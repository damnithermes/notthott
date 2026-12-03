#!/usr/bin/env python3
"""no_hardcode.py — refuse a market or player value baked into a script.

The wow-auction tools take identity, market and budget from `ah_settings.py`
(CLI > env > the committed settings file). A literal assignment such as
`HOUSE = 111` or `CHARACTER = "<operator-slug>"` puts one player's economy back
into the source and breaks every other player; this gate fails the build when
that happens.

What it refuses:
  * an assignment whose target is a scope name and whose value is a literal
    (`HOUSE = 111`, `CUT = 0.05`, `PROFESSIONS = ["Alchemy"]`, ...)
  * an argparse default that bakes a scope value (`--house`, default=111)
  * the operator's character slug anywhere in pipeline source

Derived values (`HOUSE = cfg["market"]["house"]`) pass: that is the parameter
layer doing its job.

Exit 0 clean, 1 violations, 2 self-test failure. `--self-test` includes the
negative control: re-adding the removed constant to a copy of a real script
must fail the scan.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ROOT = ROOT / "wow-auction/router/scripts"
CANARY_BAD = ROOT / "testing/fixtures/auction-settings/hardcoded-canary.py.txt"

# Scope names whose literal value is a parameter, not a constant.
DENY_NAMES = {
    "CHARACTER", "CHARACTER_SLUG", "PLAYER", "PLAYER_SLUG",
    "HOUSE", "HOUSE_ID", "RULESET", "RULESET_ID",
    "CUT", "BUDGET", "BUDGET_G", "BUDGET_COPPER",
    "PROFESSIONS", "REALM", "FACTION",
}
# CLI options that carry scope; a literal default re-bakes the value.
DENY_OPTIONS = {
    "--character", "--house", "--ruleset", "--ruleset-name", "--realm",
    "--faction", "--cut", "--budget-g", "--professions", "--region",
}
PERSONA = re.compile(r"douglas[-_ ]falcon", re.IGNORECASE)


def _is_literal(node):
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(isinstance(item, ast.Constant) for item in node.elts)
    return False


def _literal_text(node):
    if isinstance(node, ast.Constant):
        return repr(node.value)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return "[" + ", ".join(repr(item.value) for item in node.elts) + "]"
    return "?"


def scan_source(text, filename="<source>"):
    """Return a list of violations as dicts: file, line, rule, detail."""
    violations = []
    try:
        tree = ast.parse(text, filename=filename)
    except SyntaxError as exc:
        return [{"file": filename, "line": exc.lineno or 0, "rule": "unparsed",
                 "detail": f"cannot parse: {exc.msg}"}]

    for node in ast.walk(tree):
        targets = []
        value = None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        for target in targets:
            if isinstance(target, ast.Name) and target.id in DENY_NAMES and _is_literal(value):
                violations.append({
                    "file": filename, "line": node.lineno, "rule": "literal-scope-assignment",
                    "detail": f"{target.id} = {_literal_text(value)}",
                })

        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and \
                node.func.attr == "add_argument":
            option = next((arg.value for arg in node.args
                           if isinstance(arg, ast.Constant)
                           and isinstance(arg.value, str)
                           and arg.value in DENY_OPTIONS), None)
            default = next((kw.value for kw in node.keywords if kw.arg == "default"), None)
            if option and default is not None and _is_literal(default) and \
                    not (isinstance(default, ast.Constant) and default.value is None):
                violations.append({
                    "file": filename, "line": node.lineno, "rule": "literal-cli-default",
                    "detail": f"{option} default={_literal_text(default)}",
                })

    for lineno, line in enumerate(text.splitlines(), 1):
        match = PERSONA.search(line)
        if match:
            violations.append({
                "file": filename, "line": lineno, "rule": "persona-literal",
                "detail": match.group(0),
            })
    return violations


def scan_paths(paths):
    violations = []
    for path in paths:
        violations.extend(scan_source(Path(path).read_text(encoding="utf-8"), str(path)))
    return violations


def python_files(root):
    base = Path(root)
    if base.is_file():
        return [base] if base.suffix == ".py" else []
    return sorted(base.rglob("*.py"))


def self_test():
    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    clean = "def pick(cfg):\n    house = cfg['market']['house']\n    return house\n"
    check("derived value passes", scan_source(clean) == [])

    planted = ('CHARACTER = "canary-player"\nHOUSE = 111\nCUT = 0.05\n'
               'PROFESSIONS = ["Alchemy"]\n')
    rules = {v["rule"] for v in scan_source(planted)}
    check("literal assignments are flagged", "literal-scope-assignment" in rules, str(rules))
    check("planted sample finds every assignment", len(scan_source(planted)) >= 4,
          str(len(scan_source(planted))))

    cli = "import argparse\np = argparse.ArgumentParser()\np.add_argument('--house', type=int, default=111)\n"
    check("literal argparse default is flagged",
          any(v["rule"] == "literal-cli-default" for v in scan_source(cli)))

    cli_ok = ("import argparse\np = argparse.ArgumentParser()\n"
              "p.add_argument('--house', type=int, default=None)\n")
    check("None argparse default passes", scan_source(cli_ok) == [])

    if CANARY_BAD.is_file():
        canary = scan_source(CANARY_BAD.read_text(encoding="utf-8"), str(CANARY_BAD))
        check("committed canary fails the scan", len(canary) >= 4, str(len(canary)))
    else:
        check("committed canary exists", False, str(CANARY_BAD))

    # negative control: re-add the removed guard to a real script copy.
    real = DEFAULT_ROOT / "wow_ah_sync.py"
    if real.is_file():
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "wow_ah_sync.py"
            mutated_source = real.read_text(encoding="utf-8") + "\nHOUSE = 111\n"
            copy.write_text(mutated_source, encoding="utf-8", newline="")
            mutated = scan_source(copy.read_text(encoding="utf-8"), str(copy))
            check("re-added HOUSE = 111 fails the scan",
                  any(v["rule"] == "literal-scope-assignment" for v in mutated))
    else:
        check("real script exists for the negative control", False, str(real))

    live = scan_paths(python_files(DEFAULT_ROOT))
    check("live tree is clean", live == [], json.dumps(live[:3]))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "no_hardcode").splitlines()[0])
    parser.add_argument("--root", default=str(DEFAULT_ROOT),
                        help="file or directory to scan (default: wow-auction/router/scripts)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--self-test", action="store_true",
                        help="run the gate self-test (includes the negative control)")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    violations = scan_paths(python_files(args.root))
    if args.json:
        print(json.dumps({"ok": not violations, "violations": violations}, indent=2))
    elif violations:
        print(f"FAIL — {len(violations)} hardcoded scope value(s)")
        for violation in violations:
            print(f"  {violation['file']}:{violation['line']}: "
                  f"{violation['rule']}: {violation['detail']}")
        print("Move the value into wow-auction/router/settings/defaults.json or a CLI flag.")
    else:
        print("PASS — no hardcoded player, market or budget values")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
