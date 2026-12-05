#!/usr/bin/env python3
"""soak.py — many seeded markets, byte-identical reruns, a runtime ceiling.

The other layers check specific shapes. This one walks a seeded random market
(TIMES seeds, each with its own books) and asks three questions per seed:

  1. does the planner answer at all — clean plan or named refusal, never a trace;
  2. does the same seed produce byte-identical output twice;
  3. do the invariants hold on whatever it produced.

A run that is merely slow is a failure too: the ceiling is a per-plan wall time,
so a depth loop that quietly goes quadratic on a deep book shows up here rather
than in someone's morning.

Usage:
  python3 lab/auction/soak.py --seeds 8          # the CI-sized soak
  python3 lab/auction/soak.py --seeds 200        # the long one, manual
  python3 lab/auction/soak.py --self-test

Exit codes: 0 pass, 1 failure, 2 usage.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import forge  # noqa: E402
import harness  # noqa: E402
import invariants  # noqa: E402

CEILING_SECONDS = 5.0


def one_seed(tmp: Path, seed: int, budget_g=None) -> dict:
    """Audit one seeded market: (ok, reason, seconds, rerun identical)."""
    scene = tmp / f"seed-{seed:04d}"
    forge.materialise("random_market", seed, scene)
    started = time.monotonic()
    rc1, doc1, out1, err1 = harness.plan(scene, budget_g=budget_g)
    elapsed = time.monotonic() - started
    rc2, _doc2, out2, _err2 = harness.plan(scene, budget_g=budget_g)

    if harness.is_traceback(err1):
        return {"seed": seed, "ok": False, "reason": "traceback", "seconds": elapsed,
                "detail": err1.strip().splitlines()[-1][:120], "identical": False}
    identical = (rc1, out1) == (rc2, out2)
    if rc1 == 3:
        return {"seed": seed, "ok": identical, "reason": "refused", "seconds": elapsed,
                "detail": "named refusal", "identical": identical}
    if rc1 != 0:
        return {"seed": seed, "ok": False, "reason": f"exit {rc1}", "seconds": elapsed,
                "detail": (err1 or out1).strip()[:120], "identical": identical}
    if doc1 is None:
        return {"seed": seed, "ok": False, "reason": "no json", "seconds": elapsed,
                "detail": out1.strip()[:120], "identical": identical}
    found = invariants.problems(doc1, invariants.available_units(scene))
    slow = elapsed > CEILING_SECONDS
    return {"seed": seed, "ok": identical and not found and not slow, "reason": "planned",
            "seconds": elapsed, "detail": "; ".join(found[:2])[:120],
            "identical": identical, "slow": slow}


def soak(seeds: int, budget_g=None, quiet=False) -> int:
    failures = 0
    slowest = 0.0
    reasons = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for seed in range(seeds):
            row = one_seed(tmp, seed, budget_g)
            reasons[row["reason"]] = reasons.get(row["reason"], 0) + 1
            slowest = max(slowest, row["seconds"])
            if not row["ok"]:
                failures += 1
                print(f"  FAIL seed {row['seed']:04d} {row['reason']:10} "
                      f"identical={row['identical']} {row['detail']}")
            elif not quiet:
                print(f"  ok   seed {row['seed']:04d} {row['reason']:10} "
                      f"{row['seconds'] * 1000:6.0f} ms")
    if not quiet or failures:
        tally = ", ".join(f"{name} {count}" for name, count in sorted(reasons.items()))
        print(f"\n{tally} | slowest {slowest * 1000:.0f} ms "
              f"(ceiling {CEILING_SECONDS * 1000:.0f} ms) | {failures} failure(s)")
    return 0 if not failures else 1


def main(argv):
    parser = argparse.ArgumentParser(description="seeded soak of the auction planner")
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--budget-g", type=float, default=None)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv[1:])

    if args.self_test:
        # Eight seeds is the CI shape: enough to hit both planned and refused
        # markets, small enough to keep the pipeline fast.
        rc = soak(8, args.budget_g)
        print("self-test PASS" if rc == 0 else "self-test FAILED")
        return rc

    rc = soak(args.seeds, args.budget_g, quiet=args.quiet)
    print("soak PASS" if rc == 0 else "soak FAILED")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
