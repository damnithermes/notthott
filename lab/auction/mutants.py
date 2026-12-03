#!/usr/bin/env python3
"""mutants.py — mutate the auction module and require the gate to notice.

A test suite that has never caught anything is a suite nobody has calibrated.
`testing/auction_stress.py` plants two defects by hand; this plants eight and
measures the kill rate, so a change that quietly weakens the planner's ledgers
shows up as a surviving mutant instead of a green build.

Each mutant is applied to a throwaway copy of `wow-auction/router/scripts`, so
the working tree is never modified. A mutant is killed when the lab invariants
report a problem, the CLI dies with a traceback, or the money gate disagrees —
anything except a clean plan.

Usage:
  python3 lab/auction/mutants.py --list
  python3 lab/auction/mutants.py --all          # the kill matrix
  python3 lab/auction/mutants.py --only purse_double
  python3 lab/auction/mutants.py --self-test    # CI: every mutant must die

Exit codes: 0 all killed, 1 a survivor, 2 usage.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "wow-auction/router/scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

import forge  # noqa: E402
import harness  # noqa: E402
import invariants  # noqa: E402

PLANNER = "auction_plan.py"

# id, file, old text, new text, scenario, why this mutant matters
MUTATIONS = (
    dict(id="stack_reused", file=PLANNER,
         old="                row[1] -= take\n", new="                row[1] -= 0\n",
         scenario="deep_output_thin_ore",
         why="the depth ledger stops consuming units, so one stack funds every craft"),
    dict(id="purse_doubled", file=PLANNER,
         old="    left = budget\n", new="    left = budget * 2\n",
         scenario="healthy",
         why="the plan may spend twice the purse"),
    dict(id="purse_frozen", file=PLANNER,
         old="        left -= cost\n", new="        left -= 0\n",
         scenario="healthy",
         why="spending never draws the purse down"),
    dict(id="units_drift", file=PLANNER,
         old='        line["units"] += recipe["output_count"]\n',
         new='        line["units"] += 1\n',
         scenario="healthy",
         why="a craft yields one unit regardless of output_count"),
    dict(id="reagent_units_understated", file=PLANNER,
         old='            entry["units"] += int(units)\n',
         new='            entry["units"] += 0\n',
         scenario="healthy",
         why="the per-line reagent ledger reports nothing, hiding double-spend"),
    dict(id="cut_applied_twice", file=PLANNER,
         old='"sale_unit_after_cut": int(int(market) * (1 - cut)),\n',
         new='"sale_unit_after_cut": int(int(market) * (1 - cut) ** 2),\n',
         scenario="healthy",
         why="the auction cut is charged twice, understating every sale"),
    dict(id="zero_unit_guard_dropped", file=PLANNER,
         old="    if not units or market is None:\n",
         new="    if False:\n",
         scenario="zero_qty",
         why="the regression that made a zero-unit book crash; must never return"),
    dict(id="money_off_by_100", file="ah_money.py",
         old="GOLD_COPPER = 10_000\n", new="GOLD_COPPER = 100\n",
         scenario="healthy",
         why="gold is parsed as silver; the conversion this module was fixed for"),
)


def apply_mutation(target: Path, mutation) -> None:
    path = target / mutation["file"]
    text = path.read_text(encoding="utf-8")
    if mutation["old"] not in text:
        raise SystemExit(f"{mutation['id']}: anchor not found in {mutation['file']}")
    path.write_text(text.replace(mutation["old"], mutation["new"], 1),
                    encoding="utf-8", newline="")


def run_mutant(mutation, workdir: Path, scene: Path):
    """(killed, catcher, detail) for one mutant against the lab gate."""
    scripts = workdir / "scripts"
    if scripts.exists():
        shutil.rmtree(scripts)
    shutil.copytree(SCRIPTS, scripts)
    apply_mutation(scripts, mutation)

    # The money mutant never changes a plan, only how copper is printed: probe
    # the conversion directly rather than pretending the planner would catch it.
    if mutation["file"] == "ah_money.py":
        probe = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, %r); import ah_money; "
             "print(ah_money.format_copper(10000))" % str(scripts)],
            capture_output=True, text=True)
        text = probe.stdout.strip()
        if text != "1g 0s 0c":
            return True, "money", f"10,000c prints {text!r}"
        return False, "money", f"10,000c still prints {text!r}"

    rc, doc, stdout, stderr = harness.run(scene, script=scripts / PLANNER)
    if harness.is_traceback(stderr):
        return True, "traceback", stderr.strip().splitlines()[-1][:90]
    if rc == 3:
        return True, "refusal", "named refusal"
    if rc != 0:
        return True, f"exit {rc}", (stderr or stdout).strip()[:90]
    if doc is None:
        return True, "no json", stdout.strip()[:90]
    found = invariants.problems(doc, invariants.available_units(scene))
    if found:
        return True, "invariants", "; ".join(found[:2])[:120]
    return False, "clean plan", "no invariant fired"


def kill_matrix(only=None) -> int:
    failures = 0
    print(f"{'mutant':30} {'verdict':8} {'catcher':12} detail")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for mutation in MUTATIONS:
            if only and mutation["id"] != only:
                continue
            scene = tmp / f"scene-{mutation['id']}"
            forge.materialise(mutation["scenario"], 7, scene)
            killed, catcher, detail = run_mutant(mutation, tmp, scene)
            verdict = "killed" if killed else "SURVIVED"
            print(f"{mutation['id']:30} {verdict:8} {catcher:12} {detail}")
            if not killed:
                failures += 1
                print(f"{'':30} {'':8} {'':12} why it matters: {mutation['why']}")
    return 0 if not failures else 1


def main(argv):
    parser = argparse.ArgumentParser(description="auction module mutation gate")
    parser.add_argument("--all", action="store_true", help="run every mutant")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--only", default=None)
    parser.add_argument("--self-test", action="store_true",
                        help="CI: every mutant must be killed")
    args = parser.parse_args(argv[1:])
    if args.list:
        for mutation in MUTATIONS:
            print(f"{mutation['id']:30} {mutation['file']:16} {mutation['why']}")
        return 0
    if not (args.all or args.only or args.self_test):
        parser.error("pass --all, --only ID, --list or --self-test")
    rc = kill_matrix(args.only)
    if args.self_test and rc:
        print("\nself-test FAILED: a mutant survived, so the gate is blind to it")
    elif rc == 0:
        print("\nall mutants killed")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
