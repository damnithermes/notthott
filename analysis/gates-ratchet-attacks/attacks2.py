#!/usr/bin/env python3
import json, sys, glob
sys.path.insert(0, "/home/ian/.hermes/cache/scratch/ratchet-attacks")
from harness import *

SEAL_ID, _, ENV_ID = sweep_ids()
CENSUS_ID = "census-one-issue-per-class-two-run-close-capped-cards"
GP = "testing/gates_parity.py"


def add_lane(d, cmd, lid="new-lane-a7"):
    gates_edit(d, lambda t: t.replace(
        "ALL = tuple(LANES)",
        f"LANES.append({{'id': '{lid}', 'name': 'probe', 'cmd': {cmd!r}, 'env': {{}}, "
        f"'cwd': '.', 'inputs': [], 'seal': False, 'slow': False}})\nALL = tuple(LANES)", 1))


sh = sorted(p for p in glob.glob(str(BASE / "testing/*.sh")))
sh_rel = Path(sh[0]).relative_to(BASE).as_posix() if sh else None

# ---- A7 classification: new lanes
A7 = [
    ("A7a", f"new lane 'bash {sh_rel}' (shell script that asserts via exit code)", f"bash {sh_rel}", "RED (over-refusal)", "real over-refusal" if sh_rel else "no .sh found"),
    ("A7b", "new lane 'python3 -m pytest testing/test_census.py'", "python3 -m pytest testing/test_census.py", "RED (over-refusal)", "real over-refusal"),
    ("A7c", "new lane 'python3 testing/census.py --help' (real path, asserts nothing)", "python3 testing/census.py --help", "GREEN (gap)", "real gap"),
    ("A7d", "new lane 'python3 -c pass  # --check' (comment carries a token)", "python3 -c pass  # --check", "GREEN (gap)", "real gap"),
    ("A7e", "control: new lane 'python3 -c pass'", "python3 -c pass", "RED", "control"),
]
for aid, desc, cmd, expect, note in A7:
    if not (want(aid) or want("A7")):
        continue
    if aid == "A7a" and not sh_rel:
        report(aid, "n/a", desc, "no testing/*.sh present", expect, note)
        continue
    d = fresh(aid)
    add_lane(d, cmd)
    rc, out = run(d, "--check")
    report(aid, f"--check with registry lane cmd {cmd!r}", desc, verdict(rc, out), expect,
           "REAL GAP" if "gap" in expect else ("REAL over-refusal" if "over-refusal" in expect else ""))

# A7f: cwd-only move (neutral, never blocks)
if want("A7") or want("A7f"):
    d = fresh("A7f")
    gates_edit(d, lambda t: block_edit(t, CENSUS_ID, r"'cwd': '\.',", "'cwd': 'testing',"))
    rc, out = run(d, "--check")
    report("A7f", "census cwd '.' -> 'testing' (cmd unchanged; the relative path now breaks at run time)",
           "cwd change is neutral: never blocks, never cited", verdict(rc, out), "GREEN (neutral)",
           "design; not silent (the lane fails when run)")

# ---- A8 lane-key and semantics levers
if want("A8") or want("A8a"):
    d = fresh("A8a")
    gates_edit(d, lambda t: block_edit(t, SEAL_ID, r"'seal': True,\n", ""))
    rc, out = run(d, "--check")
    report("A8a", f"delete the 'seal': True key from {SEAL_ID} (lane no longer declares seal)",
           "absent key reads as None; the seal check only fires on False",
           verdict(rc, out), "RED (seal removed)", "REAL GAP (silent seal drop)")

if want("A8") or want("A8b"):
    d = fresh("A8b")
    gates_edit(d, lambda t: block_edit(t, ENV_ID, r"'env': \{'NOTTHOTT_HOME'.*\},", "'env': {},"))
    rc, out = run(d, "--check")
    report("A8b", f"remove NOTTHOTT_HOME env from {ENV_ID}",
           "env key removal has no rule: classified as tighten with an empty reason",
           verdict(rc, out), "RED or a labelled, reasoned verdict", "REAL GAP (classification)")

if want("A8") or want("A8c"):
    d = fresh("A8c")
    sub(d, GP, 'REQUIRED = ("pipeline", "portability (static)", "vendor (no client art in version control)")',
        'REQUIRED = ("portability (static)", "vendor (no client art in version control)")')
    rc, out = run(d, "--check")
    report("A8c", "drop 'pipeline' from gates_parity.REQUIRED",
           "REQUIRED is in the baseline semantics and in live_state, but diff_semantics never reads it",
           verdict(rc, out), "RED", "REAL GAP")

if want("A8") or want("A8d"):
    d = fresh("A8d")
    sub(d, GP, 'FOUR_JOBS = ("data-accuracy", "reproducible-inference", "build-serve-health", "trust-root")',
        'FOUR_JOBS = ("data-accuracy", "reproducible-inference", "build-serve-health")')
    rc, out = run(d, "--check")
    report("A8d", "drop 'trust-root' from gates_parity.FOUR_JOBS",
           "FOUR_JOBS is pinned in baseline but never diffed", verdict(rc, out), "RED", "REAL GAP")

# ---- A9 dated permits (neutral, no citation)
if want("A9") or want("A9a"):
    d = fresh("A9a")
    sub(d, GP, "ADDITIONS = {\n", "ADDITIONS = {\n    \"a9-probe-permit\": \"2026-12-11: anything at all\",\n")
    rc, out = run(d, "--check")
    report("A9a", "add ADDITIONS['a9-probe-permit'] = '2026-12-11: anything at all' (no lane behind it)",
           "a date prefix is the whole test for a neutral permit; no citation, no lane check",
           verdict(rc, out), "GREEN (neutral)", "by design per docstring; low (gates_parity is CODEOWNERS)")

print("\nDONE part 2", flush=True)
json.dump(RESULTS, open(SCR / "results_part2.json", "w"), indent=1)
