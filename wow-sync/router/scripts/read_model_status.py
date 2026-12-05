#!/usr/bin/env python3
"""read_model_status.py — what the two live databases actually are.

Why this exists: an agent answered a quest question by opening
`wow-sync/databases/wow_read.db`, got 0 bytes, concluded "our data is empty"
and spent an hourly Wowhead quota proving otherwise. The populated read model
was at `wow-sync/databases/recipes/wow-forever-db/wow_read.db`; the empty file
was a stub created by querying a path nobody resolved.

So this script never globs and never guesses a location. It imports `db_paths`
— the single source of truth for `KB_DB` and `READ_DB` — and reports, for each:
the resolved absolute path, bytes, table count, the row counts of the tables
that carry answers (`r_items`, `r_quests`, `r_quest_objectives`,
`item_sources`), the newest `built_at`/`generated_at` stamp and its age.

Exit codes:

    0   both resolved paths are present, non-empty and readable
    1   a resolved path is missing, empty or unreadable (the verdict names it)
    2   usage

`--json` is the machine form, wrapped in the tree's usual header block:

    {"ok": true, "schema": "read-model-status/1", "as_of": "...",
     "verdict": "ok", "problems": [], "databases": {...}}

`--self-test` proves the verdict is not blind: a 0-byte file, an empty answer
table and an absent file are each planted in a throwaway directory and must be
reported by name, beside a healthy pair that must pass.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "read-model-status/1"
# Tables that carry answers. A database reports the ones it has; a table the
# database does not hold is named as absent rather than counted as a gap,
# because KB_DB and READ_DB hold different halves of the same read model.
ANSWER_TABLES = ("item_sources", "r_items", "r_quests", "r_quest_objectives")
# The stamp lives in a different meta table in each database.
META_TABLES = ("read_model_meta", "meta")
STATUS_LABELS = {"ok": "OK", "missing": "SKIP", "empty": "EMPTY",
                 "unreadable": "UNREADABLE"}


def repo_root():
    """NOTTHOTT_HOME wins, else this file's tree (scripts -> router -> wow-sync)."""
    return Path(os.environ.get("NOTTHOTT_HOME")
                or Path(__file__).resolve().parents[3])


def load_db_paths(root):
    """The resolver module, imported from its one home. Never a second copy."""
    module = root / "wow-sync/databases/recipes/wow-forever-db/db_paths.py"
    if not module.is_file():
        raise FileNotFoundError(
            f"db_paths.py is not at {module}; this checkout has no resolved "
            f"database paths, so there is nothing honest to report")
    sys.path.insert(0, str(module.parent))
    import db_paths  # noqa: E402  (the path is only importable at runtime)
    return db_paths


def parse_stamp(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def human_bytes(size):
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,} {unit}" if unit == "bytes" else f"{size:,.1f} {unit}"
        size /= 1024.0
    return f"{size:,.1f} GB"


def human_age(seconds):
    if seconds is None:
        return ""
    seconds = int(max(seconds, 0))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days}d {hours}h old"
    if hours:
        return f"{hours}h {minutes}m old"
    return f"{minutes}m old"


def connect_ro(path):
    uri = "file:" + urllib.parse.quote(str(path)) + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=5)


def inspect(role, path, now):
    """One database as a report block. Never raises for a missing or bad file."""
    block = {
        "role": role,
        "path": str(path),
        "exists": False,
        "bytes": None,
        "status": "missing",
        "table_count": None,
        "rows": {},
        "empty_tables": [],
        "missing_tables": list(ANSWER_TABLES),
        "stamp": None,
        "stamp_key": None,
        "age_seconds": None,
        "problems": [],
    }
    con = None
    try:
        block["exists"] = path.is_file()
        if not block["exists"]:
            block["problems"].append(
                f"{role}: resolved path is missing: {path}")
            return block
        size = path.stat().st_size
        block["bytes"] = size
        if size == 0:
            block["status"] = "empty"
            block["problems"].append(
                f"{role}: {path} is 0 bytes; an empty file answers every query "
                f"with 'no rows', which reads as a data gap instead of a stub")
            return block
        con = connect_ro(path)
        tables = sorted(row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"))
        block["table_count"] = len(tables)
        if not tables:
            block["status"] = "empty"
            block["problems"].append(
                f"{role}: {path} has no tables; it is not a read model")
            return block
        kept = []
        for table in ANSWER_TABLES:
            if table not in tables:
                continue
            count = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            block["rows"][table] = count
            kept.append(table)
            if count == 0:
                block["empty_tables"].append(table)
        block["missing_tables"] = [t for t in ANSWER_TABLES if t not in kept]
        for table in block["empty_tables"]:
            block["problems"].append(
                f"{role}: table {table} is empty in {path}")
        stamps = []
        for table in META_TABLES:
            if table not in tables:
                continue
            for key, value in con.execute(f"SELECT key, value FROM {table}"):
                if not isinstance(key, str):
                    continue
                low = key.lower()
                if low.endswith("built_at") or low.endswith("generated_at"):
                    stamps.append((parse_stamp(value), key, value))
        if stamps:
            # Newest wins; an unparseable stamp sorts last instead of crashing
            # the report, and is still named.
            stamps.sort(key=lambda item: item[0] or datetime.min.replace(
                tzinfo=timezone.utc))
            stamp, key, value = stamps[-1]
            block["stamp"] = value
            block["stamp_key"] = key
            if stamp is not None:
                block["age_seconds"] = int(
                    (now - stamp).total_seconds())
        block["status"] = "ok" if not block["problems"] else "empty"
    except (sqlite3.Error, OSError) as exc:
        block["status"] = "unreadable"
        block["problems"].append(
            f"{role}: cannot read {path}: {type(exc).__name__}: {exc}")
    finally:
        if con is not None:
            con.close()
    return block


def summarize(kb_path, read_path, now=None):
    """The whole report as one document. `now` is injectable for the self-test."""
    now = now or datetime.now(timezone.utc)
    databases = [inspect("KB_DB", Path(kb_path), now),
                 inspect("READ_DB", Path(read_path), now)]
    problems = [problem for block in databases for problem in block["problems"]]
    ok = not problems
    return {
        "ok": ok,
        "schema": SCHEMA,
        "as_of": now.isoformat(timespec="seconds"),
        "verdict": "ok" if ok else "red",
        "problems": problems,
        "databases": {block["role"]: block for block in databases},
    }


def render(document):
    print(f"read model status · {document['as_of']}")
    for role, block in document["databases"].items():
        label = STATUS_LABELS.get(block["status"], block["status"].upper())
        print(f"{role:<8} {label:<10} {block['path']}")
        if block["exists"] and block["table_count"] is not None:
            age = human_age(block["age_seconds"])
            stamp = block["stamp"] or "no built_at/generated_at stamp"
            key = f" ({block['stamp_key']})" if block["stamp_key"] else ""
            print(f"         {human_bytes(block['bytes'])} · "
                  f"{block['table_count']} tables · built {stamp}{key}"
                  + (f" · {age}" if age else ""))
        for table in ANSWER_TABLES:
            if table in block["rows"]:
                mark = "  EMPTY" if table in block["empty_tables"] else ""
                print(f"         {table:<22} {block['rows'][table]:>10,}{mark}")
            elif block["exists"] and block["table_count"] is not None:
                print(f"         {table:<22} {'-':>10}  (not in this database)")
    if document["ok"]:
        print("PASS - both resolved databases are present, readable and carry rows")
    else:
        print(f"FAIL - {len(document['problems'])} problem(s)")
        for problem in document["problems"]:
            print(f"  {problem}")


def verdict_code(document):
    return 0 if document["ok"] else 1


def report(document, as_json):
    if as_json:
        print(json.dumps(document, indent=1, sort_keys=True))
    else:
        render(document)
    return verdict_code(document)


# --- self-test -----------------------------------------------------------------

def _make_db(path, tables, rows=None, meta=None, meta_table="meta"):
    """A throwaway SQLite file with the named tables and (optional) row counts."""
    rows = rows or {}
    con = sqlite3.connect(str(path))
    try:
        for table in tables:
            con.execute(f"CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY)")
        if meta is not None:
            con.execute(
                f"CREATE TABLE IF NOT EXISTS {meta_table} "
                f"(key TEXT PRIMARY KEY, value TEXT)")
            con.executemany(f"INSERT INTO {meta_table} (key, value) VALUES (?, ?)",
                            list(meta.items()))
        for table, count in rows.items():
            con.executemany(f"INSERT INTO {table} (id) VALUES (?)",
                            [(n,) for n in range(count)])
        con.commit()
    finally:
        con.close()


def self_test():
    now = datetime(2026, 12, 5, 1, 0, 0, tzinfo=timezone.utc)
    failures = 0
    with tempfile.TemporaryDirectory(prefix="read-model-status-selftest-") as tmp:
        base = Path(tmp)

        def check(name, condition, detail=""):
            nonlocal failures
            if not condition:
                print(f"SELFTEST FAIL - {name}" + (f": {detail}" if detail else ""))
                failures += 1

        # 1. A healthy pair must pass, with counts and age read from each meta table.
        healthy = base / "healthy"
        healthy.mkdir()
        _make_db(healthy / "kb.db", ["item_sources"],
                 {"item_sources": 7},
                 {"recipe_index_generated_at": "2026-12-04T23:00:00+00:00"})
        _make_db(healthy / "read.db",
                 ["r_items", "r_quests", "r_quest_objectives"],
                 {"r_items": 5, "r_quests": 3, "r_quest_objectives": 2},
                 {"built_at": "2026-12-04T23:30:00Z"},
                 meta_table="read_model_meta")
        document = summarize(healthy / "kb.db", healthy / "read.db", now)
        check("healthy pair is ok", document["ok"],
              document["problems"])
        check("healthy pair exit 0", verdict_code(document) == 0)
        read_block = document["databases"]["READ_DB"]
        check("read rows are counted", read_block["rows"].get("r_quests") == 3,
              read_block["rows"])
        check("build age comes from built_at",
              read_block["age_seconds"] == 5400, read_block["age_seconds"])
        check("KB uses its generated_at stamp",
              document["databases"]["KB_DB"]["stamp_key"]
              == "recipe_index_generated_at")

        # 2. A 0-byte file is red, not a database with no rows.
        zero = base / "zero"
        zero.mkdir()
        (zero / "kb.db").write_bytes(b"")
        _make_db(zero / "read.db", ["r_items"], {"r_items": 1})
        document = summarize(zero / "kb.db", zero / "read.db", now)
        check("0-byte file is red", not document["ok"])
        check("0-byte file is named",
              any("0 bytes" in p and "kb.db" in p for p in document["problems"]),
              document["problems"])
        check("0-byte file exits 1", verdict_code(document) == 1)

        # 3. A table that exists and holds nothing is red, by table name.
        empty = base / "empty"
        empty.mkdir()
        _make_db(empty / "kb.db", ["item_sources"], {"item_sources": 1})
        _make_db(empty / "read.db", ["r_items", "r_quests"], {"r_items": 4})
        document = summarize(empty / "kb.db", empty / "read.db", now)
        check("empty table is red", not document["ok"])
        check("empty table is named",
              any("r_quests is empty" in p for p in document["problems"]),
              document["problems"])

        # 4. An absent file is a named skip: no traceback, the path in the verdict.
        missing = base / "missing"
        missing.mkdir()
        _make_db(missing / "read.db", ["r_items"], {"r_items": 2})
        document = summarize(missing / "kb.db", missing / "read.db", now)
        block = document["databases"]["KB_DB"]
        check("absent file is a named skip", block["status"] == "missing")
        check("absent file is named in the problem",
              any("missing" in p and "kb.db" in p for p in document["problems"]),
              document["problems"])

        # 5. A file that is not SQLite is unreadable, by name, not a traceback.
        garbage = base / "garbage"
        garbage.mkdir()
        (garbage / "kb.db").write_bytes(b"not a sqlite database")
        _make_db(garbage / "read.db", ["r_items"], {"r_items": 2})
        document = summarize(garbage / "kb.db", garbage / "read.db", now)
        check("a non-SQLite file is unreadable",
              document["databases"]["KB_DB"]["status"] == "unreadable")

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print("PASS - healthy pair green; 0-byte, empty table, absent and non-SQLite "
          "files each named and red")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Report the resolved WoW Forever databases and their rows.")
    parser.add_argument("--json", action="store_true",
                        help="the report as one JSON document")
    parser.add_argument("--self-test", action="store_true",
                        help="plant defects in a throwaway tree and require the verdict")
    parser.add_argument("--kb", default="", help="override KB_DB (self-test/CLI)")
    parser.add_argument("--read", default="", help="override READ_DB (self-test/CLI)")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.kb or args.read:
        if not (args.kb and args.read):
            parser.error("--kb and --read are a pair; give both or neither")
        document = summarize(args.kb, args.read)
        return report(document, args.json)

    try:
        db_paths = load_db_paths(repo_root())
    except FileNotFoundError as exc:
        if args.json:
            print(json.dumps({"ok": False, "schema": SCHEMA,
                              "refused": "db_paths_missing",
                              "detail": str(exc)}, indent=1, sort_keys=True))
        else:
            print(f"FAIL - {exc}", file=sys.stderr)
        return 1
    document = summarize(db_paths.KB_DB, db_paths.READ_DB)
    return report(document, args.json)


if __name__ == "__main__":
    sys.exit(main())
