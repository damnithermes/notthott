#!/usr/bin/env python3
"""contrast.py — the dark palette, computed from the two sheets that hold it.

`tokens-modern.css` claims its dark reading keeps every pair the light page
already passed. A claim in a comment is prose; this computes it from the values
the sheet actually declares, with WCAG 2.x relative luminance, and refuses when
a pair drops under its floor.

The light column reads `wow-site/static/tokens.css`; the dark column reads the
`prefers-color-scheme: dark` block of `lab/design/tokens-modern.css`. Neither
file is edited by this tool, and no ratio in the comparison sheet is typed by
hand — a value that moves in the sheet moves in the table on the next run.

Run: python3 lab/design/contrast.py           table, exit 0 clean / 1 on a failure
     python3 lab/design/contrast.py --json    the same numbers, machine-readable
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOKENS = ROOT / "wow-site/static/tokens.css"
MODERN = HERE / "tokens-modern.css"

DECLARATION = re.compile(r"(--nt-[a-z0-9-]+)\s*:\s*([^;{}]+);")
DARK_BLOCK = re.compile(r"@media\s*\(prefers-color-scheme:\s*dark\)\s*\{(?P<body>.*)", re.S)

# Each pair is a foreground token, a background token, and the floor it has to
# clear. 4.5:1 is text at any size this site uses (13px is not large text);
# 3:1 is a non-text boundary — the focus ring, and a control's edge.
PAIRS = (
    ("ink", "paper", 4.5),
    ("ink", "panel", 4.5),
    ("ink", "band", 4.5),
    ("ink", "zebra", 4.5),
    ("ink-muted", "paper", 4.5),
    ("ink-muted", "panel", 4.5),
    ("ink-th", "band", 4.5),
    ("link", "paper", 4.5),
    ("link", "panel", 4.5),
    ("link-hover", "paper", 4.5),
    ("link-visited", "paper", 4.5),
    ("gold", "panel", 4.5),
    ("good", "panel", 4.5),
    ("bad", "panel", 4.5),
    ("wordmark", "shell", 4.5),
    ("q-poor", "paper", 4.5),
    ("q-common", "paper", 4.5),
    ("q-uncommon", "paper", 4.5),
    ("q-rare", "paper", 4.5),
    ("q-epic", "paper", 4.5),
    ("q-legendary", "paper", 4.5),
    ("q-artifact", "paper", 4.5),
    ("q-heirloom", "paper", 4.5),
    ("focus", "paper", 3.0),
    ("focus", "panel", 3.0),
    ("focus", "fill", 3.0),
    ("focus", "band", 3.0),
    ("focus", "shell", 3.0),
    ("control-border", "paper", 3.0),
    ("control-border", "fill", 3.0),
)


def luminance(hex_text: str) -> float:
    body = hex_text.strip().lstrip("#")
    channels = [int(body[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def linear(value: float) -> float:
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def ratio(foreground: str, background: str) -> float:
    first, second = luminance(foreground), luminance(background)
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


def palette(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for name, value in DECLARATION.findall(text):
        values.setdefault(name[len("--nt-"):], value.strip())
    return values


def dark_palette(text: str) -> dict[str, str]:
    match = DARK_BLOCK.search(text)
    if match is None:
        raise SystemExit("contrast: tokens-modern.css has no dark block")
    # The block runs to the end of the file in the current sheet; declarations
    # after it (if any) can only be more `:root` values, so taking the first
    # declaration of each name is the same rule as the light side.
    return palette(match.group("body"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Compute the palette contrast.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    light = palette(TOKENS.read_text(encoding="utf-8"))
    dark = dark_palette(MODERN.read_text(encoding="utf-8"))
    rows, failures = [], []
    for foreground, background, floor in PAIRS:
        for scheme, values in (("light", light), ("dark", dark)):
            if foreground not in values or background not in values:
                failures.append(f"{scheme}: --nt-{foreground} or --nt-{background} is missing")
                continue
            value = ratio(values[foreground], values[background])
            rows.append({"pair": f"{foreground} on {background}", "scheme": scheme,
                         "ratio": round(value, 2), "minimum": floor})
            if value < floor:
                failures.append(f"{scheme}: {foreground} on {background} computes "
                                f"{value:.2f}:1, under {floor:g}:1")

    if args.json:
        print(json.dumps({"rows": rows, "failures": failures}, indent=2))
    else:
        print("| pair | light | dark | minimum |")
        print("|---|---|---|---|")
        by_pair: dict[str, dict[str, float]] = {}
        for row in rows:
            by_pair.setdefault(row["pair"], {})[row["scheme"]] = row["ratio"]
        for pair, schemes in by_pair.items():
            floor = next(row["minimum"] for row in rows if row["pair"] == pair)
            print(f"| {pair} | {schemes.get('light', '—')} | {schemes.get('dark', '—')} | "
                  f"{floor:g} |")
        if failures:
            print()
            for failure in failures:
                print(f"FAIL {failure}")
        else:
            print(f"\nPASS — {len(by_pair)} pairs, both schemes, every one over its floor")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
