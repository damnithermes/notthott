#!/usr/bin/env python3
"""The client's item table for auction rows: wow-sync's resolver, run as a CLI.

`ah_contract.py` needs the client's ItemSparse row for an item id — vendor sell
and buy price, quality, stack size, class and subclass. wow-sync owns that table
and the one loader over it, `wow-sync/router/scripts/client_items.py`; the module
boundary forbids importing a neighbour, so this file does what a dispatcher does:
it runs the documented command line and reads the JSON it prints.

The contract is the document and the exit code, never a directory layout. Rename
or move the resolver and the failure here is `client_items_missing` naming the
path that was tried — not a `ModuleNotFoundError` raised in the middle of an
auction read by an import nobody can see.

`client_items.py --document` answers a whole batch in one call (`--id` repeated,
one JSON object back with an `items` array), and the caller caches the answer for
the run: one table build serves every row of a report.

Refusals are values, and they keep the resolver's own names:

  client_table_unavailable  the CLI answered `ok: false` (no table on this host)
  client_items_missing      no resolver at the documented path
  client_items_timeout      the CLI ran past `timeout` seconds
  client_items_failed       the CLI could not be started at all
  client_items_unreadable   the CLI answered something that is not its document

An id the table has no row for — including the TACT-encrypted rows the export
skips — is simply absent from `records`. That is a fact about the item, not a
refusal, and this module never fills the gap from another source.

CLI:

    client_table_cli.py --id 19019 --id 2684      # the document, re-printed
    client_table_cli.py --id 2684 --tables-root DIR
    client_table_cli.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# The neighbour's documented entry point. Spelled as one path so the portability
# scan sees the reach and applies its dispatcher exemption deliberately.
CLIENT_ITEMS = ROOT / "wow-sync/router/scripts/client_items.py"
# The export ships in this checkout, keyed by game build. A database path, not a
# module: pinning it means the child reads the same table an in-process load
# would have read, whatever NOTTHOTT_HOME points at.
CLIENT_TABLES = ROOT / "wow-sync/databases/polestar/data/sources/client-tables"

TIMEOUT = 60  # seconds: the CLI reads a ~19k-row CSV and answers in well under one
BATCH = 500   # ids per dispatch; a whole-cache page must not outgrow argv


class ClientTableRefusal(RuntimeError):
    """The client's table was not read, and the reason is a value, not a traceback."""

    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = str(detail)


class Table:
    """One build of the client table: `records` maps an id to its resolved row."""

    __slots__ = ("build", "rows", "records")

    def __init__(self, build, rows, records):
        self.build = str(build or "")
        self.rows = int(rows or 0)
        self.records = records


def _dispatch(item_ids, tables_root, timeout):
    if not CLIENT_ITEMS.is_file():
        raise ClientTableRefusal(
            "client_items_missing",
            f"no client-item resolver at {CLIENT_ITEMS}; wow-sync owns it and this "
            f"module runs it, so a moved or renamed scripts/ directory is the cause")
    argv = [sys.executable, str(CLIENT_ITEMS), "--document",
            "--tables-root", str(tables_root)]
    for item_id in item_ids:
        argv += ["--id", str(item_id)]
    # No bytecode in the neighbour's tree: an auction read leaves it untouched.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise ClientTableRefusal(
            "client_items_timeout", f"client_items.py ran longer than {timeout}s")
    except OSError as exc:
        raise ClientTableRefusal("client_items_failed", f"client_items.py: {exc}")
    try:
        document = json.loads(done.stdout)
    except (TypeError, ValueError):
        document = None
    if not isinstance(document, dict):
        tail = " ".join((done.stderr or "").strip().splitlines()[-1:])
        raise ClientTableRefusal(
            "client_items_unreadable", f"exit {done.returncode}: {tail}"[:400])
    if not document.get("ok"):
        # The table was not read at all. Not the same answer as "no such row".
        raise ClientTableRefusal(str(document.get("refused") or "client_items_refused"),
                                 str(document.get("detail") or "")[:400])
    return document


def resolve(item_ids, tables_root=None, timeout=TIMEOUT):
    """The client's rows for `item_ids`, from one (or a few) documented calls."""
    wanted = sorted({int(item_id) for item_id in item_ids})
    if not wanted:
        return Table("", 0, {})
    root = Path(tables_root or CLIENT_TABLES)
    records, build, rows = {}, "", 0
    for start in range(0, len(wanted), BATCH):
        document = _dispatch(wanted[start:start + BATCH], root, timeout)
        build = build or str(document.get("build") or "")
        rows = max(rows, int(document.get("rows") or 0))
        for row in document.get("items") or []:
            if not isinstance(row, dict) or not row.get("resolved"):
                continue
            item_id = row.get("id")
            if isinstance(item_id, int) and not isinstance(item_id, bool):
                records[item_id] = dict(row)
    return Table(build, rows, records)


# ------------------------------------------------------------------ self-test
def self_test():
    """The happy path, the missing entry point, a bad table and a bad answer."""
    import tempfile

    failures = []

    def check(label, condition, detail=""):
        print(f"  {'ok  ' if condition else 'FAIL'} {label}{(': ' + detail) if detail and not condition else ''}")
        if not condition:
            failures.append(label)

    def refused(expected, **kwargs):
        try:
            resolve(**kwargs)
        except ClientTableRefusal as exc:
            return exc.code == expected
        return False

    table = resolve([19019, 2684, 999999999])
    check("the documented CLI answers a batch", table.records.get(19019, {}).get("quality") == 5
          and table.records.get(2684, {}).get("name") == "Coyote Steak", str(sorted(table.records)))
    check("the table names the build it was read from", bool(table.build) and table.rows > 10000,
          f"{table.build} {table.rows}")
    check("an id the table cannot name is absent, not invented", 999999999 not in table.records)
    check("an empty batch costs no call", resolve([]).records == {} and resolve([]).build == "")

    global CLIENT_ITEMS
    original = CLIENT_ITEMS
    with tempfile.TemporaryDirectory() as tmp:
        empty = Path(tmp) / "no-tables"
        empty.mkdir()
        check("an unreadable table keeps the CLI's named refusal",
              refused("client_table_unavailable", item_ids=[19019], tables_root=empty))
        CLIENT_ITEMS = Path(tmp) / "moved" / "client_items.py"
        check("a moved resolver is a named refusal, not an ImportError",
              refused("client_items_missing", item_ids=[19019]))
        impostor = Path(tmp) / "impostor.py"
        impostor.write_text("print('not a document')\n", encoding="utf-8", newline="")
        CLIENT_ITEMS = impostor
        check("a CLI that answers the wrong shape refuses by name",
              refused("client_items_unreadable", item_ids=[19019]))
    CLIENT_ITEMS = original

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(__doc__ or "client_table_cli").splitlines()[0])
    parser.add_argument("--id", type=int, action="append", default=[],
                        help="item id to resolve (repeatable)")
    parser.add_argument("--tables-root", help="override the client-tables directory")
    parser.add_argument("--timeout", type=float, default=TIMEOUT)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        table = resolve(args.id, tables_root=args.tables_root, timeout=args.timeout)
    except ClientTableRefusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail},
                         indent=2, sort_keys=True))
        return 3
    print(json.dumps({"ok": True, "build": table.build, "rows": table.rows,
                      "items": [table.records[item_id] for item_id in sorted(table.records)]},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
