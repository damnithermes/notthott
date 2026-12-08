#!/usr/bin/env python3
"""Annotate pending gps/cases.json predictions with fresh-dump evidence.

The loop's telemetry has been one-sided: every session logs a prediction, nearly
every case stays pending, nothing ever re-checks. This script surfaces what the
fresh Notthott dump proves about each pending case so the NEXT session can
close it with evidence instead of leaving it buried.

It deliberately does NOT auto-close anything. Verdict strings are only ever
appended to as 'pending_evidence' annotations; the verdict itself is left for a
human next session to write. That keeps false positives out of the ledger:
'checking whether the dump proves X' and 'concluding X' are different acts, and
only the human closes the case.

Evidence it can draw from the dump (direct observation only, nothing inferred):
  - level:     state_at_plan.level is unlocked if observed level >= it.
  - quest:     a quest-ID that appears in the prediction/known set is found in
                either the live quest log or the completed set of the dump. Note
                in the annotation whether it is 'log' (still active - the pickup
                leg is proven) or 'completed' (the whole quest is done).
  - zone:      only noted when the observed zone name matches the literal zone a
                case names as its destination (first_stop/target), NEVER matched
                off prose words like 'skip' or 'avoid' — a word appearing in a
                sentence is not the player being there.

Writes scored_at / scored_from on every case it touches so the audit trail shows
the sweep ran. --dry-run prints without writing.

Deterministic proof (t_ee7497ce): the annotation core is pure over
(case, observed-state), so --self-test / --replay / --check-bindings exercise it
hermetically and write nothing. The normal sweep still needs parse_dump.py from
the host wow-forever skill plus a dump file, and refuses by name (exit 2) when
either is missing instead of annotating from an empty observation.

  python3 score_pending.py --dry-run [DUMP]
  python3 score_pending.py --self-test
  python3 score_pending.py --replay testing/fixtures/score-pending/expected.json
  python3 score_pending.py --check-bindings
  python3 score_pending.py --header
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

CASES = Path(__file__).resolve().parent / "cases.json"
# parse_dump.py ships with the Hermes wow-forever skill, outside this repo; the
# override lets a machine put it elsewhere without editing the script.
PARSE = os.environ.get(
    "WOW_PARSE_DUMP",
    str(Path.home() / ".hermes/skills/wow-forever/addon/scripts/parse_dump.py"))
CHAR = "Douglas-6796"
ZONES = ["un'goro", "ungoro", "tanaris", "hinterlands", "searing gorge",
         "burning steppes", "felwood", "winterspring", "silithus", "feralas",
         "dustwallow", "mulgore", "duskwood", "badlands", "blasted lands",
         "wetlands", "loch modan", "stranglethorn", "desolace", "theramore"]

SCHEMA = "score-pending/1"
# Hand-check date of the committed replay fixture, not a clock read. A real
# sweep stamps scored_at from the wall clock (the sweep time, deliberately not
# a capture age); --header reads no dump and invents no capture age.
CHECKED_AT = "2026-12-08T00:00:00Z"

BINDINGS = {
    "reads": {
        "dump_state": {"kind": "source", "varies": True,
                       "why": "observed level/zone/log/completed ids from the dump slices"},
        "case": {"kind": "request", "varies": True,
                 "why": "state_at_plan, prediction, known_quest_ids and first_stop of the case being annotated"},
    },
    "writes": ["case_id", "notes"],
}


def _slice(dump, name):
    out = subprocess.run(
        ["python3", PARSE, dump, "--slice", name, "--character", CHAR],
        capture_output=True, text=True)
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return None


def load_dump_state(dump_file):
    ch = _slice(dump_file, "character") or {}
    log = _slice(dump_file, "quests") or []
    completed = _slice(dump_file, "completedQuests") or []
    log_ids = {q.get("id") for q in log if q.get("id")}
    return {
        "level": ch.get("level"),
        "zone": (ch.get("zone") or ch.get("subZone") or "").lower(),
        "log_ids": {int(i) for i in log_ids if isinstance(i, int) or str(i).isdigit()},
        "completed_ids": {int(i) for i in completed if isinstance(i, int) or str(i).isdigit()},
    }


def qids_in(text):
    return {int(m) for m in re.findall(r"\b(\d{3,6})\b", text or "")}


def zone_destination(case):
    """Return a normalized zone the case explicitly names as its DESTINATION, or None."""
    sink = case.get("first_stop") or json.dumps(case.get("prediction") or {}) or case.get("target") or ""
    sink = (sink or "").lower().replace("'", "").replace("-", " ")
    # pick the zone and confirm it's used as a destination, not a 'skip'/'avoid'
    skip_words = ["skip", "avoid", "do not", "don't", "not go", "defer", "no longer"]
    for tok in ZONES:
        nt = tok.replace("'", "").replace("-", " ")
        if nt in sink:
            idx = sink.find(nt)
            before = sink[max(0, idx - 40):idx]
            if not any(w in before for w in skip_words):
                return nt
    return None


def annotate_case(case, obs):
    notes = []
    s = case.get("state_at_plan") or {}
    pred_txt = json.dumps(case.get("prediction") or "") + " " + str(case.get("first_stop") or "")
    goal = str(case.get("goal") or "")

    # Level
    if s.get("level") is not None and obs["level"] is not None:
        if obs["level"] >= s["level"]:
            notes.append(f"level>={s['level']} confirmed (now {obs['level']})")

    # Quest
    known = case.get("known_quest_ids") or []
    ids = qids_in(pred_txt)
    if isinstance(known, list):
        ids |= {int(i) for i in known if str(i).isdigit()}
    for qid in sorted(ids):
        if qid in obs["completed_ids"]:
            notes.append(f"quest{qid} completed")
        elif qid in obs["log_ids"]:
            notes.append(f"quest{qid} in active log (pickup proven, not finished)")

    # Zone - only an exact destination match
    dest = zone_destination(case)
    if dest and obs["zone"] and (dest in obs["zone"] or obs["zone"] in dest):
        notes.append(f"in destination zone {dest}")
    elif dest:
        notes.append(f"destination {dest} - NOT where the dump places {obs['zone'] or '?'}")

    return notes


def document(cases, obs):
    """Proof-mode projection: one annotation row per case, over annotate_case."""
    rows = []
    for i, case in enumerate(cases):
        row = {"case_id": case.get("id") or f"<case #{i}>",
               "notes": annotate_case(case, obs)}
        if list(row) != BINDINGS["writes"]:
            raise ValueError(f"row fields drifted from BINDINGS: {list(row)}")
        rows.append(row)
    return rows


def header():
    return {"header": {
        "source": ("Notthott dump character/quests/completedQuests slices via "
                   "parse_dump.py (host skill) + cases.json beside this script"),
        "build": SCHEMA,
        "generated_at": CHECKED_AT,
        "content_checked_at": CHECKED_AT,
        "capture_age": "unrecorded",
        "age_basis": ("this script reads no timestamp from the dump slice; a real "
                      "sweep stamps scored_at with the sweep time, which is not a "
                      "capture age, and --header reads no dump at all"),
        "bindings": {"reads": {k: v["varies"] for k, v in BINDINGS["reads"].items()},
                     "writes": list(BINDINGS["writes"])},
    }}


def _obs(level=50, zone="tanaris", log_ids=(), completed_ids=()):
    return {"level": level, "zone": zone,
            "log_ids": set(log_ids), "completed_ids": set(completed_ids)}


def self_test():
    checks = 0
    obs = _obs(log_ids={5149}, completed_ids={5142})
    assert annotate_case({"state_at_plan": {"level": 48}}, obs) == \
        ["level>=48 confirmed (now 50)"], "level evidence wrong"
    assert annotate_case({"known_quest_ids": [5142]}, obs) == \
        ["quest5142 completed"], "completed-quest evidence wrong"
    assert annotate_case({"known_quest_ids": [5149]}, obs) == \
        ["quest5149 in active log (pickup proven, not finished)"], "log evidence wrong"
    assert annotate_case({"prediction": "go do 5142 next"}, obs) == \
        ["quest5142 completed"], "prediction quest ids not read"
    assert annotate_case({"first_stop": "Tanaris"}, obs) == \
        ["in destination zone tanaris"], "destination-zone evidence wrong"
    assert annotate_case({"first_stop": "avoid Feralas"}, obs) == [], \
        "a skipped zone was treated as a destination"
    checks += 6
    # Planted defect: drop the completed id from the observation. The completed
    # note must disappear; if it survived, the annotation was frozen, not read.
    starved = _obs(log_ids={5149}, completed_ids=set())
    assert annotate_case({"known_quest_ids": [5142]}, starved) == [], \
        "planted defect did not reach the answer (frozen completed set)"
    checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(empty completed set removed the completed note)")
    return 0


def replay(path):
    try:
        exp = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"replay: cannot read expectation {path}: {exc}", file=sys.stderr)
        return 2
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    raw = exp["obs"]
    obs = {"level": raw.get("level"), "zone": (raw.get("zone") or "").lower(),
           "log_ids": {int(i) for i in raw.get("log_ids") or []},
           "completed_ids": {int(i) for i in raw.get("completed_ids") or []}}
    got = document(exp["cases"], obs)
    want = exp["expected_annotations"]
    if got != want:
        print(f"replay: annotations differ:\n got {got}\nwant {want}", file=sys.stderr)
        return 1
    print(f"replay: PASS {len(want)} hand-checked case annotation(s)")
    return 0


def check_bindings():
    case = {"known_quest_ids": [5142], "state_at_plan": {"level": 48}}
    base = annotate_case(case, _obs(completed_ids={5142}))
    # Payloads only (the notes), never a header echoing the inputs.
    moved_state = annotate_case(case, _obs(level=10, completed_ids=set()))
    assert base != moved_state, "dump_state (source) is bound to a constant"
    moved_case = annotate_case({"known_quest_ids": [9999],
                                "state_at_plan": {"level": 48}},
                               _obs(completed_ids={5142}))
    assert base != moved_case, "case (request) is bound to a constant"
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dump", nargs="?",
                    default=str(Path.home() / ".hermes/cache/scratch/hermesaddon/Notthott.lua"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", metavar="EXPECTED",
                    help="compare annotations to a hand-checked expectation JSON (writes nothing)")
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true", help="print the provenance header as JSON")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.replay:
        return replay(args.replay)
    if args.header:
        print(json.dumps(header(), sort_keys=True))
        return 0

    if not Path(PARSE).is_file():
        print(f"score_pending: missing_dependency: parse_dump.py not at {PARSE} "
              f"(host wow-forever skill; set WOW_PARSE_DUMP)", file=sys.stderr)
        return 2
    if not Path(args.dump).is_file():
        print(f"score_pending: dump_not_found: {args.dump} "
              f"(run wow-sync/router/scripts/fetch-notthott.sh first)", file=sys.stderr)
        return 2
    if not CASES.is_file():
        print(f"score_pending: named gap: no cases ledger at {CASES}", file=sys.stderr)
        return 2

    obs = load_dump_state(args.dump)
    print(f"observed: level={obs['level']} zone={obs['zone']} "
          f"log={len(obs['log_ids'])} completed={len(obs['completed_ids'])}")

    data = json.load(open(CASES))
    now = datetime.now(timezone.utc).isoformat()
    touched = no_evidence = 0
    for i, case in enumerate(data["cases"]):
        cid = case.get("id") or f"<case #{i}>"
        v = case.get("verdict")
        if v and not str(v).startswith("pending") and v != "null":
            continue
        notes = annotate_case(case, obs)
        case["scored_at"] = now
        case["scored_from"] = f"fresh dump (level={obs['level']}, zone={obs['zone']})"
        if notes:
            case["pending_evidence"] = (case.get("pending_evidence") or "") + " | " + "; ".join(notes).lstrip("| ")
            touched += 1
            print(f"  [+] {cid}: {'; '.join(notes)}")
        else:
            no_evidence += 1
            print(f"  [ ] {cid}: no new dump evidence")

    if not args.dry_run:
        json.dump(data, open(CASES, "w", newline=""), indent=1)
    print(f"\nsweep {now}: {touched} pending cases annotated, {no_evidence} with no new evidence "
          f"({'dry run, no write' if args.dry_run else 'written'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
