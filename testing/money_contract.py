#!/usr/bin/env python3
"""money_contract.py — every copper formatter in this tree must mean 1g = 10,000c.

The tree carries one formatter per module because module boundaries forbid a
shared import: `wow-auction`, `wow-sync` and `wow-chat` each own a copy. That is
fine until one of them slips a unit, which is exactly what happened: a
hand-written analysis divided copper by 100, printed silver as gold, and called
a 30-silver play a 30-gold play (#32).

So the copies stay, and this gate requires them to agree. Each formatter is
exercised as behaviour — the module is imported and the function called; where a
module cannot be imported in CI (no vendored dependency) the function is
compiled out of its AST and called on its own. Nothing here compares source
text, so a rewrite that keeps the arithmetic passes and a rewrite that changes
it fails.

The `wow-sync` copies live under the gitignored databases tree, so a CI
checkout has none of them. They are optional targets: absent is reported as a
skip, never as a pass, and the required targets must all be present or the run
fails. Otherwise a missing directory would read as "no disagreement found".

Values include both unit boundaries (100, 10_000) and their neighbours, so a
formatter that is off by a factor of 100 cannot slip between samples.

Usage:
  python3 testing/money_contract.py
  python3 testing/money_contract.py --self-test

Exit codes: 0 pass, 1 failure, 2 usage.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Committed formatters: every one must exist and agree.
REQUIRED = (
    ("wow-auction/router/scripts/ah_money.py", "format_copper"),
    ("wow-auction/router/scripts/wow_blizzard_flip_scan.py", "money"),
    ("wow-chat/view.py", "money"),
)

# Live-tree formatters (gitignored under wow-sync/databases). Checked when the
# checkout has them, reported as skipped when it does not.
OPTIONAL = (
    ("wow-sync/databases/recipes/recipe-db/flips.py", "money"),
    ("wow-sync/databases/recipes/recipe-db/sniper.py", "money"),
    ("wow-sync/databases/recipes/recipe-db/all_recipe_flips.py", "money"),
)

# 100 copper = 1s, 10_000 = 1g. Neighbours included so an off-by-100 shows up in
# three adjacent samples instead of hiding between sparse points.
VALUES = (0, 1, 99, 100, 101, 9_999, 10_000, 10_001, 12_345, 999_999, 12_345_678)

_TOKEN = re.compile(r"(\d+)\s*([gsc])", re.IGNORECASE)
_SUFFIX = {"g": 10_000, "s": 100, "c": 1}

# Import the module and call the function; fall back to compiling just the
# function out of the AST when the module needs a vendored dependency CI lacks.
PROBE = r"""
import ast, importlib.util, json, sys
path, func, values = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])

def by_import():
    spec = importlib.util.spec_from_file_location("money_probe", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, func), "import"

def by_ast():
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func:
            namespace = {}
            module = ast.Module(body=[node], type_ignores=[])
            exec(compile(module, path, "exec"), namespace)
            return namespace[func], "ast"
    raise SystemExit("no %s in %s" % (func, path))

try:
    fn, how = by_import()
except Exception:
    fn, how = by_ast()

print(json.dumps({"how": how, "out": [fn(value) for value in values]}))
"""


def probe(path: Path, func: str):
    """Run one formatter in its own interpreter; return (how, formatted strings)."""
    done = subprocess.run(
        [sys.executable, "-c", PROBE, str(path), func, json.dumps(list(VALUES))],
        cwd=str(path.parent), capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        tail = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["no output"]
        raise RuntimeError(tail[0])
    payload = json.loads(done.stdout)
    return payload["how"], payload["out"]


def parse_money(text) -> int:
    """Independent inverse of the format; the gate's own oracle, not a shared import."""
    raw = str(text).strip().lower()
    if not raw:
        raise ValueError("empty")
    sign = -1 if raw.startswith("-") else 1
    total, seen = 0, False
    for amount, unit in _TOKEN.findall(raw.lstrip("-")):
        seen = True
        total += int(amount) * _SUFFIX[unit]
    if not seen:
        raise ValueError(f"no unit suffix in {text!r}")
    return sign * total


def _label(path: Path) -> str:
    """Repo-relative when inside the tree; a planted temp file keeps its own path."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def check_target(path: Path, func: str):
    """(label, ok, how, first disagreement or '') for one formatter."""
    try:
        how, formatted = probe(path, func)
    except Exception as exc:  # noqa: BLE001 - any failure to run is a failure
        return (_label(path), False, "error", str(exc))
    for value, text in zip(VALUES, formatted):
        try:
            back = parse_money(text)
        except ValueError as exc:
            return (_label(path), False, how, f"{value} -> {text!r}: {exc}")
        if back != value:
            return (_label(path), False, how, f"{value} -> {text!r} reads {back}")
    return (_label(path), True, how, "")


def run(required, optional):
    """Check every present formatter. Returns (failures, checked, skipped)."""
    failures = checked = skipped = 0
    for relative, func in tuple(required) + tuple(optional):
        path = ROOT / relative
        if not path.is_file():
            if (relative, func) in tuple(required):
                print(f"  FAIL {relative}::{func}  [missing] a required formatter is absent")
                failures += 1
            else:
                print(f"  skip {relative}::{func}  [absent] gitignored tree not in this checkout")
                skipped += 1
            continue
        label, ok, how, detail = check_target(path, func)
        suffix = f"  [{how}]" if ok else f"  [{how}] {detail}"
        print(f"  {'ok  ' if ok else 'FAIL'} {label}::{func}{suffix}")
        checked += 1
        failures += 0 if ok else 1
    return failures, checked, skipped


def self_test():
    """Plant the exact slip that cost the afternoon; it must be caught."""
    failures, checked, skipped = run(REQUIRED, OPTIONAL)
    if checked < len(REQUIRED):
        print("  FAIL checked fewer formatters than required; the gate is blind")
        failures += 1
    with tempfile.TemporaryDirectory() as tmp:
        broken = Path(tmp) / "broken_money.py"
        broken.write_text(
            'def money(c):\n'
            '    return f"{c // 100}g {(c % 10000) // 100}s {c % 100}c"\n',
            encoding="utf-8")
        label, ok, how, detail = check_target(broken, "money")
        # The planted formatter divides by 100, so it disagrees at the first unit
        # boundary (100 copper prints as "1g"). Any disagreement must fail the gate.
        caught = not ok and "reads" in detail
        print(f"  {'ok  ' if caught else 'FAIL'} planted /100 formatter is caught"
              f"  [{how}] {detail}")
        failures += 0 if caught else 1

        silent = Path(tmp) / "fine_money.py"
        silent.write_text(
            'def money(c):\n'
            '    return f"{c // 10000}g {(c % 10000) // 100}s {c % 100}c"\n',
            encoding="utf-8")
        label, ok, how, detail = check_target(silent, "money")
        print(f"  {'ok  ' if ok else 'FAIL'} a correct rewrite still passes  [{how}] {detail}")
        failures += 0 if ok else 1

    total = checked + 2
    print(f"\nself-test {'PASS' if not failures else 'FAILED'}: {total} check(s), "
          f"{skipped} skipped, {failures} failure(s)")
    return 0 if not failures else 1


def main(argv):
    if "--self-test" in argv:
        return self_test()
    if len(argv) > 1:
        print("usage: money_contract.py [--self-test]", file=sys.stderr)
        return 2
    failures, checked, skipped = run(REQUIRED, OPTIONAL)
    verdict = "PASS" if not failures else "FAILED"
    print(f"\n{verdict} — {checked} formatter(s) checked, {skipped} skipped, "
          f"{failures} disagreement(s)")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
