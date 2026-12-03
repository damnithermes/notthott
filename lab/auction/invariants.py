#!/usr/bin/env python3
"""invariants.py — arithmetic and ledger properties of a plan, written outside the module.

`testing/auction_stress.py` checks one pinned document. These checks run against
every forged scenario, and they are written from the schema rather than by
calling the module's own assertions, so a change that weakens the module's
self-check cannot weaken the gate.

Two layers:

  document   purse, arithmetic, craft and unit totals, reagent sums, sale band,
             integer copper, no negatives — all from the plan document alone.
  ledger     no reagent stack is spent twice: the units a plan claims to buy of
             an item never exceed the units the snapshot lists, and what it says
             it bought matches what the document charges for.

Usage:
  python3 lab/auction/invariants.py --self-test
  python3 lab/auction/invariants.py --scenario healthy --seed 7

Exit codes: 0 pass, 1 failure, 2 usage.
"""
from __future__ import annotations

import argparse
import copy
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "wow-auction/router/scripts"))

import forge  # noqa: E402  - sibling module, path resolved above
import harness  # noqa: E402

PLAN_SCHEMA = "wow-auction-plan/1"
MONEY_KEYS = ("spent_copper", "revenue_copper", "profit_copper")


def available_units(scene: Path) -> dict:
    """Units listed per item, straight from the forged snapshot."""
    path = Path(scene) / "snapshot.db"
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return {item_id: units for item_id, units in
                con.execute("SELECT item_id, SUM(qty) FROM ah_listings GROUP BY item_id")}
    finally:
        con.close()


def _int_copper(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def problems(doc, ledger=None) -> list:
    """Every way this plan document is self-contradictory. Empty is good.

    `ledger` is {item_id: units listed}; when given, the plan may not claim to
    buy more of an item than exists.
    """
    bad = []
    if not isinstance(doc, dict):
        return ["plan document is not an object"]
    if doc.get("schema") != PLAN_SCHEMA:
        bad.append(f"schema is {doc.get('schema')!r}, not {PLAN_SCHEMA!r}")
    if doc.get("ok") is not True:
        bad.append("document is not ok")
    for key in ("budget", "totals", "crafts", "sales", "scope", "snapshot"):
        if key not in doc:
            bad.append(f"missing block {key!r}")
    if bad:
        return bad

    budget, totals, lines, sales = doc["budget"], doc["totals"], doc["crafts"], doc["sales"]

    # ---- purse
    if not (_int_copper(budget.get("copper")) and _int_copper(budget.get("spent_copper"))
            and _int_copper(budget.get("left_copper"))):
        bad.append("budget block carries non-integer copper")
    elif budget["left_copper"] != budget["copper"] - budget["spent_copper"]:
        bad.append("purse left does not equal purse minus spend")
    if _int_copper(budget.get("copper")) and _int_copper(budget.get("spent_copper")):
        if budget["spent_copper"] > budget["copper"]:
            bad.append("spend exceeds the purse")
        if budget["spent_copper"] < 0 or budget["copper"] < 0:
            bad.append("negative copper in the budget")

    # ---- totals
    for key in MONEY_KEYS:
        if not _int_copper(totals.get(key)):
            bad.append(f"totals.{key} is not integer copper")
    if not bad:
        if totals["profit_copper"] != totals["revenue_copper"] - totals["spent_copper"]:
            bad.append("profit does not equal revenue minus spend")
        if totals["spent_copper"] > budget["copper"]:
            bad.append("totals spend exceeds the purse")
        if totals["crafts"] != sum(line["crafts"] for line in lines):
            bad.append("craft totals do not add up")
        if totals["spent_copper"] != sum(line["spent_copper"] for line in lines):
            bad.append("spend totals do not add up")
        if totals["revenue_copper"] != sum(line["revenue_copper"] for line in lines):
            bad.append("revenue totals do not add up")
        if totals["spent_copper"] != budget["spent_copper"]:
            bad.append("totals spend disagrees with the purse block")

    # ---- lines
    for line in lines:
        tag = f"{line.get('recipe', '?')}"
        if not isinstance(line.get("crafts"), int) or line["crafts"] < 1:
            bad.append(f"{tag}: craft count is not a positive integer")
            continue
        if line.get("units") != line["crafts"] * line.get("output_count", 0):
            bad.append(f"{tag}: units do not equal crafts x output_count")
        for key in MONEY_KEYS:
            if not _int_copper(line.get(key)):
                bad.append(f"{tag}: {key} is not integer copper")
        if not all(_int_copper(line.get(key)) for key in MONEY_KEYS):
            continue
        if line["profit_copper"] != line["revenue_copper"] - line["spent_copper"]:
            bad.append(f"{tag}: profit does not equal revenue minus spend")
        if line["spent_copper"] < 0 or line["revenue_copper"] < 0:
            bad.append(f"{tag}: negative copper on the line")
        if line["spent_copper"] != sum(int(r["copper"]) for r in line["reagents"]):
            bad.append(f"{tag}: reagent costs do not sum to the line spend")
        for reagent in line["reagents"]:
            if not _int_copper(reagent.get("units")) or reagent["units"] <= 0:
                bad.append(f"{tag}: reagent {reagent.get('name', '?')} claims "
                           f"{reagent.get('units')!r} units")
            elif not _int_copper(reagent.get("copper")) or reagent["copper"] < 0:
                bad.append(f"{tag}: reagent {reagent.get('name', '?')} carries "
                           f"bad copper {reagent.get('copper')!r}")
        if line.get("sale_unit_after_cut", 0) <= 0:
            bad.append(f"{tag}: sale unit after cut is not positive")
        if line["profit_copper"] <= 0:
            bad.append(f"{tag}: a plan line that loses money")

    # ---- sales band
    cut = doc["scope"]["cut"]
    for item_id, block in sales.items():
        if block.get("planned_units", 0) > block.get("fast_units", 0):
            bad.append(f"sales[{item_id}]: planned units exceed the fast band")
        if block.get("planned_units", 0) < 0:
            bad.append(f"sales[{item_id}]: negative planned units")
        market, after = block.get("market_unit"), block.get("sale_unit_after_cut")
        if _int_copper(market) and _int_copper(after):
            if after != int(market * (1 - cut)):
                bad.append(f"sales[{item_id}]: sale unit is not market minus the "
                           f"{int(cut * 100)}% cut ({after} vs {int(market * (1 - cut))})")

    # ---- ledger: no stack spent twice
    if ledger:
        claimed = {}
        for line in lines:
            for reagent in line["reagents"]:
                claimed[reagent["item_id"]] = (claimed.get(reagent["item_id"], 0)
                                               + int(reagent["units"]))
        for item_id, units in claimed.items():
            if units > ledger.get(item_id, 0):
                bad.append(f"item {item_id}: plan buys {units} units, book lists "
                           f"{ledger.get(item_id, 0)}")
    return bad


def _check(label, condition, detail=""):
    mark = "ok  " if condition else "FAIL"
    print(f"  {mark} {label}{'' if condition else f'  {detail}'}")
    return 0 if condition else 1


def audit_scenario(scene: Path, budget_g=None) -> tuple:
    """(label, rc, n_problems, detail) for one forged root."""
    rc, doc, stdout, stderr = harness.plan(scene, budget_g=budget_g)
    if harness.is_traceback(stderr):
        return ("traceback", rc, -1, stderr.strip().splitlines()[-1])
    if rc == 3:
        return ("refused", rc, 0, "named refusal")
    if rc != 0:
        return (f"exit {rc}", rc, -1, (stderr or stdout).strip()[:200])
    if doc is None:
        return ("no json", rc, -1, stdout.strip()[:200])
    return ("planned", rc, len(problems(doc, available_units(scene))), "")


def self_test() -> int:
    from ah_money import format_copper  # noqa: F401  - proves the lab can reach the module

    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        scene = tmp / "healthy"
        forge.materialise("healthy", 7, scene)

        rc, doc, stdout, stderr = harness.plan(scene)
        failures += _check("the forged root plans through the shipped CLI", rc == 0,
                           f"rc={rc} {(stderr or stdout).strip()[:160]}")
        if rc != 0 or doc is None:
            print("\nself-test FAILED: cannot audit a document that was never produced")
            return 1
        ledger = available_units(scene)
        found = problems(doc, ledger)
        failures += _check("a healthy plan satisfies every invariant", not found,
                           "; ".join(found[:3]))

        clean = copy.deepcopy(doc)

        def planted(label, mutate, expect):
            bad = copy.deepcopy(clean)
            mutate(bad)
            got = problems(bad, ledger)
            hit = any(expect in text for text in got)
            print(f"  {'ok  ' if hit else 'FAIL'} catches: {label}"
                  f"{'' if hit else f'  got {got[:2]}'}")
            return 0 if hit else 1

        def overspend(d):
            d["budget"]["left_copper"] -= 1

        def profit_gain(d):
            d["totals"]["profit_copper"] += 7

        def unit_drift(d):
            d["crafts"][0]["units"] += 1

        def reagent_sum(d):
            d["crafts"][0]["spent_copper"] += 5

        def over_band(d):
            for block in d["sales"].values():
                block["planned_units"] = block["fast_units"] + 1
                break

        def float_copper(d):
            d["crafts"][0]["spent_copper"] = 1.5

        def losing_line(d):
            d["crafts"][0]["profit_copper"] = -1
            d["crafts"][0]["revenue_copper"] = d["crafts"][0]["spent_copper"] - 1

        def bad_schema(d):
            d["schema"] = "wow-auction-plan/0"

        def zero_reagent_units(d):
            d["crafts"][0]["reagents"][0]["units"] = 0

        def cut_drift(d):
            for block in d["sales"].values():
                block["sale_unit_after_cut"] = int(block["market_unit"] * 0.5)
                break

        failures += planted("purse does not add up", overspend, "purse left")
        failures += planted("profit identity broken", profit_gain, "profit does not equal")
        failures += planted("craft units drift", unit_drift, "units do not equal")
        failures += planted("reagent costs no longer sum", reagent_sum,
                            "reagent costs do not sum")
        failures += planted("plan sells past the fast band", over_band, "fast band")
        failures += planted("fractional copper", float_copper, "integer copper")
        failures += planted("a line that loses money", losing_line, "loses money")
        failures += planted("wrong schema", bad_schema, "schema is")
        failures += planted("a reagent that claims no units", zero_reagent_units,
                            "units")
        failures += planted("the cut charged twice on the sale side", cut_drift,
                            "not market minus")

        # Ledger: buy more ore than the book lists.
        starved = dict(ledger)
        starved[forge.ORE_A] = 1
        hit = any("book lists" in text for text in problems(clean, starved))
        print(f"  {'ok  ' if hit else 'FAIL'} catches: a stack spent twice")
        failures += 0 if hit else 1

        # Every forged shape: a clean plan, a named refusal, or a failure. Never
        # a traceback, and never a document that contradicts itself.
        print("\n  scenario sweep")
        for name in sorted(forge.SCENARIOS):
            target = tmp / name
            forge.materialise(name, 7, target)
            label, rc, count, detail = audit_scenario(target)
            if label == "planned":
                ok = count == 0
            elif label == "refused":
                ok = True
            else:
                ok = False
            print(f"  {'ok  ' if ok else 'FAIL'} {name:20} {label:10} "
                  f"{'' if ok else detail}")
            failures += 0 if ok else 1

    print(f"\nself-test {'PASS' if not failures else 'FAILED'}: {failures} failure(s)")
    return 0 if not failures else 1


def main(argv):
    parser = argparse.ArgumentParser(description="auction plan invariants")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--scenario", default=None)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--budget-g", type=float, default=None)
    args = parser.parse_args(argv[1:])
    if args.self_test:
        return self_test()
    if not args.scenario:
        parser.error("pass --self-test or --scenario NAME")
    with tempfile.TemporaryDirectory() as tmp:
        scene = Path(tmp) / args.scenario
        forge.materialise(args.scenario, args.seed, scene)
        rc, doc, stdout, stderr = harness.plan(scene, budget_g=args.budget_g)
        if rc != 0:
            print(f"rc={rc}\n{(stderr or stdout).strip()}")
            return 0 if rc == 3 else 1
        found = problems(doc, available_units(scene))
        for text in found:
            print(f"  FAIL {text}")
        print("clean" if not found else f"{len(found)} problem(s)")
        return 0 if not found else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
