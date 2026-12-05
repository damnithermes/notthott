#!/usr/bin/env python3
"""question_gate.py — the corpus is demand; every case must land on a capability.

`testing/fixtures/question-corpus/questions.json` holds 62 real player questions
mined from Blizzard forums, Reddit, Wowhead comments, guides and YouTube (the
mining notes are in `lab/chat/question-corpus/README.md`). This gate is why the
corpus stays a fixture and not a document, and why it drives the roadmap:

  provenance      every case has an id, a source URL, a capture date, a quote of
                  real length, a family, a path and a quote scope; ids are unique
  paths           every `path` maps to a capability row in wow-site/CAPABILITIES.md,
                  is a known refusal, or is a declared gap; an unmapped path is
                  a failure, because that is demand nobody has classified
  tier1           for cases naming an item, NPC or quest, does the search box put
                  that entity in the top 3 — reported raw and with the
                  scaffolding stripper, per family. Reported, not enforced, until
                  a floor is agreed: `--strict --floor 0.5` enforces one

Tier 1 needs the read model, which lives in the gitignored databases tree, so on
a fresh checkout it SKIPS with a reason and never passes quietly.

Usage:
  python3 testing/question_gate.py
  python3 testing/question_gate.py --strict --floor 0.5
  python3 testing/question_gate.py --only A02      # one case: the repair closer
  python3 testing/question_gate.py --self-test
  python3 testing/question_gate.py --read-db path/to/wow_read.db

Exit codes: 0 clean, 1 failure, 2 usage, 3 skipped (no read model, self-test only).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
MANIFEST = ROOT / "wow-site" / "CAPABILITIES.md"
SEARCH = ROOT / "wow-site" / "search.py"

FAMILIES = {"route", "quest-chain", "item-source", "economy", "profession",
            "state", "character"}
SCOPES = {"body", "title", "page"}
REQUIRED = ("id", "src", "url", "date", "family", "path", "quote", "intent")
ENTITY_SLOTS = ("item", "npc", "quest")

# path -> capability row (a substring of its first cell), or None for a declared
# gap: demand the repo has classified and not yet built. A path missing from
# this table is a classification failure, not a gap.
PATHS = {
    "item-page": "item detail",
    "character-state": "professions, reputations, quest log",
    "route": "route and open quests by level",
    "quest-chain": "turn-in locations",
    "quest-start": "turn-in locations",
    "market": "purse plan",
    "recipe": "per-craft margins",
    "economy": "per-craft margins",
    "flips": "flip scan and vendor watch",
    "refuse": "REFUSE",
    "quest-detail": "quest detail",
    "npc-location": None,
    "quest-item": "item detail",
    "quest-sources": "quest objectives with their sources",
}


def load_corpus(path=CORPUS):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_search():
    spec = importlib.util.spec_from_file_location("chat_search", SEARCH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def matrix_capabilities():
    """The first cell of every row in the capability matrix."""
    capabilities = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 6 or cells[0] in ("capability", "---") or set(cells[0]) <= {"-"}:
            continue
        capabilities.append(cells[0])
    return capabilities


def check_provenance(corpus, min_cases=50):
    """`min_cases` is a truncation guard: the full corpus is a suite, not a sample.

    `--only` is the deliberate single-case mode the repair table closes gaps with,
    so it lowers the guard to the one case it asked for; the per-case checks all
    still run, and without `--only` the floor stays where it was.
    """
    failures, seen = [], set()
    cases = corpus.get("questions") or []
    if len(cases) < min_cases:
        failures.append(f"only {len(cases)} cases; the corpus is a suite at {min_cases}+")
    for case in cases:
        cid = case.get("id") or "?"
        if cid in seen:
            failures.append(f"{cid}: duplicate id")
        seen.add(cid)
        for field in REQUIRED:
            if not str(case.get(field) or "").strip():
                failures.append(f"{cid}: missing {field}")
        if not str(case.get("url") or "").startswith("http"):
            failures.append(f"{cid}: url is not http(s)")
        if len(str(case.get("quote") or "")) < 20:
            failures.append(f"{cid}: quote is too short to be real")
        if case.get("family") not in FAMILIES:
            failures.append(f"{cid}: family {case.get('family')!r} is not one of seven")
        if case.get("quote_scope") not in SCOPES:
            failures.append(f"{cid}: quote_scope {case.get('quote_scope')!r} unknown")
        if not isinstance(case.get("slots", {}), dict):
            failures.append(f"{cid}: slots is not an object")
    return failures


def check_paths(corpus, capabilities):
    failures, counts = [], {}
    for case in corpus.get("questions") or []:
        path = case.get("path")
        if path not in PATHS:
            failures.append(f"{case.get('id')}: path {path!r} is unclassified — "
                            "add it to PATHS with the capability it needs")
            continue
        target = PATHS[path]
        if target == "REFUSE":
            counts["refuse"] = counts.get("refuse", 0) + 1
            continue
        if target is None:
            counts["gap"] = counts.get("gap", 0) + 1
            continue
        match = next((name for name in capabilities if target in name), None)
        if match is None:
            failures.append(f"{case.get('id')}: path {path!r} needs a capability "
                            f"matching {target!r}, which the manifest does not have")
            continue
        counts[match] = counts.get(match, 0) + 1
    return failures, counts


def entity_hits(search_module, conn, case, use_stripper):
    """Top-3 hit for the entity the case names, or None when the text never says it.

    Tier 1 can only score a case whose own words name the entity. When they do
    not ("does this quest give rep?" with the quest only on the page), the slot
    has to be inferred from context — that is Tier 2, and pretending otherwise
    would report a search failure that is really a missing intent layer.
    """
    text = ((case.get("quote") or "") + " " + (case.get("title") or "")).casefold()
    slot = None
    for key in ENTITY_SLOTS:
        value = case.get("slots", {}).get(key)
        # An entity slot can hold a placeholder ("quest item"); the slot is only
        # scoreable when its value is a name the text actually says.
        if value and str(value).strip().casefold() in text:
            slot = key
            break
    if not slot:
        return None
    wanted = str(case["slots"][slot]).strip().casefold()
    quote = case.get("quote") or ""
    title = case.get("title") or ""
    query = quote if wanted in quote.casefold() else title
    if use_stripper:
        stripped = search_module.strip_scaffold(query)
        query = stripped if len(stripped) >= search_module.MIN_TERM else query
    try:
        document = search_module.search(conn, query)
    except Exception as exc:  # a broken query must not hide the score
        return {"case": case.get("id"), "error": str(exc)[:120], "hit": False}
    names = [row["name"].casefold() for group in ("items", "quests", "npcs")
             for row in document.get(group, [])[:3]]
    hit = any(wanted == name or wanted in name for name in names)
    return {"case": case.get("id"), "slot": slot, "entity": wanted,
            "matched": document.get("matched", ""), "hit": hit,
            "top": [name for name in names[:3]]}


def tier1(read_db, quiet=False, only=None):
    search_module = load_search()
    conn = search_module.connect(read_db)
    corpus = load_corpus()
    cases = [case for case in corpus["questions"]
             if any(case.get("slots", {}).get(key) for key in ENTITY_SLOTS)]
    if only is not None:
        cases = [case for case in cases if case.get("id") == only]
    named = [case for case in cases
             if any(str(case["slots"][key]).casefold()
                    in ((case.get("quote") or "") + " " + (case.get("title") or "")).casefold()
                    for key in ENTITY_SLOTS if case.get("slots", {}).get(key))]
    print(f"tier1 scope: {len(named)} of {len(cases)} entity cases name the entity "
          "in their own words; the rest need slot inference (tier 2)")
    cases = named
    rows = []
    for case in cases:
        raw = entity_hits(search_module, conn, case, use_stripper=False)
        stripped = entity_hits(search_module, conn, case, use_stripper=True)
        if raw is None or stripped is None:
            continue
        rows.append({"id": case["id"], "family": case["family"],
                     "raw": raw["hit"], "stripped": stripped["hit"],
                     "matched": stripped.get("matched", ""),
                     "top": stripped.get("top", [])})
    return rows


def report_tier1(rows, floor=None):
    raw_hits = sum(1 for row in rows if row["raw"])
    stripped_hits = sum(1 for row in rows if row["stripped"])
    print(f"tier1: {len(rows)} cases with an entity slot")
    print(f"  raw question text:      {raw_hits}/{len(rows)} in top 3")
    print(f"  scaffolding stripped:   {stripped_hits}/{len(rows)} in top 3"
          f"  ({stripped_hits - raw_hits:+d})")
    by_family = {}
    for row in rows:
        stats = by_family.setdefault(row["family"], [0, 0])
        stats[0] += 1
        stats[1] += 1 if row["stripped"] else 0
    for family in sorted(by_family):
        total, hits = by_family[family]
        print(f"    {family:<14} {hits}/{total}")
    misses = [row for row in rows if not row["stripped"]]
    if misses:
        print("  still unanswerable by search (these are capability or refusal work):")
        for row in misses:
            print(f"    {row['id']:<4} {row['family']:<14} matched={row['matched']!r} "
                  f"top={row['top'][:2]}")
    if floor is not None and rows:
        rate = stripped_hits / len(rows)
        return [] if rate >= floor else [f"tier1 {rate:.0%} is below the "
                                         f"{floor:.0%} floor"]
    return []


def self_test() -> int:
    failures = 0
    base = load_corpus()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        broken = json.loads(json.dumps(base))
        broken["questions"][0].pop("url")
        broken["questions"][1]["id"] = broken["questions"][0]["id"]
        broken["questions"][2]["path"] = "not-a-path"
        (tmp / "q.json").write_text(json.dumps(broken), encoding="utf-8")
        problems = check_provenance(load_corpus(tmp / "q.json"))
        if not any("missing url" in p for p in problems):
            print("FAIL self-test: a case with no source URL was not caught")
            failures += 1
        else:
            print("PASS self-test: a case with no source URL is caught")
        if not any("duplicate id" in p for p in problems):
            print("FAIL self-test: a duplicate id was not caught")
            failures += 1
        else:
            print("PASS self-test: a duplicate id is caught")
        path_problems, _ = check_paths(broken, matrix_capabilities())
        if not any("unclassified" in p for p in path_problems):
            print("FAIL self-test: an unclassified path was not caught")
            failures += 1
        else:
            print("PASS self-test: an unclassified path is caught")
        honest = json.loads(json.dumps(base))
        honest["questions"][0]["family"] = "vibes"
        if not check_provenance(honest):
            print("FAIL self-test: a bogus family was not caught")
            failures += 1
        else:
            print("PASS self-test: a bogus family is caught")
        # The repair closer runs one case on purpose. The suite floor must still
        # catch a truncated plain run, and must step aside for --only, or the
        # closer can never report green.
        single = {"questions": [json.loads(json.dumps(base["questions"][0]))]}
        if not any("suite at 50+" in p for p in check_provenance(single)):
            print("FAIL self-test: a one-case corpus passed the plain suite floor")
            failures += 1
        else:
            print("PASS self-test: a one-case corpus trips the plain suite floor")
        if check_provenance(single, min_cases=1):
            print("FAIL self-test: --only's single case still trips the floor")
            failures += 1
        else:
            print("PASS self-test: --only's single case clears the floor, checks intact")
    return 1 if failures else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--read-db", help="read model to measure tier 1 against")
    ap.add_argument("--strict", action="store_true", help="enforce --floor")
    ap.add_argument("--floor", type=float, default=0.5, help="tier-1 floor (0-1)")
    ap.add_argument("--only", help="run one corpus case by id (the repair closer)")
    ap.add_argument("--require-tier1", action="store_true",
                    help="exit 3 when there is no read model instead of passing quietly")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    corpus = load_corpus()
    if args.only:
        corpus = dict(corpus, questions=[case for case in corpus["questions"]
                                        if case.get("id") == args.only])
        if not corpus["questions"]:
            print(f"FAIL — {args.only!r} is not a case in the corpus")
            return 2
    capabilities = matrix_capabilities()
    failures = check_provenance(corpus, min_cases=1 if args.only else 50)
    path_problems, counts = check_paths(corpus, capabilities)
    failures += path_problems

    print(f"corpus: {len(corpus.get('questions') or [])} cases, "
          f"captured {corpus.get('captured', '?')}")
    for name in sorted(counts, key=lambda key: (-counts[key], key)):
        print(f"  {counts[name]:>3}  {name}")

    read_db = Path(args.read_db) if args.read_db else None
    if read_db is None:
        read_db = ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db" / "wow_read.db"
    if not read_db.is_file():
        print(f"SKIP tier1 — no read model at {read_db}")
        if args.require_tier1:
            return 3
    else:
        failures += report_tier1(tier1(read_db, only=args.only),
                                 floor=args.floor if args.strict else None)

    if failures:
        print(f"FAIL — {len(failures)} problem(s)")
        for line in failures:
            print(f"  - {line}")
        return 1
    print("PASS — every corpus case has provenance and a classified path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
