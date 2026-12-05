#!/usr/bin/env python3
"""Screen every indexed recipe of the scoped professions against the live AH snapshot.

Prices come from `ah_contract.py` — one reader over `ah_cache.db` keyed by the
market and player scope from `ah_settings.py`. The dated JSON archive and the
TSM CSV are not price sources; a snapshot that is missing, stale, for another
market, or without this player's profession row refuses by name (exit 3).

Known recipes come from the same cache row the contract validated, so the
screen cannot price one player's recipes with another player's profession state.

Usage:
  python3 all_recipe_flips.py
  python3 all_recipe_flips.py --professions Alchemy Enchanting --budget-g 53
  python3 all_recipe_flips.py --character another-player --house 113 --cut 0.07
  python3 all_recipe_flips.py --refresh-ah --no-cooldown --limit 20
  python3 all_recipe_flips.py --scope          # resolved scope + provenance
  python3 all_recipe_flips.py --json           # the report document on stdout

`--json` prints the same report the human run writes to `--out`, as
`wow-auction-flips/1`, and writes no file. The site dispatches this mode; a
refusal is the same `{"ok": false, "refused": ...}` object on exit 3.

Exit codes: 0 ok, 2 usage, 3 refused (named code in JSON).
"""
import argparse
import json
import sqlite3
import statistics
import sys
from pathlib import Path

import absent
import ah_contract
import ah_money
import ah_settings

OUT_DEFAULT = Path.home() / ".hermes/cache/scratch/all-recipe-flips.json"
FLIPS_SCHEMA = "wow-auction-flips/1"


def learn_sources():
    return ah_settings.tools_dir() / "learn_sources.json"


def _offer_units(offers):
    """Units listed in one item's sorted offer list; (unit, qty) rows, qty second."""
    return sum(int(row[1]) for row in offers)


def load_learn():
    """spell_id -> learn-source record, from the hand-verified sources file."""
    learn = {}
    sources = learn_sources()
    if sources.exists():
        for rec in json.loads(sources.read_text(encoding="utf-8")).get("records", []):
            learn[int(rec["spell_id"])] = rec
    return learn


def screen(cfg, snap, no_cooldown=False, kb_path=None, learn=None):
    """Price every scoped recipe against `snap`. Returns (report, rows)."""
    learn = learn if learn is not None else load_learn()
    offers = snap.offers
    known = snap.known
    recorded = snap.known_state == "recorded"
    db = Path(kb_path) if kb_path is not None else ah_settings.kb_db()
    budget = cfg["budget_copper"]
    cut = cfg["market"]["cut"]

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        ah_settings.check_kb_schema(con)
        names = {r["id"]: r["name"] for r in con.execute("SELECT id,name FROM items")}

        rows, stats = [], {}
        for prof in cfg["player"]["professions"]:
            recipes = list(con.execute("SELECT * FROM recipes WHERE profession=?",
                                       (prof,)))
            st = {"total": len(recipes), "priced": 0, "known": 0,
                  "unknown": 0, "cooldown": 0, "over_budget": 0, "no_price": 0}
            if not recorded:
                # The payload did not list this character's recipes: every row
                # is unpriced-by-knowledge, not "learn needed".
                absent.null(st, "known", "no_data")
                absent.null(st, "unknown", "no_data")
            for r in recipes:
                if r["cooldown_ms"]:
                    st["cooldown"] += 1
                if no_cooldown and r["cooldown_ms"]:
                    continue
                reags = list(con.execute(
                    "SELECT item_id,count FROM recipe_reagents WHERE spell_id=?",
                    (r["spell_id"],)))
                need = {}
                for rr in reags:
                    need[rr["item_id"]] = need.get(rr["item_id"], 0) + int(rr["count"] or 1)
                mats, missing_price = {}, False
                for iid, qty in need.items():
                    cost = ah_contract.cost_for(offers.get(iid, []), qty)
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
                # Market ceilings: the units the reagent books can actually fill, and
                # the units the output book holds. `max_crafts` is a purse cap and
                # answering "what size is this play" from it recommends crafts the
                # reagents cannot supply (#32).
                depth_crafts = None
                for iid, qty in need.items():
                    fillable = _offer_units(offers.get(iid, [])) // qty if qty else 0
                    depth_crafts = fillable if depth_crafts is None else min(depth_crafts, fillable)
                book_units = _offer_units(out_rows)
                per = r["output_count"] or 1
                units = [u for u, _q, _k in out_rows]
                lo = int(units[0] / per * (1 - cut))
                med = int(statistics.median(units) / per * (1 - cut))
                is_known = r["name"].casefold() in known
                if recorded:
                    st["known" if is_known else "unknown"] += 1
                row = {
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
                    "listing_count": len(units), "net_min": lo - cost, "net_median": med - cost,
                    "max_crafts": budget // cost if cost else 0,
                    "book_units": book_units, "depth_crafts": depth_crafts or 0,
                }
                if not recorded:
                    absent.null(row, "known", "no_data")
                # A purse cap needs a cost to divide by, and a reagent cap needs
                # a reagent list: with neither, zero is a limit nobody applied.
                if not cost:
                    absent.null(row, "max_crafts", "not_applicable")
                if depth_crafts is None:
                    absent.null(row, "depth_crafts", "not_applicable")
                rows.append(row)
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
        "snapshot": snap.data,
        "known_source": snap["sources"]["professions"],
        "stats": stats,
        "budget": budget, "cut": cut, "learn_count": len(learn),
        "recipe_index": {"db": str(db), "build": build_line,
                         "generated_at": generated},
        "rows": rows,
    }
    return report, rows


def build(cfg, args, db_path=None, kb_path=None, now=None):
    """Read the snapshot through the contract, then price the scoped recipes."""
    snap = ah_contract.read(cfg, db_path=db_path, now=now, with_offers=True,
                            max_age_minutes=getattr(args, "max_age_minutes", None))
    return screen(cfg, snap, no_cooldown=args.no_cooldown, kb_path=kb_path)


def self_test():
    """Fixture-driven: the contract's refusals reach this screen, and the pricing
    math (depth-filled reagent cost, known state, budget) is exact."""
    import tempfile

    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    def refusal(code, fn):
        try:
            fn()
        except ah_settings.Refusal as exc:
            return exc.code == code
        except Exception:  # noqa: BLE001 - any other error is a failure
            return False
        return False

    def make_kb(path):
        con = sqlite3.connect(str(path))
        con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        con.execute("CREATE TABLE recipes (spell_id INTEGER PRIMARY KEY, name TEXT, "
                    "profession TEXT, output_item_id INTEGER, output_item_name TEXT, "
                    "output_count INTEGER, cooldown_ms INTEGER, skill_tier INTEGER, "
                    "required_skill INTEGER, skill_source TEXT, build TEXT, "
                    "generated_at TEXT)")
        con.execute("CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, "
                    "item_id INTEGER, item_name TEXT, count INTEGER)")
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        con.executemany("INSERT INTO items (id,name) VALUES (?,?)",
                        [(1, "Ore"), (2, "Bar"), (3, "Widget"), (4, "Gem"),
                         (99, "Unlisted Dust")])
        con.executemany(
            "INSERT INTO recipes (spell_id,name,profession,output_item_id,output_item_name,"
            "output_count,cooldown_ms,skill_tier,required_skill,skill_source,build,"
            "generated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
                (10, "Canary Potion", "Alchemy", 3, "Widget", 2, 0, 0, 1, "trainer",
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (11, "Known Trinket", "Alchemy", 4, "Gem", 1, 0, 0, 50, "trainer",
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (12, "Cooldown Thing", "Alchemy", 3, "Widget", 1, 3600000, 0, 100, "trainer",
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (13, "Unpriced Thing", "Alchemy", 4, "Gem", 1, 0, 0, 150, "trainer",
                 "canary-build", "2026-12-01T00:00:00+00:00"),
            ])
        con.executemany(
            "INSERT INTO recipe_reagents (spell_id,slot,item_id,item_name,count) VALUES (?,?,?,?,?)",
            [(10, 0, 1, "Ore", 2), (10, 1, 2, "Bar", 1), (11, 0, 1, "Ore", 1),
             (12, 0, 1, "Ore", 1), (13, 0, 99, "Unlisted Dust", 3)])
        con.execute("INSERT INTO meta (key,value) VALUES ('build','canary-build')")
        con.commit()
        con.close()

    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    args = argparse.Namespace(no_cooldown=False, max_age_minutes=None)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        kb = tmp / "kb.db"
        make_kb(kb)

        doc = ah_contract.load_fixture()
        doc["listings"] += [
            [1, 100, 1, "c"], [1, 120, 9, "c"],   # depth: 2 ore cost 220, not 200
            [2, 500, 5, "h"],
            [3, 4000, 10, "h"],
            [4, 900, 5, "h"],
        ]
        fixture = ah_contract.build_fixture(doc, tmp / "canary.db")
        moment = ah_contract.parse_now("2026-12-03T00:10:00Z")

        report, rows = build(cfg, args, db_path=fixture, kb_path=kb, now=moment)
        by_spell = {row["spell_id"]: row for row in rows}
        check("the screen prices through the contract snapshot",
              report["snapshot"]["schema"] == ah_contract.SCHEMA)
        check("the report carries freshness and per-source provenance",
              report["snapshot"]["freshness"]["age_seconds"] == 600
              and report["snapshot"]["sources"]["commodities"]["url"].endswith("/113/commodities"))
        check("known state comes from the contract's player row",
              by_spell[10]["known"] is True and by_spell[11]["known"] is False)
        check("reagent cost fills from the cheapest listings (depth-aware)",
              by_spell[10]["cost"] == 220 + 500, str(by_spell[10]["cost"]))
        check("net is min listing after cut minus reagent cost",
              by_spell[10]["net_min"] == int(4000 / 2 * (1 - 0.07)) - 720,
              str(by_spell[10]["net_min"]))
        check("rows sort by net", [r["spell_id"] for r in rows] == [12, 10, 11],
              str([r["spell_id"] for r in rows]))
        check("budget caps the craft count",
              by_spell[10]["max_crafts"] == cfg["budget_copper"] // 720,
              str(by_spell[10]["max_crafts"]))
        check("market depth and book size are reported next to the purse cap",
              by_spell[10]["depth_crafts"] == 5 and by_spell[10]["book_units"] == 10,
              f"{by_spell[10]['depth_crafts']} crafts / {by_spell[10]['book_units']} units")
        check("money is gold at 10,000 copper, and parses back",
              ah_money.format_copper(10_000) == "1g 0s 0c"
              and ah_money.parse_money("1g 0s 0c") == 10_000,
              ah_money.format_copper(10_000))
        check("stats count priced, known, cooldown and no-price",
              report["stats"]["Alchemy"] == {"total": 4, "priced": 3, "known": 1,
                                             "unknown": 2, "cooldown": 1,
                                             "over_budget": 0, "no_price": 1},
              str(report["stats"]["Alchemy"]))

        off, off_rows = build(cfg, argparse.Namespace(no_cooldown=True,
                                                      max_age_minutes=None),
                              db_path=fixture, kb_path=kb, now=moment)
        check("--no-cooldown drops the cooldown recipe",
              off["stats"]["Alchemy"]["total"] == 4 and 12 not in
              {r["spell_id"] for r in off_rows})

        check("a stale snapshot refuses before pricing",
              refusal("stale_snapshot", lambda: build(
                  cfg, argparse.Namespace(no_cooldown=False, max_age_minutes=1),
                  db_path=fixture, kb_path=kb, now=moment)))
        other = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                   cli={"market.house": 111}, env={})
        check("a different market refuses instead of pricing the wrong cache",
              refusal("market_mismatch", lambda: build(other, args,
                                                       db_path=fixture, kb_path=kb,
                                                       now=moment)))

        no_player = json.loads(json.dumps(doc))
        no_player["players"] = {}
        path = ah_contract.build_fixture(no_player, tmp / "no-player.db")
        check("a cache without this player refuses no_player_snapshot",
              refusal("no_player_snapshot", lambda: build(cfg, args,
                                                          db_path=path, kb_path=kb,
                                                          now=moment)))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "all_recipe_flips").splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ah_settings.add_arguments(ap)
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--no-cooldown", action="store_true")
    ap.add_argument("--refresh-ah", action="store_true",
                    help="run wow_ah_sync.py for this scope first")
    ap.add_argument("--max-age-minutes", type=float, metavar="MIN",
                    help="refuse a stale snapshot (default $WOW_AUCTION_MAX_AGE_MIN or 180)")
    ap.add_argument("--self-test", action="store_true",
                    help="run the pricing self-test and exit")
    ap.add_argument("--json", action="store_true",
                    help="print the report document (wow-auction-flips/1) on stdout "
                         "and write nothing; the site dispatches this mode")
    ap.add_argument("--now", metavar="STAMP",
                    help="replay instant for the freshness bound (a gate pins it)")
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
            import wow_ah_sync
            wow_ah_sync.run(cfg)
        report, rows = build(cfg, args, now=args.now)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3

    if args.json:
        # The document half of the contract, with no file written: a request
        # that dispatches this mode leaves the data root unchanged.
        document = dict(report, ok=True, schema=FLIPS_SCHEMA)
        print(json.dumps(document, indent=2, default=str))
        return 0

    snapshot = report["snapshot"]
    known_source = report["known_source"]

    print(f"AH: {ah_settings.label(cfg)} | market {report['settings']['market_key']} | "
          f"snapshot {snapshot['freshness']['retrieved_at']} "
          f"({snapshot['freshness']['age_seconds'] // 60}m old)")
    print(f"Depth: {snapshot['market']['listings']} listings, "
          f"{snapshot['market']['units']} units, {snapshot['market']['items']} items | "
          f"houses {snapshot['sources']['houses']['url']}")
    print(f"Commodities: {snapshot['sources']['commodities']['retrieved_at']} | "
          f"{snapshot['sources']['commodities']['url']}")
    print(f"Recipe index: {report['recipe_index']['db']} | build "
          f"{report['recipe_index']['build']} | generated {report['recipe_index']['generated_at']}")
    known_count = known_source["known_recipes"]
    known_line = ("not recorded in this build" if known_count is None else
                  f"{known_count} from {known_source['character']}")
    print(f"Known recipes: {known_line} "
          f"({known_source['retrieved_at']}, {known_source['url']})")
    if known_source.get("known_state") == "recorded":
        print(f"Learn sources on file: {report['learn_count']} records "
              f"({learn_sources().name}), "
              f"{sum(1 for r in rows if not r['known'] and r['learn_source'])} "
              f"learn-needed rows annotated")
    else:
        print(f"Learn sources on file: {report['learn_count']} records "
              f"({learn_sources().name}); the profession cache listed no known "
              f"recipes, so no row claims to need learning")
    print(f"Budget {ah_money.format_copper(report['budget'])} | AH cut {int(report['cut']*100)}% | "
          f"min/median are listing prices, not sale prices")
    for p, st in report["stats"].items():
        base = (f"{st['total']} indexed, {st['priced']} priced, "
                f"{st['cooldown']} cooldown, {st['over_budget']} over budget, "
                f"{st['no_price']} no AH price")
        if st.get("known") is None:
            print(f"  {p}: {base}, known state not recorded in this build")
        else:
            print(f"  {p}: {base}, {st['known']} known, "
                  f"{st['unknown']} learn-needed")

    if known_source.get("known_state") != "recorded":
        print("\nNo craftable or learn-needed list: the profession cache did not "
              "record this character's known recipes, so no row can say which "
              "side it is on.")
        Path(args.out).write_text(json.dumps(report, indent=2, default=str) + "\n",
                                  encoding="utf-8", newline="")
        print("\nwrote", args.out)
        return 0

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
                  f"mats {ah_money.format_copper(r['cost'])} -> AH {ah_money.format_copper(r['ah_min'])}/"
                  f"{ah_money.format_copper(r['ah_median'])} "
                  f"({r['listing_count']} listings) net {ah_money.format_copper(r['net_min'])}/"
                  f"{ah_money.format_copper(r['net_median'])}, "
                  f"max {r['max_crafts']} by budget, {r['depth_crafts']} by reagents, "
                  f"{r['book_units']} units listed{src}")

    Path(args.out).write_text(json.dumps(report, indent=2, default=str) + "\n",
                              encoding="utf-8", newline="")
    print("\nwrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
