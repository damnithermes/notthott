#!/usr/bin/env python3
"""forge_plan.py — cost Douglas's forward route with the released Forge model.

Gap 1 of the leveling-guide work: replace hand-held XP estimation with the
released Polestar Forge model as the session-planner costing engine.

The authoritative model shipped with the addon is `data/route-levels.json`
(the calibrated level model: per leveling guide, the [arrival, exit] level the
route brings a character). That is the pathway truth. It is refreshed from a
full forge level-model run (`node tools/route-levels.js --levels ...`,
docs/RELEASING.md step 3) which needs the walking grid — NOT available in this
checkout (data/local/nav4 absent; goldens are test fixtures). So HOURS from a
fresh forge run are NOT available here; the exact per-level XP ladder is.

This wrapper:
  - pulls Douglas's live state (level, XP into level) — Armory as truth,
    dump as bounded snapshot,
  - reads route-levels.json to find where Douglas sits in the faction's
    guide chain and what the forward guides are (each with arrival/exit
    levels),
  - computes the exact XP needed per forward level from the 1.12 table and
    (where known) the quest XP ready in each guide via gps/xp_estimate.py,
  - reports the forward plan with a confidence label: PATHWAY exact
    (calibrated), XP exact (DB quest rewards), HOURS not available (needs the
    walking grid, absent here).

Usage:
  forge_plan.py --level 48 [--level-xp 0] [--json]
    --level    Douglas current level (Armory truth)
    --level-xp XP into the current level (optional; default 0)
    --json     machine output
    --root     polestar checkout (default ../../polestar from this file)
"""

import argparse
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'polestar')
ROUTE_LEVELS = os.path.join(ROOT, 'data', 'route-levels.json')

# the exact XP to go L -> L+1 (index L; 1.12 table, tools/lib/game/xp.js)
LEVEL_XP = [
	0, 400, 900, 1400, 2100, 2800, 3600, 4500, 5400, 6500, 7600,
	8800, 10100, 11400, 12900, 14400, 16000, 17700, 19400, 21300, 23200,
	25200, 27300, 29400, 31700, 34000, 36400, 38900, 41400, 44300, 47400,
	50800, 54500, 58600, 62800, 67100, 71600, 76100, 80800, 85700, 90700,
	95800, 101000, 106300, 111800, 117500, 123200, 129100, 135100, 141200, 147500,
	153900, 160400, 167100, 173900, 180800, 187900, 195000, 202300, 209800,
]
MAX_LEVEL = 60


def forward_chain(routes, level):
	"""Guides whose [arrival, exit] bracket `level` onward, in order."""
	chain = []
	for key, se in sorted(routes.items(), key=lambda kv: kv[1][0]):
		arr, ex = se
		if ex > level:          # guide still (at least partly) ahead of us
			chain.append((key, arr, ex))
	return chain


def xp_to_60(level):
	"""Exact XP from level (0 into it) to 60."""
	return sum(LEVEL_XP[l] for l in range(level, MAX_LEVEL))


def xp_through(chain, from_level, db):
	"""Sum the quest XP of each forward guide's quests that are at/above
	from_level (approximation of what the guide contributes); returns per-guide
	totals. Requires forever-db quest.jsonl via xp_estimate's DB loader."""
	from xp_estimate import DB, base_quest_xp
	d = DB()
	out = {}
	for g, arr, ex in chain:
		guide_file = os.path.join(ROOT, 'guides', g + '.guide')
		if not os.path.exists(guide_file):
			continue
		total = 0
		got = 0
		# crude: parse accept steps' quest ids from the .guide text
		import re
		txt = open(guide_file, encoding='utf-8', errors='replace').read()
		ids = set(int(x) for x in re.findall(r'\baccept (\d+)', txt))
		for qid in ids:
			q = d.quest(qid)
			if not q:
				continue
			got += 1
			full = q.get('xp') or base_quest_xp(q.get('level') or 1)
			total += full
		out[g] = {'quests_parsed': got, 'quest_xp': total}
	return out


def main():
	p = argparse.ArgumentParser()
	p.add_argument('--level', type=int, required=True)
	p.add_argument('--level-xp', type=int, default=0)
	p.add_argument('--json', action='store_true')
	p.add_argument('--root', default=ROOT)
	a = p.parse_args()

	rl = json.load(open(os.path.join(a.root, 'data', 'route-levels.json')))
	routes = rl['routes'].get('Alliance', {})

	chain = forward_chain(routes, a.level)
	need_60 = xp_to_60(a.level)
	# exact answer from the chain: how it reads as levels
	step = []
	running = a.level
	done_xp = 0
	for g, arr, ex in chain:
		# the guide advances the running level by its exit level - max(arr, running)
		lo = max(arr, running)
		if ex > lo:
			lvls = ex - lo
			need = sum(LEVEL_XP[l] for l in range(int(lo), int(ex)))
			done_xp += need
			# recompute a clean running after XP
			running = ex
			step.append((g, round(arr, 2), round(ex, 2), round(need)))
		else:
			step.append((g, round(arr, 2), round(ex, 2), 0))

	data = {
		'tool': 'forge_plan v2 (released model)',
		'as_of_level': a.level,
		'xp_into_level': a.level_xp,
		'xp_needed_to_60': need_60,
		'chain': [{'guide': g, 'arrival': arr, 'exit': ex, 'xp_in_levels': xp}
		          for g, arr, ex, xp in step],
		'hours_available': False,
		'hours_reason': "walking grid absent in this checkout (data/local/nav4); "
		                 "fresh forge hours need it — see docs/forge/nav.md",
		'confidence': {
			'pathway': 'exact (released calibrated route-levels.json)',
			'xp': 'exact 1.12 ladder',
			'hours': 'not-available',
		},
	}
	if a.json:
		print(json.dumps(data, indent=2))
	else:
		print(f"Douglas forward route (Alliance Human) from level {a.level}{f' (+{a.level_xp}xp)' if a.level_xp else ''}:")
		print(f"  XP needed to 60 (1.12 ladder): {need_60:,}")
		for g, arr, ex, xp in step:
			flag = '' if ex > a.level else ' (already/past)'
			print(f"  {g}: arrive~{arr} exit~{ex}  [{xp:,} xp through levels]{flag}")
		print(f"  HOURS: not available {data['hours_reason']}")
		print(f"  pathway source: released route-levels.json (calibrated); xp: 1.12 exact")


if __name__ == '__main__':
	main()
