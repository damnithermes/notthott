#!/usr/bin/env python3
"""Screen every indexed Alchemy and Enchanting recipe against the live AH snapshot.

Unlike flips.py (deprecated TSM public CSV), this reads all recipes in the
client-DB2 index, marks which ones the configured player actually knows, and
prices reagents/outputs from the newest cached Blizzard AH snapshot for the
configured market scope. No TSM price is used; no recipes.db or vendor DB
writes are made.

Every parameter comes from ah_settings.py (CLI > WOW_AUCTION_* env > the
committed defaults file): market region/faction/ruleset/house/cut, the player
slug, the professions to screen and the budget. Nothing here names a player or
a house.

Usage:
  python3 all_recipe_flips.py
  python3 all_recipe_flips.py --professions Alchemy Enchanting --budget-g 53
  python3 all_recipe_flips.py --character another-player --house 113 --cut 0.07
  python3 all_recipe_flips.py --refresh-ah --no-cooldown --limit 20
  python3 all_recipe_flips.py --scope          # resolved scope + provenance

Exit codes: 0 ok, 2 usage, 3 refused (named code in JSON).
"""
import argparse
import glob
import json
import sqlite3
import statistics
import subprocess
import sys
from pathlib import Path

import ah_settings

OUT_DEFAULT = Path.home() / ".hermes/cache/scratch/all-recipe-flips.json"


def learn_sources():
    return ah_settings.tools_dir() / "learn_sources.json"


def money(n):
    n = int(n)
    sign = "-" if n < 0 else ""
    n = abs(n)
    return f"{sign}{n // 10000}g {(n % 10000) // 100}s {n % 100}c"


def newest(kind, cfg):
    """Newest cached snapshot whose URL matches the configured ruleset+house."""
    best = None
    market = cfg["market"]
    for p in sorted(glob.glob(str(ah_settings.cache_dir() / f"*_{kind}.json"))):
        try:
            d = json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            continue
        url = d.get("url", "")
        if (f"/ruleset/{market['ruleset']}/" in url
                and f"/auctions/{market['house']}" in url):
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


def known_recipes(cfg):
    """name -> recipe api id from the newest profession snapshot for THIS player."""
    character = cfg["player"]["character"]
    files = sorted(glob.glob(str(ah_settings.cache_dir() / "*_char_professions.json")),
                   key=lambda p: json.loads(Path(p).read_text(encoding="utf-8")
                                            ).get("retrieved_at", ""),
                   reverse=True)
    for path in files:
        try:
            doc = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:
            continue
        if f"/{character}/professions" not in doc.get("url", ""):
            continue
        data = doc.get("data") or {}
        primaries = data.get("primaries")
        secondaries = data.get("secondaries")
        if not isinstance(primaries, list) or not isinstance(secondaries, list):
            raise ah_settings.Refusal(
                "refused_schema",
                f"{Path(path).name} has no primaries/secondaries lists")
        out = {}
        for pr in primaries + secondaries:
            for tier in pr.get("tiers", []):
                for r in tier.get("known_recipes", []):
                    out[r["name"].casefold()] = r["id"]
        return out, {"file": path, "retrieved_at": doc.get("retrieved_at"),
                     "url": doc.get("url")}
    raise ah_settings.Refusal(
        "no_player_snapshot",
        f"no cached profession snapshot for {character}; run wow_ah_sync.py or "
        "wow_api_refresh.py with that character")


def build(cfg, args):
    """Price every scoped recipe. Returns (report dict, printable header lines)."""
    snaps = {k: newest(k, cfg) for k in ("houses", "commodities")}
    missing = [k for k, v in snaps.items() if not v]
    if missing:
        raise ah_settings.Refusal(
            "missing_snapshot",
            f"no Blizzard AH snapshot for market {ah_settings.market_key(cfg)} "
            f"({', '.join(missing)}); run wow_ah_sync.py")
    offers = offers_from(snaps)
    known, known_source = known_recipes(cfg)
    learn = {}
    sources = learn_sources()
    if sources.exists():
        for rec in json.loads(sources.read_text(encoding="utf-8")).get("records", []):
            learn[int(rec["spell_id"])] = rec

    db = ah_settings.kb_db()
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        ah_settings.check_kb_schema(con)
        names = {r["id"]: r["name"] for r in con.execute("SELECT id,name FROM items")}
        budget = cfg["budget_copper"]
        cut = cfg["market"]["cut"]

        rows, stats = [], {}
        for prof in cfg["player"]["professions"]:
            recipes = list(con.execute("SELECT * FROM recipes WHERE profession=?",
                                       (prof,)))
            st = {"total": len(recipes), "priced": 0, "known": 0,
                  "unknown": 0, "cooldown": 0, "over_budget": 0, "no_price": 0}
            for r in recipes:
                if args.no_cooldown and r["cooldown_ms"]:
                    continue
                if r["cooldown_ms"]:
                    st["cooldown"] += 1
                reags = list(con.execute(
                    "SELECT item_id,count FROM recipe_reagents WHERE spell_id=?",
                    (r["spell_id"],)))
                need = {}
                for rr in reags:
                    need[rr["item_id"]] = need.get(rr["item_id"], 0) + int(rr["count"] or 1)
                mats, missing_price = {}, False
                for iid, qty in need.items():
                    cost = cost_for(offers.get(iid, []), qty)
                    if cost is None:
                        missing_price = True
                        break
                    mats[iid] = {"name": names.get(iid, str(iid)), "qty": qty, "cost": cost}
                out_rows = offers.get(r["output_item_id"], [])
                if missing_price or not out_rows:
                    st["no_price"] += 1
                    continue
                st["priced"] += 1
                cost = sum(v["cost"] for v in mats.values())
                if cost > budget:
                    st["over_budget"] += 1
                per = r["output_count"] or 1
                units = [u for u, _q, _k in out_rows]
                lo = int(units[0] / per * (1 - cut))
                med = int(statistics.median(units) / per * (1 - cut))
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
        build_line = con.execute("SELECT build FROM recipes LIMIT 1").fetchone()[0]
        generated = con.execute("SELECT generated_at FROM recipes LIMIT 1").fetchone()[0]
    finally:
        con.close()

    rows.sort(key=lambda r: r["net_min"], reverse=True)
    report = {
        "settings": {
            "market_key": ah_settings.market_key(cfg),
            "market": cfg["market"], "player": cfg["player"],
            "budget_copper": budget, "budget_g": cfg["budget_g"],
            "sources": cfg["sources"],
            "settings_file": cfg["settings_file"],
        },
        "ah_sources": snaps, "known_source": known_source, "stats": stats,
        "budget": budget, "cut": cut, "learn_count": len(learn),
        "recipe_index": {"db": str(db), "build": build_line,
                         "generated_at": generated},
        "rows": rows,
    }
    return report, rows


def self_test():
    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    snaps = {"houses": {"data": {"auctions": [
        {"item": {"id": 1}, "buyout": 900, "quantity": 3},
        {"item": {"id": 2}, "unit_price": 40, "quantity": 10},
    ]}}, "commodities": {"data": {"auctions": [
        {"item": {"id": 2}, "unit_price": 40, "quantity": 10},
    ]}}}
    offers = offers_from(snaps)
    check("house buyout is divided by quantity", offers[1] == [(300, 3, "houses")],
          str(offers.get(1)))
    check("depth is kept per listing", offers[2] == [(40, 10, "commodities")],
          str(offers.get(2)))
    check("cost fills from the cheapest listings", cost_for(offers[2], 10) == 400)
    check("depth cap refuses more than the book holds", cost_for(offers[2], 11) is None)
    canary = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                 cli={"market.house": 999999}, env={})
    check("a market with no snapshot refuses missing_snapshot",
          _refusal("missing_snapshot",
                   lambda: build(canary, argparse.Namespace(no_cooldown=False))))
    check("canary scope reaches the snapshot filter",
          ah_settings.endpoints(canary)["auctions"]["houses"].endswith("/999999"))
    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def _refusal(code, fn):
    try:
        fn()
    except ah_settings.Refusal as exc:
        return exc.code == code
    except Exception:  # noqa: BLE001 - any other error is a failure
        return False
    return False


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "all_recipe_flips").splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ah_settings.add_arguments(ap)
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--no-cooldown", action="store_true")
    ap.add_argument("--refresh-ah", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="run the pricing self-test and exit")
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0

    try:
        if args.refresh_ah:
            subprocess.run([sys.executable, str(ah_settings.tools_dir() / "fetch_alliance_ah.py"),
                            "--houses", str(cfg["market"]["house"])], check=True)
        report, rows = build(cfg, args)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3

    snaps = report["ah_sources"]
    known_source = report["known_source"]

    print(f"AH: {ah_settings.label(cfg)} | {snaps['houses']['retrieved_at']} | "
          f"{snaps['houses']['url']}")
    print(f"Commodities: {snaps['commodities']['retrieved_at']} | "
          f"{snaps['commodities']['url']}")
    print(f"Recipe index: {report['recipe_index']['db']} | build "
          f"{report['recipe_index']['build']} | generated {report['recipe_index']['generated_at']}")
    print(f"Known recipes from {known_source['file'] if known_source else 'none'} "
          f"({known_source['retrieved_at'] if known_source else 'unknown'})")
    print(f"Learn sources on file: {report['learn_count']} records ({learn_sources().name}), "
          f"{sum(1 for r in rows if not r['known'] and r['learn_source'])} learn-needed rows annotated")
    print(f"Budget {money(report['budget'])} | AH cut {int(report['cut']*100)}% | "
          f"min/median are listing prices, not sale prices")
    for p, st in report["stats"].items():
        print(f"  {p}: {st['total']} indexed, {st['priced']} priced, {st['known']} known, "
              f"{st['unknown']} learn-needed, {st['cooldown']} cooldown, "
              f"{st['over_budget']} over budget, {st['no_price']} no AH price")

    for label, predicate in (
        ("CRAFTABLE NOW (known recipes)", lambda r: r["known"] and r["net_min"] > 0),
        ("LEARN NEEDED (not in the Blizzard profession cache)",
         lambda r: not r["known"] and r["net_min"] > 0),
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
            print(f"  [{r['profession']}] {r['name']} (spell {r['spell_id']}, "
                  f"tier {r['skill_tier']}{cd}{eff}): "
                  f"mats {money(r['cost'])} -> AH {money(r['ah_min'])}/{money(r['ah_median'])} "
                  f"({r['ah_listings']} listings) net {money(r['net_min'])}/{money(r['net_median'])}, "
                  f"max {r['max_crafts']} crafts{src}")

    Path(args.out).write_text(json.dumps(report, indent=2, default=str) + "\n",
                              encoding="utf-8", newline="")
    print("\nwrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
