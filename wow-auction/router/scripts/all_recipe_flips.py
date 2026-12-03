#!/usr/bin/env python3
"""Screen every indexed Alchemy and Enchanting recipe against live house-111 AH.

Unlike flips.py (TSM public CSV) and the known-only scratch screen, this reads
all recipes in the client-DB2 index, marks which ones Douglas actually knows,
and prices reagents/outputs from the newest cached Blizzard AH snapshots.
No TSM price is used; no recipes.db or vendor DB writes are made.

Usage:
  python3 all_recipe_flips.py
  python3 all_recipe_flips.py --professions Alchemy Enchanting --budget-g 53
  python3 all_recipe_flips.py --refresh-ah --no-cooldown --limit 20
"""
import argparse
# wow-db namespace resolver
import sys as _sys
_sys.path.insert(0, '/home/ian/wow-forever/wow-sync/databases/recipes/wow-forever-db')
import db_paths as _db_paths
import csv
import glob
import json
import os
import sqlite3
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "vendor" / "api_cache"
DB = _db_paths.KB_DB
OUT_DEFAULT = Path("/home/ian/.hermes/cache/scratch/all-recipe-flips.json")
LEARN_SOURCES = Path(__file__).resolve().parent / "learn_sources.json"
HOUSE = 111
CUT = 0.05


def money(n):
    n = int(n)
    sign = "-" if n < 0 else ""
    n = abs(n)
    return f"{sign}{n // 10000}g {(n % 10000) // 100}s {n % 100}c"


def newest(kind):
    best = None
    for p in sorted(glob.glob(str(CACHE / f"*_{kind}.json"))):
        try:
            d = json.loads(Path(p).read_text())
        except Exception:
            continue
        if "/ruleset/2/" in d.get("url", "") and f"/auctions/{HOUSE}" in d.get("url", ""):
            if best is None or d.get("retrieved_at", "") > best.get("retrieved_at", ""):
                best = d
    return best


def offers_from(snaps):
    """item_id -> sorted list of (unit copper, qty, source kind)."""
    out = {}
    for kind, doc in snaps.items():
        if not doc:
            continue
        for a in (doc.get("data", {}).get("auctions") or []):
            try:
                iid = int(a["item"]["id"])
                qty = max(1, int(float(a.get("quantity") or 1)))
                unit = float(a.get("unit_price") if kind == "commodities"
                             else float(a.get("buyout") or 0) / qty)
                unit = int(round(unit))
            except (KeyError, TypeError, ValueError):
                continue
            if unit > 0:
                out.setdefault(iid, []).append((unit, qty, kind))
    for v in out.values():
        v.sort()
    return out


def cost_for(rows, need):
    """Cheapest copper for `need` units, filling from the cheapest listings."""
    left, cost = need, 0
    for unit, qty, _kind in rows:
        take = min(left, qty)
        cost += take * unit
        left -= take
        if left <= 0:
            return cost
    return None


def known_recipes():
    """name -> (recipe api id, source stamp) from the newest cached profession API response."""
    src = None
    files = sorted(glob.glob(str(CACHE / "*_char_professions.json")),
                   key=lambda p: json.loads(Path(p).read_text()).get("retrieved_at", ""),
                   reverse=True)
    if not files:
        return {}, None
    src = files[0]
    doc = json.loads(Path(src).read_text())
    out = {}
    for pr in doc.get("data", {}).get("primaries", []) + doc.get("data", {}).get("secondaries", []):
        for tier in pr.get("tiers", []):
            for r in tier.get("known_recipes", []):
                out[r["name"].casefold()] = r["id"]
    return out, {"file": src, "retrieved_at": doc.get("retrieved_at"),
                 "url": doc.get("url")}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--professions", nargs="+", default=["Alchemy", "Enchanting"])
    ap.add_argument("--budget-g", type=float, default=53)
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--no-cooldown", action="store_true")
    ap.add_argument("--refresh-ah", action="store_true")
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    args = ap.parse_args()

    if args.refresh_ah:
        subprocess.run([sys.executable, str(ROOT / "fetch_alliance_ah.py"),
                        "--houses", str(HOUSE)], check=True)
    snaps = {k: newest(k) for k in ("houses", "commodities")}
    if not snaps["houses"] or not snaps["commodities"]:
        raise SystemExit("no house-111 AH snapshots found; run fetch_alliance_ah.py --houses 111")
    offers = offers_from(snaps)
    known, known_source = known_recipes()
    learn = {}
    if LEARN_SOURCES.exists():
        for rec in json.loads(LEARN_SOURCES.read_text()).get("records", []):
            learn[int(rec["spell_id"])] = rec

    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    names = {r["id"]: r["name"] for r in con.execute("SELECT id,name FROM items")}
    budget = int(args.budget_g * 10000)

    rows, stats = [], {}
    for prof in args.professions:
        recipes = list(con.execute("SELECT * FROM recipes WHERE profession=?", (prof,)))
        st = {"total": len(recipes), "priced": 0, "known": 0,
              "unknown": 0, "cooldown": 0, "over_budget": 0, "no_price": 0}
        for r in recipes:
            if args.no_cooldown and r["cooldown_ms"]:
                continue
            if r["cooldown_ms"]:
                st["cooldown"] += 1
            reags = list(con.execute(
                "SELECT item_id,count FROM recipe_reagents WHERE spell_id=?", (r["spell_id"],)))
            need = {}
            for rr in reags:
                need[rr["item_id"]] = need.get(rr["item_id"], 0) + int(rr["count"] or 1)
            mats, missing = {}, False
            for iid, qty in need.items():
                c = cost_for(offers.get(iid, []), qty)
                if c is None:
                    missing = True
                    break
                mats[iid] = {"name": names.get(iid, str(iid)), "qty": qty, "cost": c}
            out_rows = offers.get(r["output_item_id"], [])
            if missing or not out_rows:
                st["no_price"] += 1
                continue
            st["priced"] += 1
            cost = sum(v["cost"] for v in mats.values())
            if cost > budget:
                st["over_budget"] += 1
            per = r["output_count"] or 1
            units = [u for u, _q, _k in out_rows]
            lo, med = int(units[0] / per * (1 - CUT)), int(statistics.median(units) / per * (1 - CUT))
            is_known = r["name"].casefold() in known
            st["known" if is_known else "unknown"] += 1
            rows.append({
                "profession": prof, "name": r["name"], "spell_id": r["spell_id"],
                "skill_tier": r["skill_tier"], "required_skill": r["required_skill"],
                "skill_source": r["skill_source"], "cooldown_ms": r["cooldown_ms"],
                "known": is_known, "known_recipe_id": known.get(r["name"].casefold()),
                "learn_source": learn.get(r["spell_id"], {}).get("learn"),
                "source_url": learn.get(r["spell_id"], {}).get("source_url"),
                "source_age": learn.get(r["spell_id"], {}).get("observed_at"),
                "effective_skill": learn.get(r["spell_id"], {}).get("skill_required"),
                "output": r["output_item_name"], "output_id": r["output_item_id"],
                "output_count": per,
                "reagents": sorted(mats.values(), key=lambda m: m["cost"], reverse=True),
                "cost": cost, "ah_min": units[0], "ah_median": int(statistics.median(units)),
                "ah_listings": len(units), "net_min": lo - cost, "net_median": med - cost,
                "max_crafts": budget // cost if cost else 0,
            })
        stats[prof] = st

    rows.sort(key=lambda r: r["net_min"], reverse=True)
    print(f"AH: house {HOUSE} | {snaps['houses']['retrieved_at']} | "
          f"{snaps['houses']['url']}")
    print(f"Commodities: {snaps['commodities']['retrieved_at']} | "
          f"{snaps['commodities']['url']}")
    print(f"Recipe index: {DB} | build {con.execute('SELECT build FROM recipes LIMIT 1').fetchone()[0]} "
          f"| generated {con.execute('SELECT generated_at FROM recipes LIMIT 1').fetchone()[0]}")
    print(f"Known recipes from {known_source['file'] if known_source else 'none'} "
          f"({known_source['retrieved_at'] if known_source else 'unknown'})")
    print(f"Learn sources on file: {len(learn)} records ({LEARN_SOURCES.name}), "
          f"{sum(1 for r in rows if not r['known'] and r['learn_source'])} learn-needed rows annotated")
    print(f"Budget {money(budget)} | AH cut {int(CUT*100)}% | min/median are listing prices, not sale prices")
    for p, st in stats.items():
        print(f"  {p}: {st['total']} indexed, {st['priced']} priced, {st['known']} known, "
              f"{st['unknown']} learn-needed, {st['cooldown']} cooldown, "
              f"{st['over_budget']} over budget, {st['no_price']} no AH price")

    for label, predicate in (
        ("CRAFTABLE NOW (known recipes)", lambda r: r["known"] and r["net_min"] > 0),
        ("LEARN NEEDED (not in Blizzard profession cache)", lambda r: not r["known"] and r["net_min"] > 0),
        ("POSITIVE ONLY AT MEDIAN LISTING", lambda r: r["net_min"] <= 0 < r["net_median"]),
    ):
        picked = [r for r in rows if predicate(r)]
        if label.startswith("LEARN"):
            picked.sort(key=lambda r: r["net_min"], reverse=True)
        elif label.startswith("POSITIVE"):
            picked.sort(key=lambda r: r["net_median"], reverse=True)
        print(f"\n{label} — {len(picked)} rows, top {min(args.limit, len(picked))}")
        for r in picked[:args.limit]:
            cd = f" CD {r['cooldown_ms'] // 3600000}h" if r["cooldown_ms"] else ""
            eff = f" skill {r['effective_skill']}" if r["effective_skill"] else ""
            src = f" | learn: {r['learn_source'] or 'unresolved'}" if label.startswith("LEARN") else ""
            print(f"  [{r['profession']}] {r['name']} (spell {r['spell_id']}, tier {r['skill_tier']}{cd}{eff}): "
                  f"mats {money(r['cost'])} -> AH {money(r['ah_min'])}/{money(r['ah_median'])} "
                  f"({r['ah_listings']} listings) net {money(r['net_min'])}/{money(r['net_median'])}, "
                  f"max {r['max_crafts']} crafts{src}")

    Path(args.out).write_text(json.dumps({
        "ah_sources": snaps, "known_source": known_source, "stats": stats,
        "budget": budget, "rows": rows,
    }, indent=2, default=str))
    print("\nwrote", args.out)


if __name__ == "__main__":
    main()