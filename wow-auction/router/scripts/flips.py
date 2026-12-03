#!/usr/bin/env python3
"""Rank recipes from the complete wow_forever.db index using TSM Forever US data.

DEPRECATED: the TSM public CSV is no longer a price source. `AH-CONTRACT.md`
makes the Blizzard snapshot cache (ah_cache.db / dated API snapshots) the only
price source; use all_recipe_flips.py instead. This script is kept for
comparison only and prints a deprecation warning on every run.

The index is client-DB2 sourced (see build_recipe_index.py); prices are from
TradeSkillMaster's public Forever US CSV. No price or recipe fact is invented.

Usage:
  python3 flips.py --profession Alchemy --max-skill 300
  python3 flips.py --profession Alchemy --max-skill 300 --cut 0.05 --limit 20
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import ah_settings

sys.path.insert(0, str(Path.home() / ".hermes/skills/wow-forever/hud/scripts"))
try:
    import tsm_prices  # noqa: E402
except ImportError:  # pragma: no cover - deprecated dependency
    tsm_prices = None


def money(n):
    return f"{n // 10000}g {(n % 10000) // 100}s {n % 100}c"


def main():
    p = argparse.ArgumentParser(description=(__doc__ or "flips").splitlines()[0])
    ah_settings.add_arguments(p)
    p.add_argument("--profession", help="profession to rank (default from settings)")
    p.add_argument("--max-skill", type=int, default=300,
                   help="upper bound on skill_tier (gray-out threshold; "
                        "required skill is ~15 lower at artisan tier)")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--no-cooldown", action="store_true",
                   help="exclude recipes with a cooldown (repeatable flips)")
    p.add_argument("--refresh", action="store_true", help="redownload TSM CSV")
    args = p.parse_args()

    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(f"REFUSED {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0
    profession = args.profession or (cfg["player"]["professions"] or [None])[0]
    if not profession:
        print("REFUSED settings_incomplete: no profession in scope; pass --profession",
              file=sys.stderr)
        return 3

    print("DEPRECATED: flips.py prices from the TSM CSV; AH-CONTRACT.md makes the "
          "Blizzard snapshot cache the only price source. Use all_recipe_flips.py.",
          file=sys.stderr)
    if tsm_prices is None:
        print("REFUSED missing_dependency: tsm_prices is not installed; "
              "use all_recipe_flips.py", file=sys.stderr)
        return 3

    rows = tsm_prices.load_rows(args.refresh)
    prices = {}
    for r in rows:
        name = r.get("name", "")
        if name:
            prices.setdefault(name.casefold(), r)
    updated = sorted({r.get("updatedAt", "") for r in rows if r.get("updatedAt")})

    try:
        db = ah_settings.kb_db()
        con = sqlite3.connect(db)
        con.row_factory = sqlite3.Row
        ah_settings.check_kb_schema(con)
    except ah_settings.Refusal as exc:
        print(f"REFUSED {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    recipes = con.execute(
        "SELECT * FROM recipes WHERE profession=? AND "
        "(skill_tier IS NULL OR skill_tier<=?) ORDER BY skill_tier,name",
        (profession, args.max_skill)).fetchall()
    if args.no_cooldown:
        recipes = [r for r in recipes if not (r["cooldown_ms"] or 0)]
    cut = cfg["market"]["cut"]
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
        cut = cfg["market"]["cut"]
        net_avg = round(rec["output_count"] * out_avg * (1 - cut) - mat_avg)
        net_mkt = round(rec["output_count"] * out_mkt * (1 - cut) - mat_mkt)
        results.append((net_avg, net_mkt, rec, out, reagents, mat_avg, mat_mkt))

    print(f"{profession} recipes at skill_tier<={args.max_skill}: "
          f"{len(recipes)} indexed, {len(results)} with complete TSM prices")
    print(f"TSM Forever US data updated {', '.join(updated)}; pricing data from "
          f"TradeSkillMaster; AH cut {cut:.0%}")
    for net_avg, net_mkt, rec, out, reagents, mat_avg, mat_mkt in sorted(
            results, reverse=True, key=lambda r: r[0])[:args.limit]:
        sold = out.get("soldPerDay", "?")
        cd = f" cooldown {rec['cooldown']}" if rec["cooldown"] else ""
        print(f"{rec['name']} [spell {rec['spell_id']}, tier {rec['skill_tier']}{cd}] "
              f"net avgSale {money(net_avg)} | net market {money(net_mkt)} | "
              f"{sold}/day | mats avgSale {money(mat_avg)} -> "
              f"{rec['output_count']}x {rec['output_item_name']} "
              f"avgSale {money(int(float(out['avgSalePrice'])))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
