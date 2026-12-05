#!/usr/bin/env python3
"""portability.py — checks that keep this tree honest about where it lives.

Static only, no network. Run by CI on Linux; safe to run by hand after touching
a script. The name is older than the scope: this is not a cross-OS promise, it
is a hygiene check on a tree that has to run from its own location on one host.

What it refuses:
  * a literal home path (a Unix home directory prefix) in a script that is part
    of the pipeline, because it pins the tree to one machine — which is what a
    host move and a directory rename break
  * CRLF line endings in a committed guide, plan or evidence file, because the
    goldens are compared byte for byte
  * a module reaching into another module's router/ by path — the boundary rule
    in AGENTS.md, which says a neighbour is reached through its contract. One
    shape is allowed without an entry here: a file that starts a process
    (`import subprocess`, `sys.executable`) and reads nothing (`DISPATCH_TOKENS`
    below) runs a neighbour's documented CLI, and the contract is the JSON and
    the exit code. `wow-site/leveling.py` and
    `wow-auction/router/scripts/client_table_cli.py` are the worked examples,
    and the self-test plants one that must pass. Two reaches still need a named
    entry in `CROSS_MODULE_ALLOWED`, because each also opens files and so cannot
    be a dispatcher: `wow-site/server.py` runs the auction plan engine as a
    subprocess, and `wow-site/drafted.py` checks `is_dir()` on the vendored
    polestar checkout to say which host dependency is missing. Each exception is
    written there with its reason, rather than split into path fragments in the
    module so the scan cannot see it. Importing a neighbour's module is never on
    that list: an import reaches the directory layout, which a CLI does not.

Exit 0 clean, 1 violations found.

`--self-test` proves the checks are not blind: it builds a throwaway tree with
one planted defect per check and requires each to be caught, beside a clean
tree that must pass. CI runs it before the live scan.
"""
from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = [
    "wow-sync/router/scripts",
    "wow-leveling/router/scripts",
    "wow-auction/router/scripts",
    "wow-character/router",
    "wow-site",
    "wow-learning",
    "wow-timeline",
    "wow-talents",
    "testing",
]
# Built from parts so this file does not contain a literal it would flag.
UNIX_HOME = "/" + "home/"
USERS_HOME = "/" + "Users/"
HOME_PATHS = re.compile(r"""["'](?:""" + UNIX_HOME + r"|" + USERS_HOME + r")")
MODULES = ("wow-sync", "wow-leveling", "wow-character", "wow-auction", "wow-assistant",
           "wow-site", "wow-learning", "wow-timeline")
CROSS_MODULE = re.compile(
    r"""["'][^"']*?(wow-(?:sync|leveling|character|auction|assistant))/router/""")
# (owner file) -> the neighbour modules it may name. One entry, one reason: the
# site's plan route dispatches the engine as a subprocess, which the boundary
# rule requires instead of an import, so the script path has to be somewhere.
CROSS_MODULE_ALLOWED = {
    "wow-site/server.py": {"wow-auction"},
    # The drafted-guide route does not dispatch. It reads the folder
    # `char_guide.py` wrote (`wow-leveling/out/<slug>/`, the drafter's documented
    # output) and has to say which host dependency blocks a draft when that
    # folder is absent. The only `router/` name is the vendored polestar
    # checkout, and it is tested with `is_dir()` — named so the refusal can be
    # exact, never read.
    "wow-site/drafted.py": {"wow-leveling"},
}


def _repo_relative(path, root):
    return path.relative_to(root).as_posix()

# A module may *invoke* a neighbour's documented CLI — AGENTS.md names "the
# runner's JSON and exit codes" as the contract — but it may not read the
# neighbour's files. So the exemption is narrow and behavioural: a file that
# starts a process (`import subprocess`, `sys.executable`) and opens nothing
# (`open(`, `.read_text(`, `.read_bytes(`, `sqlite3.connect(`) may name an entry
# point. `wow-site/leveling.py` is the worked example; the self-test plants both
# a dispatcher that must pass and a reader that must still fail.
DISPATCH_TOKENS = ("import subprocess", "sys.executable")
READER_TOKENS = ("open(", ".read_text(", ".read_bytes(", "sqlite3.connect(")


def python_files(root):
    for rel in PIPELINE:
        base = root / rel
        if base.is_dir():
            yield from sorted(base.rglob("*.py"))


def check_absolute_paths(violations, root):
    for path in python_files(root):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if HOME_PATHS.search(line):
                violations.append(f"{path.relative_to(root)}:{lineno}: literal home path")


def check_line_endings(violations, root):
    for pattern in ("**/*.guide", "**/plan.md", "**/evidence.json"):
        for path in root.glob(pattern):
            posix = path.as_posix()
            if "/out/" in posix or "/tests/golden/" in posix:
                data = path.read_bytes()
                if b"\r\n" in data:
                    violations.append(f"{path.relative_to(root)}: CRLF line endings")


def check_module_boundaries(violations, root):
    """A module may not reach into another module's router/ by path.

    The harness (testing/) is exempt: invoking a module's CLI is its job, and the
    path literals in this file describe where those CLIs live. Real violations
    are module code embedding a neighbour's path for its data, which is what the
    data/ move is meant to remove. A dispatcher that runs a documented CLI and
    opens no file is the one exception (see DISPATCH_TOKENS).
    """
    for path in python_files(root):
        if path.name == "portability.py":
            continue
        owner = next((m for m in MODULES if m in path.parts), None)
        if owner is None:
            continue
        text = path.read_text(encoding="utf-8")
        dispatch = (all(token in text for token in DISPATCH_TOKENS)
                    and not any(token in text for token in READER_TOKENS))
        allowed = CROSS_MODULE_ALLOWED.get(_repo_relative(path, root), set())
        for lineno, line in enumerate(text.splitlines(), 1):
            found = CROSS_MODULE.search(line)
            if found and found.group(1) != owner and not dispatch \
                    and found.group(1) not in allowed:
                violations.append(
                    f"{path.relative_to(root)}:{lineno}: reaches into {found.group(1)}/router")


def run_checks(root):
    violations = []
    check_absolute_paths(violations, root)
    check_line_endings(violations, root)
    check_module_boundaries(violations, root)
    return violations


def report(violations):
    if violations:
        print(f"FAIL - {len(violations)} portability violation(s)")
        for line in violations:
            print(f"  {line}")
        return 1
    print("PASS - no literal home paths, no CRLF artifacts, no cross-module router/ reaches")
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
    # 2. A module reaching into a neighbour's router/ by path for data.
    plant("wow-sync/router/scripts/cross.py",
          'PACK = "wow-leveling/router/polestar/polestar/data"\n', "reaches into wow-leveling/router")
    # 2b. A dispatcher that runs a neighbour's documented CLI and opens nothing
    #     is allowed: the contract is the runner's JSON and exit codes.
    plant("wow-site/leveling.py",
          "import subprocess\n"
          "import sys\n"
          "TOOLS = {'plan': 'wow-leveling/router/scripts/gps/forge_plan.py'}\n"
          "def run(name, args):\n"
          "    return subprocess.run([sys.executable, TOOLS[name], *args])\n", None)
    # 2c. The same shape minus the bar on reading: a dispatcher that also reads
    #     the neighbour's data is the violation the exemption must not cover.
    plant("wow-site/reader.py",
          "import subprocess\n"
          "import sys\n"
          "from pathlib import Path\n"
          "PACK = 'wow-leveling/router/polestar/polestar/data/route-levels.json'\n"
          "def read():\n"
          "    return Path(PACK).read_text(encoding='utf-8')\n"
          "def run(name, args):\n"
          "    return subprocess.run([sys.executable, name, *args])\n",
          "reaches into wow-leveling/router")
    # 3. CRLF in a committed guide.
    plant("wow-leveling/tests/golden/crlf.guide",
          b"# guide\r\nstep one\r\n", "CRLF line endings")
    # 4. The module added in phases 0-2 is scanned too — otherwise "must pass
    # the portability gate" would be true by not looking.
    plant("wow-site/search.py",
          'STATE = "' + UNIX_HOME + 'operator/state"\n', "literal home path")
    # 5. The one allowlisted reach is the plan dispatch, and the allowlist is by
    # target: the same file naming a *different* module's router/ is still a
    # violation, and the allowed line does not count as one.
    plant("wow-site/server.py",
          'ENGINE = "wow-auction/router/scripts"\n'
          'QUEUE = "wow-leveling/router/scripts/next.py"\n',
          "reaches into wow-leveling/router")
    # 6. The auction module reaches wow-sync's client-item resolver the same way
    #    the site reaches the plan engine: as a documented CLI. A planted
    #    dispatcher naming that entry point must pass, and the same owner file
    #    naming a neighbour's router/ without dispatching is still a violation —
    #    the exemption is behavioural, not per module.
    plant("wow-auction/router/scripts/client_table_cli.py",
          "import subprocess\n"
          "import sys\n"
          "ENTRY = 'wow-sync/router/scripts/client_items.py'\n"
          "def run(ids):\n"
          "    return subprocess.run([sys.executable, ENTRY, '--document', *ids])\n",
          None)
    plant("wow-auction/router/scripts/peek.py",
          "ENTRY = 'wow-sync/router/scripts/client_items.py'\n"
          "def read():\n"
          "    with open(ENTRY, encoding='utf-8') as fh:\n"
          "        return fh.read()\n",
          "reaches into wow-sync/router")

    violations = run_checks(base)
    print(f"self-test: {len(violations)} violation(s) in the planted tree")
    for line in violations:
        print(f"  {line}")

    def split_violation(text):
        """("wow-leveling/router/.../f.py", "2: message") with '/' separators.

        The cases are written with '/', so normalise the reported path to the
        same shape before comparing.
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
