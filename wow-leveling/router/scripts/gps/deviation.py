#!/usr/bin/env python3
"""deviation.py — gap 2: feed Douglas's real state and detect over/under-leveling.

The released Forge model (route-levels.json) says the [arrival, exit] level of
every guide. This script takes Douglas's *actual* level + completed quests and
answers, per forward guide:

  - how many quests he has left there (completed filter),
  - how much quest XP they're worth (from forever-db real rewards),
  - whether he is ahead of, behind, or on the model's bracket for that zone,
    and where that puts him (the over/under-level auto-detect).

This is the "deviation as first-class input" that static guides can't do: it
reads the player as he is right now, not as the guide assumed.

Inputs:
  --level N            current level (Armory truth)
  --completed FILE     douglas-completed-quests.json (id list)
  --guides ROOT        polestar checkout (default ../../polestar)
  --chain              also print the full forward chain from route-levels
  --json

Output per remaining guide: { guide, arrival, exit, bracket (ahead|behind|on),
  quests_total, quests_done, quests_left, quest_xp_left (approx: only parseable
  accepts with an xp in the DB), level_gap }.

The user's completed-quests set is the ground truth for "done"; the guide's
accepts are parsed from the .guide text. Quests whose reward isn't in the DB
are counted but not xp-priced (flag shown).
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

# Polestar is this module's own vendor checkout; the repo root comes from
# WOW_FOREVER_HOME or the tree (gps -> scripts -> router -> wow-leveling -> repo).
REPO_ROOT = Path(os.environ.get('WOW_FOREVER_HOME') or Path(__file__).resolve().parents[4])
POLESTAR = REPO_ROOT / 'wow-leveling/router/polestar/polestar'
ROOT = str(POLESTAR)
ROUTE_LEVELS = os.path.join(ROOT, 'data', 'route-levels.json')
GUIDES = os.path.join(ROOT, 'guides')

# Completed quests are character state (wow-character/<slug>/), not the pinned
# dataset under data/.
COMPLETED_DEFAULT = str(
    REPO_ROOT / 'wow-character/douglas-falcon/douglas-completed-quests.json')

EPS = 1e-6


def guide_path(alliance_key):
    return os.path.join(GUIDES, alliance_key + '.guide')


def parse_accepts(txt):
    return set(int(x) for x in re.findall(r'\baccept (\d+)', txt))


def load_completed(path):
    d = json.load(open(path))
    qs = d.get('quests', d) if isinstance(d, dict) else d
    if isinstance(qs, list):
        return set(int(q.get('id', q)) for q in qs if isinstance(q, dict) or isinstance(q, (int, str)))
    return set()


def guide_totals(guide_key, completed, dbxp):
    """guidance + per-quest reward availability for a guide."""
    gp = guide_path(guide_key)
    if not os.path.exists(gp):
        return None
    txt = open(gp, encoding='utf-8', errors='replace').read()
    ids = parse_accepts(txt)
    done = ids & completed
    left = ids - completed
    xp_left = 0
    unknown = []
    for qid in sorted(left):
        v = dbxp.get(qid)
        if v is not None:
            xp_left += v
        else:
            unknown.append(qid)
    return {
        'quests_total': len(ids),
        'quests_done': len(done),
        'quests_left': len(left),
        'quest_xp_left': xp_left,
        'unknown_xp': unknown,
    }


def load_quest_xp():
    """id -> full reward xp from forever-db; fallback to xp_estimate anchors."""
    fp = os.path.join(ROOT, 'forever-db', 'data', 'quest.jsonl')
    out = {}
    if os.path.exists(fp):
        for line in open(fp, encoding='utf-8'):
            q = json.loads(line)
            if q.get('xp') is not None:
                out[int(q['id'])] = q['xp']
    return out


def chain_from_level(routes, level):
    return [(k, a, e) for k, (a, e) in sorted(routes.items(), key=lambda kv: kv[1][0])
            if e > level]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--level', type=int, required=True)
    p.add_argument('--completed', default=COMPLETED_DEFAULT)
    p.add_argument('--root', default=ROOT)
    p.add_argument('--chain', action='store_true')
    p.add_argument('--json', action='store_true')
    a = p.parse_args()

    rl = json.load(open(os.path.join(a.root, 'data', 'route-levels.json')))
    routes = rl['routes'].get('Alliance', {})
    completed = load_completed(a.completed)
    dbxp = load_quest_xp()

    chain = chain_from_level(routes, a.level)
    rows = []
    for g, arr, ex in chain:
        # model bracket: is the player ahead/behind/on for this zone?
        # a level within 1.0 below arrival is "at" the zone's start, not behind it
        if a.level < arr - 1.0:
            bracket = 'behind'          # zone is clearly above player
        elif a.level < arr + EPS:
            bracket = 'at_start'        # at the very start of the bracket
        elif a.level <= ex:
            bracket = 'on'              # inside the zone's bracket
        else:
            bracket = 'ahead'           # player already past it
        t = guide_totals(g, completed, dbxp)
        rows.append({
            'guide': g, 'arrival': arr, 'exit': ex, 'bracket': bracket,
            **t,
        })

    if a.chain:
        print("Forward chain (released model):")
        for r in rows:
            print(f"  {r['bracket']:>6}  {r['guide']}  [{r['arrival']:.2f}->{r['exit']:.2f}]  "
                  f"{r['quests_done']}/{r['quests_total']} done, {r['quests_left']} left, "
                  f"{r['quest_xp_left']:,} xp left"
                  + (f"  (+{len(r['unknown_xp'])} unxp)" if r['unknown_xp'] else ''))
    elif a.json:
        print(json.dumps(rows, indent=2))
    else:
        for r in rows:
            state = "AHEAD OF ZONE" if r['bracket'] == 'ahead' else \
                    ("BEHIND ZONE" if r['bracket'] == 'behind' else
                     ("at start" if r['bracket'] == 'at_start' else "on-bracket"))
            print(f"[{state}] {r['guide']}: {r['quests_done']}/{r['quests_total']} done, "
                  f"{r['quests_left']} left, ~{r['quest_xp_left']:,} xp left")
        # verdict
        ahead = [r for r in rows if r['bracket'] == 'ahead']
        behind = [r for r in rows if r['bracket'] == 'behind']
        on = [r for r in rows if r['bracket'] in ('on', 'at_start')]
        v = []
        if behind: v.append(f"behind {len(behind)} zone(s) starting at {behind[0]['guide']} "
                            f"(arrives {behind[0]['arrival']}; you're {a.level})")
        if on: v.append(f"on-bracket for {', '.join(r['guide'].rsplit('/',1)[-1] for r in on[:2])}")
        if ahead: v.append(f"AHEAD: you can skip {ahead[0]['guide'].rsplit('/',1)[-1]} "
                           f"(its {ahead[0]['quests_left']} left are optional/skip)")
        print("\nVerdict:", "; ".join(v) if v else "clean")


if __name__ == '__main__':
    main()
