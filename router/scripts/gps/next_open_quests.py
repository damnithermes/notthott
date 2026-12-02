#!/usr/bin/env python3
"""Genuinely-open quest report: the ONLY source of truth for 'what can I go do'.

Distinguishes a LEVEL-BAND (where the model thinks the player should be) from
OPEN QUEST WORK (quests in a guide that the player has NOT completed). The two
are routinely different — Searing Gorge was 'the 48 band' while all its
startable quests were already done.

Usage:  next_open_quests.py --level <current>
Reads:  gps/cases-style douglas-completed-quests.json (completed set),
        polestar guides *.guide (per-guide quest IDs), forever-db quest.jsonl
Output: per guide in the forward chain, the quests NOT in the completed set,
        each with level/min_level/title, tagged STARTABLE when solo-able at the
        current level (elites and group steps are surfaced, not hidden).

Route ONLY from this output. If a band shows no STARTABLE quests, that band is
CLEARED — do not send the player there; move to the next band with work.
"""
import argparse, json, re, sys
from pathlib import Path

GUIDES = Path('/home/ian/wow-forever/wow-leveling/router/polestar/polestar/forge/seed/guides/forever/alliance')
COMPLETED = '/home/ian/wow-forever/data/douglas-completed-quests.json'
DB = '/home/ian/wow-forever/wow-leveling/router/polestar/polestar/forever-db/data/quest.jsonl'

# forward chain order (level bands) — derived from the released model
CHAIN = [
    ('40-50/04-tanaris',       47),
    ('40-50/05-the-hinterlands',47),
    ('40-50/06-searing-gorge',  48),
    ('40-50/07-un-goro-crater', 49),
    ('50-60/01-burning-steppes',50),
    ('50-60/02-felwood',        51),
    ('50-60/03-winterspring',   52),
    ('50-60/04-western-plaguelands',54),
    ('50-60/06-silithus',       57),
]


def load_db():
    db = {}
    for line in open(DB):
        o = json.loads(line)
        db[o['id']] = o
    return db


def guide_quest_ids(guide_path):
    ids = set()
    for line in guide_path.open(errors='replace'):
        for m in re.finditer(r'(?:accept|turnin|complete)\s+(\d+)', line):
            ids.add(int(m.group(1)))
        # skip the guide's own 'turnin <id> optional' duplicates harmlessly
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--level', type=int, required=True)
    a = ap.parse_args()
    have = set(q['id'] for q in json.load(open(COMPLETED))['quests'])
    db = load_db()

    for rel, band in CHAIN:
        g = GUIDES / f"{rel}.guide"
        if not g.exists():
            continue
        ids = guide_quest_ids(g)
        open_ids = sorted(ids - have)
        if not open_ids:
            continue  # band fully cleared
        zone = g.read_text(errors='replace').splitlines()[0].lstrip('#')
        rows = []
        for qid in open_ids:
            e = db.get(qid, {})
            lvl = e.get('level', 0)
            accept = e.get('min_level', 0)
            # STARTABLE only when BOTH: he can accept it (min_level <= current)
            # AND the quest's real level is within ~2 of his (actually farmable).
            # Keying off min_level alone is the bug that sent a lv55-quest tagged
            # STARTABLE at level 48. Key the flag off the quest's level.
            doable = accept <= a.level and lvl <= a.level + 2
            rows.append((qid, e.get('title', '?'), lvl, doable))
        done_in_guide = len(ids & have)
        print(f"\n[{rel}]  ({done_in_guide}/{len(ids)} done)  band {band}+")
        for qid, title, lvl, vul in sorted(rows, key=lambda r: r[2]):
            tag = 'STARTABLE' if vul else 'above'
            print(f"  {qid:6} {title[:48]:48} lv{lvl}  {tag}")


if __name__ == '__main__':
    main()
