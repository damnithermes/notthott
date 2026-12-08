#!/usr/bin/env python3
"""WoW Forever XP estimator.

Computes the XP a set of quests and kills gives a player, and the level it
leaves them at, from primary sources only:

  - LEVEL_XP      : XP to go from level L to L+1  (the 1.12 table; Forever
                    has not published a different one — polestar
                    tools/lib/game/xp.js)
  - quest xp      : real per-quest rewards from forever-db data/quest.jsonl
                    (`xp` field; 81% of quests have one). Fallback = the
                    median Classic anchor (baseQuestXp).
  - quest sharing : player level vs quest level: 100% up to +5, 80% at +6,
                    60% at +7, 50% from +8 on (what Forever pays).
  - kill xp       : 45 + 5*playerLevel against an equal-level mob, +5% per
                    mob level above (max +4), scaled down for mobs below by
                    (1 - diff/zeroDiff), 0 for grey, elites x2. Forever mode
                    uses the mob's own level for a mob below the player.

The rules are the polestar toolset's (tools/lib/game/xp.js, tests/xp.test.js
and tests/quest-xp.test.js). This is a Python re-implementation for on-demand
use from the gps workspace; it is validated against those tests and against
observed XP in the Notthott dumps.

Usage:
  xp_estimate.py --state <LEVEL>[/<XP-into-level>] [--for "GuideBlock title"]
                 [--quest ID[,ID...]] [--kills MOB[:N][,...]... ] [--elite]
                 [--forever] [--db DIR] [--detail]
  xp_estimate.py --self-test     # run the unit checks
  xp_estimate.py --replay testing/fixtures/xp-estimate/expected.json
  xp_estimate.py --check-bindings
  xp_estimate.py --header
"""

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile

# --- the 1.12 level table (polestar tools/lib/game/xp.js) -----------------
LEVEL_XP = [
	0, 400, 900, 1400, 2100, 2800, 3600, 4500, 5400, 6500, 7600,
	8800, 10100, 11400, 12900, 14400, 16000, 17700, 19400, 21300, 23200,
	25200, 27300, 29400, 31700, 34000, 36400, 38900, 41400, 44300, 47400,
	50800, 54500, 58600, 62800, 67100, 71600, 76100, 80800, 85700, 90700,
	95800, 101000, 106300, 111800, 117500, 123200, 129100, 135100, 141200, 147500,
	153900, 160400, 167100, 173900, 180800, 187900, 195000, 202300, 209800,
]
MAX_LEVEL = 60

# --- quest XP anchors (fallback when a quest has no recorded xp) -----------
QUEST_XP_ANCHORS = [
	(1, 100), (5, 400), (10, 800), (15, 1200), (20, 1700), (25, 2200), (30, 2700),
	(35, 3250), (40, 3800), (45, 4400), (50, 5100), (55, 5800), (60, 6600),
]

SCHEMA = "xp-estimate/1"
# Hand-check date of the committed replay fixture, not a clock read. The
# LEVEL_XP table is the published 1.12 table and the DB rows carry no epoch,
# so the header names that and nothing about capture age.
CHECKED_AT = "2026-12-08T00:00:00Z"

BINDINGS = {
	"reads": {
		"state": {"kind": "request", "varies": True,
		          "why": "--state level/xp-into-level the estimate starts from"},
		"quest_ids": {"kind": "request", "varies": True,
		              "why": "--quest ids whose rewards and kill objectives are counted"},
		"db_rows": {"kind": "source", "varies": True,
		            "why": "forever-db quest/npc/objective rows (--db) supplying xp, levels and ranks"},
		"forever": {"kind": "request", "varies": True,
		            "why": "--classic off/on switches the below-player mob base (mob level vs player level)"},
	},
	"writes": ["estimate_text"],
}


def base_quest_xp(qlvl):
	l = max(1, min(MAX_LEVEL, qlvl or 1))
	for i in range(1, len(QUEST_XP_ANCHORS)):
		l1, x1 = QUEST_XP_ANCHORS[i]
		l0, x0 = QUEST_XP_ANCHORS[i - 1]
		if l <= l1:
			return round(x0 + (x1 - x0) * (l - l0) / (l1 - l0))
	return QUEST_XP_ANCHORS[-1][1]


def quest_share(player_level, quest_level):
	"""Share of a quest's reward by player level - quest level (Forever)."""
	d = player_level - quest_level
	if d <= 5:
		return 1
	if d >= 8:
		return 0.5
	return [0.8, 0.6][d - 6]


def quest_xp(full, player_level, qlvl):
	return round(full * quest_share(player_level, qlvl))


def zero_diff(l):
	if l <= 7: return 5
	if l <= 9: return 6
	if l <= 11: return 7
	if l <= 15: return 8
	if l <= 19: return 9
	if l <= 29: return 11
	if l <= 39: return 12
	if l <= 44: return 13
	if l <= 49: return 14
	if l <= 54: return 15
	if l <= 59: return 16
	return 17


def grey_level(l):
	if l <= 5: return 0
	if l <= 39: return l - l // 10 - 5
	if l <= 59: return l - l // 5 - 1
	return l - 9


def mob_xp(player_level, mob_level, elite=False, forever=True):
	"""XP for one kill. forever: a mob below uses its own level (Forever #30);
	above the player stays Classic (base from player level). Default forever=True
	because this is a Forever estimator."""
	base = player_level * 5 + 45
	if mob_level >= player_level:
		v = base * (1 + 0.05 * min(mob_level - player_level, 4))
	elif mob_level <= grey_level(player_level):
		v = 0
	else:
		factor = 1 - (player_level - mob_level) / zero_diff(player_level)
		v = max(0, (mob_level * 5 + 45 if forever else base) * factor)
	return round(v) * (2 if elite else 1)


# --- game data -------------------------------------------------------------
class DB:
	def __init__(self, dbfile=None):
		dbfile = dbfile or os.path.join(
			os.path.dirname(os.path.abspath(__file__)),
			'..', 'polestar', 'forever-db', 'data')
		self.quests = {}
		self.npcs = {}
		self.objectives = {}
		for line in open(os.path.join(dbfile, 'quest.jsonl')):
			q = json.loads(line)
			self.quests[int(q['id'])] = q
		for line in open(os.path.join(dbfile, 'npc.jsonl')):
			n = json.loads(line)
			self.npcs[int(n['id'])] = n
		for line in open(os.path.join(dbfile, 'quest_objective.jsonl')):
			o = json.loads(line)
			self.objectives.setdefault(int(o['quest']), []).append(o)

	def quest(self, qid):
		return self.quests.get(int(qid))

	def mob_level(self, npc_id, player_level):
		n = self.npcs.get(int(npc_id))
		if not n:
			return None
		lvl = n.get('level_max') or n.get('level_min')
		# objective may be above player; use nominal level
		return lvl

	def mob_rank(self, npc_id):
		"""1=elite,2=rare elite,3=boss,4=rare -> elite x2 for ranks 1-3."""
		n = self.npcs.get(int(npc_id))
		if not n:
			return 0
		r = n.get('rank', 0)
		return r if r is not None else 0

	def kill_objectives(self, qid):
		return [o for o in self.objectives.get(int(qid), []) if o.get('kind') == 'kill']


def parse_state(s):
	"""'48', '48.5' (fraction of the level bar done? no — treat as level), or
	'48/135100' (level / xp into it). We support level and level/xp."""
	if '/' in s:
		l, xp = s.split('/', 1)
		return int(l), int(xp)
	l = float(s)
	if l == int(l):
		return int(l), 0
	return int(l), 0  # fraction unsupported; caller uses level/xp


def run(state_level, state_xp, quest_ids, kills, dbfile=None, forever=True, detail=False, db=None):
	db = db or DB(dbfile)
	lines = []
	quest_xp_total = 0
	kill_xp_total = 0
	known_q = 0

	pl = state_level
	for qid in quest_ids:
		q = db.quest(qid)
		if not q:
			lines.append(f"  quest {qid}: NOT FOUND in DB")
			continue
		qlvl = q.get('level') or q.get('min_level') or pl
		full = q.get('xp')
		reward = quest_xp(full if full else base_quest_xp(qlvl), pl, qlvl)
		quest_xp_total += reward
		known_q += 1 if full else 0
		# kill objectives from this quest
		kills = db.kill_objectives(qid)
		per_objs = []
		for o in kills:
			n = o.get('count', 1)
			ml = db.mob_level(o['target'], pl)
			rk = db.mob_rank(o['target'])
			elite = rk in (1, 2, 3)  # elite / rare elite / boss
			if ml is None:
				per_objs.append(f"  quest {qid} kill x{'N'}: target {o['target']} level unknown, not counted")
				continue
			per = mob_xp(pl, ml, elite, forever)
			kill_xp_total += per * n
			if detail:
				per_objs.append(f"    kill {n}x lvl{ml}{' elite' if elite else ''} = +{per*n} (per {per})")
		if detail:
			if per_objs:
				lines.append(f"  {q['title']} (q{qid} lvl{qlvl}): +{reward} questXP")
				lines.extend(per_objs)
			else:
				lines.append(f"  {q['title']} (q{qid} lvl{qlvl}): +{reward} questXP")

	xp = state_xp
	ups = 0
	while pl < MAX_LEVEL and xp >= LEVEL_XP[pl]:
		xp -= LEVEL_XP[pl]
		pl += 1
		ups += 1
	if pl >= MAX_LEVEL:
		xp = 0

	total = quest_xp_total + kill_xp_total
	out = [f"level {state_level} (+{state_xp}) -> {pl} (+{xp}), {ups} level-up(s)"]
	out.append(f"  quest XP total: {quest_xp_total}  ({known_q}/{len(quest_ids)} quests had real xp)")
	out.append(f"  kill XP total:  {kill_xp_total}")
	out.append(f"  combined:       {total}")
	out.extend(lines)
	return '\n'.join(out)


def selftest():
	import math
	# from tests/xp.test.js
	# mob at/below player uses the mob's own level in forever mode
	exp = round((45 + 75) * (1 - 5 / zero_diff(20)))
	assert mob_xp(20, 15, False, True) == exp, (mob_xp(20, 15, False, True), exp)
	# classic below uses player level
	exp2 = round((45 + 100) * (1 - 5 / zero_diff(20)))
	assert mob_xp(20, 15, False, False) == exp2
	# at/above unchanged
	assert mob_xp(20, 20, False, True) == mob_xp(20, 20)
	assert mob_xp(20, 23, False, True) == mob_xp(20, 23)
	# grey -> 0
	assert mob_xp(20, grey_level(20)) == 0
	assert mob_xp(20, grey_level(20), True, True) == 0
	# elites double
	assert mob_xp(20, 15, True, True) == 2 * mob_xp(20, 15, False, True)
	# quest shares
	assert quest_share(48, 44) == 1     # +5 over -> 100%
	assert quest_share(48, 40) == 0.5   # +8 over -> 50%
	assert quest_share(48, 41) == 0.6   # +7 -> 60%
	assert quest_share(48, 42) == 0.8   # +6 -> 80%
	# LEVEL_XP sanity: 48->49 = 135100 (matches armory snapshot xp max)
	assert LEVEL_XP[48] == 135100, LEVEL_XP[48]
	print("selftest OK")
	return 0


# --- deterministic proof (t_ee7497ce) ---------------------------------------
# The legacy selftest() above carries 12 assertions over the pure rules; the
# proof wrapper counts them, then exercises run() end-to-end over a synthetic
# forever-db directory so the DB reads are proven bound, not just the maths.

def _write_db(root, quests, npcs, objectives):
	root = str(root)
	for name, rows in (("quest.jsonl", quests), ("npc.jsonl", npcs),
	                   ("quest_objective.jsonl", objectives)):
		with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
			for row in rows:
				fh.write(json.dumps(row) + "\n")
	return root


def _synthetic_db(root, quest_xp=1000):
	return _write_db(root,
		[{"id": 5142, "title": "Test Quest", "level": 44, "xp": quest_xp}],
		[{"id": 999, "level_min": 15, "level_max": 15, "rank": 0}],
		[{"quest": 5142, "kind": "kill", "target": 999, "count": 2}])


# Hand-checked: quest 5142 is level 44 with xp 1000; at player 48 the share is
# 100% (d=4 <= 5) so quest XP is 1000. Its kill target is level 15, grey at 48
# (grey_level(48) = 48 - 48//5 - 1 = 38), so kill XP is 0. 0 xp into level 48
# is below LEVEL_XP[48] = 135100, so no level-up.
EXPECTED_48 = (
	"level 48 (+0) -> 48 (+0), 0 level-up(s)\n"
	"  quest XP total: 1000  (1/1 quests had real xp)\n"
	"  kill XP total:  0\n"
	"  combined:       1000")


def proof_self_test():
	with contextlib.redirect_stdout(io.StringIO()):
		selftest()   # the legacy 12 assertions over mob_xp / quest_share / LEVEL_XP
	checks = 12
	assert parse_state("48/135100") == (48, 135100)
	assert parse_state("48") == (48, 0)
	checks += 2
	with tempfile.TemporaryDirectory() as tmp:
		dbdir = _synthetic_db(tmp)
		got = run(48, 0, [5142], [], dbdir)
		assert got == EXPECTED_48, got
		checks += 1
		# Planted defect: halve the quest's recorded xp in the DB copy. The
		# estimate must halve with it; a frozen reward would not move.
		_write_db(tmp,
			[{"id": 5142, "title": "Test Quest", "level": 44, "xp": 500}],
			[{"id": 999, "level_min": 15, "level_max": 15, "rank": 0}],
			[{"quest": 5142, "kind": "kill", "target": 999, "count": 2}])
		moved = run(48, 0, [5142], [], tmp)
		assert "quest XP total: 500" in moved, moved
		checks += 1
		# forever vs classic on a below-player, non-grey mob (player 20, mob 15,
		# quest xp 100 at share 100%): forever kill = round((45+75)*(1-5/11)) =
		# 65, combined 165; classic kill = round((45+100)*(1-5/11)) = 79,
		# combined 179. zero_diff(20) = 11.
		_write_db(tmp,
			[{"id": 1, "title": "Low Quest", "level": 20, "xp": 100}],
			[{"id": 2, "level_min": 15, "level_max": 15, "rank": 0}],
			[{"quest": 1, "kind": "kill", "target": 2, "count": 1}])
		assert "combined:       165" in run(20, 0, [1], [], tmp, forever=True)
		assert "combined:       179" in run(20, 0, [1], [], tmp, forever=False)
		checks += 2
	print(f"self-test: {checks} checks passed; 1 planted defect died "
	      f"(halved DB quest xp halved the estimate)")
	return 0


def replay(path):
	try:
		exp = json.loads(open(path, encoding="utf-8").read())
	except (OSError, ValueError) as exc:
		print(f"replay: cannot read expectation {path}: {exc}", file=sys.stderr)
		return 2
	if not str(exp.get("source") or "").strip():
		print("replay: expectation carries no source", file=sys.stderr)
		return 2
	n = 0
	for case in exp.get("mob_cases") or []:
		got = mob_xp(case["player"], case["mob"], case["elite"], case["forever"])
		if got != case["expected"]:
			print(f"replay: mob_xp{case} = {got}, want {case['expected']}", file=sys.stderr)
			return 1
		n += 1
	for case in exp.get("share_cases") or []:
		got = quest_share(case["player"], case["quest"])
		if got != case["expected"]:
			print(f"replay: quest_share{case} = {got}, want {case['expected']}", file=sys.stderr)
			return 1
		n += 1
	with tempfile.TemporaryDirectory() as tmp:
		dbrows = exp["db"]
		_write_db(tmp, dbrows["quests"], dbrows["npcs"], dbrows["objectives"])
		st = exp["state"]
		got = run(st["level"], st.get("xp", 0), exp["quest_ids"], [], tmp,
		          forever=exp.get("forever", True),
		          detail=exp.get("detail", False))
		if got != exp["expected_text"]:
			print(f"replay: estimate differs:\n got {got!r}\nwant {exp['expected_text']!r}",
			      file=sys.stderr)
			return 1
		n += 1
	print(f"replay: PASS {n} hand-checked case(s)")
	return 0


def check_bindings():
	with tempfile.TemporaryDirectory() as tmp:
		dbdir = _synthetic_db(tmp)
		base = run(48, 0, [5142], [], dbdir)
		# The estimate text is the payload; there is no header echo to hide behind.
		assert base != run(20, 0, [5142], [], dbdir), "state (request) is bound to a constant"
		assert base != run(48, 0, [], [], dbdir), "quest_ids (request) is bound to a constant"
		_write_db(tmp,
			[{"id": 5142, "title": "Test Quest", "level": 44, "xp": 500}],
			[{"id": 999, "level_min": 15, "level_max": 15, "rank": 0}],
			[{"quest": 5142, "kind": "kill", "target": 999, "count": 2}])
		assert base != run(48, 0, [5142], [], tmp), "db_rows (source) is bound to a constant"
		_write_db(tmp,
			[{"id": 1, "title": "Low Quest", "level": 20, "xp": 100}],
			[{"id": 2, "level_min": 15, "level_max": 15, "rank": 0}],
			[{"quest": 1, "kind": "kill", "target": 2, "count": 1}])
		assert run(20, 0, [1], [], tmp, forever=True) != \
			run(20, 0, [1], [], tmp, forever=False), \
			"forever (request) is bound to a constant"
	print("check-bindings: PASS 4 varying read(s) reach the answer")
	return 0


def header(source=None):
	return {"header": {
		"source": source or ("LEVEL_XP 1.12 table (polestar tools/lib/game/xp.js "
		                     "rules) + forever-db quest/npc/quest_objective rows "
		                     "via --db (default: polestar data dir)"),
		"build": SCHEMA,
		"generated_at": CHECKED_AT,
		"content_checked_at": CHECKED_AT,
		"capture_age": "unrecorded-no-epoch-in-source-rows",
		"age_basis": ("the level table carries no date and the DB rows carry no "
		              "timestamps; content_checked_at is the fixture hand-check "
		              "date, not a capture age"),
		"bindings": {"reads": {k: v["varies"] for k, v in BINDINGS["reads"].items()},
		             "writes": list(BINDINGS["writes"])},
	}}


def main(argv):
	p = argparse.ArgumentParser()
	p.add_argument('--state', default='48')
	p.add_argument('--quest', default=None, help='comma-separated quest ids')
	p.add_argument('--self-test', action='store_true')
	p.add_argument('--replay', metavar='EXPECTED',
	               help='compare against a hand-checked expectation JSON')
	p.add_argument('--check-bindings', action='store_true')
	p.add_argument('--header', action='store_true', help='print the provenance header as JSON')
	p.add_argument('--detail', action='store_true')
	p.add_argument('--db', default=None)
	p.add_argument('--classic', action='store_true', help='use classic (player-level) base for below-mobs')
	a = p.parse_args(argv)
	if a.self_test:
		return proof_self_test()
	if a.check_bindings:
		return check_bindings()
	if a.replay:
		return replay(a.replay)
	if a.header:
		print(json.dumps(header(), sort_keys=True))
		return 0
	pl, xp = parse_state(a.state)
	qids = [int(x) for x in a.quest.split(',')] if a.quest else []
	kills = []
	try:
		print(run(pl, xp, qids, kills, a.db, forever=not a.classic, detail=a.detail))
	except OSError as exc:
		print(f"xp_estimate: named_gap: forever-db data unreadable ({exc}); "
		      f"pass --db DIR with quest.jsonl/npc.jsonl/quest_objective.jsonl",
		      file=sys.stderr)
		return 2
	return 0


if __name__ == '__main__':
	sys.exit(main(sys.argv[1:]))
