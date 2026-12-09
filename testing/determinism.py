#!/usr/bin/env python3
"""determinism.py — every capability script stays a tool, never prose.

`deterministic-answers` states the contract: a capability is a script whose
answer is a fact over data, and it owes five properties — a `--self-test` that
runs byte-identical twice, a `--replay` against an expectation a human wrote,
a `BINDINGS` declaration proved by `--check-bindings`, a `--json` header
carrying origin and age, and no clock read inside the logic (a tool that reads
the wall clock cannot reproduce its own bytes).

This gate adjudicates that contract over `testing/*.py`, and the adjudication
is a ratchet, not a report:

- **Classification is AST, never strings.** A capability is a committed Python
  file with a `__main__` guard and (`argparse` imported or `sys.argv`
  referenced). A docstring *mentioning* `--json` cannot make a helper into a
  capability, and a real CLI printing `json.dumps(rows())` cannot hide from
  one — both evasions of the old string match are `--self-test` cases.
- **Identities are frozen, not counts.** `.determinism.toml` lists each
  capability's missing properties with a one-line reason, plus a declared
  `kind` (true-capability / live-reader / consumer-gate /
  transport-or-driver) that joins at the report layer only — kind is
  never debt relief and never enters the BINDINGS write set. The gate
  fails when
  a listed file *improves* (the entry must be retired explicitly:
  `Determinism-Ratchet: retire <file>` in the commit message), when a new CLI
  file arrives incomplete (freeze an entry with a reason), or when a listed
  file gets *worse*. Renames leave a stale entry plus an unfrozen new name;
  deletions leave a stale entry. No case silently improves the score.
- **The clock is informational.** A static scan cannot tell an injected clock
  (`def _now(stamp=None)`) from an ambient one, and the injected shape is the
  *correct* pattern — flagging it teaches somebody to delete it. The enforced
  clock test is `--replay`: a tool reading the wall clock cannot reproduce
  bytes, and that is where a clock read fails, for the actual reason.
- **The readers outside `testing/` owe the same replay.** `wow-*/router/scripts/`
  and `wow-site/` carry scripts that accept `--replay` and commit an expectation
  for it, and until this mode existed nothing in CI ran a single one of them:
  the ratchet above never sees those directories. `--reader-replays` executes
  every declared pair for real and names any reader that takes the flag without
  an expectation, so a gap is a line in the lane's output, never a silent skip.
  The table is data, not discovery: a reader that loses the flag, a fixture that
  disappears, and a new `--replay` with no expectation each refuse by name.

Receipts for the autonomy loop are a different boundary, owned by
`autonomy_check.py`: a merge receipt counts only when its `cron_run.run_id`
appears in the cron records the receipt writer does not control.

    python3 testing/determinism.py --audit            # report, exit 0 (1 on a parse error)
    python3 testing/determinism.py --audit --json    # machine form
    python3 testing/determinism.py --ratchet         # the gate CI runs
    python3 testing/determinism.py --self-test       # the classifier's own cases
    python3 testing/determinism.py --check-bindings  # root and manifest reach the answer
    python3 testing/determinism.py --replay FILE     # against a hand-written expectation
    python3 testing/determinism.py --reader-replays  # every reader's --replay, for real
    python3 testing/determinism.py --reader-replays --self-test  # its planted defects

Exit 0 when the ratchet holds, 1 when it refuses, 2 on usage.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPABILITY_ROOT = ROOT / "testing"
MANIFEST = ROOT / ".determinism.toml"
FIXTURE = CAPABILITY_ROOT / "fixtures" / "determinism"

PROPERTIES = ("selftest", "replay", "bindings", "header")
KINDS = ("true-capability", "live-reader", "consumer-gate",
         "transport-or-driver")
DEFAULT_KIND = "true-capability"
HEADER_FIELDS = ("source", "build", "generated_at", "content_checked_at")
CLOCK_CALLS = {"now", "today", "time", "utcnow", "monotonic"}
STAMP_PARAMS = {"stamp", "now", "clock", "at", "when"}
RETIRE = re.compile(r"^\s*Determinism-Ratchet:\s*retire\s+(.+?)\s*$", re.M)


# --- classification: AST, never strings ---------------------------------------

def has_main_guard(tree: ast.Module) -> bool:
    """A top-level `if __name__ == "__main__":` block."""
    return any(
        isinstance(node, ast.If) and "__main__" in ast.unparse(node.test)
        for node in tree.body
    )


def uses_cli(tree: ast.Module) -> bool:
    """`argparse` imported or `sys.argv` referenced, anywhere in the tree.

    Both are code, so a docstring or comment cannot manufacture the signal —
    the failure this replaces was a string match over the whole source.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name == "argparse" for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module == "argparse":
                return True
        elif isinstance(node, ast.Attribute):
            if (isinstance(node.value, ast.Name) and node.value.id == "sys"
                    and node.attr == "argv"):
                return True
    return False


def is_capability(tree: ast.Module) -> bool:
    return has_main_guard(tree) and uses_cli(tree)


def clock_in_logic(tree: ast.Module) -> list[int]:
    """Line numbers of ambient clock reads inside decision code.

    INFORMATIONAL ONLY — a ratchet failure is never built from this list. A
    scan cannot tell an injected clock from an ambient one, and the injected
    shape (`def _now(stamp=None)`) is the pattern the contract *wants*, so a
    function carrying a stamp-like parameter is skipped entirely. The
    enforced clock test is `--replay`: bytes that cannot be reproduced are
    refused there, by name, for the actual reason.
    """
    hits: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in {"main", "header"}:
            continue
        params = ({arg.arg for arg in node.args.args}
                  | {arg.arg for arg in node.args.kwonlyargs})
        if params & STAMP_PARAMS:
            continue  # the injected-clock shape; never debt
        for inner in ast.walk(node):
            if (isinstance(inner, ast.Call)
                    and isinstance(inner.func, ast.Attribute)
                    and inner.func.attr in CLOCK_CALLS):
                hits.append(inner.lineno)
    return sorted(set(hits))


# --- per-file properties ------------------------------------------------------

def inspect(path: Path) -> dict:
    source = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return {"file": path.name, "capability": True,
                "error": f"syntax: {error}",
                "selftest": False, "replay": False, "bindings": False,
                "header": [], "clock": [], "missing": list(PROPERTIES)}
    if not is_capability(tree):
        return {"file": path.name, "capability": False}
    header = [name for name in HEADER_FIELDS
              if f'"{name}"' in source or f"'{name}'" in source]
    row = {
        "file": path.name,
        "capability": True,
        "selftest": ("--self-test" in source or "--selftest" in source
                     or "self_test" in source),
        "replay": "--replay" in source,
        "bindings": "BINDINGS" in source and "check-bindings" in source,
        "header": header,
        "clock": clock_in_logic(tree),
    }
    row["missing"] = [
        p for p in PROPERTIES
        if (p == "header" and len(header) < len(HEADER_FIELDS))
        or (p != "header" and not row[p])
    ]
    return row


def audit(root: Path) -> list[dict]:
    rows = [inspect(path) for path in sorted(root.glob("*.py"))]
    return [row for row in rows if row.get("capability")]


def with_kinds(rows: list[dict], manifest: dict[str, dict]) -> list[dict]:
    """Report layer only: join the manifest `kind` onto audit rows.

    inspect() and the BINDINGS write set stay unchanged — kind is never a
    declared write, so --check-bindings and --replay fixture comparisons
    are unaffected. A file with no manifest entry (or no kind) defaults
    to true-capability in audit output.
    """
    out: list[dict] = []
    for row in rows:
        entry = manifest.get(row["file"]) or {}
        kind = str(entry.get("kind") or "").strip() or DEFAULT_KIND
        out.append({**row, "kind": kind})
    return out


def kind_counts(rows: list[dict]) -> dict[str, int]:
    """Per-kind counts over report rows, in KINDS order (unknown kinds the
    manifest declares — which ratchet() refuses — follow, sorted)."""
    counts: dict[str, int] = {kind: 0 for kind in KINDS}
    for row in rows:
        kind = row.get("kind") or DEFAULT_KIND
        counts[kind] = counts.get(kind, 0) + 1
    ordered = {kind: counts[kind] for kind in KINDS}
    for kind in sorted(counts):
        if kind not in ordered:
            ordered[kind] = counts[kind]
    return ordered


# --- the ratchet: identities, not counts --------------------------------------

def load_manifest(path: Path) -> dict[str, dict]:
    """`{file: {"missing": [...], "kind": str, "reason": str}}` from
    .determinism.toml. `kind` is the declared classification (see KINDS);
    it is carried through for the report layer and validated in ratchet()."""
    if not path.is_file():
        return {}
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError):
        return {}
    out: dict[str, dict] = {}
    for entry in doc.get("file", []):
        name = str(entry.get("path") or "").strip()
        if name:
            out[name] = {"missing": [str(p) for p in entry.get("missing", [])],
                         "kind": str(entry.get("kind") or "").strip(),
                         "reason": str(entry.get("reason") or "").strip()}
    return out


def commit_message() -> str:
    proc = subprocess.run(["git", "log", "-1", "--format=%B"],
                          capture_output=True, text=True, cwd=ROOT)
    return proc.stdout if proc.returncode == 0 else ""


def ratchet(rows: list[dict], manifest: dict[str, dict],
            message: str) -> tuple[list[str], list[str]]:
    """(failures, notes). Identity per file; a count of debt is never compared.

    Three moves refuse: a frozen file gains a missing property (regression), a
    frozen file loses one without a retire line (improvement must be
    explicit), and a new capability arrives incomplete (freeze it or finish
    it). A manifest entry whose file is gone is stale and refuses the same
    way — deleting a debtful file cannot improve the score. An entry
    declaring an unknown `kind` also refuses by name; kind is otherwise
    report-only and never changes a missing/regression/stale verdict.
    """
    failures: list[str] = []
    notes: list[str] = []
    retired = {name.strip() for name in RETIRE.findall(message or "")}
    for name, entry in sorted(manifest.items()):
        kind = str(entry.get("kind") or "").strip()
        if kind and kind not in KINDS:
            failures.append(
                f"{name}: unknown kind {kind!r} in .determinism.toml — "
                f"valid kinds are {', '.join(KINDS)}")
    seen: set[str] = set()
    for row in rows:
        name = row["file"]
        seen.add(name)
        current = list(row["missing"])
        entry = manifest.get(name)
        if entry is None:
            if current:
                failures.append(
                    f"{name}: new capability arrives incomplete — missing "
                    f"{', '.join(current)}; freeze an identity entry in "
                    f".determinism.toml with a one-line reason")
            else:
                notes.append(
                    f"{name}: complete but not frozen — add an identity entry "
                    f"so a rename cannot pass silently")
            continue
        frozen = list(entry["missing"])
        worse = [p for p in current if p not in frozen]
        better = [p for p in frozen if p not in current]
        if worse:
            failures.append(
                f"{name}: regression — newly missing {', '.join(worse)}; the "
                f"frozen identity said missing "
                f"{', '.join(frozen) or 'nothing'}")
        if better:
            if name in retired:
                notes.append(f"{name}: identity retired in this commit "
                             f"({', '.join(better)} no longer missing)")
            else:
                failures.append(
                    f"{name}: improved ({', '.join(better)} no longer "
                    f"missing) — retire the entry explicitly with "
                    f"'Determinism-Ratchet: retire {name}' in the commit "
                    f"message")
    for name, entry in sorted(manifest.items()):
        if name in seen:
            continue
        if name in retired:
            notes.append(f"{name}: identity retired in this commit (was: "
                         f"missing {', '.join(entry['missing']) or 'nothing'})")
        else:
            failures.append(
                f"{name}: stale identity entry — the file is gone or is no "
                f"longer a capability; retire it explicitly with "
                f"'Determinism-Ratchet: retire {name}' in the commit message")
    return failures, notes


# --- rendering ----------------------------------------------------------------

def render(rows: list[dict]) -> str:
    width = max((len(row["file"]) for row in rows), default=10) + 2
    out = [f"{'file':<{width}}{'kind':<21}{'selftest':<9}{'replay':<8}{'bindings':<10}"
           f"{'header':<8}{'missing':<24}clock(info)"]
    for row in rows:
        missing = ", ".join(row["missing"]) or "-"
        out.append(
            f"{row['file']:<{width}}"
            f"{(row.get('kind') or DEFAULT_KIND):<21}"
            f"{('yes' if row['selftest'] else 'NO'):<9}"
            f"{('yes' if row['replay'] else '-'):<8}"
            f"{('yes' if row['bindings'] else '-'):<10}"
            f"{len(row['header'])}/4{'':<5}"
            f"{missing:<24}"
            f"{','.join(str(n) for n in row['clock']) or '-'}"
        )
    out.append("")
    out.append("kinds: " + ", ".join(
        f"{kind} {count}" for kind, count in kind_counts(rows).items()))
    out.append(f"{len(rows)} capability script(s) under testing/; clock reads "
               f"are informational (the enforced clock test is --replay)")
    return "\n".join(out)


BINDINGS = {
    "reads": [
        # The two varying reads: the tree being audited and the frozen
        # manifest it is ratcheted against. --check-bindings audits two
        # different trees and requires the rows to differ; the manifest is
        # exercised by the self-test's ratchet cases, where every planted
        # manifest change must move the verdict.
        {"name": "root", "kind": "source", "varies": True},
        {"name": "manifest", "kind": "source", "varies": True},
    ],
    "writes": ["file", "capability", "selftest", "replay", "bindings",
               "header", "clock", "missing"],
}

CONTENT_CHECKED_AT = "2026-12-06T23:55:00+00:00"


def header(root: Path) -> dict:
    """Provenance: what was read, from where, and when it was last checked."""
    build = "unknown"
    proc = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True, cwd=ROOT)
    if proc.returncode == 0:
        build = proc.stdout.strip()
    return {
        "source": str(root),
        "build": build,
        "bindings": BINDINGS,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "content_checked_at": CONTENT_CHECKED_AT,
    }


def as_row(row: dict) -> dict:
    """The declared write set, and nothing else."""
    return {key: row.get(key) for key in BINDINGS["writes"] if key in row}


def report_row(row: dict) -> dict:
    """as_row plus the report-layer `kind` — for --audit/--ratchet JSON only.

    BINDINGS writes and as_row() are unchanged, so --check-bindings and
    --replay still compare exactly the declared write set.
    """
    return {**as_row(row), "kind": row.get("kind") or DEFAULT_KIND}


def check_bindings() -> int:
    """A varying read must reach the output: two trees, two tables, or fail."""
    if not FIXTURE.is_dir():
        print(f"FAIL check-bindings: fixture tree missing at {FIXTURE}")
        return 1
    first = [as_row(row) for row in audit(FIXTURE)]
    second = [as_row(row) for row in audit(CAPABILITY_ROOT)]
    if not first:
        print("FAIL check-bindings: the fixture tree produced no rows, "
              "so nothing varied")
        return 1
    if first == second:
        print("FAIL check-bindings: the same table came back for two different "
              "roots; the root is not reaching the query")
        return 1
    for row in first:
        if set(row) != set(BINDINGS["writes"]):
            print("FAIL check-bindings: a row's fields drifted from the "
                  "BINDINGS declaration")
            return 1
    print(f"PASS check-bindings: root varies ({len(first)} row(s) from the "
          f"fixture tree, {len(second)} from testing/), rows carry exactly "
          f"the declared write set")
    return 0


def replay(expect_path: Path) -> int:
    """Compare the audit to an expectation written from the fixture by hand.

    The fixture is checked in and the expectation hand-written from it: an
    expectation dumped from this tool only proves the tool is stable, which
    its self-test already says, and it would keep passing while wrong.
    """
    if not expect_path.is_file():
        print(f"FAIL replay: no expectation at {expect_path}")
        return 1
    expected = json.loads(expect_path.read_text(encoding="utf-8"))
    got = [as_row(row) for row in audit(FIXTURE)]
    want = [as_row(row) for row in expected.get("rows", [])]
    failures = 0
    if len(got) != len(want):
        print(f"REPLAY FAIL: {len(got)} row(s), expected {len(want)}")
        failures += 1
    for index, (mine, theirs) in enumerate(zip(got, want), start=1):
        if mine != theirs:
            print(f"REPLAY FAIL row {index}: got {mine!r}, want {theirs!r}")
            failures += 1
    if failures:
        print(f"FAIL replay: {failures} difference(s) from {expect_path}")
        return 1
    print(f"PASS replay: {len(want)} case(s) from {expect_path.name}, written "
          f"from the fixture by hand before the tool was run")
    return 0


# --- self-test ----------------------------------------------------------------

def self_test() -> int:
    """The classifier's cases, plus the ratchet's refusal cases.

    The two evasion cases are the string-matching failures the AST classifier
    replaces: a docstring *mentioning* `--json` (false positive) and a real
    CLI *printing* `json.dumps(rows())` with no flag text (false negative).
    The ratchet cases are the owner's test — a session that touches a
    capability script cannot add debt silently: every way debt can arrive
    (regress, arrive new, improve without retirement, go stale) refuses by
    name.
    """
    cases = {
        # false positive of the old string match: mentions every flag, is not a CLI
        "evade.py": (
            '"""A helper that has no --json flag, no --self-test and no '
            '--replay; only the docstring mentions them."""\n'
            'def helper():\n    return 1\n'
        ),
        # false negative of the old string match: a real JSON CLI
        "jsonish.py": (
            'import argparse\nimport json\n'
            'def rows():\n    return [{"n": 1}]\n'
            'if __name__ == "__main__":\n'
            '    parser = argparse.ArgumentParser()\n'
            '    parser.parse_args()\n'
            '    print(json.dumps(rows()))\n'
        ),
        "complete.py": (
            'import argparse\n'
            'BINDINGS = {}\n'
            'def header():\n'
            '    return {"source": 1, "build": 2, "generated_at": 3, '
            '"content_checked_at": 4}\n'
            'def rows(x):\n    return x\n'
            'if __name__ == "__main__":\n'
            '    parser = argparse.ArgumentParser()\n'
            '# --json --self-test --replay --check-bindings\n'
        ),
        "partial.py": (
            'import argparse\n'
            'if __name__ == "__main__":\n'
            '    parser = argparse.ArgumentParser()\n'
            '# --json --self-test\n'
        ),
        "clocked.py": (
            'import argparse\nimport datetime\n'
            'def decide():\n    return datetime.datetime.now()\n'
            'if __name__ == "__main__":\n'
            '    parser = argparse.ArgumentParser()\n'
            '# --json --self-test --replay --check-bindings\n'
            'BINDINGS = {}\n'
        ),
        # the injected-clock shape the old heuristic flagged as debt
        "injected.py": (
            'import argparse\nimport datetime\n'
            'def _now(stamp=None):\n'
            '    return datetime.datetime.now(stamp)\n'
            'def header():\n'
            '    return {"source": 1, "build": 2, "generated_at": 3, '
            '"content_checked_at": 4}\n'
            'if __name__ == "__main__":\n'
            '    parser = argparse.ArgumentParser()\n'
            '# --json --self-test --replay --check-bindings\n'
            'BINDINGS = {}\n'
        ),
    }
    failures = 0
    with tempfile.TemporaryDirectory(prefix="determinism-") as tmp:
        root = Path(tmp)
        for name, body in cases.items():
            (root / name).write_text(body)
        rows = {row["file"]: row for row in audit(root)}

        def fail(msg: str) -> None:
            nonlocal failures
            failures += 1
            print(f"SELFTEST FAIL: {msg}")

        if set(rows) != {"jsonish.py", "complete.py", "partial.py",
                         "clocked.py", "injected.py"}:
            fail(f"wrong capability set: {sorted(rows)} (evade.py must not "
                 f"classify from its docstring)")
        if "evade.py" in rows:
            fail("evade.py: docstring false positive classified as capability")
        if "jsonish.py" not in rows:
            fail("jsonish.py: a real CLI printing json.dumps(rows()) "
                 "escaped classification")
        if rows.get("complete.py", {}).get("missing") != []:
            fail(f"complete.py not recognised as fully conformant: "
                 f"{rows.get('complete.py', {}).get('missing')}")
        if rows.get("partial.py", {}).get("missing") != ["replay", "bindings",
                                                          "header"]:
            fail(f"partial.py missing set wrong: "
                 f"{rows.get('partial.py', {}).get('missing')}")
        if rows.get("injected.py", {}).get("clock"):
            fail("injected.py: `def _now(stamp=None)` flagged as ambient "
                 "clock debt — the injected-clock shape is the correct pattern")
        if not rows.get("clocked.py", {}).get("clock"):
            fail("clocked.py: ambient datetime.now() inside a decision "
                 "function not reported (informational)")

        # --- the ratchet: the owner's test -----------------------------------
        by_name = list(rows.values())

        # A session adds a capability script with debt: refused by name.
        f, n = ratchet([r for r in by_name if r["file"] == "jsonish.py"], {}, "")
        if not any("jsonish.py" in line for line in f):
            fail(f"new incomplete capability not refused: failures={f}")
        if n:
            fail(f"new incomplete capability must refuse, not note: {f} {n}")

        # A frozen file regresses: refused by name.
        f, n = ratchet([dict(rows["complete.py"], missing=["replay"])],
                       {"complete.py": {"missing": [], "reason": "complete"}}, "")
        if not any("complete.py: regression" in line for line in f):
            fail(f"regression not refused: failures={f}")

        # A frozen file improves without a retire line: refused.
        f, n = ratchet([rows["complete.py"]],
                       {"complete.py": {"missing": ["replay"],
                                        "reason": "frozen"}}, "")
        if not any("retire" in line for line in f):
            fail(f"improvement without retirement not refused: failures={f}")

        # The same improvement with the retire line: a note, not a failure.
        f, n = ratchet(
            [rows["complete.py"]],
            {"complete.py": {"missing": ["replay"], "reason": "frozen"}},
            "feat: land it\n\nDeterminism-Ratchet: retire complete.py\n")
        if f or not any("retired" in line for line in n):
            fail(f"retirement not honoured: failures={f} notes={n}")

        # A stale entry (rename, split or deletion): refused without the line.
        f, n = ratchet([rows["complete.py"]],
                       {"complete.py": {"missing": [], "reason": "complete"},
                        "ghost.py": {"missing": ["replay"],
                                     "reason": "renamed away"}}, "")
        if not any("ghost.py: stale" in line for line in f):
            fail(f"stale entry not refused: failures={f}")

        # The clock is informational: clock lines never build a failure.
        # clocked.py carries an ambient read (clock=[4]) yet ratchets green
        # once its missing set is empty — a clock read alone must not refuse.
        f, n = ratchet([dict(rows["clocked.py"], missing=[])],
                       {"clocked.py": {"missing": [], "reason": "frozen"}}, "")
        if f:
            fail(f"clock reads leaked into the ratchet as a failure: {f}")

        # A file that stopped being a capability (argparse removed) is stale.
        f, n = ratchet([rows["complete.py"]],
                       {"complete.py": {"missing": [], "reason": "complete"},
                        "partial.py": {"missing": ["replay"],
                                       "reason": "frozen"}}, "")
        if not any("partial.py: stale" in line for line in f):
            fail(f"de-classified file not refused as stale: failures={f}")

        # --- declared kinds: report layer only ------------------------------
        kind_rows = {row["file"]: row for row in with_kinds(by_name, {
            "partial.py": {"missing": ["replay", "bindings", "header"],
                           "reason": "frozen", "kind": "live-reader"},
            "complete.py": {"missing": [], "reason": "complete",
                            "kind": "consumer-gate"}})}
        if (kind_rows.get("partial.py", {}).get("kind") != "live-reader"
                or kind_rows.get("complete.py", {}).get("kind")
                != "consumer-gate"):
            fail("audit row kind does not equal the manifest kind: "
                 f"{kind_rows.get('partial.py', {}).get('kind')}, "
                 f"{kind_rows.get('complete.py', {}).get('kind')}")
        if "kind" in as_row(kind_rows.get("partial.py", {})):
            fail("kind leaked into the BINDINGS write set — inspect()/as_row "
                 "must stay unchanged so --check-bindings/--replay hold")

        # An unknown kind in the manifest refuses by name.
        f, n = ratchet([rows["complete.py"]],
                       {"complete.py": {"missing": [], "reason": "complete",
                                        "kind": "bogus-kind"}}, "")
        if not any("complete.py" in line and "bogus-kind" in line
                   for line in f):
            fail(f"unknown kind not refused by name: failures={f}")

        # An unlisted file defaults to true-capability in audit output.
        default_rows = {row["file"]: row for row in with_kinds(by_name, {})}
        if default_rows.get("jsonish.py", {}).get("kind") != "true-capability":
            fail("unlisted file does not default to true-capability: "
                 f"{default_rows.get('jsonish.py', {}).get('kind')}")

    if failures:
        print(f"FAIL self-test: {failures} case(s)")
        return 1
    print("PASS self-test: 19/19 checks passed — docstring evasion refused, "
          "json.dumps CLI caught, injected clock exempt, ambient clock "
          "informational, every ratchet move (regress, arrive-new, "
          "improve, go stale) refused by name, and declared kinds "
          "(manifest kind emitted, unknown kind refused, unlisted file "
          "defaults true-capability, BINDINGS write set unchanged)")
    return 0


# --- reader replays: the readers outside testing/ -----------------------------
#
# The ratchet above adjudicates `testing/*.py`. The domain readers live in
# `wow-*/router/scripts/` and `wow-site/`, accept `--replay`, and commit the
# expectation beside it — and nothing in CI ran one of those pairs. This is that
# run: reader -> expectation, executed for real, plus a named reason for any
# reader that takes the flag and has no expectation to run.

READER_GLOBS = ("wow-*/router/scripts/**/*.py", "wow-site/*.py")
READER_REPLAYS = {
    "wow-auction/router/scripts/ah_contract.py":
        "testing/fixtures/auction-readers/ah-contract-expected.json",
    "wow-auction/router/scripts/ah_history.py":
        "testing/fixtures/price-history/expected.json",
    "wow-auction/router/scripts/auction_report.py":
        "testing/fixtures/auction-readers/auction-report-expected.json",
    "wow-auction/router/scripts/item_repair_cost.py":
        "testing/fixtures/item-repair-cost/expected.json",
    "wow-auction/router/scripts/repair_cost.py":
        "testing/fixtures/vendor-repair/expected.json",
    "wow-auction/router/scripts/tsm_vendor.py":
        "testing/fixtures/tsm-vendor/expected.json",
    "wow-auction/router/scripts/wow_price_supply.py":
        "testing/fixtures/price-supply/expected.json",
    "wow-auction/router/scripts/wow_vendor_watch.py":
        "testing/fixtures/vendor-watch/expected.json",
    "wow-leveling/router/scripts/gps/refresh_completed_quests.py":
        "testing/fixtures/refresh-completed-quests/expected.json",
    "wow-leveling/router/scripts/quest_log_coverage.py":
        "testing/fixtures/quest-log-coverage/expected.json",
    "wow-leveling/router/scripts/reputation_standing.py":
        "testing/fixtures/reputation-standing/expected.json",
    "wow-leveling/router/scripts/trainer_services.py":
        "testing/fixtures/trainer-services/expected.json",
    "wow-site/drop_heatmap.py":
        "testing/fixtures/drop-heatmap/expected.json",
    "wow-sync/router/scripts/armory_parse.py":
        "testing/fixtures/armory-parse/expected.json",
    "wow-sync/router/scripts/client_items.py":
        "testing/fixtures/client-items/expected.json",
    "wow-sync/router/scripts/client_table_index.py":
        "testing/fixtures/client-table-index/expected.json",
    "wow-sync/router/scripts/gps/dungeon_scan.py":
        "testing/fixtures/dungeon-scan/expected.json",
    "wow-sync/router/scripts/gps/score_pending.py":
        "testing/fixtures/score-pending/expected.json",
    "wow-sync/router/scripts/gps/snapshot.py":
        "testing/fixtures/snapshot/expected.json",
    "wow-sync/router/scripts/gps/xp_estimate.py":
        "testing/fixtures/xp-estimate/expected.json",
    "wow-sync/router/scripts/loot_vendor_diff.py":
        "testing/fixtures/loot-vendor/expected.json",
    "wow-sync/router/scripts/wow_character_sync.py":
        "testing/fixtures/wow-character-sync/expected.json",
    "wow-sync/router/scripts/wow_read_build.py":
        "testing/fixtures/read-build-durability/expected.json",
}
# A reader that takes `--replay` and has no committed expectation is listed with
# its reason, never skipped. Empty at HEAD: every reader that takes the flag has
# an expectation the lane runs.
READER_REPLAY_GAPS = {}
REPLAY_TIMEOUT = 180
REPLAY_WORKERS = 8
MIN_GAP_REASON = 12


def _docstring_constants(tree: ast.Module) -> set[int]:
    """The string constants that are docstrings, so a mention is not a flag."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.FunctionDef,
                                 ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        body = getattr(node, "body", [])
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            skip.add(id(body[0].value))
    return skip


def accepts_replay(tree: ast.Module) -> bool:
    """`--replay` as code: an argparse option or an argv comparison.

    A docstring that documents the flag is not an acceptance — the same
    string-match evasion the classifier above refuses.
    """
    skip = _docstring_constants(tree)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in skip
                and (node.value == "--replay"
                     or node.value.startswith("--replay="))):
            return True
    return False


def reader_files(root: Path) -> list[Path]:
    found: set[Path] = set()
    for pattern in READER_GLOBS:
        found.update(root.glob(pattern))
    return sorted(p for p in found if "__pycache__" not in p.parts)


def discover_replays(root: Path) -> dict[str, Path]:
    """Every reader under the two roots whose code takes `--replay`."""
    out: dict[str, Path] = {}
    for path in reader_files(root):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        if accepts_replay(tree):
            out[str(path.relative_to(root))] = path
    return out


def reader_replay_audit(root: Path, table: dict[str, str],
                        gaps: dict[str, str]) -> tuple[list[str], list[tuple[str, str]]]:
    """(problems, unenforced). Every acceptance is tabulated or reasoned."""
    problems: list[str] = []
    discovered = discover_replays(root)
    for reader in sorted(table):
        if reader not in discovered:
            problems.append(
                f"{reader}: declares an expectation but its code does not "
                f"accept --replay")
        fixture = root / table[reader]
        if not fixture.is_file():
            problems.append(f"{reader}: expectation is missing: {table[reader]}")
    unenforced: list[tuple[str, str]] = []
    for reader in sorted(discovered):
        if reader in table:
            continue
        reason = (gaps.get(reader) or "").strip()
        if not reason:
            problems.append(
                f"{reader}: accepts --replay but has no committed expectation "
                f"and no recorded reason — commit an expectation, or freeze a "
                f"reason in READER_REPLAY_GAPS")
        elif len(reason) < MIN_GAP_REASON:
            problems.append(
                f"{reader}: the recorded reason is too short to name anything: "
                f"{reason!r}")
        else:
            unenforced.append((reader, reason))
    for reader in sorted(gaps):
        if reader in table:
            problems.append(
                f"{reader}: both an expectation and a gap reason — the table "
                f"is the answer; drop the reason")
        elif reader not in discovered:
            problems.append(
                f"{reader}: gap reason names a reader that does not accept "
                f"--replay")
    return problems, unenforced


def _run_one_replay(root: Path, reader: str, fixture: str) -> dict:
    try:
        proc = subprocess.run(
            [sys.executable, str(root / reader), "--replay", fixture],
            cwd=str(root), capture_output=True, text=True, timeout=REPLAY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {"reader": reader, "fixture": fixture, "rc": None,
                "tail": f"timeout after {REPLAY_TIMEOUT}s"}
    except OSError as exc:
        return {"reader": reader, "fixture": fixture, "rc": None,
                "tail": str(exc)[:300]}
    lines = [l for l in ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()
             if l.strip()]
    return {"reader": reader, "fixture": fixture, "rc": proc.returncode,
            "tail": lines[-1][:300] if lines else ""}


def run_reader_replays(root: Path, table: dict[str, str]) -> list[dict]:
    """Run every declared pair. Read order is the table's, output is sorted."""
    readers = sorted(table)
    if not readers:
        return []
    with ThreadPoolExecutor(max_workers=min(REPLAY_WORKERS, len(readers))) as pool:
        return list(pool.map(lambda r: _run_one_replay(root, r, table[r]), readers))


def reader_replays(root: Path, as_json: bool = False,
                   table: dict[str, str] | None = None,
                   gaps: dict[str, str] | None = None) -> int:
    table = READER_REPLAYS if table is None else table
    gaps = READER_REPLAY_GAPS if gaps is None else gaps
    problems, unenforced = reader_replay_audit(root, table, gaps)
    rows = run_reader_replays(root, table)
    failed = [r for r in rows if r["rc"] != 0]
    enforced = len(rows) - len(failed)
    verdict = "green" if not problems and not failed else "red"
    if as_json:
        print(json.dumps({"header": header(root),
                          "expectations": rows,
                          "unenforced": [{"reader": r, "reason": why}
                                         for r, why in unenforced],
                          "problems": problems, "verdict": verdict},
                         indent=2, sort_keys=True))
        return 0 if verdict == "green" else 1
    print(f"READER REPLAYS — {enforced} of {len(rows)} "
          f"expectation(s) enforced, {len(unenforced)} reader(s) without one")
    for row in rows:
        mark = "PASS" if row["rc"] == 0 else "FAIL"
        print(f"  {mark}  {row['reader']}  <-  {row['fixture']}")
        if row["rc"] != 0:
            print(f"        rc={row['rc']} {row['tail']}")
    for reader, reason in unenforced:
        print(f"  UNENFORCED  {reader} — {reason}")
    for problem in problems:
        print(f"  REFUSED  {problem}")
    print(f"VERDICT: {verdict.upper()}")
    return 0 if verdict == "green" else 1


PLANTED_READER = '''\
import argparse
import json


def document():
    return {"item": "cookie", "n": 1}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay")
    args = ap.parse_args(argv)
    if not args.replay:
        return 2
    with open(args.replay, encoding="utf-8") as fh:
        want = json.load(fh)
    if document() != want:
        print("document differs from the expectation")
        return 1
    print("matches the expectation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

DOCSTRING_ONLY_READER = '''\
"""A reader that documents --replay and never implements it."""


def main():
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def reader_replays_self_test() -> int:
    """The lane's own cases: each way the table can lie must refuse by name."""
    checks: list[tuple[str, bool]] = []
    good = json.dumps({"item": "cookie", "n": 1})
    bad = json.dumps({"item": "cookie", "n": 2})
    with tempfile.TemporaryDirectory(prefix="reader-replays-") as tmp:
        counter = {"n": 0}

        def plant(files: dict[str, str]) -> Path:
            counter["n"] += 1
            root = Path(tmp) / f"tree{counter['n']}"
            for rel, body in files.items():
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
            return root

        scripts = "wow-auction/router/scripts"
        expectation = "testing/fixtures/replay/expected.json"
        base = {
            f"{scripts}/ok.py": PLANTED_READER,
            f"{scripts}/silent.py": PLANTED_READER,
            f"{scripts}/reasoned.py": PLANTED_READER,
            f"{scripts}/mentions.py": DOCSTRING_ONLY_READER,
            expectation: good,
        }

        def audit(table, gaps):
            return reader_replay_audit(root, table, gaps)

        root = plant(base)
        gaps_both = {
            f"{scripts}/silent.py": "no expectation committed yet: live capture only",
            f"{scripts}/reasoned.py": "no expectation committed yet: live capture only",
        }

        # 1. a declared pair runs, and the run is the reader's own comparison.
        problems, unenforced = audit({f"{scripts}/ok.py": expectation}, gaps_both)
        rows = run_reader_replays(root, {f"{scripts}/ok.py": expectation})
        checks.append(("a declared expectation runs and passes",
                       not problems and rows[0]["rc"] == 0))
        checks.append(("reasoned readers are listed with their reason",
                       sorted(r for r, _ in unenforced) ==
                       [f"{scripts}/reasoned.py", f"{scripts}/silent.py"]))

        # 2. a reader that takes --replay with no expectation and no reason refuses.
        problems, _ = audit({f"{scripts}/ok.py": expectation},
                            {f"{scripts}/reasoned.py": gaps_both[f"{scripts}/reasoned.py"]})
        checks.append(("an untabulated --replay reader refuses by name",
                       any(f"{scripts}/silent.py" in p and "no recorded reason" in p
                           for p in problems)))

        # 3. a docstring that mentions the flag is not an acceptance.
        discovered = discover_replays(root)
        checks.append(("a docstring mention is not an acceptance",
                       f"{scripts}/mentions.py" not in discovered))
        checks.append(("the real acceptances are discovered",
                       f"{scripts}/ok.py" in discovered
                       and f"{scripts}/silent.py" in discovered))

        # 4. a declared expectation that is not on disk refuses by name.
        problems, _ = audit({f"{scripts}/ok.py": "testing/fixtures/replay/absent.json"},
                            gaps_both)
        checks.append(("a missing expectation refuses by name",
                       any("expectation is missing" in p for p in problems)))

        # 5. a table row for a reader that does not take --replay refuses by name.
        problems, _ = audit({f"{scripts}/ok.py": expectation,
                             f"{scripts}/mentions.py": expectation}, gaps_both)
        checks.append(("an expectation for a reader without --replay refuses",
                       any(f"{scripts}/mentions.py" in p for p in problems)))

        # 6. the comparison bites: a drifted expectation is a red run, not a pass.
        drift = plant({**base, expectation: bad})
        rows = run_reader_replays(drift, {f"{scripts}/ok.py": expectation})
        checks.append(("a drifted expectation fails the run", rows[0]["rc"] == 1))
        with contextlib.redirect_stdout(io.StringIO()):
            rc = reader_replays(drift, table={f"{scripts}/ok.py": expectation},
                                gaps=gaps_both)
        checks.append(("the mode reports red on a failed run", rc == 1))

        # 7. both a table row and a gap reason is a contradiction.
        problems, _ = audit({f"{scripts}/ok.py": expectation},
                            {**gaps_both,
                             f"{scripts}/ok.py": "no expectation committed yet: live capture only"})
        checks.append(("both an expectation and a reason refuses",
                       any("both an expectation and a gap reason" in p for p in problems)))

    print("SELF-TEST (reader replays, planted defects)")
    for name, passed in checks:
        print(f"  {'PASS' if passed else 'FAIL'}  {name}")
    passed_n = sum(1 for _, p in checks if p)
    print(f"VERDICT: {'GREEN' if passed_n == len(checks) else 'RED'} "
          f"({passed_n}/{len(checks)} checks)")
    return 0 if passed_n == len(checks) else 1


# --- entry --------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--ratchet", action="store_true",
                        help="gate: compare the audit against .determinism.toml")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--header", action="store_true")
    parser.add_argument("--replay", metavar="FILE")
    parser.add_argument("--reader-replays", action="store_true",
                        help="run every reader's --replay against its expectation")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--root", type=Path, default=CAPABILITY_ROOT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args(argv)
    if args.reader_replays:
        if args.self_test:
            return reader_replays_self_test()
        return reader_replays(ROOT, args.json)
    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.header:
        # process_watchdog reads document["header"]: a flat dict reads as a
        # missing header, which is how this failed its own gate twice.
        print(json.dumps({"header": header(args.root)}, indent=2, sort_keys=True))
        return 0
    if args.replay:
        return replay(Path(args.replay))
    if args.ratchet:
        manifest = load_manifest(args.manifest)
        rows = with_kinds(audit(args.root), manifest)
        failures, notes = ratchet(rows, manifest, commit_message())
        if args.json:
            print(json.dumps({"header": header(args.root),
                              "rows": [report_row(row) for row in rows],
                              "failures": failures, "notes": notes},
                             indent=2, sort_keys=True))
        else:
            print(render(rows))
            print()
            for note in notes:
                print(f"note  {note}")
            for line in failures:
                print(f"RATCHET FAIL: {line}")
            frozen = sum(1 for row in rows if row["file"] in manifest)
            print(f"\n{len(rows)} capability script(s); {frozen} frozen "
                  f"identit{'y' if frozen == 1 else 'ies'}; "
                  f"{len(failures)} refusal(s)")
        return 1 if failures else 0
    if not args.audit:
        parser.print_help()
        return 2
    rows = with_kinds(audit(args.root), load_manifest(args.manifest))
    if args.json:
        print(json.dumps({"header": header(args.root),
                          "rows": [report_row(row) for row in rows]},
                         indent=2, sort_keys=True))
    else:
        print(render(rows))
    return 1 if any(row.get("error") for row in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())