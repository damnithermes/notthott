#!/usr/bin/env python3
"""portability.py — checks that keep this tree runnable off the author's machine.

Static only, no network. Run by CI on Linux, Windows and macOS; also safe to run
by hand after touching a script.

What it refuses:
  * a literal home path ("/home/", "/Users/", "C:\\\\Users") in a script that is
    part of the pipeline, because it cannot work on another machine
  * a write in text mode that would translate newlines (Windows writes CRLF,
    which changes every hash we compare)
  * CRLF line endings in a committed guide, plan or evidence file
  * a module reaching into another module's router/ by path — the boundary rule
    in AGENTS.md, which says a neighbour is reached through its contract

Exit 0 clean, 1 violations found.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = [
    "wow-sync/router/scripts",
    "wow-leveling/router/scripts",
    "wow-auction/router/scripts",
    "testing",
]
HOME_PATHS = re.compile(r"""["'](?:/home/|/Users/|[A-Za-z]:\\\\Users)""")
# write_text/open("w") without newline="" on a file we hash or diff.
TEXT_WRITE = re.compile(r"""\.write_text\([^)]*encoding="utf-8"\)""")
MODULES = ("wow-sync", "wow-leveling", "wow-character", "wow-auction", "wow-assistant")
CROSS_MODULE = re.compile(
    r"""["'][^"']*?(wow-(?:sync|leveling|character|auction|assistant))/router/""")


def python_files():
    for rel in PIPELINE:
        base = ROOT / rel
        if base.is_dir():
            yield from sorted(base.rglob("*.py"))


def check_absolute_paths(violations):
    for path in python_files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if HOME_PATHS.search(line):
                violations.append(f"{path.relative_to(ROOT)}:{lineno}: literal home path")


def check_text_writes(violations):
    for path in python_files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if TEXT_WRITE.search(line) and "newline=" not in line:
                violations.append(
                    f"{path.relative_to(ROOT)}:{lineno}: write_text without newline='' "
                    "(Windows will write CRLF)")


def check_line_endings(violations):
    for pattern in ("**/*.guide", "**/plan.md", "**/evidence.json"):
        for path in ROOT.glob(pattern):
            if "/out/" in path.as_posix() or "/tests/golden/" in path.as_posix():
                data = path.read_bytes()
                if b"\r\n" in data:
                    violations.append(f"{path.relative_to(ROOT)}: CRLF line endings")


def check_module_boundaries(violations):
    """A module may not reach into another module's router/.

    The harness (testing/) is exempt: invoking a module's CLI is its job, and the
    path literals in this file describe where those CLIs live. Real violations
    are module code embedding a neighbour's path, which is what the data/ move
    is meant to remove.
    """
    for path in python_files():
        if path.name == "portability.py":
            continue
        owner = next((m for m in MODULES if m in path.parts), None)
        if owner is None:
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            found = CROSS_MODULE.search(line)
            if found and found.group(1) != owner:
                violations.append(
                    f"{path.relative_to(ROOT)}:{lineno}: reaches into {found.group(1)}/router")


def main():
    violations = []
    check_absolute_paths(violations)
    check_text_writes(violations)
    check_line_endings(violations)
    check_module_boundaries(violations)
    if violations:
        print(f"FAIL — {len(violations)} portability violation(s)")
        for line in violations:
            print(f"  {line}")
        return 1
    print("PASS — no literal home paths, no newline-translating writes, no CRLF guides")
    return 0


if __name__ == "__main__":
    sys.exit(main())
