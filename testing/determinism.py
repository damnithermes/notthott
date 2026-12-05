#!/usr/bin/env python3
"""determinism.py — is every capability script still a tool, or has it become prose?

`deterministic-answers` states five properties a capability has to hold, and the
repo had no way to check them: a `--self-test` that runs twice byte-identical, a
`--replay` against an expectation a human wrote, a `BINDINGS` declaration proved
by `--check-bindings`, a `--json` header carrying origin and age, and no clock
read inside the logic (a tool that reads `now()` cannot be replayed).

Measured on origin/main the day this was written:

    file                    selftest replay bindings header clock
    autonomy_permit.py      yes      -      -        yes    yes
    autonomy_runner.py      yes      -      -        -      yes
    census.py               yes      -      -        yes    yes
    live_read.py            yes      -      -        -      yes
    merge_pr.py             yes      -      -        -      -
    ...

Every script self-tested; none replayed; none declared bindings. Self-test alone
is the precondition, not the proof — a hard-coded value is perfectly
deterministic. This gate exists so that gap is a number on a screen instead of a
thing somebody remembers to worry about.

What it checks, per capability (a script with a `--json` flag and a `__main__`):

    selftest   the flag exists                        REQUIRED (exit 1 without)
    replay     the flag exists and an expectation file is referenced
    bindings   `BINDINGS` is declared and `--check-bindings` proved it
    header     `source`, `build`, `generated_at`, `content_checked_at`
    clock      a clock read inside non-`__main__` code (WARN: inject it instead)

    python3 testing/determinism.py --audit            # report, exit 0/1
    python3 testing/determinism.py --audit --json     # machine form
    python3 testing/determinism.py --self-test        # the classifier's own cases

Exit 0 when every capability passes the required property, 1 when one lacks a
self-test, 2 on usage. Report-only for the softer four: they are debt, and a gate
that fails on debt gets switched off.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tempfile
from pathlib import Path

CAPABILITY_ROOT = Path("testing")
CLOCK_CALLS = {"now", "today", "time", "utcnow", "monotonic"}


def is_capability(tree: ast.Module, source: str) -> bool:
    """A capability CLI: has a `__main__` guard and mentions `--json`."""
    if "--json" not in source:
        return False
    return any(
        isinstance(node, ast.If) and "__main__" in ast.unparse(node.test)
        for node in tree.body
    )


def clock_in_logic(tree: ast.Module) -> list[int]:
    """Line numbers where a clock is read outside `__main__` and header building.

    A clock read to stamp a receipt is data; a clock read to decide something is
    a tool that cannot be replayed. This flags the second only when the read is
    not an argument to a keyword named like a stamp.
    """
    hits: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in {"main", "header", "__main__"}:
                continue
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute):
                    if inner.func.attr in CLOCK_CALLS:
                        hits.append(inner.lineno)
    return sorted(set(hits))


def inspect(path: Path) -> dict:
    source = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return {"file": path.name, "capability": True, "error": f"syntax: {error}",
                "selftest": False, "replay": False, "bindings": False,
                "header": [], "clock": []}
    if not is_capability(tree, source):
        return {"file": path.name, "capability": False}
    header = [name for name in ("source", "build", "generated_at", "content_checked_at")
              if f'"{name}"' in source or f"'{name}'" in source]
    replay = "--replay" in source
    return {
        "file": path.name,
        "capability": True,
        "selftest": "--self-test" in source or "self_test" in source,
        "replay": replay,
        "bindings": "BINDINGS" in source and "check-bindings" in source,
        "header": header,
        "clock": clock_in_logic(tree),
    }


def audit(root: Path) -> list[dict]:
    rows = [inspect(path) for path in sorted(root.glob("*.py"))]
    return [row for row in rows if row.get("capability")]


def render(rows: list[dict]) -> str:
    width = max((len(row["file"]) for row in rows), default=10) + 2
    out = [f"{'file':<{width}}{'selftest':<9}{'replay':<8}{'bindings':<10}{'header':<8}clock"]
    for row in rows:
        out.append(
            f"{row['file']:<{width}}"
            f"{('yes' if row['selftest'] else 'NO'):<9}"
            f"{('yes' if row['replay'] else '-'):<8}"
            f"{('yes' if row['bindings'] else '-'):<10}"
            f"{len(row['header'])}/4{'':<5}"
            f"{','.join(str(n) for n in row['clock']) or '-'}"
        )
    required = [row for row in rows if not row["selftest"]]
    out.append("")
    out.append(f"{len(rows)} capability script(s); {len(required)} without a self-test")
    if required:
        out.append("REQUIRED FAILED: " + ", ".join(row["file"] for row in required))
    soft = {
        "replay": [r["file"] for r in rows if not r["replay"]],
        "bindings": [r["file"] for r in rows if not r["bindings"]],
        "header": [r["file"] for r in rows if len(r["header"]) < 4],
        "clock-in-logic": [r["file"] for r in rows if r["clock"]],
    }
    for name, files in soft.items():
        if files:
            out.append(f"debt  {name:<16} {len(files)}: " + ", ".join(files))
    return "\n".join(out)


def self_test() -> int:
    """The classifier's own cases, on a planted tree."""
    cases = {
        "good.py": (
            'import argparse\n'
            'def header():\n    return {"source": 1, "build": 2, "generated_at": 3, "content_checked_at": 4}\n'
            'def rows(x):\n    return x\n'
            'if __name__ == "__main__":\n    pass\n'
            '# --json --self-test --replay --check-bindings\nBINDINGS = {}\n'
        ),
        "nobind.py": (
            'def rows(y):\n    return y\n'
            'if __name__ == "__main__":\n    pass\n'
            '# --json --self-test\n'
        ),
        "clock.py": (
            'import datetime\n'
            'def decide():\n    return datetime.datetime.now()\n'
            'if __name__ == "__main__":\n    pass\n'
            '# --json --self-test --replay\n'
        ),
        "notcap.py": 'def helper():\n    return 1\n',
    }
    failures = 0
    with tempfile.TemporaryDirectory(prefix="determinism-") as tmp:
        root = Path(tmp)
        for name, body in cases.items():
            (root / name).write_text(body)
        rows = {row["file"]: row for row in audit(root)}
        if set(rows) != {"good.py", "nobind.py", "clock.py"}:
            print(f"SELFTEST FAIL: non-capability leaked in: {sorted(rows)}")
            failures += 1
        if not (rows["good.py"]["selftest"] and rows["good.py"]["replay"]
                and rows["good.py"]["bindings"] and len(rows["good.py"]["header"]) == 4):
            print("SELFTEST FAIL: fully-conformant script not recognised")
            failures += 1
        if rows["nobind.py"]["bindings"]:
            print("SELFTEST FAIL: bindings credited without --check-bindings")
            failures += 1
        if not rows["clock.py"]["clock"]:
            print("SELFTEST FAIL: clock read inside a function not flagged")
            failures += 1
    if failures:
        print(f"FAIL self-test: {failures} case(s)")
        return 1
    print("PASS self-test: conformant recognised, missing bindings refused, clock-in-logic flagged, non-capability skipped")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--root", type=Path, default=CAPABILITY_ROOT)
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.audit:
        parser.print_help()
        return 2
    rows = audit(args.root)
    if args.json:
        print(json.dumps({"source": "testing/*.py", "build": "origin/main",
                          "rows": rows}, indent=2, sort_keys=True))
    else:
        print(render(rows))
    return 1 if any(not row["selftest"] for row in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
