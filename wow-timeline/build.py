#!/usr/bin/env python3
"""build.py — per-build ledgers and the timeline document, from exports only.

Input:  `client-tables/<build>/` — the per-build CSV exports plus the
        `source.json` that came with them; and `hotfixes/*.json`, the hotfix
        sweep's snapshots.
Output: `data/timeline/<build>.json` — one ledger per build; and
        `data/timeline.json` — the document the site draws.

Three rules decide every byte here:

  * no clock. A build's stamp is what its own `source.json` recorded when the
    export was taken. `--build` reads that, never `now`, so a ledger rebuilt
    tomorrow is byte-identical to the one committed today.
  * stable order. Builds by version tuple then build id; tables by name; rows
    by entity id. JSON keys are sorted and the file ends in one LF.
  * no invention. A build with no `source.json` is refused by name. A row cap
    travels with the rows it capped (`cap`, `counts`, `listed`), so a page can
    say "showing 20 of 1,234" instead of quietly showing 20.

The diff is table by table, keyed on the first column (`ID` in every export
this tree reads). Rows added and removed are recorded whole-less: their label
column and its value. A changed row records only the columns whose value moved.
A table present in one build and not the other is named, never diffed.

Usage:

    python3 wow-timeline/build.py --build 1.60.1.71139
    python3 wow-timeline/build.py --document
    python3 wow-timeline/build.py --check          # rebuild in a temp dir, compare bytes

Exit 0 clean, 1 a difference or a failed check, 3 a refused input.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parent
TABLES_ROOT = MODULE_DIR / "client-tables"
DATA_DIR = MODULE_DIR / "data"
LEDGER_DIR = DATA_DIR / "timeline"
DOCUMENT = DATA_DIR / "timeline.json"
PREHISTORY = DATA_DIR / "prehistory.json"
HOTFIX_DIR = MODULE_DIR / "hotfixes"

# The tables the ledger diffs. A fixed tuple, not a directory listing: a new
# export table becomes a ledger fact on purpose, in a change that moves the
# goldens, rather than appearing in a diff because a fetch happened to include
# it. Only tables present in both builds are diffed; the rest are named.
TABLES = ("Item", "ItemSparse", "QuestXP", "SpellEffect", "SpellName", "SpellReagents")
# Rows listed per kind per table. A cap is not a truncation when the count
# travels with it: every ledger row set carries the full `counts`, what it
# `listed`, and this number. Per kind, not per table, because a table with 2,000
# changed rows would otherwise list only the ten added rows that sort first.
ROW_CAP = 8
# Columns quoted for one changed row. The hover card has room for a handful;
# the ledger keeps the row honest about how many moved.
COLUMN_CAP = 6
# The column whose value names a row on the page, per table. A table not named
# here falls back to the first `*_lang` column that is not a description, then
# to the first column after the id. One deterministic rule, no guessing.
LABEL_COLUMNS = {
    "ItemSparse": "Display_lang",
    "SpellName": "Name_lang",
    "SpellEffect": "EffectName_lang",
}
NAME_COLUMN = "Display_lang"
BUILD_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Refusal(Exception):
    """A named stop: bad input is refused, never worked around."""

    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def version_key(build):
    """`1.60.1.71139` -> (1, 60, 1, 71139). The one ordering builds have."""
    if not BUILD_RE.match(build or ""):
        raise Refusal("bad_build", f"{build!r} is not N.N.N.N")
    return tuple(int(part) for part in build.split("."))


def _refuse(code, detail):
    return Refusal(code, detail)


def read_json(path, code):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        raise _refuse(code, f"{path.name} is missing")
    except ValueError as error:
        raise _refuse(code, f"{path.name} is not JSON ({error})")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_export(build_dir):
    """The build's own `source.json`, plus the export's portable provenance.

    Only fields that survive a move between hosts are copied: the URL the
    export came from, the fetch stamp it recorded, the product it names, and a
    sha256 per table. A local path in `source.json` is that host's business and
    does not belong in a committed ledger.
    """
    source = read_json(build_dir / "source.json", "missing_source")
    if not isinstance(source, dict):
        raise _refuse("bad_source", "source.json is not an object")
    fetched = source.get("fetched")
    if fetched is not None and not DATE_RE.match(str(fetched)):
        raise _refuse("bad_source", f"fetched {fetched!r} is not YYYY-MM-DD")
    return {
        "product": source.get("product"),
        "url": source.get("url"),
        "fetched": fetched,
        "tables": source.get("tables"),
    }


def read_table(path, table):
    """One CSV export as (columns, rows keyed by id). Refusals are exact.

    Every value stays a string. A number that arrives as text is never parsed
    into a float, so no float formatting can drift between builds; the diff
    compares the bytes the exporter wrote.
    """
    columns = []
    rows = {}
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if not header:
                raise _refuse("empty_table", f"{table}.csv has no header")
            columns = [cell.strip() for cell in header]
            if len(set(columns)) != len(columns):
                raise _refuse("duplicate_column", f"{table}.csv repeats a column name")
            for row in reader:
                if not row or all(not cell for cell in row):
                    continue
                if len(row) != len(columns):
                    raise _refuse("ragged_row",
                                  f"{table}.csv row {reader.line_num} has "
                                  f"{len(row)} cells for {len(columns)} columns")
                key = row[0].strip()
                if key in rows:
                    raise _refuse("duplicate_row_id", f"{table}.csv repeats id {key!r}")
                rows[key] = row
    except FileNotFoundError:
        raise _refuse("missing_table", f"{table}.csv is missing")
    except UnicodeDecodeError as error:
        raise _refuse("bad_encoding", f"{table}.csv is not UTF-8 ({error})")
    return columns, rows


def label_column(table, columns):
    named = LABEL_COLUMNS.get(table)
    if named and named in columns:
        return named
    for column in columns[1:]:
        if column.endswith("_lang") and column != "Description_lang":
            return column
    return columns[1] if len(columns) > 1 else columns[0]


def _id_key(entity_id):
    return (0, int(entity_id), "") if entity_id.lstrip("-").isdigit() else (1, 0, entity_id)


def diff_table(table, old_columns, old_rows, new_columns, new_rows):
    """One table's added, removed and changed rows, capped and counted."""
    old_columns_set, new_columns_set = set(old_columns), set(new_columns)
    old_ids, new_ids = set(old_rows), set(new_rows)
    shared = [column for column in new_columns if column in old_columns_set]
    dropped = [column for column in old_columns if column not in new_columns_set]
    added_columns = [column for column in new_columns if column not in old_columns_set]
    old_index = {column: index for index, column in enumerate(old_columns)}
    new_index = {column: index for index, column in enumerate(new_columns)}
    label = label_column(table, new_columns if new_columns else old_columns)

    changes = []
    for entity_id in sorted(new_ids - old_ids, key=_id_key):
        row = new_rows[entity_id]
        changes.append({
            "id": entity_id,
            "kind": "added",
            "label": row[new_index[label]] if label in new_index else row[0],
        })
    for entity_id in sorted(old_ids - new_ids, key=_id_key):
        row = old_rows[entity_id]
        changes.append({
            "id": entity_id,
            "kind": "removed",
            "label": row[old_index[label]] if label in old_index else row[0],
        })
    renamed = 0
    for entity_id in sorted(old_ids & new_ids, key=_id_key):
        before, after = old_rows[entity_id], new_rows[entity_id]
        moved = [column for column in shared
                 if before[old_index[column]] != after[new_index[column]]]
        if not moved:
            continue
        if table == "ItemSparse" and moved == [NAME_COLUMN]:
            renamed += 1
        listed = moved[:COLUMN_CAP]
        changes.append({
            "id": entity_id,
            "kind": "changed",
            "columns": listed,
            "columns_moved": len(moved),
            "delta": {column: [before[old_index[column]], after[new_index[column]]]
                      for column in listed},
            "label": after[new_index[label]] if label in new_index else after[0],
        })

    counts = {"added": len(new_ids - old_ids),
              "removed": len(old_ids - new_ids),
              "changed": sum(1 for change in changes if change["kind"] == "changed")}
    # Membership is capped per kind; the listed rows are then put in the one
    # order the ledger promises, entity id, so a page's list is stable no matter
    # which kinds survived the cap.
    kept = []
    listed = {}
    for kind in ("changed", "removed", "added"):
        of_kind = [change for change in changes if change["kind"] == kind]
        kept.extend(of_kind[:ROW_CAP])
        listed[kind] = len(of_kind[:ROW_CAP])
    kept.sort(key=lambda change: _id_key(change["id"]))
    return {
        "table": table,
        "columns_added": sorted(added_columns),
        "columns_removed": sorted(dropped),
        "columns_compared": len(shared),
        "counts": counts,
        "renamed": renamed,
        "cap": {"per_kind": ROW_CAP, "columns_per_row": COLUMN_CAP},
        "listed": listed,
        "rows": kept,
    }


def ledger_for(build, tables_root, diff_from=None):
    """One build's ledger. The diff is against `diff_from`, or the build before it."""
    version_key(build)          # a malformed build is a refusal, not a missing dir
    build_dir = Path(tables_root) / build
    if not build_dir.is_dir():
        raise _refuse("missing_build", f"{build_dir.name}/ is not an export directory")
    source = read_export(build_dir)

    available = sorted((path.stem for path in build_dir.glob("*.csv")), key=str)
    cached = sorted((path.name for path in Path(tables_root).iterdir()
                     if path.is_dir() and BUILD_RE.match(path.name)), key=version_key)
    if diff_from is None:
        earlier = [name for name in cached if version_key(name) < version_key(build)]
        diff_from = earlier[-1] if earlier else None
    elif diff_from not in cached:
        raise _refuse("missing_build", f"{diff_from}/ is not cached")
    if diff_from == build:
        raise _refuse("bad_diff", "a build cannot be diffed against itself")

    table_facts = []
    missing_tables = []
    present_tables = [table for table in TABLES if table in available]
    if diff_from is None:
        tables = []
    else:
        old_dir = Path(tables_root) / diff_from
        old_available = {path.stem for path in old_dir.glob("*.csv")}
        for table in TABLES:
            if table not in available or table not in old_available:
                if table in available or table in old_available:
                    missing_tables.append(table)
                continue
            old_columns, old_rows = read_table(old_dir / f"{table}.csv", table)
            new_columns, new_rows = read_table(build_dir / f"{table}.csv", table)
            table_facts.append(diff_table(table, old_columns, old_rows,
                                          new_columns, new_rows))
        tables = table_facts

    version = ".".join(build.split(".")[:3])
    ledger = {
        "kind": "ledger",
        "build": build,
        "build_id": int(build.split(".")[3]),
        "version": version,
        "source": {
            "kind": "export",
            "product": source.get("product"),
            "url": source.get("url"),
            "fetched": source.get("fetched"),
            "tables": {table: sha256_file(build_dir / f"{table}.csv")
                       for table in TABLES if table in available},
        },
        "stamp": source.get("fetched"),
        "baseline": diff_from is None,
        "diff_from": diff_from,
        "tables": tables,
        "tables_present": present_tables,
        "tables_not_compared": sorted(missing_tables),
        "notes": _ledger_notes(source, diff_from, missing_tables, tables),
    }
    return ledger


def _ledger_notes(source, diff_from, missing_tables, tables):
    notes = []
    if source.get("fetched"):
        notes.append("stamp is the export's own fetch date, recorded in source.json; "
                     "this build records no release date")
    else:
        notes.append("source.json carries no fetch stamp, so this build has no date; "
                     "a date is not read from the clock")
    if diff_from is None:
        notes.append("no earlier export is cached: this build is the baseline, "
                     "not a patch with no changes")
    if missing_tables:
        notes.append("not compared (absent from one side of the diff): "
                     + ", ".join(missing_tables))
    if tables:
        notes.append("a change row lists at most %d rows per kind per table and "
                     "%d columns per row; each table's counts are the full totals"
                     % (ROW_CAP, COLUMN_CAP))
    return notes


def hotfix_nodes(hotfix_dir=HOTFIX_DIR):
    """Hotfix snapshots from the sweep, or an honest zero.

    The sweep may not have run. The document then says zero snapshots are
    cached, which is a fact about this tree, not a claim that the server
    overrode nothing.
    """
    nodes = []
    directory = Path(hotfix_dir)
    if directory.is_dir():
        for path in sorted(directory.glob("*.json"), key=lambda item: item.name):
            snap = read_json(path, "bad_hotfix")
            if not isinstance(snap, dict) or snap.get("kind") != "hotfix":
                raise _refuse("bad_hotfix", f"{path.name} is not a hotfix snapshot")
            stamp = str(snap.get("stamp") or "")
            if stamp and not DATE_RE.match(stamp):
                raise _refuse("bad_hotfix", f"{path.name} stamp {stamp!r} is not YYYY-MM-DD")
            nodes.append({
                "kind": "hotfix",
                "id": str(snap.get("id") or path.stem),
                "stamp": stamp or None,
                "build": snap.get("build"),
                "source": snap.get("source"),
                "changes": snap.get("changes") or [],
                "notes": snap.get("notes") or [],
            })
    nodes.sort(key=lambda node: (node["stamp"] or "", node["id"]))
    note = ("no hotfix snapshot is cached; the count is zero because the sweep has "
            "not written one here, not because the server overrode nothing")
    if nodes:
        note = (f"{len(nodes)} hotfix snapshot(s) cached; each node carries the "
                "snapshot's own stamp and source")
    return {"snapshots": len(nodes), "nodes": nodes, "note": note}


def assemble(ledger_dir=LEDGER_DIR, prehistory=PREHISTORY, hotfix_dir=HOTFIX_DIR,
             builds=None):
    """The document: builds in version order, prehistory, hotfixes.

    This is a pure function of committed files, so the gate can rebuild it and
    compare bytes without holding the exports.
    """
    ledgers = []
    for path in sorted(Path(ledger_dir).glob("*.json"), key=lambda item: item.stem):
        ledger = read_json(path, "bad_ledger")
        if ledger.get("kind") != "ledger":
            raise _refuse("bad_ledger", f"{path.name} is not a ledger")
        ledgers.append(ledger)
    if builds is not None:
        wanted = [ledger for ledger in ledgers if ledger.get("build") in builds]
        ledgers = wanted
    ledgers.sort(key=lambda ledger: version_key(ledger["build"]))

    nodes = []
    if Path(prehistory).is_file():
        document = read_json(prehistory, "bad_prehistory")
        if not isinstance(document, dict) or document.get("kind") != "prehistory":
            raise _refuse("bad_prehistory", "prehistory.json is not a prehistory node set")
        nodes = document.get("nodes") or []
        nodes = sorted(nodes, key=lambda node: (node.get("date") or "", str(node.get("id"))))

    return {
        "kind": "timeline",
        "builds": ledgers,
        "prehistory": nodes,
        "hotfixes": hotfix_nodes(hotfix_dir),
        "notes": [
            "every sentence on the page is a template over these counts; no "
            "model wrote one",
            "no build appears without a source.json, and no date comes from the clock",
        ],
    }


def dump(document):
    """Sorted keys, two-space indent, UTF-8, LF, one trailing newline."""
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump(document))
    return path


def build_ledgers(tables_root=TABLES_ROOT, ledger_dir=LEDGER_DIR, only=None):
    """One ledger per cached build, written to ``ledger_dir``. Returns paths.

    The exports are the only input: a directory without a ``source.json`` is
    refused by ``ledger_for`` rather than skipped, so a cache cannot silently
    shrink the ledger set.
    """
    root = Path(tables_root)
    builds = sorted((path.name for path in root.iterdir() if path.is_dir()
                     and BUILD_RE.match(path.name)), key=version_key)
    if only:
        builds = [build for build in builds if build in only]
    written = []
    for build in builds:
        ledger = ledger_for(build, root)
        written.append(write(Path(ledger_dir) / f"{build}.json", ledger))
    return written


def build_all(tables_root=TABLES_ROOT, data_dir=DATA_DIR, only=None):
    """Rebuild every cached build's ledger, then the document. Returns paths."""
    data_dir = Path(data_dir)
    ledger_dir = data_dir / "timeline"
    written = build_ledgers(tables_root, ledger_dir, only)
    document = assemble(ledger_dir, data_dir / "prehistory.json")
    written.append(write(data_dir / "timeline.json", document))
    return written


def check(tables_root=TABLES_ROOT, data_dir=DATA_DIR):
    """Rebuild in a temp dir and compare bytes; then re-assemble the document.

    Two checks, two claims: the exports rebuild the committed ledgers, and
    the committed ledgers assemble to the committed document. The second holds
    in a checkout, which is what makes it a gate.

    The temp rebuild writes ledgers only. Assembling a document in the temp dir
    would read that dir's missing prehistory and compare a blank spine against
    the real one — a red gate that measured the harness, not the data.
    """
    tables_root = Path(tables_root)
    data_dir = Path(data_dir)
    problems = []
    if tables_root.is_dir() and any(tables_root.iterdir()):
        with tempfile.TemporaryDirectory(prefix="timeline-check-") as tmp:
            built = build_ledgers(tables_root, Path(tmp) / "timeline")
            for path in built:
                relative = path.relative_to(Path(tmp))
                committed = data_dir / relative
                if not committed.is_file():
                    problems.append(f"{relative}: built here, not committed")
                elif committed.read_bytes() != path.read_bytes():
                    problems.append(f"{relative}: rebuilt bytes differ from the committed file")
    with tempfile.TemporaryDirectory(prefix="timeline-doc-") as tmp:
        document = assemble(data_dir / "timeline", data_dir / "prehistory.json")
        rebuilt = Path(tmp) / "timeline.json"
        rebuilt.write_bytes(dump(document))
        committed = data_dir / "timeline.json"
        if not committed.is_file():
            problems.append("data/timeline.json: not committed")
        elif committed.read_bytes() != rebuilt.read_bytes():
            problems.append("data/timeline.json: does not assemble from the committed ledgers")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="build per-build ledgers and the timeline document, from exports only")
    parser.add_argument("--build", help="build a ledger for one export, e.g. 1.60.1.71139")
    parser.add_argument("--all", action="store_true", help="rebuild every cached build")
    parser.add_argument("--document", action="store_true", help="reassemble timeline.json only")
    parser.add_argument("--check", action="store_true", help="rebuild in a temp dir, compare bytes")
    parser.add_argument("--diff-from", help="diff against this build instead of the one before it")
    parser.add_argument("--tables-root", default=str(TABLES_ROOT))
    parser.add_argument("--data", default=str(DATA_DIR))
    args = parser.parse_args(argv)

    try:
        if args.check:
            problems = check(Path(args.tables_root), Path(args.data))
            if problems:
                print("FAIL — the committed bytes are not the rebuild")
                for problem in problems:
                    print(f"  {problem}")
                return 1
            print("PASS — the ledgers rebuild byte-identically and the document assembles")
            return 0
        if args.document:
            write(Path(args.data) / "timeline.json",
                  assemble(Path(args.data) / "timeline", Path(args.data) / "prehistory.json"))
            print(f"wrote {Path(args.data) / 'timeline.json'}")
            return 0
        if args.all:
            paths = build_all(Path(args.tables_root), Path(args.data))
        elif args.build:
            ledger = ledger_for(args.build, Path(args.tables_root), args.diff_from)
            paths = [write(Path(args.data) / "timeline" / f"{args.build}.json", ledger)]
            paths.append(write(Path(args.data) / "timeline.json",
                               assemble(Path(args.data) / "timeline",
                                        Path(args.data) / "prehistory.json")))
        else:
            parser.error("one of --build, --all, --document or --check is required")
    except Refusal as refusal:
        print(f"REFUSED {refusal.code}: {refusal.detail}", file=sys.stderr)
        return 3
    for path in paths:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
