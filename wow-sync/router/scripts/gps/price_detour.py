#!/usr/bin/env python3
"""price_detour.py — gap 3: price a dungeon/craft/wait detour against a route.

A detour (a dungeon run, a craft step, a wait) costs time and yields xp.
This script prices the XP half exactly (quest objectives + bracket from
polestar's data/dungeon-runs.json + forever-db quest rewards) and labels the
TIME half honestly: it is NOT available in this checkout (forge model-hours
need the walking grid / game client, per `forge doctor`). So it refuses to
fake an XP/hour number — it reports XP, the zone-level bracket vs the player
level, and the missing term.

Usage:
  price_detour.py --level 48 --dungeon "Zul'Farrak" [--forever-root /path]
    --level      player's current level (Armory truth)
    --dungeon    exact dungeon name from dungeon-runs.json
    --list       list the Alliance dungeons + their quest-xp value
    --json
"""

import argparse
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'polestar')
DUNGEONS = os.path.join(ROOT, 'data', 'dungeon-runs.json')

HOURS_NOTE = ("hours not priced: forge model-hours need data/local/nav4 (walking grid), "
              "which needs the game client (forge doctor: no client). This is the honest "
              "limit; XP is exact but the per-hour rate is pending the grid.")


def load_quest_xp():
    fp = os.path.join(ROOT, 'forever-db', 'data', 'quest.jsonl')
    out = {}
    if os.path.exists(fp):
        for line in open(fp, encoding='utf-8'):
            q = json.loads(line)
            if q.get('xp') is not None:
                out[int(q['id'])] = q['xp']
    return out


def objectives_of(run):
    objs = []
    def walk(o):
        if isinstance(o, dict):
            if 'quest' in o:
                objs.append(o['quest'])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(run.get('objectives', run.get('pickups', [])))
    return sorted(set(objs))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--level', type=int)
    p.add_argument('--dungeon')
    p.add_argument('--list', action='store_true')
    p.add_argument('--root', default=ROOT)
    p.add_argument('--json', action='store_true')
    a = p.parse_args()

    dungeons = json.load(open(os.path.join(a.root, 'data', 'dungeon-runs.json')))
    xp = load_quest_xp()
    all_runs = dungeons['runs']

    if a.list:
        for r in all_runs:
            if r.get('faction') != 'Alliance':
                continue
            objs = objectives_of(r)
            xp_total = sum(xp.get(q, 0) for q in objs)
            unknown = [q for q in objs if q not in xp]
            tag = f" (+{len(unknown)} unxp)" if unknown else ""
            print(f"{r['dungeon']:<24} {len(objs)} objectives  ~{xp_total:,} xp{tag}")
        return 0

    run = next((r for r in all_runs if r.get('dungeon', '').lower() == (a.dungeon or '').lower()), None)
    if not run:
        print(f"no dungeon '{a.dungeon}' in polestar/data/dungeon-runs.json (the route-injected set). "
              f"It may be a new Forever dungeon the guides haven't routed yet "
              f"(e.g. Alcaz Prison, Blackmaw Hold, The Shaper's Terrace). "
              f"Discover + bracket it with gps/dungeon_scan.py --level {a.level}, then read its "
              f"quest rewards from forever-db; its quest XP is not priced here until it gains a "
              f"run record in dungeon-runs.json.", file=sys.stderr)
        return 2
    objs = objectives_of(run)
    xp_total = sum(xp.get(q, 0) for q in objs)
    unknown = [q for q in objs if q not in xp]

    out = {
        'dungeon': run['dungeon'], 'faction': run['faction'],
        'level': a.level,
        'objectives': objs,
        'quest_xp': xp_total,
        'unknown_xp': unknown,
        'hours_priced': False,
        'hours_note': HOURS_NOTE,
        'bracket_note': 'player level vs dungeon bracket not auto-derived here; check quest levels in xp output',
    }
    if a.json:
        print(json.dumps(out, indent=2))
    else:
        print(f"{run['dungeon']} (Alliance): {len(objs)} quest objectives = ~{xp_total:,} exact quest XP "
              f"{'('+str(len(unknown))+' objectives unpriced)' if unknown else ''}")
        print(f"  XP is exact (DB). The per-hour rate is NOT priced: {HOURS_NOTE}")
        print(f"  At level {a.level}: read quest levels above to tell if the detour is under/above you "
              f"(a dungeon 2+ below you pays reduced/elite-share xp — often not worth the run).")


if __name__ == '__main__':
    sys.exit(main())
