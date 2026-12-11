#!/usr/bin/env python3
"""ask_eval.py — the corpus that turns "the chat works" into a number.

`wow-site/ask.py` maps a line of text to one of three outcomes: a matched
intent and its slots, a sorted ambiguity, or the menu. Every downstream surface
trusts that mapping, so a phrasing that silently stops resolving is a product
regression with no other detector: the gates assert routes and documents, not
whether the words a player types still reach them.

What this runs:

  * `testing/fixtures/chat-intent-corpus/cases.json` holds one line per case,
    the outcome ask.py must produce for it, and why. Every intent in ask.INTENTS
    needs at least one case, and all three outcomes need cases too. The runner
    enforces both rather than trusting the file. ask.INTENTS is the manifest's
    answer rows — `testing/site_gates.py` `ask-manifest` keeps the table and
    `CAPABILITIES.md` identical — so covering the table is covering the shipped
    capabilities, and a new surface row (`/ask`, the door rather than an answer)
    does not demand a case of its own.
  * The real parser, loaded from `wow-site/ask.py`. No fixture parser, no model,
    no network, no clock: the same corpus yields the same lines.
  * One line per case with the line, the expected outcome and the actual intent
    and slots; misses are spelled out. Then a count and the coverage numbers.

Exit codes: 0 always, even when cases miss; `--strict` exits 1 when anything
misses, so this can become a gate later without today's build going red. A
corpus that will not parse or a case that names an unknown intent exits 2 —
that is a broken harness, not a parser miss. `--replay` exits 1 on any
mismatch against the hand-derived fixture and 2 on a missing/malformed one;
`--self-test`/`--plants` exit 1 when any planted defect survives.

`known_blind` marks a case whose expectation is right and whose answer does not
exist yet. It still counts as a miss (and still fails `--strict`); the label
only keeps the finding attributed. The corpus is a spec, not a snapshot: when a
case misses, the line says what the player expected and what the parser
returned, and the case stays until either the parser or the expectation is
argued down.

`--self-test` corrupts every expectation and the coverage check, plants a
third-party import and a random source in a throwaway tree, and requires each
planted defect to be caught, so a comparison that cannot fail is visible.

Determinism retirement (t_f837d8ba): byte-reproducible, fixture-backed,
binding-proven, oracle:hand-authored-corpus, stamp+scope carried

  * `--replay testing/fixtures/ask-eval/expected.json` re-runs the corpus
    and compares every case and the tallied summary against that
    hand-derived fixture (see its `source` field; never dumped from this
    runner's or the parser's output). Oracle: oracle:hand-authored-corpus —
    live re-asking the site would be the same parser judging itself, so a
    live check is not a valid oracle here however cheap.
  * `BINDINGS` declares the reads (the corpus, `wow-site/ask.py`
    BY_NAME/parse, the replay expectation) and the writes (per-case
    verdicts, misses, blind count, coverage). `--check-bindings` proves the
    corpus read reaches the answer: flipping one expected intent in a
    temporary corpus copy must move that case to FAIL.
  * `--header` carries source, build, generated_at and content_checked_at
    plus the claim above and the scope. Build names the ask-manifest /
    BY_NAME identity the corpus covers; content_checked_at is the git-log
    date of the hand-derived fixture/corpus, never the run time.
    Scope is intent routing only, not downstream capability answers.
  * `--self-test` also runs PLANTS-style formula-mutation probes against
    throwaway copies of `wow-site/ask.py` (slots-dropped, ranked-reversed,
    ambiguous-collapsed-to-first, missing-dropped; gold-cost order), each
    requiring the pristine `--strict` subprocess to go red naming its case
    with rc=1, and labelled probes for the legs a text mutation cannot
    reach (see `run_plants` / `run_unprobeable_legs`).

Run: python3 testing/ask_eval.py
     python3 testing/ask_eval.py --strict
     python3 testing/ask_eval.py --self-test
     python3 testing/ask_eval.py --replay testing/fixtures/ask-eval/expected.json
     python3 testing/ask_eval.py --check-bindings
     python3 testing/ask_eval.py --header
     python3 testing/ask_eval.py --plants
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT / "wow-site"
CORPUS_PATH = ROOT / "testing" / "fixtures" / "chat-intent-corpus" / "cases.json"
EXPECTED_PATH = ROOT / "testing" / "fixtures" / "ask-eval" / "expected.json"
CLAIM = ("byte-reproducible, fixture-backed, binding-proven, "
         "oracle:hand-authored-corpus, stamp+scope carried")

# The determinism contract surface. `reads` names what this gate's answer is
# bound to; `--check-bindings` proves the corpus read reaches a verdict by
# moving one expected intent and requiring that case to FAIL. The parser
# read is proven by the PLANTS probes in --self-test, which mutate a
# throwaway copy of ask.py and require the pristine --strict gate to go red.
# Scope: intent routing only (matched/ambiguous/menu plus slots/missing over
# the corpus) — this gate does not claim downstream capability answers.
BINDINGS = {
    "reads": {
        "corpus": ("testing/fixtures/chat-intent-corpus/cases.json (the "
                   "hand-authored intent corpus; each case's q/expect/why) — "
                   "varies with the corpus: per-case verdicts are its rows "
                   "judged against the parser"),
        "parser": ("wow-site/ask.py BY_NAME/parse, loaded by path via "
                   "--module — varies with the parser: a mutated copy must "
                   "move verdicts (proven by PLANTS, not by a live re-ask)"),
        "expectation": ("the expectation document given to --replay "
                        "(default testing/fixtures/ask-eval/expected.json) "
                        "— varies with the document"),
    },
    "writes": ["verdicts", "misses", "known_blind", "coverage"],
}
STATUSES = ("matched", "ambiguous", "menu")
MENU = "menu"
INTENT_WIDTH = 14
QUERY_WIDTH = 44
FORBIDDEN_IMPORTS = ("time", "datetime", "random", "socket", "urllib", "http")


class CorpusError(Exception):
    """The corpus or the harness is malformed; that is not a parser miss."""


def load_ask(module_dir):
    """Import `ask.py` by path. Registering it in sys.modules is required for
    its dataclasses to resolve their own module under Python 3.12+."""
    path = Path(module_dir) / "ask.py"
    if not path.is_file():
        raise CorpusError(f"no ask.py at {path}")
    spec = importlib.util.spec_from_file_location("chat_ask_eval", path)
    if spec is None or spec.loader is None:
        raise CorpusError(f"{path} is not importable")
    module = importlib.util.module_from_spec(spec)
    sys.modules["chat_ask_eval"] = module
    # `ask.py` imports its sibling `slots`; register the module directory so the
    # import resolves whatever the caller's sys.path looks like.
    if str(Path(module_dir).resolve()) not in sys.path:
        sys.path.insert(0, str(Path(module_dir).resolve()))
    spec.loader.exec_module(module)
    return module


def load_corpus(ask, path):
    """Read the corpus file, then check it."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise CorpusError(f"cannot read {path}: {error}") from error
    except ValueError as error:
        raise CorpusError(f"{path} is not JSON: {error}") from error
    return check_corpus(ask, data, str(path))


def check_corpus(ask, data, where):
    """Parse and check the corpus, including capability and outcome coverage."""
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise CorpusError(f"{where} has no cases")

    known = set(ask.BY_NAME)
    seen_ids, seen_lines = set(), set()
    statuses, covered = set(), set()

    for index, case in enumerate(cases):
        label = f"{where}: case {index}"
        if not isinstance(case, dict):
            raise CorpusError(f"{label} is not an object")
        for key in ("id", "q", "group", "expect", "why"):
            if key not in case:
                raise CorpusError(f"{label} has no {key!r}")
        if not isinstance(case["q"], str) or not case["q"].strip():
            raise CorpusError(f"{label} q is not a non-empty string")
        if not isinstance(case["why"], str) or not case["why"].strip():
            raise CorpusError(f"{label} has no argued 'why'")
        if case["id"] in seen_ids:
            raise CorpusError(f"{where}: duplicate case id {case['id']!r}")
        seen_ids.add(case["id"])
        if case["q"] in seen_lines:
            raise CorpusError(f"{where}: duplicate line {case['q']!r}")
        seen_lines.add(case["q"])

        expect = case["expect"]
        if not isinstance(expect, dict) or expect.get("status") not in STATUSES:
            raise CorpusError(
                f"{where}: expect.status must be one of {list(STATUSES)}")
        status = expect["status"]
        statuses.add(status)

        if status == "matched":
            intent = expect.get("intent")
            if intent not in known or intent == MENU:
                raise CorpusError(f"{where}: matched needs a real intent, got {intent!r}")
            covered.add(intent)
            slots = expect.get("slots")
            if slots is not None and not isinstance(slots, dict):
                raise CorpusError(f"{where}: slots must be an object when present")
            missing = expect.get("missing")
            if missing is not None and not isinstance(missing, list):
                raise CorpusError(f"{where}: missing must be a list when present")
        elif status == "ambiguous":
            candidates = expect.get("candidates")
            if (not isinstance(candidates, list) or len(candidates) < 2
                    or not all(name in known and name != MENU for name in candidates)):
                raise CorpusError(
                    f"{where}: ambiguous needs at least two known intents in "
                    f"candidates, got {candidates!r}")
            if candidates != sorted(candidates) or len(set(candidates)) != len(candidates):
                raise CorpusError(f"{where}: candidates must be sorted and unique")
            if "intent" in expect or "slots" in expect:
                raise CorpusError(f"{where}: an ambiguity picks no intent and no slots")
            covered.update(candidates)
        else:
            if expect.get("intent") != MENU:
                raise CorpusError(f"{where}: menu expects intent {MENU!r}")

    expected_intents = {name for name in ask.BY_NAME if name != MENU}
    uncovered = sorted(expected_intents - covered)
    if uncovered:
        raise CorpusError(f"{where} covers no case for intent(s) {uncovered}")
    extra = sorted(covered - expected_intents)
    if extra:
        raise CorpusError(f"{where} names intent(s) not in ask.INTENTS: {extra}")
    missing_statuses = [status for status in STATUSES if status not in statuses]
    if missing_statuses:
        raise CorpusError(f"{where} has no case for outcome(s) {missing_statuses}")
    return data, cases, covered


def _matches(result, expect, unstable=False):
    """True when one parsed result is exactly what `expect` says."""
    ok = result.status == expect["status"]
    if ok and result.status == "matched":
        ok = result.intent == expect["intent"]
        if ok and "slots" in expect:
            ok = result.slots == expect["slots"]
        if ok and "missing" in expect:
            ok = result.missing == tuple(expect["missing"])
    elif ok and result.status == "ambiguous":
        ok = result.candidates == tuple(expect["candidates"])
    elif ok and result.status == "menu":
        ok = result.intent == MENU and not result.candidates
    return ok and not unstable


def run_case(ask, case):
    """(ok, actual, unstable) for one case. Parse twice to prove determinism."""
    actual = ask.parse(case["q"])
    again = ask.parse(case["q"])
    unstable = (actual.status, actual.intent, actual.slots, actual.candidates,
                actual.missing) != (again.status, again.intent, again.slots,
                                    again.candidates, again.missing)
    return _matches(actual, case["expect"], unstable), actual, unstable


def describe_expect(case):
    expect = case["expect"]
    if expect["status"] == "matched":
        text = f'matched {expect["intent"]}'
        if "slots" in expect:
            text += f' slots={expect["slots"]}'
        if "missing" in expect:
            text += f' missing={list(expect["missing"])}'
        return text
    if expect["status"] == "ambiguous":
        return f'ambiguous {list(expect["candidates"])}'
    return "menu"


def describe_actual(result):
    text = f'{result.status} {result.intent}'
    if result.slots:
        text += f' {result.slots}'
    if result.candidates:
        text += f' candidates={list(result.candidates)}'
    if result.missing:
        text += f' missing={list(result.missing)}'
    return text


def render(results, cases):
    """One line per case, the miss explained, then the count and coverage."""
    id_width = max(len(case["id"]) for case in cases)
    misses, blind = [], 0
    for case, (ok, actual, unstable) in zip(cases, results):
        verdict = "PASS" if ok else "FAIL"
        line = f'"{case["q"]}"'
        print(f'{verdict}  {case["id"]:<{id_width}}  q={line:<{QUERY_WIDTH}}  '
              f'intent={str(actual.intent):<{INTENT_WIDTH}}  slots={actual.slots}')
        if not ok:
            label = "  (known blind)" if case.get("known_blind") else ""
            misses.append(case["id"])
            if case.get("known_blind"):
                blind += 1
            print(f'        expected {describe_expect(case)}{label}')
            print(f'        actual   {describe_actual(actual)}')
            if unstable:
                print("        the same line parsed two different ways")
            print(f'        why: {case["why"]}')
            if case.get("source"):
                source = case["source"]
                print(f'        source: {source["id"]} {source["url"]}')
    return misses, blind


def summarise(cases, misses, blind, covered, ask):
    passed = len(cases) - len(misses)
    outcomes = {status: sum(1 for case in cases if case["expect"]["status"] == status)
                for status in STATUSES}
    intents = len([name for name in ask.BY_NAME if name != MENU])
    print(f"\n{len(cases)} cases: {passed} pass, {len(misses)} miss "
          f"({blind} known blind, {len(misses) - blind} new)")
    print("outcomes: " + ", ".join(f"{status} {outcomes[status]}" for status in STATUSES))
    print(f"coverage: intents {len(covered)}/{intents}, "
          f"outcomes {len([s for s in STATUSES if outcomes[s]])}/3")
    if misses:
        print("misses: " + ", ".join(misses))
        print("A miss is a finding: the corpus says what the player asked for, "
              "the parser says what it heard.")


def source_imports(module_dir=None, paths=None):
    """Imports this runner and `ask.py` make that are neither standard library
    nor a module living beside `ask.py`.

    `ask.py` loads its sibling `slots` from the module directory, so a root that
    resolves to `<module_dir>/<root>.py` or `<module_dir>/<root>/__init__.py` is
    local code, not a dependency — the rule is about where the module lives, not
    a list of names to allowlist. A root that exists nowhere is a dependency.
    `FORBIDDEN_IMPORTS` is checked separately: those are stdlib, so the location
    rule above would wave them through, and a clock, a network module or a
    random source is exactly what this corpus may not have.

    One exemption, mirroring `testing/determinism.py`'s clock scan: imports
    inside the `header()` stamp function are not logic imports. `--header`
    must stamp `generated_at`, and no decision code may read a clock — so
    `header()` is the only place a datetime import may live, and it is
    imported locally there, never at module top level."""
    module_dir = Path(module_dir if module_dir is not None else MODULE_DIR)
    if paths is None:
        paths = (Path(__file__), module_dir / "ask.py")
    stdlib = set(sys.stdlib_module_names)
    found = set()
    for path in paths:
        path = Path(path)
        text = path.read_text(encoding="utf-8")
        for root in _import_roots(text):
            if root in FORBIDDEN_IMPORTS:
                found.add(f"{path.name} imports {root}")
                continue
            if root in stdlib or root == "__future__":
                continue
            if _is_local_module(module_dir, root):
                continue
            found.add(f"{path.name} imports {root}")
    return sorted(found)


def _import_roots(text):
    """Import roots in `text` at any nesting, skipping any `header()` body.

    AST-parsed so a docstring quoting an import cannot manufacture one and
    the stamp-only `header()` exemption cannot be borrowed by decision
    code. Falls back to the line regex on unparseable text."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return [name.split(".")[0] for name in
                re.findall(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)",
                           text, re.MULTILINE)]
    roots = []

    def visit(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and child.name == "header":
                continue
            if isinstance(child, ast.Import):
                roots.extend(alias.name.split(".")[0] for alias in child.names)
            elif isinstance(child, ast.ImportFrom):
                if child.module:
                    roots.append(child.module.split(".")[0])
            visit(child)

    visit(tree)
    return roots


def _is_local_module(module_dir, root):
    """True when `root` is a module or package in the directory `ask.py` lives
    in: the import is local code loaded by path, not a third-party package."""
    return ((module_dir / f"{root}.py").is_file()
            or (module_dir / root / "__init__.py").is_file())


# -------------------------------------------------- replay, bindings, header


def _git_log_date(path):
    """Commit date (`%cI`) of the last commit touching `path`, or ""."""
    try:
        done = subprocess.run(
            ["git", "log", "-1", "--format=%cI", "--", str(path)],
            capture_output=True, text=True, cwd=ROOT, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _content_checked_at():
    """When the hand-derived content was last verified: the newest git-log
    date of the expected fixture or the corpus it was derived from. Never
    the run time — `generated_at` is that, and the two are not conflated."""
    dates = [d for d in (_git_log_date("testing/fixtures/ask-eval/expected.json"),
                         _git_log_date("testing/fixtures/chat-intent-corpus/cases.json"))
             if d]
    return max(dates) if dates else "unrecorded"


def _fixture_source():
    """The fixture's own `source` declaration, or a named fallback."""
    try:
        doc = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
        source = str(doc.get("source") or "").strip()
    except (OSError, ValueError):
        source = ""
    if source:
        return source
    return ("testing/fixtures/ask-eval/expected.json: "
            "testing/fixtures/chat-intent-corpus/cases.json (role: the "
            "hand-authored intent corpus, each case's expect+why is the "
            "derivation), wow-site/ask.py (role: parser under test), "
            "testing/fixtures/ask-eval/expected.json (hand-derived by "
            "transcribing cases.json expect+why case by case, tallying "
            "counts from the corpus, never dumped from ask_eval.py output; "
            "independently recomputed by tallying cases.json fields)")


def header(module_dir=MODULE_DIR):
    """Provenance of this gate's answer, as JSON. Stamp/scope carriage:
    `source` names every input and its role, `build` names the governing
    ask-manifest/BY_NAME identity explicitly, `generated_at` is run time,
    `content_checked_at` is the fixture/corpus git-log date, and scope
    rides in BINDINGS — intent routing only, not downstream answers."""
    from datetime import datetime, timezone  # header()-only: the stamp, never logic
    try:
        ask = load_ask(module_dir)
        names = sorted(ask.BY_NAME)
        build = (f"wow-site/ask.py BY_NAME/INTENTS identity "
                 f"({len(names)} intents including menu, "
                 f"{len(names) - 1} non-menu: {','.join(names)}), audited "
                 f"against wow-site/CAPABILITIES.md by testing/site_gates.py "
                 f"ask-manifest")
    except CorpusError:
        build = ("wow-site/ask.py BY_NAME/INTENTS identity (unloaded: "
                 "ask.py not importable from --module), audited against "
                 "wow-site/CAPABILITIES.md by testing/site_gates.py "
                 "ask-manifest")
    document = {
        "source": _fixture_source(),
        "build": build,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "content_checked_at": _content_checked_at(),
        "claim": CLAIM,
        "scope": ("intent routing only: matched/ambiguous/menu, slots and "
                  "missing over the committed corpus; not downstream "
                  "capability answers"),
        "bindings": BINDINGS,
    }
    print(json.dumps({"header": document}, indent=2, sort_keys=True))
    return 0


def replay(expectation_path, ask, cases, covered):
    """The corpus/parser answer against the hand-derived fixture, field by
    field: every case's q/expect/why must equal its fixture row, the parsed
    result must match the fixture's expect, and the tallies recomputed from
    the corpus (outcomes, covered intents, known-blind, misses) must equal
    the fixture summary. Exit 1 on any mismatch, 2 on a missing or
    source-less expectation."""
    expectation_path = Path(expectation_path)
    try:
        expected = json.loads(expectation_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"replay: cannot read expectation {expectation_path}: {error}",
              file=sys.stderr)
        return 2
    if not str(expected.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    fixture_cases = expected.get("cases")
    if not isinstance(fixture_cases, list) or not fixture_cases:
        print("replay: expectation has no cases", file=sys.stderr)
        return 2
    by_id = {}
    failures = []
    for row in fixture_cases:
        if not isinstance(row, dict) or "id" not in row or "expect" not in row:
            failures.append("replay: a fixture row has no id/expect")
            continue
        if row["id"] in by_id:
            failures.append(f"replay: duplicate fixture case {row['id']}")
        by_id[row["id"]] = row
    corpus_ids = {case["id"] for case in cases}
    for case_id in sorted(set(by_id) - corpus_ids):
        failures.append(f"replay: fixture case {case_id} is not in the corpus")
    misses = []
    for case in cases:
        row = by_id.get(case["id"])
        if row is None:
            failures.append(f"replay: {case['id']} is not in the fixture")
            continue
        if row.get("q") != case["q"]:
            failures.append(f"replay: {case['id']} q differs from the fixture")
        if row.get("expect") != case["expect"]:
            failures.append(
                f"replay: {case['id']} corpus expect differs from its "
                f"hand-derived fixture row")
        if "why" in row and row.get("why") != case.get("why"):
            failures.append(f"replay: {case['id']} why differs from the fixture")
        _, actual, unstable = run_case(ask, case)
        if not _matches(actual, row["expect"], unstable):
            misses.append(case["id"])
            failures.append(
                f"replay: {case['id']} parsed as {describe_actual(actual)}, "
                f"fixture expects {row['expect']}")
    outcomes = Counter(case["expect"]["status"] for case in cases)
    computed = {
        "cases": len(cases),
        "outcomes": {status: outcomes.get(status, 0) for status in STATUSES},
        "known_blind": sum(1 for case in cases if case.get("known_blind")),
        "intents_covered": sorted(covered),
        "intents_total": len([n for n in ask.BY_NAME if n != MENU]),
        "outcomes_covered": sum(1 for status in STATUSES if outcomes.get(status)),
        "misses": len(misses),
    }
    want = expected.get("summary") or {}
    for key, value in want.items():
        if computed.get(key) != value:
            failures.append(
                f"replay: summary.{key} want {value!r}, got {computed.get(key)!r}")
    if failures:
        for line in failures:
            print(f"FAIL {line}", file=sys.stderr)
        print(f"replay: {len(failures)} difference(s) against "
              f"{expectation_path}", file=sys.stderr)
        return 1
    print(f"replay: PASS — {len(cases)} case(s) match {expectation_path} "
          f"({computed['outcomes']['matched']} matched, "
          f"{computed['outcomes']['ambiguous']} ambiguous, "
          f"{computed['outcomes']['menu']} menu; "
          f"{len(computed['intents_covered'])}/"
          f"{computed['intents_total']} intents covered, "
          f"{computed['known_blind']} known blind, 0 misses)")
    return 0


def _run_strict(module_dir, corpus_path):
    """This gate as a subprocess under `--strict`; returns the process."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, str(Path(__file__).resolve()),
         "--module", str(Path(module_dir).resolve()),
         "--corpus", str(Path(corpus_path).resolve()), "--strict"],
        capture_output=True, text=True, timeout=180, env=env)


def _fail_names(output, case_id):
    """True when a FAIL verdict line names `case_id`."""
    return any(line.startswith("FAIL") and case_id in line
               for line in output.splitlines())


def check_bindings(module_dir, corpus_path):
    """A varying read must reach the answer: flipping one expected intent
    in a throwaway copy of the corpus (`search-who-drops-name`: search ->
    item) must move exactly that case to FAIL under `--strict` (rc=1). A
    corpus read that changes nothing is decorative, and a BINDINGS
    declaration naming it is worse than none. The pristine corpus must
    pass first, so the movement is the sentinel's doing, not a red gate."""
    sentinel_id = "search-who-drops-name"
    try:
        doc = json.loads(Path(corpus_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"FAIL check-bindings: cannot read corpus {corpus_path}: {error}",
              file=sys.stderr)
        return 1
    by_id = {case.get("id"): case for case in doc.get("cases") or []
             if isinstance(case, dict)}
    case = by_id.get(sentinel_id)
    if case is None or case.get("expect", {}).get("intent") != "search":
        print(f"FAIL check-bindings: sentinel case {sentinel_id} is not the "
              f"expected search case (corpus shape changed?)", file=sys.stderr)
        return 1
    baseline = _run_strict(module_dir, corpus_path)
    if baseline.returncode != 0:
        print("FAIL check-bindings: the pristine corpus must pass --strict "
              f"first (rc={baseline.returncode})", file=sys.stderr)
        print((baseline.stdout + baseline.stderr).strip()[:400], file=sys.stderr)
        return 1
    flipped = json.loads(json.dumps(doc))
    for row in flipped["cases"]:
        if row.get("id") == sentinel_id:
            row["expect"]["intent"] = "item"
    with tempfile.TemporaryDirectory(prefix="ask-eval-bindings-") as temp:
        moved = Path(temp) / "cases.json"
        moved.write_text(json.dumps(flipped), encoding="utf-8")
        done = _run_strict(module_dir, moved)
    if done.returncode != 1 or not _fail_names(done.stdout + done.stderr, sentinel_id):
        print(f"FAIL check-bindings: flipping {sentinel_id} (search -> item) "
              f"did not move that case to FAIL (rc={done.returncode})",
              file=sys.stderr)
        print((done.stdout + done.stderr).strip()[:400], file=sys.stderr)
        return 1
    print(f"check-bindings: PASS — flipping {sentinel_id}'s expected intent "
          f"(search -> item) in a temp corpus copy moved that case to FAIL "
          f"(rc=1); the corpus read reaches the verdict")
    return 0


# ------------------------------------------------------------- PLANTS probes
#
# Formula-mutation probes (Retirement template v2 §3), gold-cost order:
# each plant mutates a throwaway copy of wow-site/ask.py, then the pristine
# gate (`--module <copy> --strict`, this file as a subprocess) must go red
# with rc=1 naming every required case. A missing or non-unique anchor is
# FAIL cannot-plant, never a skip. Adaptations, verified against ask.py at
# a62b91b (method adapted, assertions not weakened):
#   * missing-dropped: Result.missing is a derived property in ask.py, not
#     a constructor field, so the plant mutates that property to always
#     return () — the same observable defect through the only seam ask.py
#     actually has.
#   * ranked-reversed: the card named auction-plan-craft-with-gold and
#     flip-scan-scan-the-house, but each of those lines has exactly one
#     usable matching rule (verified via _ranked), so reversing the sort
#     cannot move them — a sole match wins at any rank. The plant keeps
#     the card's exact anchor (reverse=True -> False) and requires the
#     cases it demonstrably catches, including both repair-cost gold
#     cases, which misroute to the item page when worst-first wins.

PLANTS = (
    # (name, required catching cases, ((anchor, replacement), ...))
    ("slots-dropped",
     ("auction-plan-craft-with-gold",),
     (("fill_slot_values(declared, text, slots)", "{}"),)),
    ("ranked-reversed",
     ("item-where-does-id-drop", "repair-cost-for-item",
      "repair-cost-question"),
     (("found.sort(key=lambda item: (item[0], item[1]), reverse=True)",
       "found.sort(key=lambda item: (item[0], item[1]), reverse=False)"),)),
    ("ambiguous-collapsed-to-first",
     ("state-ambiguous-item-vs-quest", "slot-bare-number-is-also-a-level"),
     (('return Result("ambiguous", None, {}, tuple(chosen), text)',
       'return Result("matched", chosen[0], {}, (), text)'),
      ('return Result("ambiguous", None, {}, candidates, text)',
       'return Result("matched", candidates[0], {}, (), text)'))),
    ("missing-dropped",
     ("auction-plan-craft-with-gold",),
     (("        return tuple(name for name in BY_NAME[self.intent].slots\n"
       "                     if name not in self.slots)",
       "        return ()"),)),
)

_DOUBLE_PARSE_ANCHOR = ("    return _resolve(_normalise(line), RULES, quoted=_is_quoted(line),\n"
                       "                    read_conn=read_conn)")
_DOUBLE_PARSE_REPLACEMENT = (
    "    globals()[\"_ask_eval_parse_calls\"] = "
    "globals().get(\"_ask_eval_parse_calls\", 0) + 1\n"
    "    if globals()[\"_ask_eval_parse_calls\"] % 2 == 0:\n"
    "        return Result(\"menu\", MENU, {}, (), _normalise(line))\n"
    "    return _resolve(_normalise(line), RULES, quoted=_is_quoted(line))")


def _copy_module(module_dir, dest):
    shutil.copytree(Path(module_dir).resolve(), dest,
                    ignore=shutil.ignore_patterns("__pycache__"))


def _apply_edits(copy_dir, edits):
    """Apply (anchor, replacement) edits to ask.py in `copy_dir`.
    Returns None on success, else a cannot-plant reason naming the anchor."""
    target = Path(copy_dir) / "ask.py"
    text = target.read_text(encoding="utf-8")
    for anchor, replacement in edits:
        count = text.count(anchor)
        if count != 1:
            return f"cannot plant: anchor occurs {count} time(s): {anchor[:60]!r}"
        text = text.replace(anchor, replacement, 1)
    target.write_text(text, encoding="utf-8")
    return None


def run_plants(module_dir, corpus_path):
    """Every PLANTS mutation must be caught by name with rc=1. Returns the
    number of failures. Prints one `caught <name>: <case> went red` line
    per required case and a counted `<n>/<N>` summary."""
    module_dir = Path(module_dir).resolve()
    with tempfile.TemporaryDirectory(prefix="ask-eval-baseline-") as temp:
        pristine = Path(temp) / "wow-site"
        _copy_module(module_dir, pristine)
        base = _run_strict(pristine, corpus_path)
        if base.returncode != 0:
            print(f"FAIL plants: pristine copy must pass --strict first "
                  f"(rc={base.returncode})", file=sys.stderr)
            print((base.stdout + base.stderr).strip()[:400], file=sys.stderr)
            print(f"plants: 0/{len(PLANTS)} planted defects caught")
            return 1
    caught = 0
    all_rc_one = True
    failures = 0
    for name, required, edits in PLANTS:
        with tempfile.TemporaryDirectory(prefix=f"ask-eval-plant-{name}-") as temp:
            copy = Path(temp) / "wow-site"
            _copy_module(module_dir, copy)
            problem = _apply_edits(copy, edits)
            if problem is not None:
                failures += 1
                print(f"FAIL {name}: {problem}", file=sys.stderr)
                continue
            done = _run_strict(copy, corpus_path)
        output = done.stdout + done.stderr
        if done.returncode != 1:
            all_rc_one = False
        missing = [case_id for case_id in required
                   if not _fail_names(output, case_id)]
        if done.returncode == 1 and not missing:
            caught += 1
            for case_id in required:
                print(f"caught {name}: {case_id} went red (rc=1)")
        else:
            failures += 1
            print(f"FAIL {name}: rc={done.returncode} (want 1), "
                  f"unnamed required case(s): {missing or 'none'}",
                  file=sys.stderr)
            print(output.strip()[:600], file=sys.stderr)
    if all_rc_one and caught == len(PLANTS):
        print("caught exit-code-formula: every plant asserted the --strict "
              "subprocess rc=1, not verdict text only")
    print(f"plants: {caught}/{len(PLANTS)} planted defects caught")
    return failures


def run_unprobeable_legs(cases, module_dir, corpus_path):
    """Legs a plain text mutation / a valid-corpus replay cannot reach.
    Each is probed for real where a canary exists and labelled as such;
    none is silently omitted. Returns the number of failures."""
    failures = 0
    module_dir = Path(module_dir).resolve()

    # Double-parse instability: a stateful canary parser whose successive
    # parse() calls disagree. run_case must flag the instability and
    # --strict must go red naming a case.
    with tempfile.TemporaryDirectory(prefix="ask-eval-doubleparse-") as temp:
        copy = Path(temp) / "wow-site"
        _copy_module(module_dir, copy)
        problem = _apply_edits(copy, ((_DOUBLE_PARSE_ANCHOR,
                                       _DOUBLE_PARSE_REPLACEMENT),))
        if problem is not None:
            failures += 1
            print(f"FAIL double-parse-instability: {problem}", file=sys.stderr)
        else:
            done = _run_strict(copy, corpus_path)
            output = done.stdout + done.stderr
            if done.returncode == 1 and "parsed two different ways" in output:
                named = next((case["id"] for case in cases
                              if _fail_names(output, case["id"])), None)
                print(f"caught double-parse-instability (stateful canary "
                      f"parser): {named} went red, instability named (rc=1)")
            else:
                failures += 1
                print(f"FAIL double-parse-instability: rc={done.returncode}, "
                      f"instability named={'parsed two different ways' in output}",
                      file=sys.stderr)
                print(output.strip()[:400], file=sys.stderr)

    # check_corpus exit-2 paths bypass scoring, so they are run here as
    # subprocess corpus canaries (rc=2), not claimed as replay coverage.
    doc = json.loads(Path(corpus_path).read_text(encoding="utf-8"))
    stripped = {"cases": [case for case in doc["cases"]
                          if case["expect"].get("intent") != "vendor_watch"]}
    typo = json.loads(json.dumps(doc))
    typo["cases"][0]["expect"]["intent"] = "serch"
    for label, payload, needle in (
            ("stripped-intent", stripped, "vendor_watch"),
            ("unknown-intent", typo, "serch")):
        with tempfile.TemporaryDirectory(prefix=f"ask-eval-{label}-") as temp:
            bad = Path(temp) / "cases.json"
            bad.write_text(json.dumps(payload), encoding="utf-8")
            done = _run_strict(module_dir, bad)
        output = done.stdout + done.stderr
        if done.returncode == 2 and "corpus-error" in output and needle in output:
            print(f"caught check-corpus-exit2-{label} (subprocess canary): "
                  f"rc=2 naming {needle}")
        else:
            failures += 1
            print(f"FAIL check-corpus-exit2-{label}: rc={done.returncode} "
                  f"(want 2), corpus-error named={'corpus-error' in output}",
                  file=sys.stderr)
            print(output.strip()[:400], file=sys.stderr)

    # known_blind accounting: the real corpus has none, so a synthetic temp
    # corpus plants one (a redundant search case flipped to item and marked
    # known_blind). --strict must fail it, label it, and count it.
    blind_id = "search-look-up-abbreviation"
    synthetic = json.loads(json.dumps(doc))
    planted = False
    for case in synthetic["cases"]:
        if case.get("id") == blind_id and \
                case["expect"].get("intent") == "search":
            case["expect"]["intent"] = "item"
            case["known_blind"] = True
            planted = True
    if not planted:
        failures += 1
        print(f"FAIL known-blind-accounting: synthetic case {blind_id} not "
                f"found as a search case", file=sys.stderr)
    else:
        with tempfile.TemporaryDirectory(prefix="ask-eval-blind-") as temp:
            bad = Path(temp) / "cases.json"
            bad.write_text(json.dumps(synthetic), encoding="utf-8")
            done = _run_strict(module_dir, bad)
        output = done.stdout + done.stderr
        if done.returncode == 1 and _fail_names(output, blind_id) \
                and "(known blind)" in output and "1 known blind" in output:
            print(f"caught known-blind-accounting (synthetic corpus): "
                  f"{blind_id} went red labelled known blind, counted 1 "
                  f"(rc=1)")
        else:
            failures += 1
            print(f"FAIL known-blind-accounting: rc={done.returncode} "
                  f"(want 1), labelled={'(known blind)' in output}, "
                  f"counted={'1 known blind' in output}", file=sys.stderr)
            print(output.strip()[:400], file=sys.stderr)
    return failures


def self_test(ask, cases, module_dir=MODULE_DIR, corpus_path=CORPUS_PATH):
    """Every expectation, corrupted, must miss; the coverage check must bite."""
    print(f"self-test: {len(cases)} corrupted expectations must each miss\n")
    failures = 0
    for case in cases:
        corrupt = json.loads(json.dumps(case))
        expect = corrupt["expect"]
        if expect["status"] == "menu":
            expect.update(status="matched", intent="search", slots={"q": "x"})
        elif expect["status"] == "ambiguous":
            expect["candidates"] = expect["candidates"][:1]
        elif "slots" in expect and expect["slots"]:
            key = sorted(expect["slots"])[0]
            value = expect["slots"][key]
            expect["slots"][key] = value + 1 if isinstance(value, int) else value + "x"
        elif "missing" in expect and expect["missing"]:
            expect["missing"] = expect["missing"][1:]
        elif "slots" in expect and not expect["slots"]:
            expect["slots"] = {"made-up": True}
        else:
            other = "item" if expect["intent"] != "item" else "quest"
            expect["intent"] = other
        ok, actual, _ = run_case(ask, corrupt)
        if ok:
            failures += 1
            print(f'MISSED  {case["id"]:<32} corrupted to {describe_expect(corrupt)}, '
                  f'still passed as {describe_actual(actual)}')
        else:
            print(f'caught  {case["id"]:<32} {describe_expect(corrupt)}')

    # Canary: a corpus that covers no case for one intent must be refused.
    stripped = [case for case in cases
                if case["expect"].get("intent") != "vendor_watch"]
    try:
        check_corpus(ask, {"cases": stripped}, "coverage canary")
    except CorpusError as error:
        print(f"caught  coverage canary: {error}")
    else:
        failures += 1
        print("MISSED  coverage canary: a corpus with no vendor_watch case loaded")

    # Canary: an unknown intent in a case must be refused, not scored.
    typo = json.loads(json.dumps(cases))
    typo[0]["expect"]["intent"] = "serch"
    try:
        check_corpus(ask, {"cases": typo}, "unknown-intent canary")
    except CorpusError as error:
        print(f"caught  unknown-intent canary: {error}")
    else:
        failures += 1
        print("MISSED  unknown-intent canary: a case naming 'serch' loaded")

    # Canary: the dependency rule must bite where it claims to. Plant a tree
    # where `slots` is a sibling file (local code) and `requests` exists
    # nowhere, alongside a forbidden stdlib clock. Only the last two may be
    # named; a check that passes this tree has stopped seeing dependencies.
    with tempfile.TemporaryDirectory() as temp:
        tree = Path(temp)
        (tree / "slots.py").write_text("VALUE = 1\n", encoding="utf-8")
        (tree / "ask.py").write_text(
            "import slots\nimport requests\nfrom random import choice\n",
            encoding="utf-8")
        planted = source_imports(tree, paths=(tree / "ask.py",))
        expected = ["ask.py imports random", "ask.py imports requests"]
        if planted == expected:
            print("caught  dependency canary: sibling module passed, "
                  "a missing package and a random source named")
        else:
            failures += 1
            print(f"MISSED  dependency canary: planted requests and random, "
                  f"check said {planted or 'nothing'}")

    # The live tree: this runner and ask.py import stdlib and local modules only.
    live = source_imports(module_dir)
    if live:
        failures += 1
        print("MISSED  dependency check: " + "; ".join(live))
    else:
        print("caught  dependency check: stdlib and sibling modules only, "
              "no clock, no network, no randomness")

    # Formula-mutation plants and the legs a text mutation cannot reach
    # (Retirement template v2 §3): double-parse instability, check_corpus
    # exit-2 paths, known-blind accounting, and the --strict exit-code
    # formula asserted by every plant subprocess.
    print()
    failures += run_unprobeable_legs(cases, module_dir, corpus_path)
    failures += run_plants(module_dir, corpus_path)

    if failures:
        print(f"\nFAIL - {failures} planted defect(s) survived the harness")
        return 1
    print(f"\nPASS - all {len(cases)} corrupted expectations were rejected, and "
          "the coverage and dependency checks bit")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="Does a line a player types still reach the right capability?")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 when any case misses")
    parser.add_argument("--self-test", action="store_true",
                        help="corrupt every expectation and require every case to miss")
    parser.add_argument("--plants", action="store_true",
                        help="run only the PLANTS formula-mutation probes "
                             "(also run by --self-test)")
    parser.add_argument("--replay", nargs="?", metavar="EXPECTATION",
                        const=str(EXPECTED_PATH), default=None,
                        help="compare the corpus/parser answer against a "
                             "hand-derived expectation (default: the "
                             "fixture's expected.json)")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove the corpus read reaches the verdict "
                             "(a flipped expected intent must FAIL its case)")
    parser.add_argument("--header", action="store_true",
                        help="print this gate's provenance as JSON")
    parser.add_argument("--corpus", default=str(CORPUS_PATH))
    parser.add_argument("--module", default=str(MODULE_DIR))
    args = parser.parse_args(argv)

    if args.header:
        return header(args.module)

    try:
        ask = load_ask(args.module)
        _, cases, covered = load_corpus(ask, args.corpus)
    except CorpusError as error:
        print(f"corpus-error: {error}")
        return 2

    if args.self_test:
        return self_test(ask, cases, args.module, args.corpus)
    if args.plants:
        return 1 if run_plants(args.module, args.corpus) else 0
    if args.check_bindings:
        return check_bindings(args.module, args.corpus)
    if args.replay is not None:
        return replay(Path(args.replay), ask, cases, covered)

    print(f'intent corpus {_relative(Path(args.corpus))}: {len(cases)} cases')
    print(f'parser {_relative(Path(args.module) / "ask.py")}\n')
    results = [run_case(ask, case) for case in cases]
    misses, blind = render(results, cases)
    summarise(cases, misses, blind, covered, ask)
    if misses and not args.strict:
        print("exit 0: a miss is a finding, not a build failure (--strict to fail)")
    return 1 if (misses and args.strict) else 0


def _relative(path):
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(main())
