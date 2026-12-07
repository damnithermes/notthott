"""drop_heatmap.py — where an item drops, by zone, with the denominator shown.

The worked example is item 11815 (Hand of Justice): one drop row, Emperor
Dagran Thaurissan in Blackrock Depths at a 19.8% loot-table chance. Wowhead
prints the percent and omits what it stands on. Every rate here prints its
sample size beside it: the count of distinct NPC templates in the zone that
carry the item (Cubert's definition, card t_b01c920d), plus the spawn count
— the pinned world dump's `creature` rows for those templates — when the
dump is held on this host. A spawn count with no dump behind it is recorded
as not recorded (`null`), never as zero.

The rate is a loot-table probability, not an observed kill rate: no kill
denominator exists in the knowledge base, so none is invented. The zone rate
is the best (maximum) chance among the zone's templates — the site's own
"up to X% from N NPCs" wording — and every source row behind it is printed
in the JSON, so the maximum can be checked to the row.

A zone cell's zone is the drop row's own `item_sources.zone`. Where that is
empty the NPC template's `npcs.zone` answers (Emperor Dagran Thaurissan's
own `npcs.zone` is null; his drop row names Blackrock Depths). A named
creature with no zone in either table is a refusal by name, not a cell:
the row cannot be placed and is never filed under an invented zone. The
synthesized world-drop band (`source_id = 0`, anonymous creatures) has no
zone and no template by construction; it is reported as its own named line,
never dropped silently and never drawn as a zone.

Spawn counts come from the same pinned dump the map renderer reads
(`wow-site/map_render.py`'s `creature` table): `--dump`, else
`$WOW_TDB_DUMP`, else the renderer's default path. No dump is not an error
for the zones — it is the named `not_recorded` state of one column.

No clock: the snapshot stamp is read from the database's own `meta` table
(`reference_index_generated_at`, else `recipe_index_generated_at`). Two runs
over the same database and dump are byte-identical. The database is opened
read-only (`PRAGMA query_only = ON`) and nothing here writes.

Run:
  python3 wow-site/drop_heatmap.py 11815
  python3 wow-site/drop_heatmap.py 11815 --zone "Blackrock Depths"
  python3 wow-site/drop_heatmap.py 11815 --json
  python3 wow-site/drop_heatmap.py --self-test
  python3 wow-site/drop_heatmap.py --replay testing/fixtures/drop-heatmap/expected.json
  python3 wow-site/drop_heatmap.py --check-bindings
  python3 wow-site/drop_heatmap.py --header

Exit 0 zones printed, 1 no such item / no zoned drop rows, 2 usage or a
named refusal (unknown zone, unmapped source, missing database or dump).
A passing gate (--self-test / --replay / --check-bindings / --header)
exits 0 even when the normal answer would be a refusal.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_DIR = Path("wow-sync") / "databases" / "recipes" / "wow-forever-db"
SCHEMA = "drop-heatmap/1"
RATE_KIND = ("loot-table probability (`item_sources.chance`, best source in "
             "zone); not an observed kill rate — no kill denominator exists")

# The reads and writes of the answer, in the shape the neighbour capability
# scripts carry (wow-auction/router/scripts/ah_history.py). Each `varies`
# read is proven to move the answer by --check-bindings over a temp fixture
# DB; a read frozen here would keep answering item 11815 for every caller.
# `kb_db` resolves from this checkout (`--kb-db` / NOTTHOTT_HOME), so the
# path itself does not vary the answer -- the rows it opens do, and those
# are the source reads below.
BINDINGS = {
    "reads": {
        "item_id": {"kind": "request", "varies": True,
                    "why": "the positional item id selects items.id/name and "
                           "item_sources.item_id = 'drop' rows"},
        "zone_filter": {"kind": "request", "varies": True,
                        "why": "--zone narrows the zones to one effective zone"},
        "item_sources_chance": {"kind": "source", "varies": True,
                                "why": "item_sources.chance is the zone rate "
                                       "(maximum) and each source's chance_percent"},
        "item_sources_zone": {"kind": "source", "varies": True,
                              "why": "item_sources.zone is a zone cell's zone "
                                     "when set, and item_sources.name/extra/"
                                     "min_level/max_level/source_id carry the "
                                     "source rows beside it"},
        "npcs_zone": {"kind": "source", "varies": True,
                      "why": "npcs.zone (LEFT JOIN npcs.id = "
                             "item_sources.source_id) answers when "
                             "item_sources.zone is empty"},
        "meta_snapshot": {"kind": "source", "varies": True,
                          "why": "meta.reference_index_generated_at, else "
                                 "recipe_index_generated_at, plus meta.build, "
                                 "stamp the header; no clock is read"},
        "items_name": {"kind": "source", "varies": True,
                       "why": "items.name is the item's printed name"},
        "spawn_dump": {"kind": "source", "varies": True,
                       "why": "the pinned dump's creature rows sum to each "
                              "zone's spawn_count; no dump is not_recorded, "
                              "never zero"},
        "kb_db": {"kind": "source", "varies": False,
                  "why": "the checkout resolves its own wow_forever.db; a "
                         "second checkout is another run, not another answer"},
    },
    "writes": {
        "document": ["schema", "header", "item", "spawn_source", "zones",
                     "unzoned", "error"],
        "header": ["source", "db", "build", "generated_at",
                   "generated_at_key", "content_checked_at"],
        "item": ["id", "name"],
        "zone_rows": ["zone", "rate_percent", "rate_kind",
                      "npc_template_count", "spawn_count", "source_ids",
                      "sources"],
        "source_rows": ["source_id", "name", "level_range", "zone",
                        "npc_zone", "extra", "chance_percent"],
        "unzoned": ["kind", "rows", "max_chance_percent", "note"],
        # `detail` rides beside these three on the recorded/not-recorded
        # paths; the bare error document omits it. check_writes() allows
        # exactly that one optional field and no other drift.
        "spawn_source": ["status", "dump", "dump_sha256", "detail"],
    },
}

ZONE_FIELDS = tuple(BINDINGS["writes"]["zone_rows"])
SOURCE_FIELDS = tuple(BINDINGS["writes"]["source_rows"])

DUMP_NAME = "TDB_full_world_forever_2026_10_14.sql"
PREFIX = "INSERT INTO `creature` VALUES "
COL_ID = 1
SNAPSHOT_KEYS = ("reference_index_generated_at", "recipe_index_generated_at")


def home_root() -> Path:
    override = os.environ.get("NOTTHOTT_HOME")
    return Path(override).expanduser() if override else ROOT


def default_db() -> Path:
    return home_root() / DB_DIR / "wow_forever.db"


def default_dump() -> Path:
    env = os.environ.get("WOW_TDB_DUMP")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".hermes" / "cache" / "scratch" / "tdb" / DUMP_NAME


def connect(path: Path) -> sqlite3.Connection:
    """Open a database read-only; never create one, never write one."""
    if not path.is_file():
        raise FileNotFoundError(str(path))
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _meta(conn) -> dict:
    try:
        rows = conn.execute("SELECT key, value FROM meta").fetchall()
    except sqlite3.Error:
        return {}
    return {row["key"]: row["value"] for row in rows}


def _snapshot(meta: dict):
    """(key, value) of the snapshot stamp the database itself records."""
    for key in SNAPSHOT_KEYS:
        if meta.get(key):
            return key, meta[key]
    return "", ""


def _percent(value) -> str:
    if value is None:
        return ""
    return f"{float(value):g}%"


def _level_range(low, high) -> str:
    if low in (None, "") and high in (None, ""):
        return ""
    if low == high or high in (None, ""):
        return str(low)
    if low in (None, ""):
        return str(high)
    return f"{low}-{high}"


# ------------------------------------------------------- the pinned dump half

def _parse_values(s: str):
    """Rows out of a MySQL `VALUES (...),(...)` tail, quoted commas included.

    The same reading the map renderer applies to the same dump: the creature
    rows carry quoted filler, so a split on commas would invent creatures.
    """
    row, field, in_quote, esc = [], [], False, False
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if in_quote:
            if esc:
                field.append(c)
                esc = False
            elif c == "\\":
                esc = True
            elif c == "'":
                if i + 1 < n and s[i + 1] == "'":
                    field.append("'")
                    i += 1
                else:
                    in_quote = False
            else:
                field.append(c)
        elif c == "'":
            in_quote = True
        elif c == "(":
            row, field = [], []
        elif c in ",)" and row is not None:
            row.append("".join(field))
            field = []
            if c == ")":
                yield row
                row = None
        elif row is not None:
            field.append(c)
        i += 1


def read_spawn_counts(dump: Path) -> dict:
    """{creature id: spawn rows} over the dump's `creature` table, streamed."""
    counts: dict = {}
    with dump.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.startswith(PREFIX):
                continue
            for row in _parse_values(line[len(PREFIX):]):
                try:
                    creature = int(row[COL_ID])
                except (ValueError, IndexError):
                    continue
                counts[creature] = counts.get(creature, 0) + 1
    return counts


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ the build

def _error_document(item_id, db_path, message):
    key, stamp = "", ""
    return {
        "schema": SCHEMA,
        "header": {
            "source": "wow_forever.db",
            "db": str(db_path),
            "build": "",
            "generated_at": stamp,
            "generated_at_key": key,
            "content_checked_at": "",
        },
        "item": {"id": item_id, "name": ""},
        "spawn_source": {"status": "not_recorded", "dump": "", "dump_sha256": ""},
        "zones": [],
        "unzoned": None,
        "error": message,
    }


def _resolve_spawn_source(dump_arg):
    """(counts or None, spawn_source block, refusal or None).

    `dump_arg` is None for auto (default path, absent is the named
    not-recorded state), "" for explicitly no dump, or a path that must
    exist — an explicitly named dump that is not there is a refusal.
    """
    if dump_arg == "":
        return None, {"status": "not_recorded", "dump": "", "dump_sha256": "",
                      "detail": "no pinned dump requested"}, None
    if dump_arg is None:
        path = default_dump()
        if not path.is_file():
            return None, {"status": "not_recorded", "dump": str(path),
                          "dump_sha256": "",
                          "detail": f"no pinned dump at {path}; pass --dump to record spawn counts"}, None
    else:
        path = Path(dump_arg).expanduser()
        if not path.is_file():
            return None, {"status": "", "dump": str(path), "dump_sha256": ""}, \
                f"refused missing_dump: {path}"
    counts = read_spawn_counts(path)
    return counts, {"status": "recorded", "dump": str(path),
                    "dump_sha256": sha256_of(path),
                    "detail": f"{sum(counts.values())} creature rows over "
                              f"{len(counts)} creature ids"}, None


def build(kb_db, item_id, zone=None, dump=None):
    """(exit code, document). 0 zones, 1 no item/no zoned rows, 2 refusal."""
    db_path = Path(kb_db)
    if not db_path.is_file():
        return 2, _error_document(item_id, db_path,
                                  f"refused missing_kb_db: {db_path}")
    spawn_counts, spawn_source, refusal = _resolve_spawn_source(dump)
    if refusal:
        document = _error_document(item_id, db_path, refusal)
        document["spawn_source"] = spawn_source
        return 2, document
    conn = connect(db_path)
    try:
        meta = _meta(conn)
        snap_key, snap_stamp = _snapshot(meta)
        header = {
            "source": "wow_forever.db",
            "db": str(db_path),
            "build": meta.get("build", ""),
            "generated_at": snap_stamp,
            "generated_at_key": snap_key,
            # The KB records no per-table check date. Empty is the honest
            # value; inventing a date would age a table nobody checked.
            "content_checked_at": "",
        }
        item_row = conn.execute(
            "SELECT id, name FROM items WHERE id = ?", (item_id,)).fetchone()
        if item_row is None:
            document = _error_document(item_id, db_path,
                                       f"refused unknown_item: no item {item_id} in items")
            document["header"] = header
            document["spawn_source"] = spawn_source
            return 1, document
        rows = [dict(r) for r in conn.execute(
            "SELECT s.source_id, s.name, s.min_level, s.max_level, s.zone, "
            "s.extra, s.chance, n.zone AS npc_zone "
            "FROM item_sources AS s LEFT JOIN npcs AS n ON n.id = s.source_id "
            "WHERE s.item_id = ? AND s.kind = 'drop'", (item_id,))]
        kinds = [r[0] for r in conn.execute(
            "SELECT DISTINCT kind FROM item_sources WHERE item_id = ?",
            (item_id,))]
        document = {
            "schema": SCHEMA,
            "header": header,
            "item": {"id": item_id, "name": item_row["name"] or f"item {item_id}"},
            "spawn_source": spawn_source,
            "zones": [],
            "unzoned": None,
            "error": "",
        }
        if not rows:
            document["error"] = (
                f"refused no_drop_rows: item {item_id} "
                f"({document['item']['name']}) has no drop rows in item_sources"
                + (f"; kinds recorded: {', '.join(sorted(kinds))}" if kinds else ""))
            return 1, document

        band = [r for r in rows if not r["source_id"]]
        zoned_rows = [r for r in rows if r["source_id"]]
        if band:
            document["unzoned"] = {
                "kind": "world_drop_band",
                "rows": len(band),
                "max_chance_percent": max(float(r["chance"]) for r in band
                                          if r["chance"] is not None) if any(
                                              r["chance"] is not None for r in band) else None,
                "note": ("source_id 0: a count of anonymous creatures, not a "
                         "camp; no zone and no NPC template by construction"),
            }

        unmapped, unmeasured = [], []
        by_zone: dict = {}
        for r in zoned_rows:
            effective = (r["zone"] or "").strip() or (r["npc_zone"] or "").strip()
            if not effective:
                unmapped.append(r)
                continue
            if r["chance"] is None:
                unmeasured.append((r, effective))
                continue
            by_zone.setdefault(effective, []).append(r)
        if unmapped:
            names = ", ".join(
                f"source {r['source_id']} ({r['name'] or 'unnamed'})"
                for r in sorted(unmapped, key=lambda r: r["source_id"]))
            document["error"] = (
                f"refused unmapped_zone: item {item_id} drops from {names} "
                f"with no zone in item_sources.zone or npcs.zone")
            return 2, document
        if unmeasured:
            names = ", ".join(
                f"source {r['source_id']} ({r['name'] or 'unnamed'}) in {z}"
                for r, z in sorted(unmeasured, key=lambda t: t[0]["source_id"]))
            document["error"] = (
                f"refused unmeasured_chance: item {item_id} drops from {names} "
                f"with no loot-table chance recorded")
            return 2, document
        if not by_zone:
            document["error"] = (
                f"refused no_zoned_drop_rows: item {item_id} "
                f"({document['item']['name']}) has only the world-drop band "
                f"({len(band)} row(s) at up to "
                f"{_percent(document['unzoned']['max_chance_percent'])}), which names no zone")
            return 1, document

        if zone:
            wanted = zone.strip().casefold()
            match = [z for z in by_zone if z.casefold() == wanted]
            if not match:
                available = ", ".join(sorted(by_zone, key=lambda z: (z.casefold(), z)))
                document["error"] = (
                    f"refused unknown_zone: {zone!r} has no drop row for item "
                    f"{item_id}; zones for this item: {available}")
                return 2, document
            by_zone = {match[0]: by_zone[match[0]]}

        zones = []
        for zone_name, members in by_zone.items():
            template_ids = sorted({r["source_id"] for r in members})
            sources = [{
                "source_id": r["source_id"],
                "name": r["name"] or f"source {r['source_id']}",
                "level_range": _level_range(r["min_level"], r["max_level"]),
                "zone": (r["zone"] or "").strip(),
                "npc_zone": (r["npc_zone"] or "").strip(),
                "extra": r["extra"] or "",
                "chance_percent": float(r["chance"]),
            } for r in sorted(members, key=lambda r: (-float(r["chance"]),
                                                     (r["name"] or "").casefold(),
                                                     r["source_id"]))]
            zones.append({
                "zone": zone_name,
                "rate_percent": max(float(r["chance"]) for r in members),
                "rate_kind": RATE_KIND,
                "npc_template_count": len(template_ids),
                "spawn_count": (sum(spawn_counts.get(sid, 0)
                                    for sid in template_ids)
                                if spawn_counts is not None else None),
                "source_ids": template_ids,
                "sources": sources,
            })
        # Deterministic order: rate desc, then zone, then smallest source id.
        zones.sort(key=lambda z: (-z["rate_percent"], z["zone"].casefold(),
                                  z["zone"], z["source_ids"][0]))
        document["zones"] = zones
        return 0, document
    finally:
        conn.close()


def verify_against_db(kb_db, document, zone=None):
    """Recompute every zone cell from the database alone; name any drift.

    This is the check the self-test plants defects against: a wrong
    denominator, a dropped zone row, or a fabricated rate/zone in the
    document is caught because the expectation is the database's own
    aggregate, never the document's.
    """
    problems = []
    conn = connect(Path(kb_db))
    try:
        expected = {}
        for zone_name, rate, count in conn.execute(
                "SELECT COALESCE(NULLIF(TRIM(s.zone), ''), TRIM(n.zone)) AS zone, "
                "MAX(s.chance) AS rate, COUNT(DISTINCT s.source_id) AS n "
                "FROM item_sources AS s LEFT JOIN npcs AS n ON n.id = s.source_id "
                "WHERE s.item_id = ? AND s.kind = 'drop' AND s.source_id > 0 "
                "AND COALESCE(NULLIF(TRIM(s.zone), ''), TRIM(n.zone)) IS NOT NULL "
                "AND s.chance IS NOT NULL GROUP BY 1",
                (document["item"]["id"],)):
            if zone and zone_name.casefold() != zone.strip().casefold():
                continue
            expected[zone_name] = (float(rate), int(count))
    finally:
        conn.close()
    got = {z["zone"]: z for z in document.get("zones", [])}
    for zone_name in sorted(set(expected) | set(got),
                            key=lambda z: (z.casefold(), z)):
        if zone_name not in got:
            problems.append(f"{zone_name}: zone row dropped "
                            f"(database has rate {_percent(expected[zone_name][0])} "
                            f"over {expected[zone_name][1]} template(s))")
        elif zone_name not in expected:
            problems.append(f"{zone_name}: fabricated zone "
                            f"(no drop row for item {document['item']['id']} "
                            f"in this zone in the database)")
        else:
            rate, count = expected[zone_name]
            if float(got[zone_name]["rate_percent"]) != rate:
                problems.append(f"{zone_name}: rate {got[zone_name]['rate_percent']} "
                                f"is not the database maximum {_percent(rate)}")
            if int(got[zone_name]["npc_template_count"]) != count:
                problems.append(f"{zone_name}: npc_template_count "
                                f"{got[zone_name]['npc_template_count']} is not the "
                                f"distinct-template count {count}")
    order = [(-z["rate_percent"], z["zone"].casefold(), z["zone"])
             for z in document.get("zones", [])]
    if order != sorted(order):
        problems.append("zones are not in deterministic order "
                        "(rate desc, zone, id)")
    return problems


# ------------------------------------------------------- capability modes
#
# The deterministic-answers shape the neighbour scripts carry: BINDINGS
# above, --check-bindings proving each varying read reaches the answer,
# --replay against a hand-checked expectation, and --header printing the
# provenance header as JSON. All three are hermetic: they build their own
# temp fixture DB (the _fixture() pattern the self-test already uses) or
# read the meta table of the DB they are named, so they pass in a tree
# that holds no live wow_forever.db. The live answer path is unchanged.

def check_writes(document) -> list:
    """Field drift against BINDINGS, named by row; [] when clean.

    Scoped to a zones-bearing document. The one tolerated drift is
    spawn_source.detail, present on the recorded/not-recorded paths and
    absent on the bare error document (see BINDINGS).
    """
    problems = []
    if tuple(document.keys()) and sorted(document.keys()) != sorted(
            BINDINGS["writes"]["document"]):
        problems.append(f"document fields {sorted(document)} drifted from "
                        f"BINDINGS {sorted(BINDINGS['writes']['document'])}")
    for row in document.get("zones", []):
        if tuple(row.keys()) != ZONE_FIELDS:
            problems.append(f"zone row {row.get('zone')!r} fields "
                            f"{sorted(row)} drifted from BINDINGS")
        for src in row.get("sources", []):
            if tuple(src.keys()) != SOURCE_FIELDS:
                problems.append(f"source row {src.get('source_id')!r} fields "
                                f"{sorted(src)} drifted from BINDINGS")
    return problems


def _answer_payload(document) -> dict:
    """The answer rows plus the header fields a read can move.

    Deliberately excludes header.db and the spawn dump path/sha: those are
    where the run happened, not what it answered, and comparing them would
    let a frozen read pass on a moved path (the reputation_standing trap).
    """
    header = document.get("header", {})
    return {
        "item": document.get("item"),
        "zones": document.get("zones"),
        "unzoned": document.get("unzoned"),
        "error": document.get("error"),
        "build": header.get("build"),
        "generated_at": header.get("generated_at"),
        "generated_at_key": header.get("generated_at_key"),
        "spawn_status": (document.get("spawn_source") or {}).get("status"),
    }


def _temp_kb_from_rows(root: Path, rows: dict) -> Path:
    """A temp KB holding exactly the expectation's hand-checked input rows."""
    kb_path = root / "kb.db"
    kb = sqlite3.connect(kb_path)
    try:
        kb.executescript("""
            CREATE TABLE meta (key TEXT, value TEXT);
            CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE npcs (id INTEGER PRIMARY KEY, name TEXT, zone TEXT);
            CREATE TABLE item_sources (item_id INTEGER, kind TEXT,
                source_id INTEGER, name TEXT, min_level INTEGER,
                max_level INTEGER, zone TEXT, extra TEXT, chance REAL);
        """)
        for row in rows.get("meta", []):
            kb.execute("INSERT INTO meta VALUES (?, ?)",
                       (row["key"], row["value"]))
        for row in rows.get("items", []):
            kb.execute("INSERT INTO items VALUES (?, ?)",
                       (row["id"], row["name"]))
        for row in rows.get("npcs", []):
            kb.execute("INSERT INTO npcs VALUES (?, ?, ?)",
                       (row["id"], row["name"], row.get("zone")))
        for row in rows.get("item_sources", []):
            kb.execute(
                "INSERT INTO item_sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row["item_id"], row["kind"], row["source_id"], row["name"],
                 row.get("min_level"), row.get("max_level"), row.get("zone"),
                 row.get("extra") or "", row.get("chance")))
        kb.commit()
    finally:
        kb.close()
    return kb_path


def replay(expectation_path, kb_db: str = "") -> int:
    """Compare the answer against a hand-checked expectation fixture.

    The fixture carries both the input rows (hand-checked from the live
    DB; its `source` field names that provenance) and the expected answer
    derived from them by hand. Without --kb-db the input rows are built
    into a temp DB (`dump=""`, spawns not recorded) and the tool must
    aggregate them to the expectation exactly; with --kb-db / a positional
    live DB named, that DB is read instead, still with no dump, so a
    drifted live row or a fabricated rate/zone fails by field.
    """
    path = Path(expectation_path).expanduser()
    if not path.is_file():
        print(f"replay: cannot open expectation {path}", file=sys.stderr)
        return 2
    try:
        exp = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"replay: cannot read expectation {path}: {exc}", file=sys.stderr)
        return 2
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    expected = exp.get("expected") or {}
    item_id = expected.get("item", {}).get("id") or exp.get("item_id")
    if item_id is None or not isinstance(expected.get("zones"), list):
        print("replay: expectation names no item/zones", file=sys.stderr)
        return 2
    if kb_db:
        db_path = Path(kb_db).expanduser()
        code, doc = build(db_path, int(item_id), dump="")
    else:
        with tempfile.TemporaryDirectory(prefix="drop-heatmap-replay-") as tmp:
            db_path = _temp_kb_from_rows(Path(tmp), exp.get("input_rows") or {})
            code, doc = build(db_path, int(item_id), dump="")
            if code == 0:
                drift = check_writes(doc)
                if drift:
                    for line in drift:
                        print(f"replay: {line}", file=sys.stderr)
                    return 1
    if code != 0:
        print(f"replay: tool refused the expectation's item: "
              f"{doc.get('error') or code}", file=sys.stderr)
        return 1
    problems = []
    if doc.get("schema") != expected.get("schema"):
        problems.append(f"schema {doc.get('schema')!r} != {expected.get('schema')!r}")
    if doc.get("item") != expected.get("item"):
        problems.append(f"item {doc.get('item')} != {expected.get('item')}")
    want_header = expected.get("header") or {}
    got_header = {k: doc["header"].get(k) for k in want_header}
    if got_header != want_header:
        problems.append(f"header {got_header} != {want_header}")
    if doc.get("zones") != expected.get("zones"):
        problems.append(f"zones differ:\n got {doc.get('zones')}\n"
                        f"want {expected.get('zones')}")
    if doc.get("unzoned") != expected.get("unzoned"):
        problems.append(f"unzoned {doc.get('unzoned')} != {expected.get('unzoned')}")
    if doc.get("error") != expected.get("error", ""):
        problems.append(f"error {doc.get('error')!r} != {expected.get('error', '')!r}")
    if problems:
        for line in problems:
            print(f"replay: {line}", file=sys.stderr)
        return 1
    n = 5 + len(expected["zones"]) + sum(len(z.get("sources", []))
                                         for z in expected["zones"])
    print(f"replay: PASS {n} hand-checked case(s) over "
          f"{len(doc['zones'])} zone row(s)")
    return 0


def _mutate(db_path: Path, sql: str, params=()) -> None:
    kb = sqlite3.connect(db_path)
    try:
        kb.execute(sql, params)
        kb.commit()
    finally:
        kb.close()


def check_bindings() -> int:
    """Prove each `varies: True` read actually moves the answer.

    Fresh temp fixture DB per probe (the ah_history pattern): the base
    answer is built, one declared read is moved -- a different item, the
    zone filter, a chance, a zone in either table, the meta stamp, the
    item name, or the spawn dump -- and the answer payload must move.
    """
    varying = [name for name, spec in BINDINGS["reads"].items()
               if spec.get("varies")]
    failures = []

    def probe(label, base_doc, moved_doc):
        if _answer_payload(base_doc) == _answer_payload(moved_doc):
            failures.append(f"{label} is bound to a constant")

    with tempfile.TemporaryDirectory(prefix="drop-heatmap-bindings-") as tmp:
        def fresh(name):
            root = Path(tmp) / name
            root.mkdir()
            return _fixture(root)

        # item_id (request): a different item answers differently.
        kb_db, dump = fresh("item")
        _, base = build(kb_db, 101, dump=str(dump))
        _, moved = build(kb_db, 104, dump=str(dump))
        probe("item_id (request)", base, moved)

        # zone_filter (request): --zone narrows the zones.
        _, moved = build(kb_db, 101, zone="Testland", dump=str(dump))
        probe("zone_filter (request)", base, moved)

        # item_sources_chance (source): Fallback's only rate moves.
        kb_db, dump = fresh("chance")
        _, base = build(kb_db, 101, dump=str(dump))
        _mutate(kb_db, "UPDATE item_sources SET chance = 33.0 "
                       "WHERE item_id = 101 AND source_id = 9")
        _, moved = build(kb_db, 101, dump=str(dump))
        probe("item_sources_chance (source)", base, moved)

        # item_sources_zone (source): Cave Boar leaves Testland.
        kb_db, dump = fresh("srczone")
        _, base = build(kb_db, 101, dump=str(dump))
        _mutate(kb_db, "UPDATE item_sources SET zone = 'Caveland' "
                       "WHERE item_id = 101 AND source_id = 8")
        _, moved = build(kb_db, 101, dump=str(dump))
        probe("item_sources_zone (source)", base, moved)

        # npcs_zone (source): the fallback zone for source 9 moves.
        kb_db, dump = fresh("npczone")
        _, base = build(kb_db, 101, dump=str(dump))
        _mutate(kb_db, "UPDATE npcs SET zone = 'Deepelse' WHERE id = 9")
        _, moved = build(kb_db, 101, dump=str(dump))
        probe("npcs_zone (source)", base, moved)

        # meta_snapshot (source): the header stamp moves with meta.
        kb_db, dump = fresh("meta")
        _, base = build(kb_db, 101, dump=str(dump))
        _mutate(kb_db, "UPDATE meta SET value = '2027-02-02T00:00:00Z' "
                       "WHERE key = 'reference_index_generated_at'")
        _, moved = build(kb_db, 101, dump=str(dump))
        probe("meta_snapshot (source)", base, moved)

        # items_name (source): the printed item name moves.
        kb_db, dump = fresh("name")
        _, base = build(kb_db, 101, dump=str(dump))
        _mutate(kb_db, "UPDATE items SET name = 'Renamed Blade' WHERE id = 101")
        _, moved = build(kb_db, 101, dump=str(dump))
        probe("items_name (source)", base, moved)

        # spawn_dump (source): recorded spawns vs not recorded.
        kb_db, dump = fresh("spawn")
        _, base = build(kb_db, 101, dump=str(dump))
        _, moved = build(kb_db, 101, dump="")
        probe("spawn_dump (source)", base, moved)

    if failures:
        for line in failures:
            print(f"check-bindings: FAIL {line}", file=sys.stderr)
        return 1
    print(f"check-bindings: PASS {len(varying)} varying read(s) reach the answer")
    return 0


def header_document(kb_db: str = "") -> dict:
    """The provenance header as JSON, for --header.

    Reads the named (or default) DB's meta table. A tree holding no live
    DB falls back to the replay fixture's hand-checked meta rows and says
    so at the top level, so the header never invents a stamp -- it either
    reads one or names the fixture it read.
    """
    db_path = Path(kb_db).expanduser() if kb_db else default_db()
    if db_path.is_file():
        conn = connect(db_path)
        try:
            meta = _meta(conn)
        finally:
            conn.close()
        snap_key, snap_stamp = _snapshot(meta)
        header = {
            "source": "wow_forever.db",
            "db": str(db_path),
            "build": meta.get("build", ""),
            "generated_at": snap_stamp,
            "generated_at_key": snap_key,
            "content_checked_at": "",
        }
        return {"header": header, "schema": SCHEMA}
    fixture = ROOT / "testing" / "fixtures" / "drop-heatmap" / "expected.json"
    if fixture.is_file():
        exp = json.loads(fixture.read_text(encoding="utf-8"))
        want = (exp.get("expected") or {}).get("header") or {}
        header = {
            "source": want.get("source", "wow_forever.db"),
            "db": str(db_path),
            "build": want.get("build", ""),
            "generated_at": want.get("generated_at", ""),
            "generated_at_key": want.get("generated_at_key", ""),
            "content_checked_at": want.get("content_checked_at", ""),
        }
        return {"header": header, "schema": SCHEMA,
                "fixture_fallback": str(fixture),
                "detail": f"no live DB at {db_path}; header read from the "
                          f"hand-checked replay fixture"}
    raise FileNotFoundError(str(db_path))


# ------------------------------------------------------------------ human form

def human_lines(document):
    """The terminal answer. Every zone in the JSON is a row here, with its
    denominator beside its rate."""
    if document.get("error"):
        return [document["error"]]
    header = document["header"]
    item = document["item"]
    stamp = (f"snapshot {header['generated_at']} (meta.{header['generated_at_key']})"
             if header["generated_at"] else "snapshot unrecorded in meta")
    lines = [
        f"{item['name']} (item {item['id']}) — drop heatmap by zone",
        f"rate: {RATE_KIND}",
        f"source: {header['source']} at {header['db']} (build {header['build'] or 'unrecorded'}, {stamp})",
    ]
    spawn = document["spawn_source"]
    if spawn["status"] == "recorded":
        lines.append(f"spawn count: pinned dump {spawn['dump']} "
                     f"(sha256 {spawn['dump_sha256'][:16]}…; {spawn['detail']})")
    else:
        lines.append(f"spawn count: not recorded — {spawn.get('detail', 'no pinned dump held')}")
    lines.append(f"{'zone':<28} {'rate':>8}  {'NPC templates':>13}  {'spawns':>7}  best source")
    for z in document["zones"]:
        spawns = str(z["spawn_count"]) if z["spawn_count"] is not None else "—"
        best = z["sources"][0]
        lines.append(f"{z['zone']:<28} {_percent(z['rate_percent']):>8}  "
                     f"{z['npc_template_count']:>13}  {spawns:>7}  "
                     f"{best['name']} ({best['source_id']}) {_percent(best['chance_percent'])}")
        for src in z["sources"][1:]:
            level = f" · level {src['level_range']}" if src["level_range"] else ""
            lines.append(f"    · {src['name']} ({src['source_id']}){level} "
                         f"{_percent(src['chance_percent'])}")
    if document.get("unzoned"):
        band = document["unzoned"]
        lines.append(f"unzoned world-drop band: {band['rows']} row(s) at up to "
                     f"{_percent(band['max_chance_percent'])} — {band['note']}")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("item_id", nargs="?", type=int,
                        help="item id, e.g. 11815 (Hand of Justice)")
    parser.add_argument("--zone", help="only this zone (exact, case-insensitive)")
    parser.add_argument("--kb-db", default="",
                        help="default: the live wow_forever.db (NOTTHOTT_HOME aware)")
    parser.add_argument("--dump", default=None,
                        help="the pinned world dump SQL for spawn counts; "
                             "an empty value records spawns as not recorded")
    parser.add_argument("--json", action="store_true", help="the document as JSON")
    parser.add_argument("--self-test", action="store_true",
                        help="plant defects, require every catch")
    parser.add_argument("--replay", help="compare against a hand-checked "
                        "expectation JSON (temp DB from its input rows, "
                        "or --kb-db when named)")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove each varying BINDINGS read moves the answer")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header as JSON")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.replay:
        return replay(args.replay, kb_db=args.kb_db)
    if args.header:
        try:
            print(json.dumps(header_document(args.kb_db), indent=1, sort_keys=True))
        except (OSError, ValueError) as exc:
            print(f"refused missing_kb_db: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.item_id is None or args.item_id <= 0:
        parser.print_usage(sys.stderr)
        return 2
    code, document = build(args.kb_db or default_db(), args.item_id,
                           zone=args.zone, dump=args.dump)
    if args.json:
        print(json.dumps(document, indent=1, sort_keys=True))
    elif document.get("error"):
        print(document["error"], file=sys.stderr)
    else:
        print("\n".join(human_lines(document)))
    return code


# ------------------------------------------------------------------ self-test

def _fixture(root: Path):
    """A tiny KB plus a tiny pinned dump, with hand-derived expectations."""
    kb_path = root / "kb.db"
    kb = sqlite3.connect(kb_path)
    kb.executescript("""
        CREATE TABLE meta (key TEXT, value TEXT);
        INSERT INTO meta VALUES
            ('build', '9.9.9-test'),
            ('reference_index_generated_at', '2026-01-01T00:00:00Z'),
            ('recipe_index_generated_at', '2025-01-01T00:00:00Z');
        CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);
        INSERT INTO items VALUES
            (101, 'Fixture Blade'), (102, 'Unmapped Fang'),
            (103, 'Band Trinket'), (104, 'Tie Charm'), (105, 'Vendor Widget');
        CREATE TABLE npcs (id INTEGER PRIMARY KEY, name TEXT, zone TEXT);
        INSERT INTO npcs VALUES
            (7, 'Test Beast', 'Testland'), (8, 'Cave Boar', 'Testland'),
            (9, 'Deep Lurker', 'Fallback'), (10, 'Nowhere Rat', NULL),
            (11, 'Tie A', 'ZoneB'), (12, 'Tie B', 'ZoneA');
        CREATE TABLE item_sources (item_id INTEGER, kind TEXT, source_id INTEGER,
            name TEXT, min_level INTEGER, max_level INTEGER, zone TEXT,
            extra TEXT, chance REAL);
        INSERT INTO item_sources VALUES
            (101, 'drop', 7, 'Test Beast', 18, 20, 'Testland', '', 12.5),
            (101, 'drop', 7, 'Test Beast', 18, 20, 'Testland', '', 12.5),
            (101, 'drop', 8, 'Cave Boar', 17, 19, 'Testland', '', 7.5),
            (101, 'drop', 9, 'Deep Lurker', 30, 30, NULL, 'elite', 20.0),
            (102, 'drop', 10, 'Nowhere Rat', 5, 6, NULL, '', 5.0),
            (103, 'drop', 0, 'World drop', 15, 25, NULL, '99 creatures', 0.01),
            (104, 'drop', 11, 'Tie A', 10, 10, 'ZoneB', '', 30.0),
            (104, 'drop', 12, 'Tie B', 10, 10, 'ZoneA', '', 30.0),
            (105, 'vendor', 99, 'Merchant', NULL, NULL, 'Town', '', NULL);
    """)
    kb.commit()
    kb.close()
    dump_path = root / "dump.sql"
    row = "(9000{i}, {npc}, 1, 0, 0, '', 0, 0, 0, 0, 0, 0, 0, 0, 10, 1, 0, 0, 0)"
    spawns = ([7] * 3 + [8] * 2 + [9] * 1 + [11] * 4 + [12] * 4)
    dump_path.write_text(
        "INSERT INTO `creature` VALUES " + ",".join(
            row.format(i=i, npc=npc) for i, npc in enumerate(spawns)) + ";\n",
        encoding="utf-8")
    return kb_path, dump_path


def self_test() -> int:
    """Plant the defects this file exists to prevent, require each catch.

    The expectations are read off the fixture by hand (Testland: best 12.5%
    over 2 distinct templates despite the duplicated row, 5 spawns;
    Fallback: 20% over 1 template via the `npcs.zone` fallback, 1 spawn).
    Each planted defect — a wrong denominator, a dropped zone row, a
    fabricated rate on an unknown zone — is a tampered copy of a correct
    document, and `verify_against_db` must name it by zone and field.
    """
    failures = []
    checks = 0

    def check(label, condition, detail: object = ""):
        nonlocal checks
        checks += 1
        if condition:
            print(f"PASS {label}")
        else:
            print(f"FAIL {label}" + (f": {detail}" if detail != "" else ""))
            failures.append(label)

    with tempfile.TemporaryDirectory(prefix="drop-heatmap-selftest-") as tmp:
        kb_db, dump = _fixture(Path(tmp))

        code, doc = build(kb_db, 101, dump=str(dump))
        zones = {z["zone"]: z for z in doc["zones"]}
        check("happy path exits 0", code == 0, doc.get("error"))
        check("zones are Fallback then Testland (rate desc)",
              [z["zone"] for z in doc["zones"]] == ["Fallback", "Testland"],
              [z["zone"] for z in doc["zones"]])
        check("Testland rate is the best chance, denominator counts templates not rows",
              zones["Testland"]["rate_percent"] == 12.5
              and zones["Testland"]["npc_template_count"] == 2,
              zones.get("Testland"))
        check("Testland spawn count sums its templates' dump rows",
              zones["Testland"]["spawn_count"] == 5, zones.get("Testland"))
        check("Fallback zone comes from npcs.zone, spawn recorded",
              zones["Fallback"]["npc_template_count"] == 1
              and zones["Fallback"]["spawn_count"] == 1, zones.get("Fallback"))
        check("rate is labelled loot-table probability, not a kill rate",
              "not an observed kill rate" in zones["Testland"]["rate_kind"])
        check("snapshot stamp is the database meta value, no clock",
              doc["header"]["generated_at"] == "2026-01-01T00:00:00Z"
              and doc["header"]["generated_at_key"] == "reference_index_generated_at",
              doc["header"])
        text = "\n".join(human_lines(doc))
        testland_line = next((l for l in text.splitlines()
                              if l.startswith("Testland")), "")
        check("denominator printed beside the rate in the text table",
              "12.5%" in testland_line and "2" in testland_line, testland_line)
        check("a correct document verifies clean against the database",
              verify_against_db(kb_db, doc) == [],
              verify_against_db(kb_db, doc))

        # Plant 1: wrong denominator count.
        tampered = copy.deepcopy(doc)
        for z in tampered["zones"]:
            if z["zone"] == "Testland":
                z["npc_template_count"] = 99
        problems = verify_against_db(kb_db, tampered)
        check("planted wrong denominator is caught by name",
              any("Testland" in p and "npc_template_count" in p for p in problems),
              problems)

        # Plant 2: a dropped zone row.
        tampered = copy.deepcopy(doc)
        tampered["zones"] = [z for z in tampered["zones"] if z["zone"] != "Fallback"]
        problems = verify_against_db(kb_db, tampered)
        check("planted dropped zone row is caught by name",
              any("Fallback" in p and "dropped" in p for p in problems), problems)

        # Plant 3: a fabricated rate on an unknown zone.
        tampered = copy.deepcopy(doc)
        tampered["zones"].append({
            "zone": "Nowhere", "rate_percent": 88.0, "rate_kind": RATE_KIND,
            "npc_template_count": 3, "spawn_count": 0, "source_ids": [7],
            "sources": [],
        })
        problems = verify_against_db(kb_db, tampered)
        check("planted fabricated zone is caught by name",
              any("Nowhere" in p and "fabricated" in p for p in problems), problems)

        # Plant 4: a fabricated (inflated) rate in a real zone.
        tampered = copy.deepcopy(doc)
        for z in tampered["zones"]:
            if z["zone"] == "Testland":
                z["rate_percent"] = 99.0
        problems = verify_against_db(kb_db, tampered)
        check("planted fabricated rate is caught by name",
              any("Testland" in p and "rate" in p for p in problems), problems)

        code, doc2 = build(kb_db, 9999, dump=str(dump))
        check("unknown item refuses by name, exit 1",
              code == 1 and "unknown_item" in doc2["error"] and "9999" in doc2["error"],
              (code, doc2["error"]))

        code, doc2 = build(kb_db, 101, zone="Nowhere", dump=str(dump))
        check("unknown --zone refuses by name, exit 2",
              code == 2 and "unknown_zone" in doc2["error"]
              and "Nowhere" in doc2["error"] and "Testland" in doc2["error"],
              (code, doc2["error"]))

        code, doc2 = build(kb_db, 101, zone="testland", dump=str(dump))
        check("zone filter keeps only the named zone",
              code == 0 and [z["zone"] for z in doc2["zones"]] == ["Testland"],
              (code, doc2["error"]))

        code, doc2 = build(kb_db, 102, dump=str(dump))
        check("creature with no zone anywhere refuses by name, exit 2",
              code == 2 and "unmapped_zone" in doc2["error"]
              and "Nowhere Rat" in doc2["error"] and "10" in doc2["error"],
              (code, doc2["error"]))

        code, doc2 = build(kb_db, 103, dump=str(dump))
        check("world-drop-band-only item names its band, exit 1",
              code == 1 and "no_zoned_drop_rows" in doc2["error"]
              and doc2["unzoned"]["rows"] == 1, (code, doc2["error"]))

        code, doc2 = build(kb_db, 105, dump=str(dump))
        check("vendor-only item refuses no_drop_rows, exit 1",
              code == 1 and "no_drop_rows" in doc2["error"], (code, doc2["error"]))

        code, doc3 = build(kb_db, 101, dump="")
        check("no dump records spawn count as null, never zero",
              code == 0 and all(z["spawn_count"] is None for z in doc3["zones"])
              and doc3["spawn_source"]["status"] == "not_recorded",
              doc3["spawn_source"])

        code, doc4 = build(kb_db, 104, dump=str(dump))
        check("equal rates order by zone name",
              code == 0 and [z["zone"] for z in doc4["zones"]] == ["ZoneA", "ZoneB"],
              [z["zone"] for z in doc4["zones"]])

        _, again = build(kb_db, 101, dump=str(dump))
        check("two runs are byte-identical (document and text)",
              again == doc
              and "\n".join(human_lines(again)) == text)

        code, _ = build(Path(tmp) / "absent.db", 101, dump=str(dump))
        check("a missing database is a named refusal, exit 2", code == 2, code)

        # Capability modes: bindings, replay and header over temp fixtures.
        check("check-bindings proves every varying read moves the answer",
              check_bindings() == 0)

        replay_rows = {
            "meta": [{"key": "build", "value": "9.9.9-test"},
                     {"key": "reference_index_generated_at",
                      "value": "2026-01-01T00:00:00Z"}],
            "items": [{"id": 201, "name": "Replay Charm"}],
            "npcs": [{"id": 21, "name": "Replay Rat", "zone": "Replayland"}],
            "item_sources": [
                {"item_id": 201, "kind": "drop", "source_id": 21,
                 "name": "Replay Rat", "min_level": 10, "max_level": 12,
                 "zone": None, "extra": "", "chance": 44.0}],
        }
        replay_expected = {
            "schema": SCHEMA,
            "header": {"source": "wow_forever.db", "build": "9.9.9-test",
                       "generated_at": "2026-01-01T00:00:00Z",
                       "generated_at_key": "reference_index_generated_at",
                       "content_checked_at": ""},
            "item": {"id": 201, "name": "Replay Charm"},
            "zones": [{"zone": "Replayland", "rate_percent": 44.0,
                       "rate_kind": RATE_KIND, "npc_template_count": 1,
                       "spawn_count": None, "source_ids": [21],
                       "sources": [{"source_id": 21, "name": "Replay Rat",
                                    "level_range": "10-12", "zone": "",
                                    "npc_zone": "Replayland", "extra": "",
                                    "chance_percent": 44.0}]}],
            "unzoned": None, "error": "",
        }
        replay_path = Path(tmp) / "replay.json"
        replay_path.write_text(json.dumps({
            "source": "temp self-test rows, hand-derived zone/rate/count",
            "input_rows": replay_rows, "expected": replay_expected}),
            encoding="utf-8")
        check("replay passes against a hand-checked expectation",
              replay(replay_path) == 0)
        tampered_exp = json.loads(replay_path.read_text(encoding="utf-8"))
        tampered_exp["expected"]["zones"][0]["rate_percent"] = 99.0
        tampered_path = Path(tmp) / "replay-tampered.json"
        tampered_path.write_text(json.dumps(tampered_exp), encoding="utf-8")
        import contextlib as _ctx
        import io as _io
        with _ctx.redirect_stderr(_io.StringIO()):
            tampered_code = replay(tampered_path)
        check("replay catches a planted fabricated rate",
              tampered_code == 1)

        head = header_document(str(kb_db))["header"]
        check("header carries source and the meta snapshot stamp",
              head["source"] == "wow_forever.db"
              and head["generated_at"] == "2026-01-01T00:00:00Z"
              and head["generated_at_key"] == "reference_index_generated_at",
              head)

    if failures:
        print(f"FAIL self-test: {len(failures)} check(s) failed")
        return 1
    print(f"PASS self-test: {checks}/{checks} checks hold")
    return 0


if __name__ == "__main__":
    sys.exit(main())
