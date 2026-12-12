#!/usr/bin/env python3
"""Diff the Forever world dump's creature loot and vendor stock against the KB.

The ladder in `docs/data-precedence.md` says server data owns drops and vendor
stock, and that the KB may copy a server value but is not its authority. This
tool answers what that costs: it reads the four server tables the two fields sit
in, expands the loot references, and counts where the KB (`item_sources`) agrees
with the dump, per field and per family. Nothing is written back; the migration
is a separate, carded change.

What it reads, all by name so a renamed column refuses instead of guessing:

    creature_loot_template   Entry, ItemType, Item, Chance, QuestRequired,
                             LootMode, GroupId, MinCount, MaxCount, Comment
    reference_loot_template  the same columns; a row's `ItemType` 1 points at
                             another reference entry, and that chain is expanded
                             until item rows are reached
    npc_vendor               entry, slot, item, maxcount, incrtime, ExtendedCost,
                             type
    creature                 guid, id, map, zoneId
    the KB                   item_sources (item_id, kind, source_id, name,
                             chance) plus items and npcs for the examples

A dump is the `.sql` of `TDB_full_world_forever_<date>.7z` unpacked; the KB is
`wow-forever-db/wow_forever.db`, or a `.sql` script of the same tables (the
committed fixture, so CI needs neither a 600 MB dump nor a staged data tree).

`ItemType` 0 is an item row and 1 is a reference row: the reference's own rows
are what the creature drops. A reference row's `Chance` is the group's share, so
the per-item chance is `creature row chance / rows in that reference group` --
which is exactly what the KB's builder computed, and why a KB chance that equals
no server row is a derived value, not a copy. The diff reports the three cases
apart (`match_row`, `derived_group`, `differ`) instead of calling all of them a
copy.

Families, counted not merged:

* `pair`  -- (NPC, item) presence: agree / kb_only / server_only, plus the NPC
             and item totals on each side.
* `chance`-- only for the agreeing pairs: the KB's number against the server's
             own rows. `derived_group` is named, never folded into `agree`.
* `quest_required` -- the server's quest-only rows (`QuestRequired` 1, and the
             children of a quest-only reference). The KB has no column for them,
             and they are the rows behind "where does this drop for the quest".
* `count` -- `MinCount`/`MaxCount`; `comment` -- the upstream `Comment` column
             (`VMaNGOS 1.12` and the sniff notes). The KB has neither column.
* `stock` -- `maxcount`, `incrtime`, `ExtendedCost` on the vendor side; the KB
             has none of them.

Usage:

    loot_vendor_diff.py --dump <world.sql> --kb <wow_forever.db> --document
    loot_vendor_diff.py --dump <world.sql> --kb <wow_forever.db> --report out.md
    loot_vendor_diff.py --dump <world.sql> --kb <wow_forever.db> --export
    loot_vendor_diff.py --dump <world.sql> --kb <wow_forever.db> --export --check
    loot_vendor_diff.py --dump <world.sql> --kb <wow_forever.db> --stock-export wow-site/data/vendor-stock.json
    loot_vendor_diff.py --dump <world.sql> --kb <wow_forever.db> --stock-check wow-site/data/vendor-stock.json
    loot_vendor_diff.py --self-test
    loot_vendor_diff.py --replay testing/fixtures/loot-vendor/expected.json
    loot_vendor_diff.py --check-bindings
    loot_vendor_diff.py --header          # the committed stock artifact's pin; no dump needed
    loot_vendor_diff.py --dump <world.sql> --header

`--export` writes `<root>/wow-sync/databases/server-loot/<dump stem>-<sha256[:12]>/`
with `document.json`, `source.json` and `index.json` — the flip's indexed rows
(card #231): every server drop pair indexed by item and by NPC, the chance drawn
with its group semantics, the KB's displaced percentages kept in `stale`, the
quest-only, count and comment columns recorded, and every vendor pair with its
stock columns. None carries a clock, so re-reading the same dump rewrites
identical bytes and `--check` proves it.

Exit codes: 0 the families agree, 1 a divergence was found, 2 a named gap or a
failed gate (usage, a missing table or column, an unreadable dump).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[3])
KB_DEFAULT = ROOT / "wow-sync/databases/recipes/wow-forever-db/wow_forever.db"
EXPORT_ROOT = ROOT / "wow-sync/databases/server-loot"
# From ROOT, not from this file: a copy of the script elsewhere still finds
# the tree's fixture, so the self-test can run from a planted copy.
FIXTURE = ROOT / "testing/fixtures/loot-vendor"

# Every column the answer depends on, per table. A dump that renames one refuses
# by table and column name rather than reading a zero.
TABLES = {
    "creature": ("guid", "id", "map", "zoneId"),
    "creature_loot_template": ("Entry", "ItemType", "Item", "Chance",
                               "QuestRequired", "LootMode", "GroupId",
                               "MinCount", "MaxCount", "Comment"),
    "reference_loot_template": ("Entry", "ItemType", "Item", "Chance",
                                "QuestRequired", "LootMode", "GroupId",
                                "MinCount", "MaxCount", "Comment"),
    "npc_vendor": ("entry", "slot", "item", "maxcount", "incrtime",
                   "ExtendedCost", "type"),
}
KB_TABLES = {
    "item_sources": ("item_id", "kind", "source_id", "name", "chance"),
    "items": ("id", "name"),
    "npcs": ("id", "name"),
}
SQL_ESCAPES = {"0": "\0", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a",
               "b": "\b", "\\": "\\", "'": "'", '"': '"'}
# A KB chance that came from a copied server row matches to the dump's float
# precision; the export prints three decimals, so half a unit there is equal.
# Half a unit in the third decimal -- how the KB's builder printed the value --
# plus float slack so a number that rounds up (13.4595 -> 13.460) still counts.
CHANCE_EPS = 0.0005 + 1e-9
DERIVED_EPS = 0.01
# `--check-bindings` proves a read is bound by copying it with one extra row, so
# an input large enough to make the copy the run's cost is refused by name.
BINDINGS_MAX_BYTES = 1 << 30

BINDINGS = {
    "reads": (
        {"path": "dump: creature_loot_template, reference_loot_template, "
                 "npc_vendor, creature", "kind": "source", "varies": True,
         "note": "the dump is the ladder's tier 2; a different dump is a "
                 "different answer"},
        {"path": "kb: item_sources, items, npcs", "kind": "source",
         "varies": True,
         "note": "the KB is the side under test; its rows decide every diff"},
        {"path": "limit: example rows per family", "kind": "request",
         "varies": False,
         "note": "a cap on printed examples, not on the counts; varying it "
                 "cannot change an answer"},
    ),
    "writes": ("tables", "loot", "vendor", "creature", "diff", "verdict"),
}


class Refused(Exception):
    """A named refusal: the inputs cannot answer, and the reason travels."""

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


# --- small helpers -----------------------------------------------------------

def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _int(value, default=0):
    try:
        text = str(value if value is not None else "").strip()
        return int(float(text)) if text else default
    except ValueError:
        return default


def _float(value, default=0.0):
    try:
        text = str(value if value is not None else "").strip()
        return float(text) if text else default
    except ValueError:
        return default


def _text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def dump_date(path):
    """The date the dump's own file name carries: content age, not run time."""
    match = re.search(r"(\d{4})_(\d{2})_(\d{2})", Path(path).name)
    return "-".join(match.groups()) if match else None


def dump_header(path):
    """The dump's first comment line naming a database: what built it."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.startswith("--"):
                break
            if "database" in line:
                return line[3:].strip()
    return ""


# --- the dump's SQL text -----------------------------------------------------

def read_columns(path):
    """{table: [column, ...]} for every table this tool reads."""
    wanted = set(TABLES)
    columns = {}
    current = None
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = re.match(r"CREATE TABLE `([^`]+)`", line)
            if match:
                current = match.group(1) if match.group(1) in wanted else None
                if current:
                    columns[current] = []
                continue
            if not current:
                continue
            if line.startswith(") ENGINE"):
                if not columns[current]:
                    raise Refused("table_empty", f"{current} declares no columns")
                current = None
                continue
            name = re.match(r"\s*`([^`]+)`", line)
            if name:
                columns[current].append(name.group(1))
    missing_tables = sorted(wanted - set(columns))
    if missing_tables:
        raise Refused("table_missing", ", ".join(missing_tables))
    for table, needed in TABLES.items():
        missing = [name for name in needed if name not in columns[table]]
        if missing:
            raise Refused("column_missing",
                          f"{table} lacks {', '.join(missing)}")
    return columns


def tuples(line, start):
    """Yield one list of fields per `(...)` tuple from `start`."""
    i, size = start, len(line)
    while i < size:
        while i < size and line[i] in " ,\r\n":
            i += 1
        if i >= size or line[i] == ";":
            return
        if line[i] != "(":
            raise Refused("dump_unparseable",
                          f"expected '(' at {i}: {line[i:i + 40]!r}")
        i += 1
        row = []
        while True:
            while i < size and line[i] == " ":
                i += 1
            if i >= size:
                raise Refused("dump_unparseable",
                              "an INSERT row ran off the line")
            if line[i] == "'":
                i += 1
                chunk = []
                while i < size:
                    char = line[i]
                    if char == "\\":
                        chunk.append(SQL_ESCAPES.get(line[i + 1], line[i + 1]))
                        i += 2
                    elif char == "'":
                        if i + 1 < size and line[i + 1] == "'":
                            chunk.append("'")
                            i += 2
                        else:
                            i += 1
                            break
                    else:
                        chunk.append(char)
                        i += 1
                row.append("".join(chunk))
            else:
                j = i
                while j < size and line[j] not in ",)":
                    j += 1
                token = line[i:j].strip()
                row.append(None if token.upper() == "NULL" else token)
                i = j
            while i < size and line[i] == " ":
                i += 1
            if i >= size:
                raise Refused("dump_unparseable", "unterminated tuple")
            if line[i] == ",":
                i += 1
                continue
            if line[i] == ")":
                i += 1
                break
            raise Refused("dump_unparseable",
                          f"expected ',' or ')' at {i}: {line[i:i + 40]!r}")
        yield row


def statements(path, markers):
    """Yield (table, text) for each INSERT of a table in `markers`.

    A dump writes one row list per table on one line; a hand-written fixture
    wraps it. The reader joins until the statement's own `;`, so neither shape
    is a special case, and a wrapped row is parsed rather than missed.
    """
    table, buffer = None, ""
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if table is None:
                for marker, name in markers.items():
                    position = line.find(marker)
                    if position >= 0:
                        table, buffer = name, line[position + len(marker):]
                        break
                if table is None:
                    continue
            else:
                buffer += line
            stripped = buffer.rstrip()
            if not stripped.endswith(";"):
                continue
            yield table, stripped[:-1]
            table, buffer = None, ""
    if buffer.strip():
        raise Refused("dump_unparseable",
                      f"the last {table} INSERT has no terminating ';'")


def read_dump(path):
    """The four tables of a world dump, as rows keyed by the columns read."""
    columns = read_columns(path)
    at = {table: {name: columns[table].index(name) for name in needed}
          for table, needed in TABLES.items()}
    width = {table: len(columns[table]) for table in TABLES}
    data = {table: [] for table in TABLES}
    markers = {f"INSERT INTO `{table}` VALUES": table for table in TABLES}
    for table, text in statements(path, markers):
        index = at[table]
        for row in tuples(text, 0):
            if len(row) != width[table]:
                raise Refused(
                    "dump_unparseable",
                    f"{table} row has {len(row)} fields, want {width[table]}")
            data[table].append({name: row[position]
                                for name, position in index.items()})
    empty = sorted(table for table, rows in data.items() if not rows)
    if empty:
        raise Refused("table_empty", ", ".join(empty))
    return data, columns


# --- the KB ------------------------------------------------------------------

def _sqlite_from_sql(path, workdir):
    """A `.sql` KB script as a read-only database in `workdir`."""
    target = Path(workdir) / "kb.sqlite"
    con = sqlite3.connect(target)
    try:
        con.executescript(Path(path).read_text(encoding="utf-8",
                                               errors="replace"))
        con.commit()
    finally:
        con.close()
    return target


def read_kb(path, workdir):
    """The KB's drop and vendor copies, plus the names its rows carry."""
    path = Path(path)
    if not path.is_file():
        raise Refused("kb_missing", f"no item_sources database at {path.name}")
    if path.suffix == ".sql":
        path = _sqlite_from_sql(path, workdir)
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise Refused("kb_unreadable", f"{type(exc).__name__}: {exc}") from None
    try:
        present = {row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table, needed in KB_TABLES.items():
            if table not in present:
                raise Refused("kb_table_missing", table)
            have = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
            missing = [name for name in needed if name not in have]
            if missing:
                raise Refused("kb_column_missing",
                              f"{table} lacks {', '.join(missing)}")
        drop, vendor, aggregate = {}, set(), 0
        for item, kind, source, name, chance in con.execute(
                "SELECT item_id, kind, source_id, name, chance FROM item_sources"):
            if source is None:
                continue
            source = int(source)
            if kind == "drop":
                if source == 0:
                    # The builder's own aggregate row ("19 creatures"), not a
                    # pair any server row can match.
                    aggregate += 1
                    continue
                drop[(source, int(item))] = (None if chance is None
                                             else float(chance), name)
            elif kind == "vendor":
                vendor.add((source, int(item)))
        item_names = {int(row[0]): row[1] for row in con.execute(
            "SELECT id, name FROM items")}
        npc_names = {int(row[0]): row[1] for row in con.execute(
            "SELECT id, name FROM npcs")}
    except sqlite3.Error as exc:
        raise Refused("kb_unreadable", f"{type(exc).__name__}: {exc}") from None
    finally:
        con.close()
    return {"drop": drop, "vendor": vendor, "aggregate": aggregate,
            "item_names": item_names, "npc_names": npc_names,
            "path": str(path)}


# --- loot expansion ----------------------------------------------------------

def expand_loot(loot_rows, reference_rows, kb_pairs):
    """(pairs, detail, meta) with the reference chain expanded.

    `detail` is kept only for pairs the KB also carries: the chance family
    compares one KB number against the server's rows, and holding every one of
    the dump's 1.6 million expanded rows would be a memory test, not a diff.
    """
    references = defaultdict(list)
    groups = Counter()
    for row in reference_rows:
        entry = _int(row["Entry"])
        group = _int(row["GroupId"])
        references[entry].append(row)
        groups[(entry, group)] += 1
    pairs = set()
    detail = defaultdict(list)
    counts = Counter()
    missing = set()
    nested = set()
    quest_pairs = set()

    def carry(pair, chance, group, via, quest_required):
        pairs.add(pair)
        if quest_required:
            counts["quest_required_rows"] += 1
            quest_pairs.add(pair)
        if pair in kb_pairs:
            detail[pair].append({"chance": chance, "group": group, "via": via,
                                 "quest_required": quest_required})

    for row in loot_rows:
        npc = _int(row["Entry"])
        item_type = _int(row["ItemType"])
        quest_required = _int(row["QuestRequired"]) == 1
        if item_type == 0:
            counts["item_rows"] += 1
            carry((npc, _int(row["Item"])), _float(row["Chance"]),
                  _int(row["GroupId"]), None, quest_required)
            continue
        if item_type == 1:
            counts["reference_rows"] += 1
            entry = _int(row["Item"])
            total = _float(row["Chance"])
            expanded = references.get(entry)
            if not expanded:
                missing.add(entry)
                continue
            for child in expanded:
                if _int(child["ItemType"]) != 0:
                    # A reference inside a reference: counted and named, never
                    # silently treated as an item id.
                    nested.add(entry)
                    continue
                counts["expanded_rows"] += 1
                group = _int(child["GroupId"])
                carry((npc, _int(child["Item"])), _float(child["Chance"]),
                      group, (entry, group, total, groups[(entry, group)]),
                      quest_required or _int(child["QuestRequired"]) == 1)
            continue
        counts["other_item_type_rows"] += 1
    return pairs, detail, {
        "item_rows": counts["item_rows"],
        "reference_rows": counts["reference_rows"],
        "expanded_rows": counts["expanded_rows"],
        "pairs": len(pairs),
        "items": len({item for _npc, item in pairs}),
        "npcs": len({npc for npc, _item in pairs}),
        "reference_entries": len(references),
        "reference_rows_in_tables": len(reference_rows),
        "missing_reference_entries": sorted(missing),
        "reference_chain_entries": sorted(nested),
        "other_item_type_rows": counts["other_item_type_rows"],
        "quest_required_rows": counts["quest_required_rows"],
        "quest_required_pairs": len(quest_pairs),
    }


def classify_chance(rows, kb_chance):
    """One agreeing pair's chance against the server's own rows."""
    if kb_chance is None:
        return "kb_chance_absent", None
    if any(abs(row["chance"] - kb_chance) <= CHANCE_EPS for row in rows):
        return "match_row", None
    grouped = [row for row in rows if row["chance"] == 0 and row["group"] > 0
               and row["via"] is not None]
    if grouped and len(grouped) == len(rows):
        entry, group, total, size = grouped[0]["via"]
        return "derived_group", (entry, group, total, size)
    return "differ", None


# --- the document ------------------------------------------------------------

def _example(field, pair, kb_value, server_value, verdict, names):
    """One row in the document's own format: field, item/NPC, two values."""
    npc, item = pair
    npc_name = names["npc"].get(npc) or f"npc {npc}"
    item_name = names["item"].get(item) or f"item {item}"
    return {"field": field, "npc": npc, "item": item,
            "label": f"{item_name} / {npc_name}",
            "kb": kb_value, "server": server_value, "verdict": verdict}


def build_document(dump_path, kb_path, limit=8):
    workdir = tempfile.mkdtemp(prefix="loot-vendor-")
    try:
        kb = read_kb(kb_path, workdir)
        data, columns = read_dump(dump_path)
    finally:
        for child in Path(workdir).iterdir():
            child.unlink()
        Path(workdir).rmdir()

    kb_drop = kb["drop"]
    kb_pairs = set(kb_drop)
    pairs, detail, loot_meta = expand_loot(
        data["creature_loot_template"], data["reference_loot_template"],
        kb_pairs)
    names = {"npc": kb["npc_names"], "item": kb["item_names"]}

    matching = pairs & kb_pairs
    kb_only = kb_pairs - pairs
    server_only = pairs - kb_pairs
    chance_counts = Counter()
    # Two examples per family, so a report shows a copy, a derived value and a
    # real disagreement rather than twenty rows of the first one.
    shown = Counter()
    per_family = max(1, limit // 3)
    chance_examples = []
    for pair in sorted(matching):
        kb_chance = kb_drop[pair][0]
        verdict, derived = classify_chance(detail[pair], kb_chance)
        chance_counts[verdict] += 1
        if verdict == "derived_group" and derived:
            entry, group, total, size = derived
            if size and abs(total / size - (kb_chance or 0)) <= DERIVED_EPS:
                chance_counts["derived_group_match"] += 1
        if shown[verdict] >= per_family:
            continue
        shown[verdict] += 1
        chances = sorted({row["chance"] for row in detail[pair]})
        if verdict == "match_row":
            server = f"{chances[0]:g} (server)"
        elif verdict == "derived_group" and derived:
            entry, group, total, size = derived
            server = (f"reference {entry} group {group}: {total:g} over "
                      f"{size} rows (server)")
        else:
            server = "row chances " + "-".join(f"{value:g}" for value in chances)
        chance_examples.append(_example(
            "source.chance", pair, f"{kb_chance:.3f} (kb)", server, verdict,
            names))
    order = {"match_row": 0, "derived_group": 1, "differ": 2}
    chance_examples.sort(key=lambda row: order.get(row["verdict"], 9))

    quest_required_in_kb = 0
    for pair in sorted(pairs & kb_pairs):
        if any(row["quest_required"] for row in detail[pair]):
            quest_required_in_kb += 1

    comments = Counter()
    min_max_rows = 0
    for table in ("creature_loot_template", "reference_loot_template"):
        for row in data[table]:
            comments[_text(row["Comment"])] += 1
            low, high = _int(row["MinCount"], 1), _int(row["MaxCount"], 1)
            if (low, high) != (1, 1):
                min_max_rows += 1

    drop_examples = []
    for pair in sorted(server_only)[:limit]:
        drop_examples.append(_example(
            "source.drop", pair, "no KB row", "pair present (server)",
            "differ", names))
    for pair in sorted(kb_only)[:limit]:
        drop_examples.append(_example(
            "source.drop", pair,
            f"pair present (kb), chance {(kb_drop[pair][0] or 0):.3f}",
            "no server row", "differ", names))

    creature_ids = {_int(row["id"]) for row in data["creature"]}
    maps = {_int(row["map"]) for row in data["creature"]}

    vendor_pairs = set()
    stock = Counter()
    for row in data["npc_vendor"]:
        vendor_pairs.add((_int(row["entry"]), _int(row["item"])))
        if _int(row["maxcount"]) > 0:
            stock["maxcount_rows"] += 1
        if _int(row["incrtime"]) > 0:
            stock["incrtime_rows"] += 1
        if _int(row["ExtendedCost"]) > 0:
            stock["extended_cost_rows"] += 1
    kb_vendor = kb["vendor"]
    vendor_examples = []
    for pair in sorted(kb_vendor - vendor_pairs)[:limit]:
        vendor_examples.append(_example(
            "source.vendor", pair, "sold by (kb)", "not in npc_vendor (server)",
            "differ", names))
    for pair in sorted(vendor_pairs - kb_vendor)[:limit]:
        vendor_examples.append(_example(
            "source.vendor", pair, "no KB row", "sold by (server)",
            "differ", names))

    document = {
        "ok": True,
        "header": {
            "source": f"{Path(dump_path).name} + {Path(kb_path).name}",
            "dump": {"file": Path(dump_path).name,
                     "sha256": sha256(dump_path),
                     "bytes": Path(dump_path).stat().st_size},
            "kb": {"file": Path(kb_path).name},
            "build": dump_header(dump_path),
            "generated_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "content_checked_at": dump_date(dump_path) or "undated fixture",
        },
        "bindings": echo_bindings(limit),
        "tables": {table: len(rows) for table, rows in data.items()},
        "columns": {table: list(columns[table]) for table in TABLES},
        "loot": loot_meta,
        "vendor": {
            "rows": len(data["npc_vendor"]),
            "pairs": len(vendor_pairs),
            "items": len({item for _npc, item in vendor_pairs}),
            "npcs": len({npc for npc, _item in vendor_pairs}),
            "maxcount_rows": stock.get("maxcount_rows", 0),
            "incrtime_rows": stock.get("incrtime_rows", 0),
            "extended_cost_rows": stock.get("extended_cost_rows", 0),
        },
        "creature": {"rows": len(data["creature"]),
                     "ids": len(creature_ids),
                     "maps": len(maps)},
        "diff": {
            "drop": {
                "kb_pairs": len(kb_pairs),
                "kb_aggregate_rows": kb["aggregate"],
                "kb_npcs": len({npc for npc, _item in kb_pairs}),
                "kb_items": len({item for _npc, item in kb_pairs}),
                "server_pairs": len(pairs),
                "agree": len(matching),
                "kb_only": len(kb_only),
                "server_only": len(server_only),
                "kb_npcs_in_server": len({npc for npc, _i in kb_pairs}
                                         & {npc for npc, _i in pairs}),
                "kb_items_in_server": len({i for _n, i in kb_pairs}
                                          & {i for _n, i in pairs}),
                "server_items_without_kb_row": len(
                    {i for _n, i in pairs} - {i for _n, i in kb_pairs}),
                "kb_npcs_missing": len({npc for npc, _i in kb_pairs}
                                       - {npc for npc, _i in pairs}),
                "kb_only_npcs": len({npc for npc, _i in kb_only}),
                "kb_only_items": len({i for _n, i in kb_only}),
                "server_only_npcs": len({npc for npc, _i in server_only}),
                "server_only_items": len({i for _n, i in server_only}),
                "kb_npcs_not_in_creature": sorted(
                    {npc for npc, _i in kb_pairs} - creature_ids)[:limit],
                "chance": {family: chance_counts.get(family, 0)
                           for family in ("match_row", "derived_group",
                                          "derived_group_match", "differ",
                                          "kb_chance_absent")},
                "quest_required_rows": loot_meta["quest_required_rows"],
                "quest_required_pairs": loot_meta["quest_required_pairs"],
                "quest_required_in_kb": quest_required_in_kb,
                "count_rows": min_max_rows,
                "comments": {str(key): value
                             for key, value in comments.most_common(6)},
                "comment_rows": sum(comments.values()),
                "examples": drop_examples,
                "chance_examples": chance_examples,
            },
            "vendor": {
                "kb_pairs": len(kb_vendor),
                "kb_npcs": len({npc for npc, _i in kb_vendor}),
                "kb_items": len({i for _n, i in kb_vendor}),
                "server_pairs": len(vendor_pairs),
                "agree": len(vendor_pairs & kb_vendor),
                "kb_only": len(kb_vendor - vendor_pairs),
                "server_only": len(vendor_pairs - kb_vendor),
                "kb_npcs_in_server": len({npc for npc, _i in kb_vendor}
                                         & {npc for npc, _i in vendor_pairs}),
                "kb_items_in_server": len({i for _n, i in kb_vendor}
                                          & {i for _n, i in vendor_pairs}),
                "server_items_without_kb_row": len(
                    {i for _n, i in vendor_pairs} - {i for _n, i in kb_vendor}),
                "kb_only_npcs": len({npc for npc, _i in
                                     (kb_vendor - vendor_pairs)}),
                "kb_only_items": len({i for _n, i in
                                      (kb_vendor - vendor_pairs)}),
                "server_only_npcs": len({npc for npc, _i in
                                         (vendor_pairs - kb_vendor)}),
                "server_only_items": len({i for _n, i in
                                          (vendor_pairs - kb_vendor)}),
                "stock": {family: stock.get(family, 0)
                          for family in ("maxcount_rows", "incrtime_rows",
                                         "extended_cost_rows")},
                "examples": vendor_examples,
            },
        },
    }
    document["verdict"] = _verdict(document)
    return document


def _verdict(document):
    drop = document["diff"]["drop"]
    vendor = document["diff"]["vendor"]
    if (drop["kb_only"] or drop["server_only"] or vendor["kb_only"]
            or vendor["server_only"] or drop["chance"].get("differ")
            or drop["chance"].get("derived_group")):
        return "divergent"
    return "clean"


def echo_bindings(limit):
    """The declaration, with the values actually used."""
    reads = []
    for read in BINDINGS["reads"]:
        value = limit if read["kind"] == "request" else "as named"
        reads.append(dict(read, value=value))
    return {"reads": reads, "writes": list(BINDINGS["writes"])}


# --- rendering ---------------------------------------------------------------

def _pct(part, whole):
    if not whole:
        return "0 of 0"
    return f"{part} of {whole} ({100.0 * part / whole:.1f}%)"


def render(doc):
    tables = doc["tables"]
    loot = doc["loot"]
    drop = doc["diff"]["drop"]
    vendor_diff = doc["diff"]["vendor"]
    lines = [
        "### What the dump holds",
        "",
        f"`{doc['header']['dump']['file']}` (sha256",
        f"`{doc['header']['dump']['sha256']}`), read `--document` on",
        f"{doc['header']['content_checked_at']}:",
        "",
        "| table | rows |",
        "|---|---|",
    ]
    for table in TABLES:
        lines.append(f"| `{table}` | {tables[table]:,} |")
    lines += [
        "",
        f"Loot references expand to **{loot['pairs']:,} (NPC, item) pairs** across"
        f" **{loot['items']:,} items** and **{loot['npcs']:,} creatures**:"
        f" {loot['item_rows']:,} item rows, {loot['reference_rows']:,} reference"
        f" rows through {loot['reference_entries']:,} reference entries, and"
        f" {loot['expanded_rows']:,} item rows behind them."
        f" {loot['other_item_type_rows']} rows carry an `ItemType` that is"
        " neither an item nor a reference; they are counted, not expanded."
        + (f" {len(loot['reference_chain_entries'])} reference rows point at"
           " another reference and are named, not expanded."
           if loot["reference_chain_entries"] else ""),
        "",
        "### Drops: the pairs agree, the coverage does not",
        "",
        "| family | measured |",
        "|---|---|",
        f"| KB pairs | {drop['kb_pairs']:,} |",
        f"| server pairs | {drop['server_pairs']:,} |",
        f"| agree | {drop['agree']:,} "
        f"({100.0 * drop['agree'] / drop['kb_pairs']:.2f}% of the KB's pairs) |",
        f"| KB-only pairs | {drop['kb_only']:,} |",
        f"| server-only pairs | {drop['server_only']:,} |",
        f"| KB NPCs found in the loot table | "
        f"{_pct(drop['kb_npcs_in_server'], drop['kb_npcs'])} |",
        f"| KB drop items found in the loot table | "
        f"{_pct(drop['kb_items_in_server'], drop['kb_items'])} |",
        f"| server drop items with no KB row | "
        f"{drop['server_items_without_kb_row']:,} |",
        f"| KB aggregate world-drop rows (no NPC) | "
        f"{drop['kb_aggregate_rows']:,} |",
        "",
    ]
    if drop["kb_npcs_missing"]:
        lines += [f"{drop['kb_npcs_missing']} KB NPCs have no pair in the loot"
                  " table at all; the first of them: "
                  + ", ".join(str(npc)
                              for npc in drop["kb_npcs_not_in_creature"]) + ".",
                  ""]
    if drop["examples"]:
        lines += ["```"]
        for row in drop["examples"]:
            lines.append(_row_line(row))
        lines += ["```", ""]
    lines += [
        "### Chance: copied for one agreeing pair in three, derived for the rest",
        "",
        "| chance family | pairs |",
        "|---|---|",
        f"| KB chance equals a server row | "
        f"{drop['chance'].get('match_row', 0):,} |",
        f"| KB chance is the group divided by its rows | "
        f"{drop['chance'].get('derived_group', 0):,}, of which "
        f"{drop['chance'].get('derived_group_match', 0):,} reproduce "
        "`creature chance / rows in the group` |",
        f"| neither | {drop['chance'].get('differ', 0):,} |",
        f"| KB chance absent | {drop['chance'].get('kb_chance_absent', 0):,} |",
        "",
    ]
    if drop["chance_examples"]:
        lines += ["```"]
        for row in drop["chance_examples"]:
            lines.append(_row_line(row))
        lines += ["```", ""]
    lines += [
        "A reference row's `Chance` is the group's share, so the per-item chance",
        "is `creature row chance / rows in that reference group`. The KB computed",
        "that number; it did not copy a server column.",
        "",
        "### Fields the KB has no column for",
        "",
        "| field | server rows | KB column |",
        "|---|---|---|",
        f"| `QuestRequired` | {drop['quest_required_rows']:,} rows, "
        f"{drop['quest_required_pairs']:,} pairs, of which "
        f"{drop['quest_required_in_kb']:,} are in the KB's drop rows | none |",
        f"| `MinCount`/`MaxCount` | {drop['count_rows']:,} rows where they are "
        "not 1/1 | none |",
        f"| `Comment` | {drop['comment_rows']:,} rows | none |",
        "",
        "The upstream comment is the dump's own provenance: "
        + ", ".join(f"`{value}` {count:,}"
                    for value, count in drop["comments"].items()) + ".",
        "",
        "### Vendor stock: agreement on the KB's own rows, a large unindexed rest",
        "",
        "| family | measured |",
        "|---|---|",
        f"| KB pairs | {vendor_diff['kb_pairs']:,} |",
        f"| server pairs | {vendor_diff['server_pairs']:,} |",
        f"| agree | {vendor_diff['agree']:,} "
        f"({100.0 * vendor_diff['agree'] / vendor_diff['kb_pairs']:.2f}% of the "
        "KB's pairs) |",
        f"| KB-only pairs | {vendor_diff['kb_only']:,} |",
        f"| server-only pairs | {vendor_diff['server_only']:,} |",
        f"| KB NPCs found in `npc_vendor` | "
        f"{_pct(vendor_diff['kb_npcs_in_server'], vendor_diff['kb_npcs'])} |",
        f"| KB vendor items found in `npc_vendor` | "
        f"{_pct(vendor_diff['kb_items_in_server'], vendor_diff['kb_items'])} |",
        f"| server vendor items with no KB row | "
        f"{vendor_diff['server_items_without_kb_row']:,} |",
        f"| `maxcount` set | {vendor_diff['stock'].get('maxcount_rows', 0):,} rows |",
        f"| `incrtime` set | {vendor_diff['stock'].get('incrtime_rows', 0):,} rows |",
        f"| `ExtendedCost` set | "
        f"{vendor_diff['stock'].get('extended_cost_rows', 0):,} rows |",
        "",
    ]
    if vendor_diff["examples"]:
        lines += ["```"]
        for row in vendor_diff["examples"]:
            lines.append(_row_line(row))
        lines += ["```", ""]
    lines += [f"Verdict: **{doc['verdict']}**.", ""]
    return "\n".join(lines)


ROW_VERDICT = {"match_row": "agree", "derived_group": "derived",
              "differ": "differ"}


def _row_line(row):
    """`field · item/NPC · "label" · kb value · server value · verdict`."""
    return (f"{row['field']} · {row['item']}/{row['npc']} · "
            f"\"{row['label']}\" · {row['kb']} · {row['server']} · "
            f"{ROW_VERDICT.get(row['verdict'], row['verdict'])}")


def summarise(doc):
    drop, vendor = doc["diff"]["drop"], doc["diff"]["vendor"]
    return (f"drop: {drop['agree']}/{drop['kb_pairs']} KB pairs agree,"
            f" {drop['kb_only']} KB-only, {drop['server_only']} server-only,"
            f" chance {drop['chance']};"
            f" vendor: {vendor['agree']}/{vendor['kb_pairs']} agree,"
            f" {vendor['server_only']} server-only;"
            f" verdict {doc['verdict']}")


# --- recorded absence searches -----------------------------------------------

def absence_document(dump_path, kb_path, items=None):
    """Search every held loot table plus vendor stock and the KB source index.

    This is deliberately separate from the pair-diff examples/limit: absence
    cannot be inferred from a truncated diff. The zero-source class is selected
    from the KB, with 273112 retained as the original audited claim.
    """
    dump_path, kb_path = Path(dump_path), Path(kb_path)
    if not dump_path.is_file() or not kb_path.is_file():
        raise Refused("absence_input_missing", f"{dump_path} / {kb_path}")
    columns, current = {}, None
    with dump_path.open(encoding="utf-8") as handle:
        for line in handle:
            match = re.match(r"CREATE TABLE `([^`]+)`", line)
            if match:
                name = match.group(1)
                current = name if name.endswith("_loot_template") or name == "npc_vendor" else None
                if current:
                    columns[current] = []
            elif current:
                field = re.match(r"\s*`([^`]+)`", line)
                if field:
                    columns[current].append(field.group(1))
                if line.startswith(")"):
                    current = None
    if not columns or "creature_loot_template" not in columns or "npc_vendor" not in columns:
        raise Refused("absence_tables_missing", "loot tables and npc_vendor required")
    for name, fields in columns.items():
        required = "item" if name == "npc_vendor" else "Item"
        if required not in fields:
            raise Refused("absence_column_missing", f"{name}.{required}")
    with tempfile.TemporaryDirectory(prefix="absence-kb-") as temporary:
        database = _sqlite_from_sql(kb_path, temporary) if kb_path.suffix == ".sql" else kb_path
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as conn:
            chosen = (sorted(set(int(item) for item in items)) if items is not None else
                      sorted({273112} | {row[0] for row in conn.execute(
                          "SELECT id FROM items WHERE NOT EXISTS "
                          "(SELECT 1 FROM item_sources WHERE item_id=items.id)")}))
            wanted = set(chosen)
            kb_hits = Counter()
            total = 0
            for item, in conn.execute("SELECT item_id FROM item_sources"):
                total += 1
                if item in wanted:
                    kb_hits[item] += 1
    dump_pin, kb_pin = sha256(dump_path), sha256(kb_path)
    sources = [{"source": "kb.item_sources", "pin": kb_pin,
                "query": "SELECT count(*) FROM item_sources WHERE item_id=:item",
                "rows": total, "hits": {str(k): v for k, v in sorted(kb_hits.items())},
                "verdict": "held and read" if total else "held with zero rows"}]
    counts = Counter()
    hits = {name: Counter() for name in columns}
    markers = {f"INSERT INTO `{name}` VALUES": name for name in columns}
    for name, statement in statements(dump_path, markers):
        column = "item" if name == "npc_vendor" else "Item"
        if column not in columns[name]:
            raise Refused("absence_column_missing", f"{name}.{column}")
        position = columns[name].index(column)
        for row in tuples(statement, 0):
            counts[name] += 1
            item = int(row[position])
            if item in wanted:
                hits[name][item] += 1
    for name in sorted(columns):
        column = "item" if name == "npc_vendor" else "Item"
        sources.append({"source": name, "pin": dump_pin,
                        "query": f"SELECT count(*) FROM {name} WHERE {column}=:item",
                        "rows": counts[name],
                        "hits": {str(k): v for k, v in sorted(hits[name].items())},
                        "verdict": "held and read" if counts[name] else "held with zero rows"})
    return {"schema": "notthott-absence-search/1", "items": chosen,
            "sources": sources, "tables": dict(counts),
            "header": {"dump": {"sha256": dump_pin, "file": dump_path.name},
                       "kb": {"sha256": kb_pin, "file": kb_path.name},
                       "build": "1.60.1.71139", "content_checked_at": dump_pin}}


# --- vendor stock, one row per KB vendor pair --------------------------------

def stock_document(dump_path, kb_path):
    """Per-(vendor, item) stock for the KB's own vendor sources, plus the pin.

    The pair diff counts stock columns; this answers the per-row question a
    page needs: for this vendor and this item, what does the server say it
    holds and how long until it restocks. Only pairs the KB calls a vendor
    source are carried — the capability reads nothing else, and the artifact
    stays small enough to commit. The dump itself stays out of git; the row set
    is keyed by the dump's own sha256 so a re-read of the same dump rewrites
    identical bytes and a different dump cannot pass as this one.
    """
    dump_path, kb_path = Path(dump_path), Path(kb_path)
    if not dump_path.is_file() or not kb_path.is_file():
        raise Refused("stock_input_missing", f"{dump_path} / {kb_path}")
    columns = read_columns(dump_path)
    index = {name: columns["npc_vendor"].index(name)
             for name in ("entry", "item", "maxcount", "incrtime")}
    width = len(columns["npc_vendor"])
    server = {}
    for table, text in statements(
            dump_path, {"INSERT INTO `npc_vendor` VALUES": "npc_vendor"}):
        for row in tuples(text, 0):
            if len(row) != width:
                raise Refused("dump_unparseable",
                              f"npc_vendor row has {len(row)} fields, want {width}")
            entry = _int(row[index["entry"]])
            item = _int(row[index["item"]])
            server[(entry, item)] = (_int(row[index["maxcount"]]),
                                     _int(row[index["incrtime"]]))
    with tempfile.TemporaryDirectory(prefix="stock-kb-") as temporary:
        database = (_sqlite_from_sql(kb_path, temporary)
                    if kb_path.suffix == ".sql" else kb_path)
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as conn:
            kb_pairs = {(int(source), int(item))
                        for item, source in conn.execute(
                            "SELECT item_id, source_id FROM item_sources "
                            "WHERE kind='vendor' AND source_id IS NOT NULL "
                            "AND source_id <> 0")}
    pairs = []
    unlocated = 0
    for entry, item in sorted(kb_pairs):
        stock = server.get((entry, item))
        if stock is None:
            unlocated += 1
            continue
        pairs.append({"vendor": entry, "item": item,
                      "maxcount": stock[0], "incrtime": stock[1]})
    dump_pin, kb_pin = sha256(dump_path), sha256(kb_path)
    return {
        "schema": "notthott-vendor-stock/1",
        "source": {
            "dump": {"file": dump_path.name, "sha256": dump_pin},
            "kb": {"file": kb_path.name, "sha256": kb_pin},
            "build": "1.60.1.71139",
            "content_checked_at": dump_pin,
        },
        "tables": {"npc_vendor": len(server), "kb_vendor_pairs": len(kb_pairs)},
        "pairs": pairs,
        "unlocated": {"pairs": unlocated},
    }


def _stock_body(document):
    return json.dumps(document, indent=2, sort_keys=True,
                      ensure_ascii=False) + "\n"


def write_stock(document, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_stock_body(document), encoding="utf-8", newline="")
    return path


def check_stock(document, path):
    """Rebuild and byte-compare, so the committed artifact is provably current."""
    path = Path(path)
    if not path.is_file():
        raise Refused("stock_missing", f"{path} is not in the tree")
    actual = path.read_text(encoding="utf-8")
    if actual != _stock_body(document):
        raise Refused("stock_stale",
                      f"{path} differs from a rebuild over the same dump")
    return len(actual)


def artifact_header(path):
    """The committed stock artifact's own pin, read without the world dump.

    `--header` is the proof gate's provenance command, and CI has no 15 GB dump,
    so what it can honestly show is which dump and KB the committed pairs were
    rebuilt from, pinned by sha256 — the same pin `--stock-check` compares a
    rebuild against.
    """
    path = Path(path)
    if not path.is_file():
        raise Refused("stock_missing", f"{path} is not in the tree")
    document = json.loads(path.read_text(encoding="utf-8"))
    source = document.get("source") or {}
    dump = source.get("dump") or {}
    kb = source.get("kb") or {}
    return {
        "header": {
            "source": (f"the committed stock artifact {path.name}, rebuilt "
                       f"from the world dump {dump.get('file')} "
                       f"({dump.get('sha256')}) against {kb.get('file')} "
                       f"({kb.get('sha256')})"),
            "build": source.get("build"),
            "content_checked_at": source.get("content_checked_at"),
            "tables": document.get("tables"),
            "unlocated": document.get("unlocated"),
        }
    }


# --- export ------------------------------------------------------------------

def export_dir(dump_path):
    return EXPORT_ROOT / f"{Path(dump_path).stem}-{sha256(dump_path)[:12]}"


def _export_body(doc):
    body = {key: value for key, value in doc.items() if key != "header"}
    return json.dumps(body, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_export(doc, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    # The document's clock is the header's; the export is the facts, keyed by
    # the dump's own hash, so a second read rewrites the same bytes.
    (directory / "document.json").write_text(_export_body(doc), encoding="utf-8")
    source = {
        "dump": doc["header"]["dump"],
        "kb": doc["header"]["kb"],
        "build": doc["header"]["build"],
        "content_checked_at": doc["header"]["content_checked_at"],
        "tables": doc["tables"],
    }
    (directory / "source.json").write_text(
        json.dumps(source, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return directory


def check_export(doc, directory):
    """Rebuild and byte-compare, so a rebuild is provably identical."""
    path = Path(directory) / "document.json"
    if not path.is_file():
        raise Refused("export_missing", f"{path.name} is not in {directory}")
    expected = _export_body(doc)
    actual = path.read_text(encoding="utf-8")
    if actual != expected:
        raise Refused("export_stale", f"{path} differs from a rebuild")
    return len(expected)


# --- the flip index ----------------------------------------------------------

FLIP_INDEX_NAME = "index.json"


def _index_row(by_item, item, npc):
    """One indexed row by item then NPC, or None. Shared by the checks."""
    for row in by_item.get(str(item), ()):
        if row["npc"] == npc and row["item"] == item:
            return row
    return None


def flip_index(dump_path, kb_path):
    """The indexed server rows the flip draws: every drop and vendor pair, the
    fields the KB never had included.

    Drops are indexed by item and by NPC, because the item page asks which
    creature drops an item and the NPC page asks the reverse; both indexes name
    the same rows, one row object each. A row's chance is the server's own
    `Chance` where the row carries one; a reference-expanded row whose `Chance`
    is 0 draws the creature row's share divided by the rows in its group -- the
    group semantics the KB's builder computed, and the number the diff's
    `derived_group_match` family reproduces. Where the KB also carries the pair
    and its chance matches no server row and its group derivation does not
    reproduce, the KB's percentage is kept in the row's `stale`, the way the
    quest facts keep a displaced description. The quest-only flag
    (`QuestRequired`), the count (`MinCount`/`MaxCount`, recorded where they are
    not 1/1) and the upstream `Comment` ride on the row.

    Vendor stock indexes every `npc_vendor` pair by vendor and by item with the
    `maxcount`, `incrtime`, `ExtendedCost` and `type` columns the KB has no
    counterpart for. The artifact carries no clock: a re-read of the same dump
    and KB rewrites identical bytes, and `--check` proves it.
    """
    workdir = tempfile.mkdtemp(prefix="loot-flip-")
    try:
        kb = read_kb(kb_path, workdir)
        data, _columns = read_dump(dump_path)
    finally:
        for child in Path(workdir).iterdir():
            child.unlink()
        Path(workdir).rmdir()

    references = defaultdict(list)
    groups = Counter()
    for row in data["reference_loot_template"]:
        entry = _int(row["Entry"])
        references[entry].append(row)
        groups[(entry, _int(row["GroupId"]))] += 1

    kb_drop = kb["drop"]
    by_item = defaultdict(list)
    by_npc = defaultdict(list)
    pair_rows = defaultdict(list)      # KB pairs: the rows that carry `stale`
    pair_compare = defaultdict(list)   # KB pairs: the rows classify_chance reads
    pair_ids = set()
    counts = Counter()
    quest_pairs = set()
    missing = set()
    nested = set()

    def emit(npc, item, chance, quest_required, min_count, max_count, comment,
             raw_chance, group, via):
        row = {"npc": npc, "item": item, "chance": chance}
        if quest_required:
            row["quest_required"] = True
            counts["quest_required_rows"] += 1
            quest_pairs.add((npc, item))
        if (min_count, max_count) != (1, 1):
            row["min_count"] = min_count
            row["max_count"] = max_count
        if comment:
            row["comment"] = comment
        by_item[item].append(row)
        by_npc[npc].append(row)
        pair_ids.add((npc, item))
        if (npc, item) in kb_drop:
            pair_rows[(npc, item)].append(row)
            pair_compare[(npc, item)].append(
                {"chance": raw_chance, "group": group, "via": via})

    for row in data["creature_loot_template"]:
        npc = _int(row["Entry"])
        item_type = _int(row["ItemType"])
        quest_required = _int(row["QuestRequired"]) == 1
        comment = _text(row["Comment"])
        if item_type == 0:
            raw = _float(row["Chance"])
            emit(npc, _int(row["Item"]), raw, quest_required,
                 _int(row["MinCount"], 1), _int(row["MaxCount"], 1), comment,
                 raw, _int(row["GroupId"]), None)
            continue
        if item_type == 1:
            entry = _int(row["Item"])
            total = _float(row["Chance"])
            children = references.get(entry)
            if not children:
                missing.add(entry)
                continue
            for child in children:
                if _int(child["ItemType"]) != 0:
                    # A reference inside a reference: named, never expanded,
                    # exactly as the diff names it.
                    nested.add(entry)
                    continue
                raw = _float(child["Chance"])
                group = _int(child["GroupId"])
                size = groups[(entry, group)]
                if raw > 0:
                    chance = raw
                elif group > 0 and size:
                    # The group's share over its rows: the KB's own formula.
                    chance = total / size
                else:
                    chance = raw
                emit(npc, _int(child["Item"]), chance,
                     quest_required or _int(child["QuestRequired"]) == 1,
                     _int(child["MinCount"], 1), _int(child["MaxCount"], 1),
                     _text(child["Comment"]), raw, group,
                     (entry, group, total, size))
            continue
        counts["other_item_type_rows"] += 1

    # The stale verdict is the diff's own verdict: a KB chance that matches a
    # server row, or whose group derivation reproduces, is kept as it stands;
    # the one that agrees with neither is the displaced loser and travels in
    # `stale` on every server row of the pair.
    stale_pairs = 0
    for pair in sorted(pair_rows):
        kb_chance = kb_drop[pair][0]
        verdict, derived = classify_chance(pair_compare[pair], kb_chance)
        if verdict in ("match_row", "kb_chance_absent"):
            continue
        if verdict == "derived_group" and derived:
            _entry, _group, total, size = derived
            if size and abs(total / size - (kb_chance or 0)) <= DERIVED_EPS:
                continue
        stale_pairs += 1
        for row in pair_rows[pair]:
            row["stale"] = {"chance": kb_chance}

    vendor_by_vendor = defaultdict(list)
    vendor_by_item = defaultdict(list)
    stock = Counter()
    for row in data["npc_vendor"]:
        vendor = _int(row["entry"])
        item = _int(row["item"])
        vrow = {"vendor": vendor, "item": item,
                "maxcount": _int(row["maxcount"]),
                "incrtime": _int(row["incrtime"]),
                "extended_cost": _int(row["ExtendedCost"]),
                "type": _int(row["type"])}
        vendor_by_vendor[vendor].append(vrow)
        vendor_by_item[item].append(vrow)
        if vrow["maxcount"]:
            stock["maxcount_rows"] += 1
        if vrow["incrtime"]:
            stock["incrtime_rows"] += 1
        if vrow["extended_cost"]:
            stock["extended_cost_rows"] += 1

    return {
        "schema": "notthott-server-flip/1",
        "source": {
            "dump": {"file": Path(dump_path).name,
                     "sha256": sha256(dump_path),
                     "bytes": Path(dump_path).stat().st_size},
            "kb": {"file": Path(kb_path).name, "sha256": sha256(kb_path)},
            "build": "1.60.1.71139",
            "dump_build": dump_header(dump_path),
            "content_checked_at": dump_date(dump_path) or "undated fixture",
        },
        "tables": {table: len(rows) for table, rows in data.items()},
        "drops": {
            "by_item": {str(item): rows for item, rows in sorted(by_item.items())},
            "by_npc": {str(npc): rows for npc, rows in sorted(by_npc.items())},
            "rows": sum(len(rows) for rows in by_item.values()),
            "pairs": len(pair_ids),
            "items": len(by_item),
            "npcs": len(by_npc),
            "quest_required_rows": counts["quest_required_rows"],
            "quest_required_pairs": len(quest_pairs),
            "stale_pairs": stale_pairs,
            "missing_reference_entries": sorted(missing),
            "reference_chain_entries": sorted(nested),
            "other_item_type_rows": counts["other_item_type_rows"],
        },
        "vendor": {
            "by_vendor": {str(vendor): rows
                          for vendor, rows in sorted(vendor_by_vendor.items())},
            "by_item": {str(item): rows
                        for item, rows in sorted(vendor_by_item.items())},
            "rows": sum(len(rows) for rows in vendor_by_vendor.values()),
            "vendors": len(vendor_by_vendor),
            "items": len(vendor_by_item),
            "maxcount_rows": stock.get("maxcount_rows", 0),
            "incrtime_rows": stock.get("incrtime_rows", 0),
            "extended_cost_rows": stock.get("extended_cost_rows", 0),
        },
    }


def _flip_body(document):
    return (json.dumps(document, separators=(",", ":"), ensure_ascii=False)
            + "\n")


def write_flip_index(document, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / FLIP_INDEX_NAME
    path.write_text(_flip_body(document), encoding="utf-8", newline="")
    return path


def check_flip_index(document, directory):
    """Rebuild and byte-compare, so the index is provably a rebuild."""
    path = Path(directory) / FLIP_INDEX_NAME
    if not path.is_file():
        raise Refused("export_missing", f"{path.name} is not in {directory}")
    expected = _flip_body(document)
    actual = path.read_text(encoding="utf-8")
    if actual != expected:
        raise Refused("export_stale", f"{path} differs from a rebuild")
    return len(expected)


# --- bindings audit ----------------------------------------------------------

def _copy_with_row(source, target, line):
    size = Path(source).stat().st_size
    if size > BINDINGS_MAX_BYTES:
        raise Refused("bindings_input_too_large",
                      f"{Path(source).name} is {size} bytes; the audit copies "
                      f"the input and the cap is {BINDINGS_MAX_BYTES} bytes. "
                      "Run it on the committed fixture instead.")
    with open(target, "wb") as out, open(source, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            out.write(block)
        out.write(line.encode("utf-8"))


def check_bindings(dump_path, kb_path):
    """Prove each declared read reaches the answer: plant a row, watch it move."""
    base = build_document(dump_path, kb_path)
    with tempfile.TemporaryDirectory(prefix="loot-bindings-") as tmp:
        planted = Path(tmp) / "planted.sql"
        _copy_with_row(
            dump_path, planted,
            "INSERT INTO `creature_loot_template` VALUES "
            "(99999998,0,99999998,1,0,1,0,1,1,'bindings sentinel');\n")
        moved = build_document(planted, kb_path)
        delta = (moved["diff"]["drop"]["server_pairs"]
                 - base["diff"]["drop"]["server_pairs"])
        if delta != 1:
            raise Refused("binding_frozen:dump",
                          f"a planted loot row moved server_pairs by {delta}, "
                          "not 1")
        if Path(kb_path).suffix == ".sql":
            planted_kb = Path(tmp) / "planted-kb.sql"
            _copy_with_row(
                kb_path, planted_kb,
                "INSERT INTO `item_sources` VALUES "
                "(99999998,'drop',99999998,'sentinel',1,1,NULL,NULL,1.0);\n")
        else:
            planted_kb = Path(tmp) / "planted-kb.db"
            planted_kb.write_bytes(Path(kb_path).read_bytes())
            con = sqlite3.connect(planted_kb)
            try:
                con.execute("INSERT INTO item_sources (item_id, kind, source_id,"
                            " name, chance) VALUES (99999998,'drop',99999998,"
                            "'sentinel',1.0)")
                con.commit()
            finally:
                con.close()
        moved = build_document(dump_path, planted_kb)
        delta = (moved["diff"]["drop"]["kb_pairs"]
                 - base["diff"]["drop"]["kb_pairs"])
        if delta != 1:
            raise Refused("binding_frozen:kb",
                          f"a planted KB row moved kb_pairs by {delta}, not 1")
    print("BINDINGS OK dump=+1 pair kb=+1 pair limit=8 (declared not varying)")
    return 0


# --- replay ------------------------------------------------------------------

def count_leaves(value):
    if isinstance(value, dict):
        return sum(count_leaves(child) for child in value.values())
    if isinstance(value, list):
        return sum(count_leaves(child) for child in value)
    return 1


def compare_expected(actual, expected, path=""):
    """Every key the expectation names must match exactly; order included."""
    problems = []
    for key, value in expected.items():
        here = f"{path}{key}"
        if not isinstance(actual, dict) or key not in actual:
            problems.append(f"{here}: the document has no such key")
            continue
        found = actual[key]
        if isinstance(value, dict):
            if not isinstance(found, dict):
                problems.append(f"{here}: not an object")
                continue
            problems.extend(compare_expected(found, value, f"{here}."))
        elif isinstance(value, list):
            if not isinstance(found, list) or len(found) != len(value):
                problems.append(f"{here}: {len(found) if isinstance(found, list) else found!r}"
                                f" row(s), expected {len(value)}")
                continue
            for index, (left, right) in enumerate(zip(found, value)):
                if isinstance(right, dict):
                    if not isinstance(left, dict):
                        problems.append(f"{here}[{index}]: not an object")
                        continue
                    problems.extend(compare_expected(left, right,
                                                     f"{here}[{index}]."))
                elif left != right:
                    problems.append(f"{here}[{index}]: {left!r} != {right!r}")
        elif value != found:
            problems.append(f"{here}: {found!r} != {value!r}")
    return problems


def replay(expected_path):
    """Compare the document against a hand-written expectation."""
    expected_path = Path(expected_path)
    if not expected_path.is_file():
        raise Refused("replay_missing", f"no expectation at {expected_path}")
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    dump = expected_path.parent / expected["inputs"]["dump"]
    kb = expected_path.parent / expected["inputs"]["kb"]
    document = build_document(dump, kb, limit=expected.get("limit", 8))
    problems = compare_expected(document, expected.get("expect") or {})
    if problems:
        print(f"REPLAY FAIL - {len(problems)} field(s) differ")
        for line in problems:
            print(f"  {line}")
        return 1
    checked = count_leaves(expected.get("expect") or {})
    print(f"REPLAY OK {checked} field(s) match {expected_path.name}")
    return 0


# --- self-test ---------------------------------------------------------------

CHECKS = (
    "the four tables are read",
    "a reference row expands to its items",
    "QuestRequired is carried",
    "MinCount/MaxCount are carried",
    "the comment is carried",
    "a copied chance matches within the dump's precision",
    "a grouped chance of zero is derived, not copied",
    "vendor stock columns are carried",
    "the world-drop aggregate rows are not pairs",
    "a quest-required reference carries its flag to its items",
    "the examples are ordered by NPC then item",
    "the document matches the hand-written expectation",
    "the flip index draws the group's share over its rows",
    "the flip index records the quest-only rows",
    "the flip index carries the count and comment columns",
    "the flip index carries the vendor stock columns",
    "the two drop indexes name the same rows",
    "the flip index keeps the KB's displaced chance in stale",
)

PLANTS = (
    ("reference expansion skipped",
     'if item_type == 1:\n            counts["reference_rows"] += 1',
     'if item_type == 1:\n            counts["reference_rows"] += 1\n'
     '            continue'),
    ("QuestRequired dropped",
     'if quest_required:\n            counts["quest_required_rows"] += 1',
     'if False:\n            counts["quest_required_rows"] += 1'),
    ("MinCount/MaxCount dropped",
     'if (low, high) != (1, 1):\n                min_max_rows += 1',
     'if False:\n                min_max_rows += 1'),
    ("the comment dropped",
     'comments[_text(row["Comment"])] += 1',
     'comments[None] += 1'),
    ("chance compared exactly",
     'if any(abs(row["chance"] - kb_chance) <= CHANCE_EPS for row in rows):',
     'if any(row["chance"] == kb_chance for row in rows):'),
    ("a grouped chance treated as a copy",
     'grouped = [row for row in rows if row["chance"] == 0 '
     'and row["group"] > 0\n               and row["via"] is not None]',
     'grouped = []'),
    ("vendor stock dropped",
     'if _int(row["maxcount"]) > 0:\n            stock["maxcount_rows"] += 1',
     'if False:\n            stock["maxcount_rows"] += 1'),
    ("a quest-only reference stops propagating its flag",
     'quest_required or _int(child["QuestRequired"]) == 1)',
     '_int(child["QuestRequired"]) == 1)'),
    ("examples unsorted",
     'for pair in sorted(server_only)[:limit]:',
     'for pair in sorted(server_only, reverse=True)[:limit]:'),
    ("the group share is not divided in the index",
     "elif group > 0 and size:\n"
     "                    # The group's share over its rows: the KB's own formula.\n"
     "                    chance = total / size",
     "elif group > 0 and size:\n"
     "                    # The group's share over its rows: the KB's own formula.\n"
     "                    chance = total"),
    ("the displaced KB chance is not kept",
     'for row in pair_rows[pair]:\n'
     '            row["stale"] = {"chance": kb_chance}',
     'if False:\n'
     '            row["stale"] = {"chance": kb_chance}'),
    ("the index drops the quest flag",
     'if quest_required:\n'
     '            row["quest_required"] = True',
     'if False:\n'
     '            row["quest_required"] = True'),
)

# The plants whose defect lives in the flip index, not the diff document: the
# case that must go red reads the index, so the plant loop has to build one.
INDEX_PLANTS = frozenset((
    "the group share is not divided in the index",
    "the displaced KB chance is not kept",
    "the index drops the quest flag",
))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _plant_caught(name, planted):
    """Did the planted defect move the number its check reads?"""
    drop = planted["diff"]["drop"]
    if name == "reference expansion skipped":
        return planted["loot"]["pairs"] < 7
    if name == "QuestRequired dropped":
        return drop["quest_required_rows"] == 0
    if name == "MinCount/MaxCount dropped":
        return drop["count_rows"] == 0
    if name == "the comment dropped":
        return drop["comments"].get("None") == 11
    if name == "chance compared exactly":
        return drop["chance"].get("match_row", 0) < 3
    if name == "a grouped chance treated as a copy":
        return drop["chance"].get("derived_group", 0) == 0
    if name == "a quest-only reference stops propagating its flag":
        return drop["quest_required_pairs"] < 2
    if name == "vendor stock dropped":
        return planted["diff"]["vendor"]["stock"].get("maxcount_rows", 0) == 0
    if name == "examples unsorted":
        order = [(row["npc"], row["item"]) for row in drop["examples"]]
        return order != sorted(order)
    return False


def _index_plant_caught(name, planted):
    """Did the planted defect move the number the index checks read?

    The planted index is built over the planted KB, so the stale case has a
    pair the server disagrees with to lose.
    """
    drops = planted["drops"]
    if name == "the group share is not divided in the index":
        row = _index_row(drops["by_item"], 203, 9002)
        return row is not None and row["chance"] != 50.0
    if name == "the displaced KB chance is not kept":
        row = _index_row(drops["by_item"], 200, 9002)
        return row is not None and "stale" not in row
    if name == "the index drops the quest flag":
        return drops["quest_required_rows"] == 0
    return False


def self_test():
    failures = 0
    dump = FIXTURE / "world.sql"
    kb = FIXTURE / "kb.sql"
    expected_path = FIXTURE / "expected.json"
    for path in (dump, kb, expected_path):
        if not path.is_file():
            print(f"SELFTEST FAIL - the fixture {path.name} is missing")
            return 1

    def check(name, condition, detail=""):
        nonlocal failures
        if not condition:
            print(f"SELFTEST FAIL - {name}: {detail}")
            failures += 1

    document = build_document(dump, kb)
    drop = document["diff"]["drop"]
    check("the four tables are read",
          document["tables"] == {"creature": 2, "creature_loot_template": 6,
                                 "reference_loot_template": 5,
                                 "npc_vendor": 2}, document["tables"])
    check("a reference row expands to its items",
          document["loot"]["pairs"] == 8
          and document["loot"]["expanded_rows"] == 5,
          document["loot"]["pairs"])
    check("QuestRequired is carried",
          drop["quest_required_rows"] == 2 and drop["quest_required_pairs"] == 2
          and drop["quest_required_in_kb"] == 0, drop["quest_required_rows"])
    check("a quest-required reference carries its flag to its items",
          drop["quest_required_pairs"] == 2 and drop["quest_required_rows"] == 2
          and (9002, 205) in {(row["npc"], row["item"])
                              for row in drop["examples"]},
          drop["quest_required_pairs"])
    check("MinCount/MaxCount are carried", drop["count_rows"] == 2,
          drop["count_rows"])
    check("the comment is carried",
          drop["comments"].get("VMaNGOS 1.12") == 9
          and drop["comment_rows"] == 11, drop["comments"])
    check("a copied chance matches within the dump's precision",
          drop["chance"].get("match_row") == 3, drop["chance"])
    check("a grouped chance of zero is derived, not copied",
          drop["chance"].get("derived_group") == 1
          and drop["chance"].get("derived_group_match") == 1, drop["chance"])
    check("vendor stock columns are carried",
          document["diff"]["vendor"]["stock"].get("maxcount_rows") == 1
          and document["diff"]["vendor"]["stock"].get("incrtime_rows") == 1,
          document["diff"]["vendor"]["stock"])
    check("the world-drop aggregate rows are not pairs",
          drop["kb_aggregate_rows"] == 1 and drop["kb_pairs"] == 4
          and drop["agree"] == 4,
          (drop["kb_aggregate_rows"], drop["kb_pairs"]))
    order = [(row["npc"], row["item"]) for row in drop["examples"]]
    check("the examples are ordered by NPC then item", order == sorted(order),
          order)

    problems = compare_expected(document, json.loads(
        expected_path.read_text(encoding="utf-8")).get("expect") or {})
    check("the document matches the hand-written expectation", not problems,
          problems[:3])

    # The flip index: the fixture's rows carry every shape the index must draw
    # -- a copied chance, a grouped chance of zero, a quest-only row, counts
    # other than 1/1, a comment, vendor stock. The stale case needs a KB row
    # the server disagrees with, so the KB gets one planted copy.
    flip = flip_index(dump, kb)
    drops = flip["drops"]
    check("the flip index draws the group's share over its rows",
          _index_row(drops["by_item"], 203, 9002)["chance"] == 50.0
          and _index_row(drops["by_item"], 204, 9002)["chance"] == 50.0
          and _index_row(drops["by_item"], 100, 9001)["chance"] == 80.8736
          and _index_row(drops["by_item"], 201, 9001)["chance"] == 50.0,
          drops["by_item"].get("203"))
    check("the flip index records the quest-only rows",
          drops["quest_required_rows"] == 2
          and drops["quest_required_pairs"] == 2
          and _index_row(drops["by_item"], 400, 9001).get("quest_required") is True
          and _index_row(drops["by_item"], 205, 9002).get("quest_required") is True,
          drops["quest_required_rows"])
    check("the flip index carries the count and comment columns",
          _index_row(drops["by_item"], 100, 9001).get("max_count") == 3
          and _index_row(drops["by_item"], 100, 9001).get("comment")
          == "VMaNGOS 1.12"
          and _index_row(drops["by_item"], 201, 9001).get("min_count") == 2
          and "min_count" not in _index_row(drops["by_item"], 200, 9002),
          "1/3 and 2/4 recorded, 1/1 absent")
    check("the flip index carries the vendor stock columns",
          flip["vendor"]["by_item"]["300"][0].get("maxcount") == 2
          and flip["vendor"]["by_item"]["300"][0].get("incrtime") == 3600
          and flip["vendor"]["by_item"]["301"][0].get("maxcount") == 0
          and len(flip["vendor"]["by_vendor"]["9002"]) == 2,
          flip["vendor"])
    check("the two drop indexes name the same rows",
          sorted((row["npc"], row["item"])
                 for rows in drops["by_item"].values() for row in rows)
          == sorted((row["npc"], row["item"])
                    for rows in drops["by_npc"].values() for row in rows),
          "by_item and by_npc disagree")

    with tempfile.TemporaryDirectory(prefix="loot-flip-cases-") as work:
        kb_stale = Path(work) / "kb-stale.sql"
        kb_stale.write_text(
            kb.read_text(encoding="utf-8")
            + "INSERT INTO `item_sources` VALUES "
              "(200,'drop',9002,'Fixture Ore',1,2,'Fixture Zone',NULL,5.0);\n",
            encoding="utf-8")
        stale_flip = flip_index(dump, kb_stale)
        row = _index_row(stale_flip["drops"]["by_item"], 200, 9002)
        check("the flip index keeps the KB's displaced chance in stale",
              row is not None and row.get("stale") == {"chance": 5.0}
              and stale_flip["drops"]["stale_pairs"] == 1
              and flip["drops"]["stale_pairs"] == 0,
              row)

        # Each plant is a real defect in a copy of this file, and the same case
        # that passed above has to go red. A plant whose anchor has moved is a
        # failed case, not a silent skip.
        source_text = HERE.read_text(encoding="utf-8")
        # The anchors are quoted in PLANTS below, so a plant is a unique change in
        # the code that precedes the table -- counting the table too would find
        # every anchor twice and refuse a correct case.
        code_text = source_text[:source_text.index("PLANTS = (")] + "PLANTS = ()\n"
        for slot, (name, old, new) in enumerate(PLANTS, start=1):
            if code_text.count(old) != 1:
                print(f"SELFTEST FAIL - plant {name!r}: its anchor appears "
                      f"{code_text.count(old)} times, want exactly 1")
                failures += 1
                continue
            path = Path(work) / f"plant{slot}.py"
            path.write_text(code_text.replace(old, new), encoding="utf-8")
            try:
                module = _load(path, f"loot_plant_{slot}")
                if name in INDEX_PLANTS:
                    planted = module.flip_index(dump, kb_stale)
                else:
                    planted = module.build_document(dump, kb)
            except Exception as exc:  # a crash is a red case, named
                print(f"SELFTEST FAIL - plant {name!r} crashed: "
                      f"{type(exc).__name__}: {exc}")
                failures += 1
                continue
            if name in INDEX_PLANTS:
                caught = _index_plant_caught(name, planted)
            else:
                caught = _plant_caught(name, planted)
            if not caught:
                print(f"SELFTEST FAIL - plant {name!r} changed nothing the "
                      "checks read")
                failures += 1

    if failures:
        print(f"SELFTEST FAIL - {failures} failure(s)")
        return 1
    print(f"SELFTEST OK {len(CHECKS)} checks, {len(PLANTS)} planted defects "
          "caught")
    return 0


# --- CLI ---------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Diff Forever drops and vendor stock against the KB.")
    parser.add_argument("--absence", action="store_true",
                        help="record searches for all KB items with no source row")
    parser.add_argument("--dump", help="the unpacked world dump (.sql)")
    parser.add_argument("--kb", default=str(KB_DEFAULT),
                        help="the KB database, or a .sql script of its tables")
    parser.add_argument("--document", action="store_true",
                        help="one JSON object, the machine contract")
    parser.add_argument("--report", help="write the markdown report here")
    parser.add_argument("--export", action="store_true",
                        help="write the keyed export under wow-sync/databases/")
    parser.add_argument("--check", action="store_true",
                        help="with --export: rebuild and byte-compare")
    parser.add_argument("--stock-export", metavar="PATH",
                        help="write the per-(vendor,item) stock artifact here")
    parser.add_argument("--stock-check", metavar="PATH",
                        help="rebuild the stock artifact and byte-compare it")
    parser.add_argument("--limit", type=int, default=8,
                        help="example rows printed per family (default 8)")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", metavar="EXPECTED",
                        help="compare against a hand-written expectation")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove each read reaches the answer")
    parser.add_argument("--header", action="store_true",
                        help="print only the provenance header")
    parser.add_argument("--root", help="override the export root")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.replay:
        try:
            return replay(args.replay)
        except Refused as exc:
            print(f"REPLAY REFUSED {exc.code}: {exc.detail}", file=sys.stderr)
            return 2
    if args.check_bindings:
        try:
            return check_bindings(args.dump or str(FIXTURE / "world.sql"),
                                  args.kb if args.dump
                                  else str(FIXTURE / "kb.sql"))
        except Refused as exc:
            print(f"BINDINGS FAIL {exc.code}: {exc.detail}", file=sys.stderr)
            return 2

    if args.header and not args.dump:
        path = (Path(args.stock_check) if args.stock_check
                else ROOT / "wow-site/data/vendor-stock.json")
        try:
            print(json.dumps(artifact_header(path), indent=2))
        except Refused as exc:
            print(f"REFUSED {exc.code}: {exc.detail}", file=sys.stderr)
            return 2
        except (OSError, ValueError) as exc:
            print(f"REFUSED stock_unreadable: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.stock_export or args.stock_check:
        if not args.dump:
            parser.error("--dump is required with --stock-export/--stock-check")
        try:
            document = stock_document(args.dump, args.kb)
            if args.stock_check:
                size = check_stock(document, args.stock_check)
                print(f"STOCK OK {args.stock_check} ({size} bytes, "
                      f"rebuild identical; {len(document['pairs'])} pairs, "
                      f"{document['unlocated']['pairs']} unlocated)")
            else:
                path = write_stock(document, args.stock_export)
                print(f"STOCK OK {path} ({len(document['pairs'])} pairs, "
                      f"{document['unlocated']['pairs']} unlocated, dump "
                      f"{document['source']['dump']['sha256'][:12]})")
        except Refused as exc:
            print(f"STOCK FAIL {exc.code}: {exc.detail}", file=sys.stderr)
            return 2
        return 0

    if not args.dump:
        parser.error("--dump is required")
    try:
        document = (absence_document(args.dump, args.kb) if args.absence else
                    build_document(args.dump, args.kb, limit=args.limit))
    except Refused as exc:
        if args.document:
            print(json.dumps({"ok": False, "refused": exc.code,
                              "detail": exc.detail}, ensure_ascii=False))
        else:
            print(f"ERROR {exc.code}: {exc.detail}", file=sys.stderr)
        return 2

    if args.header:
        print(json.dumps({"header": document["header"]}, indent=2))
        return 0
    if args.export:
        root = Path(args.root) if args.root else EXPORT_ROOT
        directory = root / (export_dir(args.dump).name + ("-absence" if args.absence else ""))
        try:
            if args.check:
                size = check_export(document, directory)
                line = f"EXPORT OK {directory} ({size} bytes, rebuild identical)"
                if not args.absence:
                    index = flip_index(args.dump, args.kb)
                    isize = check_flip_index(index, directory)
                    line += (f"; FLIP INDEX OK {FLIP_INDEX_NAME} ({isize} "
                             f"bytes, rebuild identical)")
            else:
                write_export(document, directory)
                line = f"EXPORT OK {directory}"
                if not args.absence:
                    index = flip_index(args.dump, args.kb)
                    path = write_flip_index(index, directory)
                    drops = index["drops"]
                    line += (f"; FLIP INDEX OK {path} ({drops['rows']:,} drop"
                             f" rows over {drops['pairs']:,} pairs,"
                             f" {index['vendor']['rows']:,} vendor rows,"
                             f" {drops['stale_pairs']:,} stale pairs)")
        except Refused as exc:
            print(f"EXPORT FAIL {exc.code}: {exc.detail}", file=sys.stderr)
            return 2
        print(line)
    if args.absence:
        if args.document:
            print(json.dumps(document, indent=2, sort_keys=True))
        else:
            print(f"ABSENCE OK {len(document['items'])} items, "
                  f"{len(document['sources'])} pinned searches")
        return 0
    if args.report:
        page = Path(args.report)
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(render(document) + "\n", encoding="utf-8")
        print(f"report: {page}")
    if args.document:
        print(json.dumps(document, ensure_ascii=False, indent=2))
    else:
        print(summarise(document))
    return 0 if document["verdict"] == "clean" else 1


if __name__ == "__main__":
    sys.exit(main())
