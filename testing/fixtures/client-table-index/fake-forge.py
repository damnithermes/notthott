#!/usr/bin/env python3
"""fake-forge.py — a four-table stand-in for `forge gamedata` in the index tests.

It exists because the real client is 49 GB and gitignored: `client_table_index.py`
proves its sweep, its resume and its byte-identical rebuild against this, and the
expectation file beside it is written from these rows, not from the tool's
output.

What it reproduces, and why each one matters:

* `list` prints a name and a fileDataID per table, plus the banner on stderr the
  real forge prints — the tool parses the product and build out of it.
* `Beta` carries a field with an embedded newline. Counting physical lines would
  report six rows instead of five; the tool must use a CSV reader.
* `Gamma` has a header and no rows: an empty table is a fact, and `0` must not
  read as "absent".
* `Bad` exits 1, so the sweep has a table it cannot export. The tool records it
  in `failures` and keeps going; a batch that aborted on the first bad table
  would have restarted 1,160 others.
* every export appends its table name to `<wow>/exports.log`, which is how the
  self-test proves a resume does not re-export a table whose part exists.

Usage follows the real CLI: `fake-forge.py --version`,
`fake-forge.py gamedata list --wow R --defs R`,
`fake-forge.py gamedata export --table T --wow R --defs R`.
"""
from __future__ import annotations

import sys
from pathlib import Path

BANNER = "wowf 9.9.9.90001 (fixture), opened in 1 ms"
TABLES = {
    "Alpha": ("ID,Name_lang,Score", [
        [1, "Alpha one", 10],
        [2, "Alpha two", 20],
        [3, "Alpha three", 30],
    ]),
    "Beta": ("ID,Name_lang", [
        [1, "Beta one"],
        [2, "Beta two"],
        [3, "Beta\nthree"],
        [4, "Beta four"],
        [5, "Beta five"],
    ]),
    "Gamma": ("ID", []),
}
BROKEN = "Bad"


def argument(name, default=None):
    if name in sys.argv:
        index = sys.argv.index(name)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return default


def main(argv):
    if "--version" in argv:
        print("forge 0.0.1 (fixture0)")
        return 0
    if "gamedata" not in argv:
        print("fake-forge: only `gamedata list|export` is simulated", file=sys.stderr)
        return 2
    command = argv[argv.index("gamedata") + 1] if "gamedata" in argv[:-1] else ""
    if command == "list":
        print(BANNER, file=sys.stderr)
        for name, fdid in (("Alpha", 101), ("Beta", 102), ("Gamma", 103),
                           (BROKEN, 104)):
            print(f"{name}\t{fdid}")
        return 0
    if command == "export":
        table = argument("--table")
        wow = Path(argument("--wow", "."))
        with (wow / "exports.log").open("a", encoding="utf-8") as log:
            log.write(f"{table}\n")
        if table == BROKEN:
            print(f"{BROKEN}: no WoWDBDefs definition lists build 9.9.9.90001",
                  file=sys.stderr)
            return 1
        if table not in TABLES:
            print(f"{table}: not a table this client holds", file=sys.stderr)
            return 1
        header, rows = TABLES[table]
        print(header)
        for row in rows:
            print(",".join(f'"{cell}"' if isinstance(cell, str) else str(cell)
                           for cell in row).replace('""', '"'))
        print(f"{table}: {len(rows)} rows in 1.0 ms", file=sys.stderr)
        return 0
    print(f"fake-forge: unknown gamedata command {command!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
