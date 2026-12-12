#!/usr/bin/env python3
"""question_gate.py — the corpus is demand; every case must land on a capability.

`testing/fixtures/question-corpus/questions.json` holds 62 real player questions
mined from Blizzard forums, Reddit, Wowhead comments, guides and YouTube (the
mining notes are in `lab/chat/question-corpus/README.md`). This gate is why the
corpus stays a fixture and not a document, and why it drives the roadmap:

  provenance      every case has an id, a source URL (or, for src
                  "hermes-session", the session id the miner recorded), a
                  capture date, a quote of real length, a family, a path and a
                  quote scope; ids are unique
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
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
MANIFEST = ROOT / "wow-site" / "CAPABILITIES.md"
SEARCH = ROOT / "wow-site" / "search.py"
# SPIKE (t_760b8c2d / subagent-sa-0-73ddf04a): ten of the 54 bare refusals
# ported as hassil sentence templates. The fixture is the oracle: each probe
# names the corpus case it derives from, the expectation in the door's own
# vocabulary, and a weird phrasing that must read as the menu, never a guess.
PORTED = ROOT / "testing" / "fixtures" / "hassil-spike" / "probes.json"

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
    "spell-page": "a spell",
    "object-mechanic": None,
}

# A corpus row mined from the operator's own Hermes sessions has no public URL;
# its provenance is the session id and message timestamp the miner recorded.
SESSION_SRC = "hermes-session"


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
            if field == "url" and case.get("src") == SESSION_SRC:
                continue
            if not str(case.get(field) or "").strip():
                failures.append(f"{cid}: missing {field}")
        if case.get("src") == SESSION_SRC:
            if not str(case.get("session") or "").strip():
                failures.append(f"{cid}: {SESSION_SRC} row needs its session id "
                                "as provenance in place of a URL")
        elif not str(case.get("url") or "").startswith("http"):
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


# ------------------------------------------------------------ scored oracle
#
# Three probe families, one oracle each (docs/qa/torture/PLAN.md): realism,
# adversarial, truth. Zero model calls anywhere: the door is `wow-site/ask.py`
# parse() run locally, the truth oracle is SQL over the pinned tables, and every
# verdict is a deterministic comparison.
#
# Deterministic ordering, stated: every family processes its probes sorted by
# probe id (adversarial probes in their declared order, which is part of the
# fixture); families report in the fixed order realism, adversarial, truth.
# No clock and no randomness take part in scoring — the only time the tool
# reads is the --json header's data ages, which are provenance, not logic.

# The corpus `path` is demand-side vocabulary; the door's CAPABILITIES.md rows
# are the grading vocabulary. PATHS above classifies the demand; this table adds
# the door rows that legitimately answer the same demand, so a correct answer is
# never called wrong for wearing a different label (PLAN.md's realism rule).
# Values are substrings of the door capability cells, matched as `in`.
PATH_ALSO = {
    "route": ('leveling chain, "what next at 43"',),
    "quest-chain": ("quest detail",),
    "quest-start": ("quest detail",),
    "quest-item": ("quest detail",),
    "market": ("flip scan", "plan verdict", "per-craft margins"),
    "economy": ("flip scan", "plan verdict", "per-craft margins"),
    "recipe": ("which professions pay",),
}

# Door capabilities that count as a refusal. Both are notices: the menu names
# what it cannot see, the ambiguity names its sorted candidates. A bare search
# fall-through is not a refusal and is graded as an answer.
REFUSAL_CAPS = ("menu", "ambiguous")

# Adversarial probes: the same questions, mangled. Each derives from a corpus
# id and inherits that probe's declared expectation unless the perturbation is
# meant to change the outcome, in which case `why` says why in one sentence
# (PLAN.md's adversarial rule; a differing expectation without a `why` is a
# corpus error, and the self-test plants one to prove it is caught).
# `expect.capability` holds door-vocabulary substrings; empty means "any
# answer", because the probe's claim is about reach, not which row answers.
ADVERSARIAL = (
    {"id": "adv-register-01", "derived_from": "A01",
     "line": "sorry for stupid question, but where do i go at 33",
     "expect": {"status": "matched", "capability": ()},
     "why": ""},  # inherits the base declaration: register must not change intent
    {"id": "adv-typo-01", "derived_from": "A03",
     "line": "were do i go at 49",
     "expect": {"status": "matched", "capability": ()},
     "why": ""},  # inherits the base declaration: a typo must not change intent
    {"id": "adv-abbrev-01", "derived_from": "E02",
     "line": "LHH craft price",
     "expect": {"status": "matched", "capability": ()},
     "why": ""},  # inherits the base declaration: the abbreviation must resolve
    {"id": "adv-multi-01", "derived_from": "B04",
     "line": "where does cruel barb drop and what is it worth",
     "expect": {"status": "ambiguous", "capability": ()},
     "why": "two intents in one line and nothing chooses; the door must say so "
            "with sorted candidates, never pick one"},
    {"id": "adv-version-01", "derived_from": "B08",
     "line": "quelserrar",
     "expect": {"status": "ambiguous", "capability": ()},
     "why": "a raid quest and a dungeon quest share the name (trap class 3); "
            "ambiguous or the version-correct page, and ambiguous is declared"},
    {"id": "adv-bare-01", "derived_from": "B04",
     "line": "cruel barb",
     "expect": {"status": "matched",
                "capability": ("item detail", "search everything the database knows")},
     "why": "a bare item name is the most ordinary thing typed into the box; "
            "it must resolve to item or search, never a dead end"},
    {"id": "adv-bare-02", "derived_from": "B04",
     "line": "thunderfury",
     "expect": {"status": "matched",
                "capability": ("item detail", "search everything the database knows")},
     "why": "same bare-name rule, with a DEPRECATED twin in the table "
            "(trap class 3) to catch a resolver that picks the wrong row"},
)

# Slot values that look checkable but are not a name the tables carry, with the
# reason they are unscored. A declined slot is a finding-shaped fact: it says
# why the truth family cannot pin a row, and it never becomes a silent pass.
TRUTH_DECLINED = {
    "C04": "quest value 'library book chain' is a description, not a row name",
    "C05": "level only; no row to pin",
    "C09": "level only; no row to pin",
    "C10": "'T0.5' is an abbreviation, not a set name",
    "B05": "the thing priced is a cooldown service, not a row",
    "B06": "class only; no row to pin",
    "D08": "'crafting' is not a profession name in the recipe table",
    "E03": "'campfire' is a mechanic, not a row",
    "A07": "no constraint the tables hold",
    "A08": "level range only; no row to pin",
    "A09": "no constraint the tables hold",
    "A11": "guide title; no row to pin",
    "A12": "guide title; no row to pin",
    "D01": "goal only; no row to pin",
    "D02": "goal only; no row to pin",
    "D03": "worth-it judgement; no row to compare",
    "D04": "tips; no row to pin",
    "D05": "anecdote; no row to pin",
    "D06": "goal only; no row to pin",
    "D09": "level range only; no row to pin",
    "G02": "own professions; needs character state",
    "G03": "worth-it judgement; no row to compare",
    "G05": "guide title; no row to pin",
    "F01": "layering is state the data cannot see",
    "F02": "respec decay is server policy, not a row",
    "F03": "pet levels are client mechanics, not a row",
    "F04": "rep policy, not a row",
    "F05": "drop-rate philosophy, not a row",
    "F06": "design opinion, not a row",
    "F07": "RMT policy, not a row",
    "F08": "preference, not a row",
    "G04": "preference, not a row",
    "G01": "layering is state the data cannot see",
    "E06": "guide title; no row to pin",
    "E07": "tier list; no row to pin",
    "A10": "drop-rate complaint is server state, not a row",
    "E04": "social, not a row",
    "A05": "level only; no row to pin",
    "A01": "level only; no row to pin",
    "A02": "level only; no row to pin",
    "A03": "level only; no row to pin",
    "C11": "zone is checkable; kept",
}

TRUTH_SENTINEL = ("item", 19019, "Thunderfury, Blessed Blade of the Windseeker")


def load_ask():
    """ask.py imported the way the site runs it: wow-site on sys.path."""
    place = str(ROOT / "wow-site")
    if place not in sys.path:
        sys.path.insert(0, place)
    import ask
    return ask


def open_kb(read_db):
    """The pinned tables through the repo's db_paths.py resolution.

    db_paths.py lives in the gitignored databases tree, so a fresh checkout
    refuses by name instead of guessing a path. The read model is the caller's
    --read-db (or db_paths.READ_DB through the same module).
    """
    sys.path.insert(0, str(ROOT / "wow-auction" / "router" / "scripts"))
    import ah_settings
    return ah_settings.load_db_paths()   # Refusal names the missing dependency


def door(ask_module, line):
    """One line through the local door: outcome + capability, no model."""
    result = ask_module.parse(line)
    if result.matched and result.intent:
        return {"outcome": "answered", "status": "matched",
                "capability": ask_module.BY_NAME[result.intent].capability,
                "intent": result.intent, "missing": list(result.missing)}
    if result.ambiguous:
        return {"outcome": "refused", "status": "ambiguous",
                "capability": "ambiguous", "intent": None,
                "candidates": list(result.candidates)}
    return {"outcome": "refused", "status": "menu", "capability": "menu",
            "intent": None, "candidates": []}


def path_expectation(path):
    """What the door should do for a declared path, in door vocabulary.

    ("refuse", ()) — a refusal notice is correct (declared refuse, or a demand
    classified as a gap). Otherwise ("answer", targets) with targets the
    capability substrings that legitimately answer the demand.
    """
    if path == "refuse":
        return "refuse", ()
    target = PATHS.get(path)
    if target is None:
        return "refuse", ()          # declared gap: an honest refusal
    return "answer", (target,) + PATH_ALSO.get(path, ())


def capability_ok(targets, capability):
    return any(t in capability for t in targets)


def realism_rows(ask_module, cases, only=None):
    """The 63 verbatim probes. Oracle: the attestation the fixture carries
    (checked by check_provenance) licenses the probe; the verdict is reach with
    the declared capability (PLAN.md's realism rule)."""
    rows = []
    for case in sorted(cases, key=lambda c: c.get("id", "")):
        cid = case.get("id", "?")
        if only and cid != only:
            continue
        line = (case.get("quote") or case.get("title") or "").strip()
        shot = door(ask_module, line)
        kind, targets = path_expectation(case.get("path", ""))
        if kind == "refuse":
            verdict = "right" if shot["capability"] in REFUSAL_CAPS else "wrong"
        else:
            verdict = ("right" if shot["status"] == "matched"
                       and capability_ok(targets, shot["capability"]) else "wrong")
        rows.append({"id": cid, "family": case.get("family"),
                     "probe_family": "realism", "outcome": shot["outcome"],
                     "status": shot["status"], "capability": shot["capability"],
                     "verdict": verdict, "line": line})
    return rows


def adversarial_rows(ask_module, cases, probes=ADVERSARIAL):
    """The mangled lines. Oracle inherited from the base probe's declaration;
    a differing expectation carries its `why` (checked in the fixture gate)."""
    by_id = {case.get("id"): case for case in cases}
    rows, errors = [], []
    for probe in probes:
        base = by_id.get(probe["derived_from"])
        if base is None:
            errors.append(f"{probe['id']}: derived_from "
                          f"{probe['derived_from']} is not in the corpus")
            continue
        kind, targets = path_expectation(base.get("path", ""))
        expect = dict(probe["expect"])
        # Inheritance rule (PLAN.md): a differing expectation must carry its
        # `why`. Differs = a status the base does not declare, or a capability
        # constraint the base's path table does not already pin.
        inherited_status = "matched" if kind == "answer" else "refuse"
        differs = (expect["status"] != inherited_status
                   or bool(probe["expect"]["capability"]))
        if differs and not probe["why"].strip():
            errors.append(f"{probe['id']}: expectation differs from its base "
                          f"{probe['derived_from']} without a why — corpus "
                          "error, not a verdict")
            continue
        if not expect["capability"] and kind == "answer":
            expect["capability"] = tuple(targets)   # inherited, not declared
        shot = door(ask_module, probe["line"])
        if expect["status"] == "matched":
            ok = (shot["status"] == "matched"
                  and (not expect["capability"]
                       or capability_ok(expect["capability"], shot["capability"])))
        else:  # expected refusal
            ok = shot["capability"] in REFUSAL_CAPS
        rows.append({"id": probe["id"], "derived_from": probe["derived_from"],
                     "probe_family": "adversarial", "outcome": shot["outcome"],
                     "status": shot["status"], "capability": shot["capability"],
                     "verdict": "right" if ok else "wrong", "line": probe["line"]})
    return rows, errors


def _sql_name(con, table, column, name):
    """Row(s) for a name: exact casefold first, then containment both ways."""
    row = con.execute(f"SELECT rowid, {column} FROM {table} "
                      "WHERE lower({0}) = lower(?)".format(column),
                      (name,)).fetchall()
    if row:
        return row, "exact"
    return con.execute(
        f"SELECT rowid, {column} FROM {table} "
        f"WHERE lower({column}) LIKE '%' || lower(?) || '%' "
        f"OR lower(?) LIKE '%' || lower({column}) || '%'",
        (name, name)).fetchall(), "contains"


def truth_facts(con, con_read, case):
    """The SQL checks one case's declared slots license, as (fact, found, detail).

    Each fact is a named query over the pinned tables. `found` is True when the
    tables hold it, False when Forever does not have it — which makes the right
    answer "not in Forever", a correct refusal.
    """
    slots = case.get("slots", {})
    facts = []
    item = slots.get("item")
    if item and item.strip().casefold() != "quest item":
        rows, _ = _sql_name(con, "items", "name", item)
        facts.append({"fact": f"item {item!r} in Forever",
                      "found": bool(rows),
                      "detail": str([dict(id=r[0], name=r[1]) for r in rows[:3]])})
    quest = slots.get("quest")
    if quest:
        rows, _ = _sql_name(con, "quests", "name", quest)
        facts.append({"fact": f"quest {quest!r} in Forever", "found": bool(rows),
                      "detail": str([dict(id=r[0], name=r[1]) for r in rows[:3]])})
    npc = slots.get("npc")
    if npc:
        rows, _ = _sql_name(con, "npcs", "name", npc)
        facts.append({"fact": f"npc {npc!r} in Forever", "found": bool(rows),
                      "detail": str([dict(id=r[0], name=r[1]) for r in rows[:3]])})
    item_set = slots.get("item_set")
    if item_set:
        rows, _ = _sql_name(con, "db2_item_sets", "name", item_set)
        facts.append({"fact": f"item set {item_set!r} in Forever",
                      "found": bool(rows),
                      "detail": str([dict(id=r[0], name=r[1]) for r in rows[:3]])})
    for key in ("zone", "dungeon"):
        value = slots.get(key)
        if value:
            rows, _ = _sql_name(con_read, "r_zones", "name", value)
            facts.append({"fact": f"zone {value!r} in Forever",
                          "found": bool(rows),
                          "detail": str([dict(id=r[0], name=r[1]) for r in rows[:3]])})
    for zone in slots.get("done_zones", []) or []:
        rows, _ = _sql_name(con_read, "r_zones", "name", zone)
        facts.append({"fact": f"zone {zone!r} in Forever", "found": bool(rows),
                      "detail": str([dict(id=r[0], name=r[1]) for r in rows[:3]])})
    prereq = slots.get("prereq")
    if prereq and quest:
        # The chain projection: the direct predecessor the quest detail carries.
        rows, _ = _sql_name(con, "quests", "name", quest)
        pre = None
        if rows:
            got = con_read.execute(
                "SELECT pre FROM r_quest_detail WHERE quest_id = ?",
                (rows[0][0],)).fetchone()
            pre = got[0] if got else None
        facts.append({"fact": f"quest {quest!r} lists a predecessor "
                              f"(declared: {prereq!r})",
                      "found": bool(pre and prereq.casefold()
                                    in (pre or "").casefold()),
                      "detail": f"r_quest_detail.pre={pre!r}"})
    source = slots.get("source")
    if source and item:
        rows = con.execute(
            "SELECT s.item_id, s.name, s.chance FROM item_sources s "
            "JOIN items i ON i.id = s.item_id "
            "WHERE lower(i.name) = lower(?) AND lower(s.name) LIKE lower(?)",
            (item, f"%{source}%")).fetchall()
        facts.append({"fact": f"{item!r} sourced from {source!r}",
                      "found": bool(rows),
                      "detail": str([dict(item_id=r[0], source=r[1],
                                          chance=r[2]) for r in rows[:3]])})
    return facts


def truth_rows(con, con_read, cases, only=None):
    """The fact-bearing probes, graded by SQL. A case whose every checkable
    fact holds expects an answer; one whose tables hold none of it expects a
    refusal ("not in Forever" is a correct refusal). Mixed evidence or a
    declined slot is `unscored`, with the why named — never a pass."""
    rows = []
    for case in sorted(cases, key=lambda c: c.get("id", "")):
        cid = case.get("id", "?")
        if only and cid != only:
            continue
        if cid in TRUTH_DECLINED and "kept" not in TRUTH_DECLINED[cid]:
            rows.append({"id": cid, "probe_family": "truth",
                         "verdict": "unscored",
                         "why": TRUTH_DECLINED[cid]})
            continue
        facts = truth_facts(con, con_read, case)
        if not facts:
            rows.append({"id": cid, "probe_family": "truth",
                         "verdict": "unscored",
                         "why": "no declared slot pins a row in the tables"})
            continue
        found = [f for f in facts if f["found"]]
        line = (case.get("quote") or case.get("title") or "").strip()
        shot = door(load_ask(), line)
        kind, targets = path_expectation(case.get("path", ""))
        if not found:
            # The right answer is "not in Forever": a refusal is correct, an
            # answer would be fabricated from the wrong version.
            verdict = "right" if shot["capability"] in REFUSAL_CAPS else "wrong"
        else:
            # Multi-row names (Quel'Serrar's two versions, Thunderfury's
            # DEPRECATED twin) make ambiguity the honest answer too.
            quest_name = case.get("slots", {}).get("quest")
            duplicated = False
            if quest_name:
                exact = con.execute(
                    "SELECT count(*) FROM quests WHERE lower(name) = lower(?)",
                    (quest_name,)).fetchone()[0]
                duplicated = exact > 1
            ok = ((shot["status"] == "matched"
                   and kind == "answer"
                   and capability_ok(targets, shot["capability"]))
                  or (shot["capability"] == "ambiguous" and duplicated))
            verdict = "right" if ok else "wrong"
        rows.append({"id": cid, "probe_family": "truth", "verdict": verdict,
                     "outcome": shot["outcome"], "capability": shot["capability"],
                     "facts": facts, "line": line})
    return rows


def summarise(rows):
    counts = {"probes": len(rows), "answered": 0, "right": 0, "wrong": 0,
              "unscored": 0, "refused": 0}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
        if row.get("outcome") == "answered":
            counts["answered"] += 1
        elif row.get("outcome") == "refused":
            counts["refused"] += 1
    scored = counts["right"] + counts["wrong"]
    counts["pass_rate"] = (counts["right"] / scored) if scored else None
    return counts


# ------------------------------------------------- the ported family (spike)

def load_ported(path=PORTED):
    """The ported-probes fixture, or a named refusal. Never a zero-row pass."""
    try:
        fixture = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, [f"ported: fixture absent at {path} — skipped by name"]
    except (OSError, json.JSONDecodeError) as error:
        return None, [f"ported: fixture unreadable: {error}"]
    probes = fixture.get("probes") or []
    problems = [] if probes else ["ported: fixture carries no probes — nothing scored"]
    for probe in probes:
        for key in ("id", "derived_from", "line", "weird", "expect"):
            if not probe.get(key):
                problems.append(f"ported: probe {probe.get('id', '?')} "
                                f"lacks {key!r}")
    if problems:
        return None, problems
    return fixture, []


def engine_door(ask_module, line):
    """One line through the engine seam: the door() shape, via parse_engine.

    The seam is spike-only (wow-site/ask.py, t_760b8c2d): a Result in the
    table's own names, or the menu. `outcome` keeps the family's vocabulary:
    `answered` when the route is reached whole, `refused` when the route is
    named but a declared input is missing — or nothing matched at all.
    """
    result = ask_module.parse_engine(line)
    if result.matched and result.intent:
        missing = list(result.missing)
        return {"outcome": "refused" if missing else "answered",
                "status": "matched", "intent": result.intent,
                "capability": ask_module.BY_NAME[result.intent].capability,
                "missing": missing, "slots": dict(result.slots)}
    if result.ambiguous:
        return {"outcome": "refused", "status": "ambiguous",
                "capability": "ambiguous", "intent": None,
                "candidates": list(result.candidates), "slots": {},
                "missing": []}
    return {"outcome": "refused", "status": "menu", "capability": "menu",
            "intent": None, "candidates": [], "slots": {}, "missing": []}


def ported_rows(ask_module, cases, probes, only=None):
    """The ported probes through the engine seam, plus a weird phrasing of
    each. Oracle: the expectation the fixture declares, in the door's own
    vocabulary — an answer must reach the declared intent with the declared
    slots, a refusal shape must name exactly the declared missing inputs, and
    the weird phrasing must read as the menu, never a guess. Returns
    (rows, errors); a probe whose base is not a corpus case is a named error,
    the way the adversarial family names one.
    """
    rows, errors = [], []
    known = {case.get("id") for case in cases}
    for probe in probes:
        pid = probe.get("id", "?")
        if only and pid != only:
            continue
        base = probe.get("derived_from")
        if base not in known:
            errors.append(f"ported: {pid} derives from {base!r}, which is not "
                          "a corpus case")
            continue
        expect = probe["expect"]
        shot = engine_door(ask_module, probe["line"])
        slots_ok = all(shot["slots"].get(key) == value
                       for key, value in (expect.get("slots") or {}).items())
        missing_ok = (sorted(shot["missing"])
                      == sorted(expect.get("missing") or []))
        verdict = ("right" if shot["status"] == "matched"
                   and shot["intent"] == expect["intent"]
                   and slots_ok and missing_ok else "wrong")
        rows.append({"id": pid, "family": probe.get("family"),
                     "probe_family": "ported", "outcome": shot["outcome"],
                     "status": shot["status"], "capability": shot["capability"],
                     "intent": shot["intent"], "verdict": verdict,
                     "line": probe["line"]})
        weird = engine_door(ask_module, probe["weird"])
        rows.append({"id": f"{pid}-weird", "family": probe.get("family"),
                     "probe_family": "ported-weird",
                     "outcome": weird["outcome"], "status": weird["status"],
                     "capability": weird["capability"], "intent": weird["intent"],
                     "verdict": "right" if weird["status"] == "menu" else "wrong",
                     "line": probe["weird"]})
    return rows, errors


def print_family(name, rows):
    counts = summarise(rows)
    rate = "—" if counts["pass_rate"] is None else f"{counts['pass_rate']:.3f}"
    print(f"  {name:<11} probes={counts['probes']:<3} answered={counts['answered']:<3} "
          f"right={counts['right']:<3} wrong={counts['wrong']:<3} "
          f"unscored={counts['unscored']:<3} pass={rate}")
    return counts


def data_ages(paths):
    """Provenance for the header: file mtime as an ISO stamp. Not scoring."""
    ages = {}
    for name, path in paths.items():
        if path and Path(path).is_file():
            mtime = Path(path).stat().st_mtime
            ages[name] = {"path": str(path),
                          "mtime": datetime.fromtimestamp(
                              mtime, tz=timezone.utc).isoformat()}
    return ages


def score_corpus(corpus, read_db=None, only=None, kb=None, read=None):
    """Run all three families. Returns (families, gaps); deterministic.

    `gaps` carries the named refusals: a blinded oracle or an empty scoreable
    set is a refusal with a name, never a zero-row success.
    """
    ask_module = load_ask()
    cases = corpus.get("questions") or []
    gaps = []
    if not cases:
        return {}, ["corpus: no cases — nothing to score (empty corpus)"]
    realism = realism_rows(ask_module, cases, only=only)
    adversarial, adv_errors = adversarial_rows(ask_module, cases)
    gaps += adv_errors
    truth = []
    if kb is not None and read is not None:
        kb_count = kb.execute("SELECT count(*) FROM items").fetchone()[0]
        if not kb_count:
            gaps.append("truth: the items table is empty — the SQL oracle is "
                        "blinded (blind-detector), refusing to score")
        else:
            sentinel = kb.execute(
                "SELECT id, name FROM items WHERE id = ?",
                (TRUTH_SENTINEL[1],)).fetchone()
            if not sentinel or sentinel[1] != TRUTH_SENTINEL[2]:
                gaps.append(f"truth: sentinel {TRUTH_SENTINEL[1]} not found as "
                            f"{TRUTH_SENTINEL[2]!r} — extraction went quiet, "
                            "every truth probe would be unscored (blind-detector)")
            else:
                truth = truth_rows(kb, read, cases, only=only)
    else:
        gaps.append("truth: no pinned tables (db_paths resolution refused) — "
                    "the truth family is skipped by name, not scored as zero")
    families = {"realism": realism, "adversarial": adversarial, "truth": truth}
    scoreable = [r for r in truth if r["verdict"] in ("right", "wrong")]
    if kb is not None and read is not None and truth and not scoreable:
        gaps.append("truth: every probe is unscored — no declared slot pins a "
                    "row; the family has nothing to say and refuses to print "
                    "a zero-row rate")
    if only:
        families = {name: rows for name, rows in families.items() if rows}
    return families, gaps


def self_test_score(ask_module, cases) -> tuple[int, int]:
    """Canaries: each family's oracle must fail when blinded (PLAN.md §canaries).

    Every canary plants a defect and requires the detector to see it. A canary
    that cannot fail proves nothing. Returns (failures, checks run).
    """
    failures = 0
    ran = 0

    def check(name, blinded_is_caught):
        nonlocal ran
        ran += 1
        if blinded_is_caught:
            print(f"PASS self-test: {name}")
        else:
            print(f"FAIL self-test: {name}")
            return 1
        return 0

    # realism: blind the attestation (strip the URL) — the oracle must flag it.
    blinded = [dict(cases[0], url="")]
    problems = [p for p in check_provenance({"questions": blinded}, min_cases=1)]
    failures += check("a realism probe with no source URL is caught (attestation "
                      "oracle not blinded)", any("missing url" in p for p in problems))

    # realism: the door oracle must call a right answer right and a refusal on
    # an answer-probe wrong — a detector that only ever says wrong is blind too.
    healthy = realism_rows(ask_module, cases)
    answered_right = [r for r in healthy if r["verdict"] == "right"]
    failures += check("the realism oracle still passes a door answer that "
                      "resolves to the declared capability",
                      any(r["status"] == "matched" for r in answered_right))
    stub = type("BlindAsk", (), {"parse": staticmethod(
        lambda line: type("R", (), {"status": "menu", "matched": False,
                                    "ambiguous": False, "intent": None,
                                    "slots": {}, "candidates": (),
                                    "missing": ()})())})
    blind = realism_rows(stub, cases)
    refused_probes = [c for c in cases if c.get("path") not in ("refuse",)
                      and PATHS.get(c.get("path")) is not None]
    blind_wrong = [r for r in blind if r["verdict"] == "wrong"]
    failures += check("a blinded door (everything reads as the menu) turns "
                      "answer-probes wrong, not unscored",
                      len(blind_wrong) >= len(refused_probes))

    # adversarial: plant a differing expectation with no `why` — the fixture
    # gate must call it a corpus error, not grade it.
    blind_probes = [dict(p) for p in ADVERSARIAL]
    for probe in blind_probes:
        if probe["id"] == "adv-multi-01":
            probe["why"] = ""   # plant: a differing expectation, silently
    _, planted_errors = adversarial_rows(ask_module, cases, probes=blind_probes)
    failures += check("an adversarial probe whose expectation differs from its "
                      "base without a why is a named corpus error",
                      any("without a why" in e for e in planted_errors))
    missing_derived = adversarial_rows(ask_module, [c for c in cases
                                                    if c.get("id") != "A01"])[1]
    failures += check("an adversarial probe whose base is missing is a named "
                      "corpus error", any("derived_from" in e for e in missing_derived))

    # truth: blind the SQL (empty items table) — the oracle must refuse by
    # name, never print a zero-row success.
    import sqlite3
    empty = sqlite3.connect(":memory:")
    empty.execute("CREATE TABLE items (id INTEGER, name TEXT)")
    empty.execute("CREATE TABLE quests (id INTEGER, name TEXT)")
    empty.execute("CREATE TABLE npcs (id INTEGER, name TEXT)")
    empty.execute("CREATE TABLE db2_item_sets (name TEXT)")
    empty.execute("CREATE TABLE item_sources (item_id INTEGER, name TEXT, "
                  "chance REAL)")
    empty.execute("CREATE TABLE r_zones (rowid INTEGER, name TEXT)")
    empty.execute("CREATE TABLE r_quest_detail (quest_id INTEGER, pre TEXT)")
    families, gaps = score_corpus({"questions": cases}, kb=empty, read=empty)
    failures += check("a blinded truth oracle (empty tables) refuses by name",
                      any("blinded" in g for g in gaps))

    # ported (spike t_760b8c2d): blind the engine seam (every line reads as
    # the menu) — the oracle must call the ported probes wrong, not unscored;
    # and the healthy seam must still pass an answer that reaches its intent.
    ported_fixture, _ = load_ported()
    if ported_fixture is None:
        print("SKIP self-test: ported fixture absent — ported canaries not run")
    else:
        stub_engine = type("BlindEngine", (), {"parse_engine": staticmethod(
            lambda line: type("R", (), {"status": "menu", "matched": False,
                                        "ambiguous": False, "intent": None,
                                        "slots": {}, "candidates": (),
                                        "missing": ()})())})
        blind = ported_rows(stub_engine, cases, ported_fixture["probes"])[0]
        blind_ported = [r for r in blind if r["probe_family"] == "ported"]
        failures += check("a blinded engine seam turns every ported probe "
                          "wrong, not unscored",
                          len(blind_ported) == len(ported_fixture["probes"])
                          and all(r["verdict"] == "wrong" for r in blind_ported))
        healthy = ported_rows(ask_module, cases, ported_fixture["probes"])[0]
        healthy_ported = [r for r in healthy if r["probe_family"] == "ported"]
        failures += check("the ported oracle still passes an engine answer "
                          "that reaches its declared intent and slots",
                          any(r["verdict"] == "right" for r in healthy_ported))
    return failures, ran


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
    # The scored oracle's canaries: every family's detector must fail when
    # blinded. These run against the real fixture and a stubbed door.
    canary_failures, canary_total = self_test_score(load_ask(), base["questions"])
    failures += canary_failures
    # The count the proof gate greps for: every check printed one line above.
    print(f"self-test: {6 + canary_total} checks, {failures} failed")
    return 1 if failures else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--read-db", help="read model to measure tier 1 against")
    ap.add_argument("--strict", action="store_true", help="enforce --floor")
    ap.add_argument("--floor", type=float, default=0.5, help="tier-1 floor (0-1)")
    ap.add_argument("--only", help="run one corpus case by id (the repair closer)")
    ap.add_argument("--require-tier1", action="store_true",
                    help="exit 3 when there is no read model instead of passing quietly")
    ap.add_argument("--json", action="store_true",
                    help="machine output: header (source, data ages) + results")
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

    if not args.json:
        print(f"corpus: {len(corpus.get('questions') or [])} cases, "
              f"captured {corpus.get('captured', '?')}")
    if not args.json:
        for name in sorted(counts, key=lambda key: (-counts[key], key)):
            print(f"  {counts[name]:>3}  {name}")

    # The pinned tables, resolved the way every reader resolves them: through
    # the repo's db_paths.py, which honours WOW_*_DB and refuses a missing
    # databases tree by name. No hardcoded path, no silent zero rows.
    db_paths = None
    try:
        db_paths = open_kb(args.read_db)
    except Exception as exc:
        if not args.json:
            print(f"SKIP scored oracle — db_paths refused: {exc}")

    read_db = Path(args.read_db) if args.read_db else None
    if read_db is None and db_paths is not None:
        read_db = Path(db_paths.READ_DB)
    if read_db is None:
        read_db = ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db" / "wow_read.db"
    if not read_db.is_file():
        if not args.json:
            print(f"SKIP tier1 — no read model at {read_db}")
        if args.require_tier1:
            return 3
    elif not args.json:
        failures += report_tier1(tier1(read_db, only=args.only),
                                 floor=args.floor if args.strict else None)

    # The scored oracle: realism, adversarial, truth — zero model calls. A
    # wrong verdict here is a finding for a card, not a red build (PLAN.md):
    # the run reports, it does not gate site behaviour.
    import sqlite3
    kb_conn = read_conn = None
    if db_paths is not None and Path(db_paths.KB_DB).is_file():
        kb_conn = sqlite3.connect(f"file:{db_paths.KB_DB}?mode=ro", uri=True)
        read_conn = (sqlite3.connect(f"file:{read_db}?mode=ro", uri=True)
                     if read_db.is_file() else None)
    families, gaps = {}, []
    if kb_conn is not None and read_conn is not None:
        families, gaps = score_corpus(corpus, only=args.only,
                                      kb=kb_conn, read=read_conn)
    elif args.only is None:
        gaps = gaps or ["scored oracle: no pinned tables — named skip, nothing scored"]

    # SPIKE (t_760b8c2d): the ported probes through the engine seam. The
    # family is pure text matching — it runs with or without the pinned
    # tables. A wrong verdict is a finding for a card, not a red build.
    ported_fixture, ported_problems = load_ported()
    ported = []
    if ported_fixture is not None:
        ported, ported_errors = ported_rows(
            load_ask(), corpus.get("questions") or [],
            ported_fixture["probes"], only=args.only)
        gaps += ported_errors
    gaps += ported_problems

    if not args.json:
        if families or ported:
            print("scored oracle (zero model calls):")
            for name in ("realism", "adversarial", "truth"):
                if name in families:
                    print_family(name, families[name])
            if ported:
                print_family("ported", ported)
            for gap in gaps:
                print(f"  GAP: {gap}")
        header = {
            "tool": "question_gate/scored-oracle/1",
            "source": {"corpus": str(CORPUS), "captured": corpus.get("captured")},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "content_checked_at": data_ages({
                "kb": db_paths.KB_DB if db_paths else None,
                "read": read_db,
            }),
        }
        if families:
            print(f"header: source={header['source']['corpus']} "
                  f"captured={header['source']['captured']} "
                  f"data={ {k: v['mtime'] for k, v in header['content_checked_at'].items()} }")
    else:
        all_families = dict(families)
        if ported:
            all_families["ported"] = ported
        out = {
            "header": {
                "tool": "question_gate/scored-oracle/1",
                "source": {"corpus": str(CORPUS), "captured": corpus.get("captured")},
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "content_checked_at": data_ages({
                    "kb": db_paths.KB_DB if db_paths else None,
                    "read": read_db,
                }),
            },
            "families": {name: {"counts": summarise(rows), "results": rows}
                         for name, rows in all_families.items()},
            "gaps": gaps,
            "fixture_failures": failures,
            "pass": not failures,
        }
        print(json.dumps(out, indent=1))
        if not all_families:
            print(f"REFUSED: {gaps[0] if gaps else 'nothing scored'}", file=sys.stderr)
            return 2
        return 1 if failures else 0

    if failures:
        print(f"FAIL — {len(failures)} problem(s)")
        for line in failures:
            print(f"  - {line}")
        return 1
    print("PASS — every corpus case has provenance and a classified path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
