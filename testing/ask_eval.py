#!/usr/bin/env python3
"""ask_eval.py — the corpus that turns "the chat works" into a number.

`wow-chat/ask.py` maps a line of text to one of three outcomes: a matched
intent and its slots, a sorted ambiguity, or the menu. Every downstream surface
trusts that mapping, so a phrasing that silently stops resolving is a product
regression with no other detector: the gates assert routes and documents, not
whether the words a player types still reach them.

What this runs:

  * `testing/fixtures/chat-intent-corpus/cases.json` holds one line per case,
    the outcome ask.py must produce for it, and why. Every intent in ask.INTENTS
    needs at least one case, and all three outcomes need cases too. The runner
    enforces both rather than trusting the file. ask.INTENTS is the manifest's
    answer rows — `testing/chat_gates.py` `ask-manifest` keeps the table and
    `CAPABILITIES.md` identical — so covering the table is covering the shipped
    capabilities, and a new surface row (`/ask`, the door rather than an answer)
    does not demand a case of its own.
  * The real parser, loaded from `wow-chat/ask.py`. No fixture parser, no model,
    no network, no clock: the same corpus yields the same lines.
  * One line per case with the line, the expected outcome and the actual intent
    and slots; misses are spelled out. Then a count and the coverage numbers.

Exit codes: 0 always, even when cases miss; `--strict` exits 1 when anything
misses, so this can become a gate later without today's build going red. A
corpus that will not parse or a case that names an unknown intent exits 2 —
that is a broken harness, not a parser miss.

`known_blind` marks a case whose expectation is right and whose answer does not
exist yet. It still counts as a miss (and still fails `--strict`); the label
only keeps the finding attributed. The corpus is a spec, not a snapshot: when a
case misses, the line says what the player expected and what the parser
returned, and the case stays until either the parser or the expectation is
argued down.

`--self-test` corrupts every expectation and the coverage check, plants a
third-party import and a random source in a throwaway tree, and requires each
planted defect to be caught, so a comparison that cannot fail is visible.

Run: python3 testing/ask_eval.py
     python3 testing/ask_eval.py --strict
     python3 testing/ask_eval.py --self-test
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT / "wow-chat"
CORPUS_PATH = ROOT / "testing" / "fixtures" / "chat-intent-corpus" / "cases.json"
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


def run_case(ask, case):
    """(ok, actual, unstable) for one case. Parse twice to prove determinism."""
    actual = ask.parse(case["q"])
    again = ask.parse(case["q"])
    unstable = (actual.status, actual.intent, actual.slots, actual.candidates,
                actual.missing) != (again.status, again.intent, again.slots,
                                    again.candidates, again.missing)

    expect = case["expect"]
    ok = actual.status == expect["status"]
    if ok and actual.status == "matched":
        ok = actual.intent == expect["intent"]
        if ok and "slots" in expect:
            ok = actual.slots == expect["slots"]
        if ok and "missing" in expect:
            ok = actual.missing == tuple(expect["missing"])
    elif ok and actual.status == "ambiguous":
        ok = actual.candidates == tuple(expect["candidates"])
    elif ok and actual.status == "menu":
        ok = actual.intent == MENU and not actual.candidates
    return ok and not unstable, actual, unstable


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
    random source is exactly what this corpus may not have."""
    module_dir = Path(module_dir if module_dir is not None else MODULE_DIR)
    if paths is None:
        paths = (Path(__file__), module_dir / "ask.py")
    stdlib = set(sys.stdlib_module_names)
    found = set()
    for path in paths:
        path = Path(path)
        text = path.read_text(encoding="utf-8")
        for name in re.findall(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)",
                               text, re.MULTILINE):
            root = name.split(".")[0]
            if root in stdlib or root == "__future__":
                continue
            if _is_local_module(module_dir, root):
                continue
            found.add(f"{path.name} imports {root}")
    for path in paths:
        path = Path(path)
        text = path.read_text(encoding="utf-8")
        for name in FORBIDDEN_IMPORTS:
            if re.search(rf"^\s*(?:from|import)\s+{name}\b", text, re.MULTILINE):
                found.add(f"{path.name} imports {name}")
    return sorted(found)


def _is_local_module(module_dir, root):
    """True when `root` is a module or package in the directory `ask.py` lives
    in: the import is local code loaded by path, not a third-party package."""
    return ((module_dir / f"{root}.py").is_file()
            or (module_dir / root / "__init__.py").is_file())


def self_test(ask, cases, module_dir=MODULE_DIR):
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
    parser.add_argument("--corpus", default=str(CORPUS_PATH))
    parser.add_argument("--module", default=str(MODULE_DIR))
    args = parser.parse_args(argv)

    try:
        ask = load_ask(args.module)
        _, cases, covered = load_corpus(ask, args.corpus)
    except CorpusError as error:
        print(f"corpus-error: {error}")
        return 2

    if args.self_test:
        return self_test(ask, cases, args.module)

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
