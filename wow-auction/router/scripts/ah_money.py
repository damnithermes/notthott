#!/usr/bin/env python3
"""ah_money.py — the one copper conversion for the auction module.

The game quotes prices in three units and the only correct conversion is
`1g = 100s = 10,000c`. Six scripts in this tree each carried a private copy of
that arithmetic, and none of them was tested: a hand-written analysis divided
copper by 100, printed silver as gold, and produced a "30g play" that was really
30 silver. Nothing in the tree could have caught it.

This module is the canonical form for `wow-auction`. `testing/money_contract.py`
requires every other copy in the tree to round-trip the same values, so a
future unit slip in any of them turns the pipeline red.

Usage:
  python3 ah_money.py --self-test
  python3 ah_money.py 12345          # -> 1g 23s 45c

Exit codes: 0 ok, 1 self-test failure, 2 usage.
"""
from __future__ import annotations

import re
import sys

GOLD_COPPER = 10_000
SILVER_COPPER = 100

# 0, the unit boundaries, values that straddle them, and both signs.
SAMPLE = (0, 1, 99, 100, 101, 9_999, 10_000, 10_001, 12_345, 999_999,
          12_345_678, -1, -100, -10_000)

_TOKEN = re.compile(r"(\d+)\s*([gsc])", re.IGNORECASE)
_SUFFIX = {"g": GOLD_COPPER, "s": SILVER_COPPER, "c": 1}


def to_copper(gold: int = 0, silver: int = 0, copper: int = 0) -> int:
    """Whole copper for a gold/silver/copper split. The one place units are multiplied."""
    return int(gold) * GOLD_COPPER + int(silver) * SILVER_COPPER + int(copper)


def format_copper(value: int) -> str:
    """Copper to the game's `Xg Ys Zc` notation. Negatives keep the sign up front.

    Always prints all three units, so `0`, `99` and `10_000` read differently at
    a glance instead of collapsing into `0c`, `99c` and `1g`.
    """
    total = int(value)
    sign = "-" if total < 0 else ""
    total = abs(total)
    return (f"{sign}{total // GOLD_COPPER}g "
            f"{(total % GOLD_COPPER) // SILVER_COPPER}s {total % SILVER_COPPER}c")


def parse_money(text: str) -> int:
    """Inverse of `format_copper`. Accepts any subset of units: `1g 23s 45c`, `23s`, `45c`.

    Raises ValueError on a string that carries no unit suffix, so a bare number is
    never silently read as copper.
    """
    raw = str(text).strip().lower()
    if not raw:
        raise ValueError("empty money string")
    sign = -1 if raw.startswith("-") else 1
    total, seen = 0, False
    for amount, unit in _TOKEN.findall(raw.lstrip("-")):
        seen = True
        total += int(amount) * _SUFFIX[unit]
    if not seen:
        raise ValueError(f"not a money string: {text!r}")
    return sign * total


def self_test() -> int:
    failures = []

    def check(label, condition, detail=""):
        suffix = f": {detail}" if detail else ""
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{suffix}")
            print(f"  FAIL {label}{suffix}")

    check("one gold is ten thousand copper", to_copper(gold=1) == 10_000,
          str(to_copper(gold=1)))
    check("one silver is one hundred copper", to_copper(silver=1) == 100,
          str(to_copper(silver=1)))
    check("the split sums without losing a copper",
          to_copper(gold=2, silver=3, copper=4) == 20_304,
          str(to_copper(gold=2, silver=3, copper=4)))
    for value in SAMPLE:
        text = format_copper(value)
        check(f"{value} formats and parses back", parse_money(text) == value, text)
    check("the formatter prints all three units",
          format_copper(10_000) == "1g 0s 0c" and format_copper(99) == "0g 0s 99c",
          f"{format_copper(10_000)} | {format_copper(99)}")
    check("a bare number is not money",
          _refuses("12345") and _refuses(""),
          "a unit-less string was accepted")

    # The canary: the exact slip that cost an afternoon. 10,000 copper divided by
    # 100 prints as "100g", and the round-trip must not agree with the input.
    broken = f"{10_000 // 100}g 0s 0c"
    check("the round-trip rejects a /100 formatter", parse_money(broken) != 10_000,
          broken)

    if failures:
        print(f"\nself-test FAILED: {len(failures)} failure(s)")
        return 1
    print("\nself-test PASS")
    return 0


def _refuses(text):
    try:
        parse_money(text)
    except ValueError:
        return True
    return False


def main(argv):
    if "--self-test" in argv:
        return self_test()
    args = [a for a in argv[1:] if a != "--self-test"]
    if len(args) != 1:
        print("usage: ah_money.py <copper> | ah_money.py --self-test", file=sys.stderr)
        return 2
    try:
        print(format_copper(int(args[0])))
    except ValueError:
        print(f"not an integer copper count: {args[0]!r}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
