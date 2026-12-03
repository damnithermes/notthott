#!/usr/bin/env python3
"""oracle.py — exhaustive optimum for tiny instances, measured against the planner.

`auction_plan.py` is greedy: take the best profit-per-copper craft available,
re-cost the books, repeat. Greedy is optimal for a fractional knapsack and *not*
optimal for an integer one, which is exactly what a craft plan is: one
big-ticket craft can beat two cheaper ones that leave the purse unusable.

This module enumerates every craft-count vector for a tiny instance (two or
three recipes, counts up to a few dozen), applies the same three constraints the
planner claims — reagent depth, the fast sale band, the purse — and reports the
best profit it can find. The planner's plan is then scored against it.

Everything here is derived from the snapshot document, not from the planner's
code, so a change to the planner cannot quietly change the yardstick.

Usage:
  python3 lab/auction/oracle.py --self-test
  python3 lab/auction/oracle.py --scenario healthy --seed 7

Exit codes: 0 pass, 1 failure, 2 usage.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import forge  # noqa: E402
import harness  # noqa: E402

BAND = (15, 100)          # the fast band the planner sells into


def fast_units(units: int) -> int:
    if units <= 0:
        return 0
    return max(1, -(-units * BAND[0] // BAND[1]))


def market_unit(units_and_prices) -> int:
    """Weighted price of the cheapest 15% of units, recomputed from the book."""
    total = sum(qty for _price, qty in units_and_prices)
    if not total:
        return 0
    target = max(1, -(-total * BAND[0] // BAND[1]))
    filled = spent = 0
    for price, qty in units_and_prices:
        take = min(qty, target - filled)
        spent += take * price
        filled += take
        if filled >= target:
            break
    return spent // filled if filled else 0


class Book:
    """Sorted (price, qty) rows per item, read straight from the forged cache."""

    def __init__(self, scene: Path):
        con = sqlite3.connect(f"file:{Path(scene) / 'snapshot.db'}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "SELECT item_id, unit_price, qty FROM ah_listings "
                "ORDER BY item_id, unit_price").fetchall()
        finally:
            con.close()
        self.book = {}
        for item_id, price, qty in rows:
            self.book.setdefault(item_id, []).append((price, qty))

    def units(self, item_id) -> int:
        return sum(qty for _price, qty in self.book.get(item_id, ()))

    def quote(self, need: dict):
        """Copper for this need, consuming cheapest first; None past the book."""
        total = 0
        for item_id, want in need.items():
            left = want
            for price, qty in self.book.get(item_id, ()):
                take = min(left, qty)
                total += take * price
                left -= take
                if left <= 0:
                    break
            if left > 0:
                return None
        return total


def recipes(scene: Path) -> list:
    """[(spell_id, name, output_id, output_count, {reagent: qty})] from the KB."""
    con = sqlite3.connect(f"file:{Path(scene) / 'kb.db'}?mode=ro", uri=True)
    try:
        shapes = {row[0]: row for row in con.execute(
            "SELECT spell_id, name, output_item_id, output_count, cooldown_ms "
            "FROM recipes WHERE profession='Alchemy'")}
        reagents = {}
        for spell_id, item_id, count in con.execute(
                "SELECT spell_id, item_id, count FROM recipe_reagents"):
            reagents.setdefault(spell_id, {})[item_id] = count
    finally:
        con.close()
    return [(spell_id, shape[1], shape[2], shape[3] or 1, reagents.get(spell_id, {}))
            for spell_id, shape in sorted(shapes.items())
            if shape[2] is not None and not shape[4]]


def best(scene: Path, budget: int, cut: float = 0.07, limit: int = 25) -> tuple:
    """(best_profit, vector) over every craft-count vector within the constraints."""
    book = Book(scene)
    shapes = recipes(scene)
    sells = {}
    for _spell, _name, output_id, _count, _need in shapes:
        rows = book.book.get(output_id, [])
        market = market_unit(rows)
        sells[output_id] = (int(market * (1 - cut)),
                            fast_units(sum(q for _p, q in rows)))

    best_profit, best_vector = 0, ()
    for vector in itertools.product(range(limit + 1), repeat=len(shapes)):
        if not any(vector):
            continue
        need, output, gross = {}, {}, 0
        cost = book.quote(_vector_need(shapes, vector, need))
        if cost is None or cost > budget:
            continue
        for count, (_spell, _name, output_id, output_count, _need) in zip(vector, shapes):
            units = count * output_count
            output[output_id] = output.get(output_id, 0) + units
        if any(units > sells[item_id][1] for item_id, units in output.items()):
            continue
        for item_id, units in output.items():
            gross += units * sells[item_id][0]     # already net of the cut
        profit = gross - cost
        if profit > best_profit:
            best_profit, best_vector = profit, vector
    return best_profit, best_vector


def _vector_need(shapes, vector, sink=None):
    need = sink if sink is not None else {}
    for count, (_spell, _name, _output, _count, reagents) in zip(vector, shapes):
        for item_id, qty in reagents.items():
            need[item_id] = need.get(item_id, 0) + qty * count
    return need


def greedy(scene: Path, budget_g: float) -> tuple:
    """(profit, crafts) from the shipped planner at this budget."""
    rc, doc, stdout, stderr = harness.plan(scene, budget_g=budget_g)
    if rc != 0 or doc is None:
        return None, f"rc={rc} {(stderr or stdout).strip()[:120]}"
    return doc["totals"]["profit_copper"], doc["totals"]["crafts"]


def compare(scene: Path, budget_g: float, limit: int = 25) -> dict:
    budget = int(round(budget_g * 10_000))
    optimum, vector = best(scene, budget, limit=limit)
    got, crafts = greedy(scene, budget_g)
    if got is None:
        return {"scenario": scene.name, "error": crafts}
    gap = optimum - got
    return {
        "scenario": scene.name,
        "budget_copper": budget,
        "optimum_copper": optimum,
        "optimum_vector": list(vector),
        "greedy_copper": got,
        "greedy_crafts": crafts,
        "gap_copper": gap,
        "gap_pct": round(100 * gap / optimum, 2) if optimum else 0.0,
    }


def self_test() -> int:
    import tempfile

    failures = 0

    def check(label, condition, detail=""):
        print(f"  {'ok  ' if condition else 'FAIL'} {label}"
              f"{'' if condition else f'  {detail}'}")
        return 0 if condition else 1

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        # A roomy purse: the planner should find (or match) the optimum.
        roomy = tmp / "healthy"
        forge.materialise("healthy", 7, roomy)
        row = compare(roomy, 10.0)
        failures += check("a comfortable budget leaves no room to improve",
                          row.get("gap_pct", 100) < 5, json.dumps(row)[:200])
        if row.get("gap_copper", 0) < 0:
            failures += check("the planner never beats the exhaustive optimum", False,
                              "greedy exceeded the oracle, so one of them is wrong")

        print(f"  info roomy purse: optimum {row.get('optimum_copper')}c "
              f"greedy {row.get('greedy_copper')}c gap {row.get('gap_pct')}%")

        # A purse that binds at roughly one craft.
        tight = tmp / "tight"
        forge.materialise("healthy", 7, tight)
        row = compare(tight, 0.055)      # 550c: one craft fits, two usually do not
        failures += check("the oracle finds a plan at a tight purse",
                          row.get("optimum_copper", 0) > 0, json.dumps(row)[:200])
        failures += check("greedy never exceeds the optimum",
                          row.get("gap_copper", 0) >= 0, json.dumps(row)[:200])
        print(f"  info tight purse: optimum {row.get('optimum_copper')}c "
              f"greedy {row.get('greedy_copper')}c gap {row.get('gap_pct')}%")

        # The integer-knapsack case the oracle exists to measure: a high-ratio
        # craft the band allows exactly once, and a pricier craft that pays more
        # on its own. Greedy is expected to lose here, and the gap must be real.
        bait = tmp / "bait"
        forge.materialise("band_limited_bait", 7, bait)
        row = compare(bait, 0.055)
        failures += check("the oracle proves a better plan exists when the band "
                          "limits the high-ratio craft",
                          row.get("gap_copper", 0) > 0, json.dumps(row)[:220])
        failures += check("greedy never exceeds the optimum",
                          row.get("gap_copper", 0) >= 0, json.dumps(row)[:200])
        print(f"  info bait: optimum {row.get('optimum_copper')}c "
              f"greedy {row.get('greedy_copper')}c gap {row.get('gap_copper')}c "
              f"({row.get('gap_pct')}%) vector {row.get('optimum_vector')}")

    print(f"\nself-test {'PASS' if not failures else 'FAILED'}: {failures} failure(s)")
    return 0 if not failures else 1


def main(argv):
    parser = argparse.ArgumentParser(description="exhaustive plan oracle")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--scenario", default="healthy")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--budget-g", type=float, default=10.0)
    args = parser.parse_args(argv[1:])
    if args.self_test:
        return self_test()
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        scene = Path(tmp) / args.scenario
        forge.materialise(args.scenario, args.seed, scene)
        print(json.dumps(compare(scene, args.budget_g), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
