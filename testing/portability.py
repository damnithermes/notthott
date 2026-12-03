#!/usr/bin/env python3
"""portability.py — checks that keep this tree runnable off the author's machine.

Static only, no network. Run by CI on Linux, Windows and macOS; also safe to run
by hand after touching a script.

What it refuses:
  * a literal home path (a Unix home directory prefix, or a Windows user folder)
    in a script that is part of the pipeline, because it cannot work on another
    machine
  * a write in text mode that would translate newlines (Windows writes CRLF,
    which changes every hash we compare) — detected on the parsed AST, so a call
    split across lines is caught the same as a one-liner
  * CRLF line endings in a committed guide, plan or evidence file
  * a module reaching into another module's router/ by path — the boundary rule
    in AGENTS.md, which says a neighbour is reached through its contract

Exit 0 clean, 1 violations found.

`--self-test` proves the checks are not blind: it builds a throwaway tree with
one planted defect per check and requires each to be caught, beside a clean
tree that must pass. CI runs it before the live scan.
"""
from __future__ import annotations

import ast
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = [
    "wow-sync/router/scripts",
    "wow-leveling/router/scripts",
    "wow-auction/router/scripts",
    "wow-chat",
    "testing",
]
# Built from parts so this file does not contain a literal it would flag.
UNIX_HOME = "/" + "home/"
USERS_HOME = "/" + "Users/"
WINDOWS_HOME = "C:" + "\\\\" + "Users"
HOME_PATHS = re.compile(
    r"""["'](?:""" + UNIX_HOME + r"|" + USERS_HOME + r"|[A-Za-z]:" + r"\\\\" + r"Users)")
MODULES = ("wow-sync", "wow-leveling", "wow-character", "wow-auction", "wow-assistant",
           "wow-chat")
CROSS_MODULE = re.compile(
    r"""["'][^"']*?(wow-(?:sync|leveling|character|auction|assistant))/router/""")


def python_files(root):
    for rel in PIPELINE:
        base = root / rel
        if base.is_dir():
            yield from sorted(base.rglob("*.py"))


def has_newline_kwarg(call):
    return any(kw.arg == "newline" for kw in call.keywords)


def text_write_mode(call):
    """Mode string of an open() call when it opens for text writing, else None."""
    mode = None
    if len(call.args) > 1 and isinstance(call.args[1], ast.Constant):
        mode = call.args[1].value
    for kw in call.keywords:
        if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
            mode = kw.value.value
    if not isinstance(mode, str):
        return None
    if any(flag in mode for flag in "wax") and "b" not in mode:
        return mode
    return None


def check_absolute_paths(violations, root):
    for path in python_files(root):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if HOME_PATHS.search(line):
                violations.append(f"{path.relative_to(root)}:{lineno}: literal home path")


def check_text_writes(violations, root):
    for path in python_files(root):
        rel = path.relative_to(root)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            # A file the checker cannot read is a blind spot, not a pass.
            violations.append(f"{rel}:{exc.lineno}: cannot parse ({exc.msg})")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == "write_text"
                    and not has_newline_kwarg(node)):
                violations.append(
                    f"{rel}:{node.lineno}: write_text without newline='' "
                    "(Windows will write CRLF)")
            elif isinstance(func, ast.Name) and func.id == "open":
                mode = text_write_mode(node)
                if mode is not None and not has_newline_kwarg(node):
                    violations.append(
                        f"{rel}:{node.lineno}: open({mode!r}) without newline='' "
                        "(Windows will write CRLF)")


def check_line_endings(violations, root):
    for pattern in ("**/*.guide", "**/plan.md", "**/evidence.json"):
        for path in root.glob(pattern):
            posix = path.as_posix()
            if "/out/" in posix or "/tests/golden/" in posix:
                data = path.read_bytes()
                if b"\r\n" in data:
                    violations.append(f"{path.relative_to(root)}: CRLF line endings")


def check_module_boundaries(violations, root):
    """A module may not reach into another module's router/.

    The harness (testing/) is exempt: invoking a module's CLI is its job, and the
    path literals in this file describe where those CLIs live. Real violations
    are module code embedding a neighbour's path, which is what the data/ move
    is meant to remove.
    """
    for path in python_files(root):
        if path.name == "portability.py":
            continue
        owner = next((m for m in MODULES if m in path.parts), None)
        if owner is None:
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            found = CROSS_MODULE.search(line)
            if found and found.group(1) != owner:
                violations.append(
                    f"{path.relative_to(root)}:{lineno}: reaches into {found.group(1)}/router")


def run_checks(root):
    violations = []
    check_absolute_paths(violations, root)
    check_text_writes(violations, root)
    check_line_endings(violations, root)
    check_module_boundaries(violations, root)
    return violations


def report(violations):
    if violations:
        print(f"FAIL - {len(violations)} portability violation(s)")
        for line in violations:
            print(f"  {line}")
        return 1
    print("PASS - no literal home paths, no newline-translating writes, no CRLF guides")
    return 0


def self_test():
    """Every check must catch its planted defect, and a clean tree must pass."""
    with tempfile.TemporaryDirectory(prefix="portability-selftest-") as tmp:
        return _self_test_tree(Path(tmp))


def _self_test_tree(base):
    cases = []

    def plant(rel, text, expected):
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        cases.append((rel, expected))

    # The clean tree: one honest script per module, no defect.
    plant("wow-sync/router/scripts/clean.py",
          "from pathlib import Path\n"
          "ROOT = Path(__file__).resolve().parents[3]\n"
          "def dump(out, text):\n"
          "    out.write_text(text, encoding='utf-8', newline='')\n", None)
    # 1. A literal home path.
    plant("wow-leveling/router/scripts/leaky.py",
          'STATE = "' + UNIX_HOME + 'operator/state"\n', "literal home path")
    # 2. write_text without newline='', split across lines (the old regex missed this).
    plant("wow-leveling/router/scripts/crlf.py",
          "def save(path, body):\n"
          "    path.write_text(\n"
          "        body,\n"
          "        encoding='utf-8')\n", "write_text without newline")
    # 3. open() in text write mode without newline=''.
    plant("wow-leveling/router/scripts/openw.py",
          "def save(path, body):\n"
          "    with open(path, 'w', encoding='utf-8') as fh:\n"
          "        fh.write(body)\n", "open('w') without newline")
    # 4. A module reaching into a neighbour's router/.
    plant("wow-sync/router/scripts/cross.py",
          'PACK = "wow-leveling/router/polestar/polestar/data"\n', "reaches into wow-leveling/router")
    # 5. CRLF in a committed guide.
    plant("wow-leveling/tests/golden/crlf.guide",
          b"# guide\r\nstep one\r\n", "CRLF line endings")
    # 6. The module added in phases 0-2 is scanned too — otherwise "must pass
    # the portability gate" would be true by not looking.
    plant("wow-chat/search.py",
          'STATE = "' + UNIX_HOME + 'operator/state"\n', "literal home path")

    violations = run_checks(base)
    print(f"self-test: {len(violations)} violation(s) in the planted tree")
    for line in violations:
        print(f"  {line}")

    def split_violation(text):
        """("wow-leveling/router/.../f.py", "2: message") with '/' separators.

        Windows reports backslashes; the cases are written with '/'. Normalise
        both sides so the same self-test reads the same on every OS.
        """
        path_part, _, rest = text.partition(":")
        return Path(path_part).as_posix(), rest

    normalised = [split_violation(v) for v in violations]
    failures = 0
    for rel, expected in cases:
        rel_posix = Path(rel).as_posix()
        hit = [rest for path, rest in normalised if path == rel_posix]
        if expected is None:
            if hit:
                print(f"SELFTEST FAIL - clean file flagged: {rel}: {hit}")
                failures += 1
        elif not any(expected in rest for rest in hit):
            print(f"SELFTEST FAIL - {rel}: expected {expected!r}, got {hit}")
            failures += 1

    # A tree with every planted defect must produce one hit per defect, no more.
    planted = sum(1 for _, expected in cases if expected)
    if len(violations) != planted:
        print(f"SELFTEST FAIL - expected {planted} violation(s), got {len(violations)}")
        failures += 1

    # The clean tree alone must be green: run the checks on a copy without the
    # planted files, so a checker that flags everything cannot pass.
    clean = base / "clean-tree"
    (clean / "wow-sync/router/scripts").mkdir(parents=True, exist_ok=True)
    (clean / "wow-sync/router/scripts/clean.py").write_text(
        "from pathlib import Path\n"
        "ROOT = Path(__file__).resolve().parents[3]\n", encoding="utf-8", newline="")
    clean_violations = run_checks(clean)
    if clean_violations:
        print(f"SELFTEST FAIL - clean tree not green: {clean_violations}")
        failures += 1

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print(f"PASS - every check caught its planted defect ({planted}) and the clean tree is green")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    root = ROOT
    if "--root" in argv:
        root = Path(argv[argv.index("--root") + 1]).resolve()
    return report(run_checks(root))


if __name__ == "__main__":
    sys.exit(main())
