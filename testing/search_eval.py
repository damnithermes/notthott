#!/usr/bin/env python3
"""search_eval.py — the relevance corpus the ranking has to pass.

`wow-site/search.py` orders hits exact match, then prefix, then length, then
name, then id. That order is a product claim: a player types a name and the top
hit has to answer it. Until this file nothing measured the claim, so a change
that reordered two tiers would still pass every other gate — those assert the
rowid join and the rendered page, not the answer.

What this runs:

  * `testing/fixtures/search-ranking/cases.json` holds the queries, the hit that
    must come first, and the tier that should put it there. The rule names are a
    closed vocabulary (RULES), so a case cannot invent its own justification.
  * The real `search.search()` against the committed read model
    (`testing/fixtures/chat-read-model/read.db`), because the live databases are
    gitignored and a corpus that only runs on the operator's machine measures
    nothing.
  * One line per case with query, expected and actual top hit, then a count.

Exit codes: 0 always, even when cases miss; `--strict` exits 1 when anything
misses, so this can become a gate later without today's build going red. A
corpus that will not parse or a fixture that is missing exits 2 — that is a
broken harness, not a search result.

The corpus is a spec, not a snapshot. When a case misses, the line says what the
player expected and what the code returned, and the case stays until either the
code or the expectation is argued down. An expectation that turns out to be
wrong is corrected with its `why` re-argued; it is never deleted to make the
count look better.

`--self-test` corrupts every expectation in a copy of the corpus and requires
each corrupted case to miss, so a comparison that cannot fail is visible.

Stdlib only, no model, no clock: the same fixture yields the same lines.

Run: python3 testing/search_eval.py
     python3 testing/search_eval.py --strict
     python3 testing/search_eval.py --self-test
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT / "wow-site"
CORPUS_PATH = ROOT / "testing" / "fixtures" / "search-ranking" / "cases.json"
FIXTURE_PATH = ROOT / "testing" / "fixtures" / "chat-read-model" / "read.db"

# The tiers of search.py, as names a case may use. Anything else is a corpus
# error: a case has to say which rule it is testing, not just what it wants.
RULES = {
    "exact-match-first",
    "prefix-before-contains",
    "prefix-then-length",
    "length-then-name",
    "contains-match",
    "no-guess",
    "no-cross-kind-guess",
    "below-minimum-term",
    "empty-query",
    "id-typed-directly",
    "kind-filter",
    "unknown-kind-refusal",
}
KINDS = {"item": "items", "quest": "quests", "npc": "npcs",
         "spell": "spells", "set": "sets"}
QUERY_WIDTH = 34


class CorpusError(Exception):
    """The corpus is malformed; that is not a search miss."""


def load_search(module_dir):
    """Import `search.py` from a module directory without touching sys.path."""
    path = Path(module_dir) / "search.py"
    if not path.is_file():
        raise CorpusError(f"no search.py at {path}")
    spec = importlib.util.spec_from_file_location("chat_search_eval", path)
    if spec is None or spec.loader is None:
        raise CorpusError(f"{path} is not importable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_corpus(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise CorpusError(f"cannot read {path}: {error}") from error
    except ValueError as error:
        raise CorpusError(f"{path} is not JSON: {error}") from error
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise CorpusError(f"{path} has no cases")
    seen = set()
    for index, case in enumerate(cases):
        where = f"{path}: case {index}"
        if not isinstance(case, dict):
            raise CorpusError(f"{where} is not an object")
        for key in ("id", "query", "expect", "rule", "why"):
            if key not in case:
                raise CorpusError(f"{where} has no {key!r}")
        if not isinstance(case["query"], str):
            raise CorpusError(f"{where} query is not a string")
        if case["id"] in seen:
            raise CorpusError(f"{path}: duplicate case id {case['id']!r}")
        seen.add(case["id"])
        if case["rule"] not in RULES:
            raise CorpusError(f"{where}: unknown rule {case['rule']!r}")
        expect = case["expect"]
        empty = isinstance(expect, dict) and expect.get("empty") is True
        refusal = isinstance(expect, dict) and expect.get("refusal") is True
        if refusal:
            # A refusal case asks the search to reject a `kind`; only a filter
            # the site does not know can do that, so the case must carry one.
            if case.get("filter") not in (None, ""):
                continue
            raise CorpusError(f"{where}: a refusal case needs a `filter` kind")
        filter_kind = case.get("filter")
        if filter_kind is not None and filter_kind not in KINDS.values():
            raise CorpusError(
                f"{where}: filter must be one of {sorted(KINDS.values())}")
        if empty:
            continue
        if not isinstance(expect, dict) or "id" not in expect or "name" not in expect:
            raise CorpusError(f"{where}: expect needs id and name, or empty: true")
        if case.get("kind") not in KINDS:
            raise CorpusError(
                f"{where}: kind must be one of {sorted(KINDS)} when expect is a hit")
    return data, cases


def run_case(search, conn, case):
    """(ok, (list, row) for the actual top hit or None, unstable kind names).

    A case may carry `filter`, the `kind` it asks the search to narrow to. The
    document must then have every other kind empty: that is the narrowing
    claim, not merely the presence of a hit. A case may also expect a refusal
    (`expect: {"refusal": true}`), which only an unknown filter produces.
    """
    expect = case["expect"]
    filter_kind = case.get("filter")
    error = None
    document = again = None
    try:
        document = search.search(conn, case["query"], kind=filter_kind)
        again = search.search(conn, case["query"], kind=filter_kind)
    except search.UnknownKind as exc:
        error = exc
    if expect.get("refusal") is True:
        if error is None:
            return False, None, []
        missing = [kind for kind in search.KINDS if kind not in str(error)]
        hit = ("refused", {"id": error.raw, "name": "refusal"})
        return not missing, hit, []
    if error is not None:
        # A refusal the case did not ask for is a miss, never a pass.
        return False, ("refused", {"id": error.raw, "name": "refusal"}), []
    if document is None or again is None:
        return False, None, []
    unstable = [key for key in search.KINDS
                if document[key] != again[key]]
    if filter_kind:
        others = [key for key in search.KINDS if key != filter_kind
                  and document[key]]
        if others:
            return False, ("narrow", {"id": filter_kind, "name": ",".join(others)}), unstable

    if expect.get("empty") is True:
        # A case that names a kind asserts emptiness of that list only; a case
        # with no kind asserts that the query found nothing anywhere.
        keys = (KINDS[case["kind"]],) if case.get("kind") in KINDS \
            else search.KINDS
        actual = next(((key, document[key][0]) for key in keys if document[key]),
                      None)
        return actual is None, actual, unstable

    key = KINDS[case["kind"]]
    rows = document[key]
    actual = (key, rows[0]) if rows else None
    ok = (actual is not None
          and actual[1].get("id") == expect["id"]
          and actual[1].get("name") == expect["name"])
    return ok, actual, unstable


SINGULAR = {value: key for key, value in KINDS.items()}


def describe(hit):
    """`item 868 "Ardent Custodian"`, `refused 'toasters'`, or `nothing`."""
    if hit is None:
        return "nothing"
    key, row = hit
    if key == "refused":
        return f'refused {row.get("id")!r}'
    if key == "narrow":
        return f'narrow {row.get("id")} leaked into {row.get("name")}'
    return f'{SINGULAR[key]} {row.get("id")} "{row.get("name")}"'


def describe_expected(case):
    expect = case["expect"]
    if expect.get("refusal") is True:
        return f'a refusal of kind {case.get("filter")!r}'
    if expect.get("empty") is True:
        return f'no hits in {case.get("kind") or "any kind"}'
    return f'{case["kind"]} {expect["id"]} "{expect["name"]}"'


def render(results, cases):
    """The report: one line per case, the misses spelled out, then the count."""
    id_width = max(len(case["id"]) for case in cases)
    misses = 0
    for case, (ok, actual, unstable) in zip(cases, results):
        query = f'"{case["query"]}"'
        verdict = "PASS" if ok and not unstable else "FAIL"
        if verdict == "FAIL":
            misses += 1
        print(f'{verdict}  {case["id"]:<{id_width}}  q={query:<{QUERY_WIDTH}}  '
              f'rule={case["rule"]:<22}  top={describe(actual)}')
        if verdict == "FAIL":
            print(f'        expected {describe_expected(case)}')
            print(f'        why: {case["why"]}')
            if unstable:
                print(f'        the same query returned two different documents ({unstable})')
            if case.get("note"):
                print(f'        note: {case["note"]}')
    return misses


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="Does the search ranking answer what a player types?")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 when any case misses")
    parser.add_argument("--self-test", action="store_true",
                        help="corrupt every expectation and require every case to miss")
    parser.add_argument("--corpus", default=str(CORPUS_PATH))
    parser.add_argument("--fixture", default=str(FIXTURE_PATH))
    parser.add_argument("--module", default=str(MODULE_DIR))
    args = parser.parse_args(argv)

    try:
        _, cases = load_corpus(args.corpus)
        search = load_search(args.module)
    except CorpusError as error:
        print(f"corpus-error: {error}")
        return 2

    fixture = Path(args.fixture)
    if not fixture.is_file():
        print(f"corpus-error: no read model at {fixture}")
        return 2
    try:
        conn = search.connect(fixture)
    except Exception as error:  # noqa: BLE001 - a bad fixture is a harness error
        print(f"corpus-error: cannot open {fixture}: {error}")
        return 2

    try:
        if args.self_test:
            return self_test(search, conn, cases)

        print(f'search ranking against {_relative(fixture)}')
        print(f'corpus {_relative(Path(args.corpus))}: {len(cases)} cases\n')
        results = [run_case(search, conn, case) for case in cases]
        misses = render(results, cases)
        passed = len(cases) - misses
        print(f"\n{len(cases)} cases: {passed} pass, {misses} miss")
        if misses and not args.strict:
            print("exit 0: a miss is a finding, not a build failure (--strict to fail)")
        return 1 if (misses and args.strict) else 0
    finally:
        conn.close()


def self_test(search, conn, cases):
    """Every expectation, corrupted by one, must miss. A blind compare fails."""
    print(f"self-test: {len(cases)} corrupted expectations must each miss\n")
    failures = 0
    for case in cases:
        corrupt = json.loads(json.dumps(case))
        if corrupt["expect"].get("refusal") is True:
            # A refusal case corrupted into "no hits" must miss: the search
            # still refuses, and an unexpected refusal is not a pass.
            corrupt["expect"] = {"empty": True}
        elif corrupt["expect"].get("empty") is True:
            corrupt["expect"] = {"id": -1, "name": "no such row"}
            corrupt["kind"] = "item"
        else:
            corrupt["expect"]["id"] = int(corrupt["expect"]["id"]) + 1
        ok, actual, _ = run_case(search, conn, corrupt)
        verdict = "caught" if not ok else "MISSED"
        if ok:
            failures += 1
        print(f'{verdict}  {case["id"]:<32} wanted {describe_expected(corrupt)}, '
              f'got {describe(actual)}')
    if failures:
        print(f"\nFAIL - {failures} corrupted expectation(s) passed; the comparison is blind")
        return 1
    print(f"\nPASS - all {len(cases)} corrupted expectations were rejected")
    return 0


def _relative(path):
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(main())
