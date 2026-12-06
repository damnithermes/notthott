#!/usr/bin/env python3
"""literals.py — what the dark block cannot reach, counted.

`tokens-modern.css` reprints the `--nt-` palette for a dark visitor. A rule in
`theme-2006.css` or `style.css` that declares a literal colour instead of
`var(--nt-…)` ignores that reprint: it stays cream on a near-black page. The
count below is the honest size of that gap, per sheet, and it is the number the
comparison sheet's cost column quotes rather than a round guess.

Measured, not asserted: every declaration whose value is a hex colour, an
`rgb()`/`rgba()` literal or a named colour, outside a comment. Values inside
`var(...)` and the token definitions at the top of each sheet are skipped —
those are the palette, and the palette is what the dark block rewrites.

Run: python3 lab/design/literals.py
Exit 0 always: this is a measurement, not a gate. It prints a table a person
reads, and the README freezes the output beside the date it was taken.
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SHEETS = ("wow-site/static/style.css", "wow-site/static/theme-2006.css",
          "wow-site/static/tooltip.css")

DECLARATION = re.compile(r"(?P<prop>[-a-z]+)\s*:\s*(?P<value>[^;{}]+);")
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\([^)]*\)|\b(?:white|black|silver|gray|grey|navy|maroon)\b")
# The custom-property definitions are the palette itself; a `--nt-`/`--bs-` name
# is an indirection, not a literal.
SKIP_PROPS = ("--",)
COMMENT = re.compile(r"/\*.*?\*/", re.S)


def count(path: Path) -> tuple[int, list[str]]:
    text = COMMENT.sub("", path.read_text(encoding="utf-8"))
    found = []
    for match in DECLARATION.finditer(text):
        prop = match.group("prop").strip()
        value = match.group("value").strip()
        if prop.startswith(SKIP_PROPS) or "var(" in value:
            continue
        if COLOUR.search(value):
            found.append(f"{prop}: {value}")
    return len(found), found


def main() -> int:
    rows = []
    for rel in SHEETS:
        path = ROOT / rel
        if not path.is_file():
            print(f"{rel}: missing")
            continue
        total, found = count(path)
        rows.append((rel, total))
        print(f"{rel}: {total} literal colour declaration(s)")
        for line in found:
            print(f"    {line}")
    print(f"total: {sum(total for _, total in rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
