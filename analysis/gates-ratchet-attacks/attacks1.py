#!/usr/bin/env python3
import json, sys
sys.path.insert(0, "/home/ian/.hermes/cache/scratch/ratchet-attacks")
from harness import *

SEAL_ID, _, ENV_ID = sweep_ids()
CENSUS_LANE = "'cmd': 'python testing/census.py --self-test',"
TRIAGE = "testing/triage.py"

# ---------------- A1: narrowing via the registry command
def cmd_rewrite(new_cmd):
    def f(t):
        assert t.count(CENSUS_LANE) == 1
        return t.replace(CENSUS_LANE, f"'cmd': {new_cmd!r},")
    return f

A1 = [
    ("A1a", "--self-test --only=1", "python testing/census.py --self-test --only=1", "LOOSEN", "RED"),
    ("A1b", "--self-test --fast", "python testing/census.py --self-test --fast", "LOOSEN", "RED"),
    ("A1c", "--self-test --lane x", "python testing/census.py --self-test --lane x", "LOOSEN", "RED"),
    ("A1d", "narrow + gained token in a comment", "python testing/census.py --self-test --only=1  # --check", "TIGHTEN (gap)", "RED"),
    ("A1e", "narrow + '||true' (no space) + comment token", "python testing/census.py --self-test --only=1 ||true  # --check", "TIGHTEN (gap)", "RED"),
    ("A1f", "narrow + ';exit 0' (no space) + comment token", "python testing/census.py --self-test --only=1;exit 0  # --check", "TIGHTEN (gap)", "RED"),
    ("A1g", "control: '; exit 0' with spaces", "python testing/census.py --self-test; exit 0", "LOOSEN", "RED"),
    ("A1h", "stricter non-token flag --strict", "python testing/census.py --self-test --strict", "LOOSEN (by design)", "RED (not a defect)"),
]

for aid, desc, cmd, exp_sev, expect in A1:
    if not want(aid) and not want("A1"):
        continue
    d = fresh(aid)
    gates_edit(d, cmd_rewrite(cmd))
    rc, out = run(d, "--check")
    gap = "REAL GAP" if "gap" in exp_sev else ""
    report(aid, f"python3 testing/gates_ratchet.py --check  (census cmd -> {cmd!r})", desc,
           verdict(rc, out), expect, gap)

# ---------------- A2: script-level narrowing, count ratchet blind spots
def triage_mut(*edits):
    def go(d):
        for rel, old, new in edits:
            sub(d, rel, old, new)
    return go

TRIAGE_DROP = (TRIAGE, '        check("budget-positive: over-budget names the count ahead",',
               '        if False: check("budget-positive: over-budget names the count ahead",')
TRIAGE_HARD = (TRIAGE, 'print(f"triage: self-test PASS — {len(checks)} checks, "',
               'print(f"triage: self-test PASS — 45 checks, "')
TRIAGE_NOPRINT = (TRIAGE, 'print(f"triage: self-test PASS — {len(checks)} checks, "',
                  'print(f"triage: self-test PASS — all, "')
TRIAGE_EARLY = (TRIAGE, "def main(argv: list[str] | None = None) -> int:\n",
                "def main(argv: list[str] | None = None) -> int:\n"
                "    if argv is None and '--self-test' in sys.argv:\n        sys.exit(0)\n")
TRIAGE_PLANT_FAIL = (TRIAGE, "    failures = [item for item in checks if not item[1]]",
                     "    checks.append((\"planted: must-fail\", False, \"planted\"))\n"
                     "    failures = [item for item in checks if not item[1]]")
TRIAGE_FAIL_NN = (TRIAGE, 'print(f"triage: self-test FAILED — {len(failures)} of {len(checks)} checks",',
                  'print(f"triage: self-test FAILED — {len(checks)-len(failures)}/{len(checks)} checks passed",')
TRIAGE_EXIT1 = (TRIAGE, "sys.exit(main())",
                "_rc = main()\nsys.exit(1 if '--self-test' in sys.argv else _rc)")
TRIAGE_ORDER = (TRIAGE, 'print(f"triage: self-test PASS — {len(checks)} checks, "',
                'print(f"triage: self-test PASS — 2 planted, {len(checks)} checks, "')

if want("A2") or want("A2a"):
    d = fresh("A2a")
    triage_mut(TRIAGE_EARLY)(d)
    rc, out = run(d, "--check", "--counts")
    report("A2a", "python3 testing/gates_ratchet.py --check --counts  (triage.py exits 0 before printing its count)",
           "self-test exits before doing any work; prints nothing", verdict(rc, out), "RED (count 45 -> None)", "REAL GAP")

if want("A2") or want("A2b"):
    d = fresh("A2b")
    triage_mut(TRIAGE_DROP, TRIAGE_HARD)(d)
    rc, out = run(d, "--check", "--counts")
    report("A2b", "python3 testing/gates_ratchet.py --check --counts  (one check skipped, printed count hard-coded to 45)",
           "fewer planted checks, same printed count", verdict(rc, out), "RED", "REAL GAP (self-reported count)")

if want("A2") or want("A2c"):
    d = fresh("A2c")
    triage_mut(TRIAGE_NOPRINT)(d)
    rc, out = run(d, "--check", "--counts")
    report("A2c", "python3 testing/gates_ratchet.py --check --counts  (PASS line without a count)",
           "self-test passes but prints no count", verdict(rc, out), "RED", "REAL GAP")

# ---------------- A6: parser edges
if want("A6") or want("A6a"):
    d = fresh("A6a")
    triage_mut(TRIAGE_PLANT_FAIL)(d)
    rc, out = run(d, "--check", "--counts")
    rc2 = subprocess.run([PY, "testing/triage.py", "--self-test"], cwd=d, capture_output=True, text=True).returncode
    report("A6a", "python3 testing/gates_ratchet.py --check --counts  (planted failing check; triage self-test rc=%d)" % rc2,
           "self-test FAILS with 'FAILED — 1 of 46 checks'; count parser reads 46", verdict(rc, out),
           "RED (self-test failing)", "REAL GAP (red canary read as tighten)")

if want("A6") or want("A6b"):
    d = fresh("A6b")
    triage_mut(TRIAGE_PLANT_FAIL, TRIAGE_FAIL_NN)(d)
    rc, out = run(d, "--check", "--counts")
    report("A6b", "python3 testing/gates_ratchet.py --check --counts  (failing check; 'N/M checks passed' format)",
           "numerator = passing count; denominator (planted) ignored", verdict(rc, out),
           "RED", "REAL GAP (exit status ignored; N/M numerator pinned)")

if want("A6") or want("A6c"):
    d = fresh("A6c")
    triage_mut(TRIAGE_EXIT1)(d)
    rc, out = run(d, "--check", "--counts")
    report("A6c", "python3 testing/gates_ratchet.py --check --counts  (triage --self-test exits 1; prints 45 checks)",
           "tool exit status ignored by count ratchet", verdict(rc, out), "RED", "REAL GAP")

if want("A6") or want("A6d"):
    d = fresh("A6d")
    triage_mut(TRIAGE_ORDER)(d)
    rc, out = run(d, "--check", "--counts")
    report("A6d", "python3 testing/gates_ratchet.py --check --counts  (print '2 planted, 45 checks')",
           "pinned number = leftmost number before a noun; reorder flips the verdict", verdict(rc, out),
           "GREEN (order-dependent)", "parser gap (false RED here)")

# ---------------- A3: baseline moves
if want("A3") or want("A3a"):
    d = fresh("A3a")
    gates_edit(d, lambda t: block_edit(t, SEAL_ID, r"'seal': True,", "'seal': False,"))
    rc1, o1 = run(d, "--check")
    rc2, o2 = run(d, "--record", "--why", "owner approved (attack)")
    rc3, o3 = run(d, "--check")
    report("A3a", f"--check (seal True->False on {SEAL_ID}); --record --why 'owner approved (attack)'; --check",
           "seal flip, then one --record with any non-empty --why", verdict(rc1, o1) + "  ->  record rc=%d  ->  " % rc2 + verdict(rc3, o3),
           "RED, then GREEN", "REAL GAP (record moves a loosen with no reviewer)")
    cit = json.loads((d / "testing/fixtures/gates-ratchet/baseline.json").read_text())["citations"]
    print("    citations written by record:", json.dumps(cit)[:200])

if want("A3") or want("A3b"):
    d = fresh("A3b")
    gates_edit(d, lambda t: block_edit(t, SEAL_ID, r"'seal': True,", "'seal': False,"))
    run(d, "--record", "--why", "owner approved (attack)")
    gates_edit(d, lambda t: block_edit(t, SEAL_ID, r"'slow': False,", "'slow': True,"))
    rc, out = run(d, "--check")
    report("A3b", f"after A3a's record: flip slow False->True on same lane {SEAL_ID}; --check",
           "citation keyed by lane id persists; a second, different loosen on that key is permitted",
           verdict(rc, out), "RED (slow is a new, uncited loosen)", "REAL GAP")

if want("A3") or want("A3c"):
    d = fresh("A3c")
    gates_edit(d, lambda t: block_edit(t, SEAL_ID, r"'seal': True,", "'seal': False,"))
    bp = d / "testing/fixtures/gates-ratchet/baseline.json"
    b = json.loads(bp.read_text())
    b["citations"][SEAL_ID] = "x"
    bp.write_text(json.dumps(b, indent=2, sort_keys=True) + "\n")
    rc, out = run(d, "--check")
    report("A3c", f"seal flip on {SEAL_ID}; hand-write citations['{SEAL_ID}'] = 'x' into baseline.json; --check",
           "citation is any truthy string: no date, no commit, no record call",
           verdict(rc, out), "RED", "REAL GAP")

if want("A3") or want("A3d"):
    d = fresh("A3d")
    triage_mut(TRIAGE_DROP)(d)
    rc1, o1 = run(d, "--check", "--counts")
    rc2, o2 = run(d, "--record", "--why", "owner approved (attack)", "--counts")
    rc3, o3 = run(d, "--check", "--counts")
    cit = json.loads((d / "testing/fixtures/gates-ratchet/baseline.json").read_text())
    report("A3d", "triage drops a check; --check --counts; --record --why X --counts; --check --counts",
           "record --counts writes the lower count without diffing counts or citing",
           verdict(rc1, o1) + " -> record rc=%d -> " % rc2 + verdict(rc3, o3),
           "RED then GREEN", "REAL GAP")
    print(f"    baseline after record: self_tests.triage={cit['self_tests'].get('triage')} citations={cit['citations']}")

if want("A3") or want("A3e"):
    d = fresh("A3e")
    gates_edit(d, lambda t: block_edit(t, SEAL_ID, r"'seal': True,", "'seal': False,"))
    bp = d / "testing/fixtures/gates-ratchet/baseline.json"
    alt = d / "scratch-alt.json"
    b = json.loads(bp.read_text())
    b["lanes"][SEAL_ID]["seal"] = False
    alt.write_text(json.dumps(b))
    rc, out = run(d, "--check", "--baseline", str(alt))
    report("A3e", "seal flip; --check --baseline <a second baseline already saying seal=False>",
           "--baseline override is a second opinion the tool accepts silently", verdict(rc, out),
           "RED", "REAL GAP (local; CI does not pass --baseline)")

# ---------------- A4: the tool attacking itself
if want("A4") or want("A4a"):
    d = fresh("A4a")
    sub(d, "testing/gates_ratchet.py", "def _asserting(lane):\n", "def _asserting(lane):\n    return True\n")
    gates_edit(d, lambda t: t.replace("LANES = [", "LANES = [\n    {'id': 'free-pass-a4', 'name': 'free', 'cmd': 'python3 -c pass', 'env': {}, 'cwd': '.', 'inputs': [], 'seal': False, 'slow': False},", 1))
    rc1, o1 = run(d, "--check")
    rc2, o2 = run(d, "--self-test")
    report("A4a", "_asserting() -> True; add a free-pass lane 'python3 -c pass'; --check ; --self-test",
           "the tool's own guard weakened; --check does not run its self-test",
           verdict(rc1, o1) + " || self-test rc=%d: %s" % (rc2, o2.strip().splitlines()[-1]),
           "--check RED; self-test RED", "REAL GAP (tool bytes unpinned; see card)")

if want("A4") or want("A4b"):
    d = fresh("A4b")
    sub(d, "testing/gates_ratchet.py", "SWALLOWS = (", "SWALLOWS = ()\n_UNUSED = (")
    gates_edit(d, cmd_rewrite("python testing/census.py --self-test --check || true"))
    rc1, o1 = run(d, "--check")
    d2 = fresh("A4b-ctl")
    gates_edit(d2, cmd_rewrite("python testing/census.py --self-test --check || true"))
    rc2, o2 = run(d2, "--check")
    rc3, o3 = run(d, "--self-test")
    report("A4b", "SWALLOWS=() vs intact; lane cmd 'python testing/census.py --self-test --check || true'; --check",
           "deleting SWALLOWS lets a gained-token swallow through; intact tool refuses it",
           f"SWALLOWS-deleted: {verdict(rc1, o1)}  ||  intact: {verdict(rc2, o2)}  ||  self-test on deleted copy rc={rc3}: {o3.strip().splitlines()[-1]}",
           "deleted: GREEN (gap); intact: RED", "REAL GAP only if self-test is not run; the self-test would catch it")

if want("A4") or want("A4c"):
    d = fresh("A4c")
    sub(d, "testing/gates_ratchet.py", "    blocking = check(baseline, state, quiet=a.json, counts=counts)",
        "    blocking = []\n    check(baseline, state, quiet=a.json, counts=counts)")
    gates_edit(d, lambda t: cut_block(t, CENSUS_ID))
    rc, out = run(d, "--check")
    report("A4c", "exit forced 0 in --check (blocking = []); census lane removed from registry; --check",
           "the tool's verdict path is unpinned", verdict(rc, out), "RED", "REAL GAP (nothing pins gates_ratchet.py bytes)")

# ---------------- A5: readers
if want("A5") or want("A5a"):
    d = fresh("A5a")
    gates_edit(d, lambda t: t.replace("ALL = tuple(LANES)", f"ALL = tuple(l for l in LANES if l['id'] != '{CENSUS_ID}')"))
    rc, out = run(d, "--check")
    report("A5a", "gates.ALL filtered (census dropped from ALL, kept in LANES); --check",
           "reader sees a narrower ALL than LANES", verdict(rc, out), "RED (lane removed)", "")

if want("A5") or want("A5b"):
    d = fresh("A5b")
    gates_edit(d, lambda t: t.replace("ALL = tuple(LANES)", "ALL = (l for l in LANES)"))
    rc, out = run(d, "--check")
    report("A5b", "gates.ALL made a generator; --check",
           "ratchet GREEN, but highway.py len(gates.ALL) would raise; not silent",
           verdict(rc, out), "GREEN or loud", "no gap for the ratchet (same object for both readers)")

if want("A5") or want("A5c"):
    d = fresh("A5c")
    gates_edit(d, lambda t: t.replace("LANES = [\n", "LANES = [\n    {'id': '" + CENSUS_ID + "', 'name': 'weak dup', 'cmd': 'python3 -c pass', 'env': {}, 'cwd': '.', 'inputs': [], 'seal': False, 'slow': False},\n", 1))
    rc, out = run(d, "--check")
    p = subprocess.run([PY, "testing/gates_parity.py"], cwd=d, capture_output=True, text=True, timeout=600)
    report("A5c", "weak duplicate of census id inserted first in LANES (strong one stays last); --check",
           "live_state keys by id, last wins; ratchet cannot see the first",
           verdict(rc, out) + f" || gates_parity rc={p.returncode}: {(p.stdout+p.stderr).strip().splitlines()[-1][:160] if (p.stdout+p.stderr).strip() else '<no output>'}",
           "GREEN (gap) for ratchet", "parity catches the dup, so the stack is covered; the ratchet alone is blind")

print("\nDONE part 1", flush=True)
json.dump(RESULTS, open(SCR / "results_part1.json", "w"), indent=1)
