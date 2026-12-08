#!/usr/bin/env python3
"""Annotate pending gps/cases.json predictions with fresh-dump evidence.

The loop's telemetry has been one-sided: every session logs a prediction, nearly
every case stays pending, nothing ever re-checks. This script surfaces what the
fresh HermesAddon dump proves about each pending case so the NEXT session can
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


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dump", nargs="?",
                    default=str(Path.home() / ".hermes/cache/scratch/hermesaddon/HermesAddon.lua"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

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


if __name__ == "__main__":
    main()
