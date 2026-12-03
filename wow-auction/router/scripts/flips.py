#!/usr/bin/env python3
"""Rank recipes from the complete wow_forever.db index using TSM Forever US data.

The index is client-DB2 sourced (see build_recipe_index.py); prices are from
TradeSkillMaster's public Forever US CSV. No price or recipe fact is invented.

Usage:
  python3 flips.py --profession Alchemy --max-skill 300
  python3 flips.py --profession Alchemy --max-skill 300 --cut 0.05 --limit 20
"""
import argparse
# wow-db namespace resolver
import sys as _sys
_sys.path.insert(0, '/home/ian/wow-forever/wow-sync/databases/recipes/wow-forever-db')
import db_paths as _db_paths
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, "/home/ian/.hermes/skills/wow-forever/hud/scripts")
import tsm_prices  # noqa: E402

DB = _db_paths.KB_DB


def money(n):
    return f"{n//10000}g {(n%10000)//100}s {n%100}c"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profession", default="Alchemy")
    p.add_argument("--max-skill", type=int, default=300,
                   help="upper bound on skill_tier (gray-out threshold; "
                        "required skill is ~15 lower at artisan tier)")
    p.add_argument("--cut", type=float, default=0.05, help="AH cut fraction")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--no-cooldown", action="store_true",
                   help="exclude recipes with a cooldown (repeatable flips)")
    p.add_argument("--refresh", action="store_true", help="redownload TSM CSV")
    args = p.parse_args()

    rows = tsm_prices.load_rows(args.refresh)
    prices = {}
    for r in rows:
        name = r.get("name", "")
        if name:
            prices.setdefault(name.casefold(), r)
    updated = sorted({r.get("updatedAt", "") for r in rows if r.get("updatedAt")})

    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    recipes = con.execute(
        "SELECT * FROM recipes WHERE profession=? AND "
        "(skill_tier IS NULL OR skill_tier<=?) ORDER BY skill_tier,name",
        (args.profession, args.max_skill)).fetchall()
    if args.no_cooldown:
        recipes = [r for r in recipes if not (r["cooldown_ms"] or 0)]
    results = []
    for rec in recipes:
        out = prices.get((rec["output_item_name"] or "").casefold())
        if not out:
            continue
        reagents = con.execute(
            "SELECT rr.item_name,rr.count FROM recipe_reagents rr "
            "WHERE rr.spell_id=?", (rec["spell_id"],)).fetchall()
        mat_avg = mat_mkt = 0
        missing = False
        for r in reagents:
            price = prices.get((r["item_name"] or "").casefold())
            if not price:
                missing = True
                break
            try:
                mat_avg += int(float(price["avgSalePrice"])) * r["count"]
                mat_mkt += int(float(price["marketValue"])) * r["count"]
            except (TypeError, ValueError):
                missing = True
                break
        if missing:
            continue
        try:
            out_avg = int(float(out["avgSalePrice"]))
            out_mkt = int(float(out["marketValue"]))
        except (TypeError, ValueError):
            continue
        net_avg = round(rec["output_count"] * out_avg * (1 - args.cut) - mat_avg)
        net_mkt = round(rec["output_count"] * out_mkt * (1 - args.cut) - mat_mkt)
        results.append((net_avg, net_mkt, rec, out, reagents, mat_avg, mat_mkt))

    print(f"{args.profession} recipes at skill_tier<={args.max_skill}: "
          f"{len(recipes)} indexed, {len(results)} with complete TSM prices")
    print(f"TSM Forever US data updated {', '.join(updated)}; pricing data from "
          f"TradeSkillMaster; AH cut {args.cut:.0%}")
    for net_avg, net_mkt, rec, out, reagents, mat_avg, mat_mkt in sorted(
            results, reverse=True, key=lambda r: r[0])[:args.limit]:
        sold = out.get("soldPerDay", "?")
        cd = f" cooldown {rec['cooldown']}" if rec["cooldown"] else ""
        print(f"{rec['name']} [spell {rec['spell_id']}, tier {rec['skill_tier']}{cd}] "
              f"net avgSale {money(net_avg)} | net market {money(net_mkt)} | "
              f"{sold}/day | mats avgSale {money(mat_avg)} -> "
              f"{rec['output_count']}x {rec['output_item_name']} "
              f"avgSale {money(int(float(out['avgSalePrice'])))}")


if __name__ == "__main__":
    main()