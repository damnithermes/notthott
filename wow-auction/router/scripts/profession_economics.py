#!/usr/bin/env python3
"""Which professions this book pays — market-wide, and never a tier list.

The question "what professions should I take" has a half this module can answer
and a half it cannot:

  * It can price every indexed recipe with the arithmetic `all_recipe_flips.py`
    already uses — depth-priced reagents, the cheapest output listing after the
    auction cut — and report which professions' crafts clear gold on one house's
    book. **One house, one book**: never a figure spanning economies.
  * It cannot say which profession is "best" or "most powerful". Levelling
    speed, raid utility and PvP value are in no dataset here, so the page states
    that refusal in words and ranks gold only.

No character is needed. A visitor asking what to take has no recipes yet, so the
screen prices the whole index rather than one player's known list. The recipes
themselves are priced by `all_recipe_flips.screen()`; this module is a
projection over its rows, not a second pricing engine.

A profession is **ranked** only when its best craft clears a positive margin and
the output book holds at least `MIN_CRAFTS` crafts' worth of units: one listing
is not a market. A profession that clears on a thinner book is a **lead** — the
margin is real, the market is not — and the page says so instead of promoting it
to a recommendation.

Usage:
  python3 profession_economics.py
  python3 profession_economics.py --professions Alchemy Tailoring
  python3 profession_economics.py --json       # the document on stdout
  python3 profession_economics.py --self-test

`--json` prints `wow-auction-professions/1` and writes no file. A refusal is the
same `{"ok": false, "refused": ...}` object with exit 3.

Exit codes: 0 ok, 2 usage, 3 refused (named code in JSON).
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

import ah_contract
import ah_money
import ah_settings
import all_recipe_flips

SCHEMA = "wow-auction-professions/1"
# The book must hold at least this many crafts' worth of the output before the
# profession is ranked. One listing of ten units can absorb a craft, so the
# floor is units, not listings; and one craft is a sale, not a market.
MIN_CRAFTS = 2


def index_facts(db):
    """(professions in the index, build, generated_at) — decoration and scope."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        professions = [row[0] for row in con.execute(
            "SELECT profession FROM recipes WHERE profession IS NOT NULL "
            "AND profession <> '' GROUP BY profession ORDER BY profession")]
        meta = con.execute("SELECT build, generated_at FROM recipes LIMIT 1").fetchone()
    finally:
        con.close()
    return professions, (meta[0] if meta else ""), (meta[1] if meta else "")


def entry(profession, rows, indexed):
    """One profession's summary from its priced rows (best net first).

    The reason is the whole verdict and it is never inferred from the number
    alone: `no_priced_recipe`, `no_positive_margin`, `thin_book` or `ranked`.
    """
    best = rows[0] if rows else None
    if best is None:
        return {"profession": profession, "indexed": indexed, "priced": 0,
                "clearing": 0, "rankable": False, "reason": "no_priced_recipe"}
    per = best["output_count"] or 1
    need = MIN_CRAFTS * per
    finding = {
        "profession": profession,
        "indexed": indexed,
        "priced": len(rows),
        "clearing": sum(1 for row in rows if row["net_min"] > 0),
        "best_net_copper": best["net_min"],
        "best_median_copper": best["net_median"],
        "best_recipe": best["name"],
        "best_spell_id": best["spell_id"],
        "output": best["output"],
        "output_count": per,
        "cost_copper": best["cost"],
        "ah_unit_copper": best["ah_min"],
        "book_units": best["book_units"],
        "listing_count": best["listing_count"],
        "depth_crafts": best["depth_crafts"],
        "need_units": need,
    }
    if best["net_min"] <= 0:
        finding["reason"] = "no_positive_margin"
    elif best["book_units"] < need:
        finding["reason"] = "thin_book"
    else:
        finding["reason"] = "ranked"
    finding["rankable"] = finding["reason"] == "ranked"
    return finding


def project(rows, professions, stats):
    """Rows -> (ranking, leads, quiet, unpriced) in a deterministic order."""
    by_profession = {}
    for row in rows:
        by_profession.setdefault(row["profession"], []).append(row)
    findings = [entry(name, by_profession.get(name, []),
                      stats.get(name, {}).get("total", 0))
                for name in professions]

    def rank_key(finding):
        return (-finding["best_net_copper"], finding["profession"])

    def lead_key(finding):
        return (-finding["best_net_copper"], finding["profession"])

    def name_key(finding):
        return finding["profession"]

    ranking = sorted([f for f in findings if f["reason"] == "ranked"], key=rank_key)
    leads = sorted([f for f in findings if f["reason"] == "thin_book"], key=lead_key)
    quiet = sorted([f for f in findings if f["reason"] == "no_positive_margin"],
                   key=name_key)
    unpriced = sorted([f for f in findings if f["reason"] == "no_priced_recipe"],
                      key=name_key)
    return ranking, leads, quiet, unpriced


def build(cfg, args, db_path=None, kb_path=None, now=None):
    """Read the snapshot, screen the index through the flips engine, project it.

    `cfg['player']['professions']` is the chosen set: the visitor's pair when
    `--professions` was given, else every profession the recipe index carries.
    """
    snap = ah_contract.read(cfg, db_path=db_path, now=now, with_offers=True,
                            max_age_minutes=getattr(args, "max_age_minutes", None))
    db = Path(kb_path) if kb_path is not None else ah_settings.kb_db()
    chosen = list(cfg["player"]["professions"])
    screen_cfg = dict(cfg)
    screen_cfg["player"] = dict(cfg["player"], professions=chosen)
    report, rows = all_recipe_flips.screen(
        screen_cfg, snap, no_cooldown=getattr(args, "no_cooldown", False),
        kb_path=db)
    ranking, leads, quiet, unpriced = project(rows, chosen, report["stats"])
    _, build_line, generated = index_facts(db)
    return {
        "ok": True,
        "schema": SCHEMA,
        "scope": {
            "cut": cfg["market"]["cut"],
            "market": cfg["market"],
            "market_key": ah_settings.market_key(cfg),
            "settings_file": cfg["settings_file"],
        },
        "market": snap["market"],
        "freshness": snap["freshness"],
        "recipe_index": {"db": str(db), "build": build_line,
                         "generated_at": generated},
        "floor": {"min_crafts": MIN_CRAFTS, "min_net_copper": 1},
        "professions": chosen,
        "ranking": ranking,
        "leads": leads,
        "quiet": quiet,
        "unpriced": unpriced,
    }


def chosen_professions(cfg, args_asked, kb):
    """The professions to screen, or a named refusal for one the index lacks."""
    if not args_asked:
        professions, _build, _generated = index_facts(kb)
        if not professions:
            raise ah_settings.Refusal(
                "missing_recipe_index",
                f"recipe index {kb} carries no profession; nothing to rank")
        return professions
    known = set(index_facts(kb)[0])
    chosen = list(cfg["player"]["professions"])
    missing = [name for name in chosen if name not in known]
    if missing:
        raise ah_settings.Refusal(
            "profession_not_indexed",
            f"{', '.join(missing)} is not a profession the recipe index carries "
            f"({', '.join(sorted(known))})")
    return chosen


def _money_line(copper):
    return ah_money.format_copper(copper)


def self_test():
    """Fixture-driven: the projection, the floor and the refusals.

    Two clearable crafts with books deep enough to rank, one that clears on a
    one-unit book (a lead, not a rank), and a losing row that must be quiet.
    """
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
        con.executemany("INSERT INTO items (id,name) VALUES (?,?)",
                        [(1, "Ore"), (2, "Bar"), (3, "Widget"), (4, "Gem"),
                         (5, "Herb"), (6, "Flask"), (7, "Trinket")])
        con.executemany(
            "INSERT INTO recipes (spell_id,name,profession,output_item_id,"
            "output_item_name,output_count,cooldown_ms,skill_tier,required_skill,"
            "skill_source,build,generated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
                (10, "Canary Potion", "Alchemy", 3, "Widget", 2, 0, 0, 1, "trainer",
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (20, "Canary Flask", "Tailoring", 6, "Flask", 1, 0, 0, 1, "trainer",
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (21, "Thin Trinket", "Leatherworking", 7, "Trinket", 1, 0, 0, 1,
                 "trainer", "canary-build", "2026-12-01T00:00:00+00:00"),
                (22, "Losing Potion", "Enchanting", 2, "Bar", 1, 0, 0, 1,
                 "trainer", "canary-build", "2026-12-01T00:00:00+00:00"),
            ])
        con.executemany(
            "INSERT INTO recipe_reagents (spell_id,slot,item_id,item_name,count) "
            "VALUES (?,?,?,?,?)",
            [(10, 0, 1, "Ore", 2), (10, 1, 2, "Bar", 1), (20, 0, 5, "Herb", 2),
             (21, 0, 5, "Herb", 1), (22, 0, 1, "Ore", 9)])
        con.commit()
        con.close()

    args = argparse.Namespace(no_cooldown=True, max_age_minutes=None)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        kb = tmp / "kb.db"
        make_kb(kb)
        doc = ah_contract.load_fixture()
        doc["listings"] += [
            [1, 100, 1, "c"], [1, 120, 9, "c"], [2, 500, 5, "h"],
            [3, 4000, 10, "h"], [4, 900, 5, "h"], [5, 200, 4, "c"],
            [6, 3000, 3, "c"], [7, 1000, 1, "h"],
        ]
        fixture = ah_contract.build_fixture(doc, tmp / "canary.db")
        moment = ah_contract.parse_now("2026-12-03T00:10:00Z")

        base = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
        every = chosen_professions(base, None, kb)
        check("a market-wide screen reads every profession in the index",
              every == ["Alchemy", "Enchanting", "Leatherworking", "Tailoring"],
              str(every))
        cfg = dict(base, player=dict(base["player"], professions=every))
        document = build(cfg, args, db_path=fixture, kb_path=kb, now=moment)

        check("the document is its own schema and carries one market",
              document["schema"] == SCHEMA
              and document["scope"]["market_key"] == "us:horde:2:113",
              document["scope"]["market_key"])
        names = [row["profession"] for row in document["ranking"]]
        check("the ranking is by best net, gold only",
              names == ["Tailoring", "Alchemy"], str(names))
        check("deeper output book ranks, margin is after the cut",
              document["ranking"][0]["best_net_copper"] == 2390
              and document["ranking"][0]["book_units"] == 3,
              str(document["ranking"][0]))
        check("the reagent book caps the craft count",
              document["ranking"][0]["depth_crafts"] == 2,
              str(document["ranking"][0]["depth_crafts"]))
        check("a one-unit book keeps its margin and loses its rank",
              [row["profession"] for row in document["leads"]]
              == ["Leatherworking"]
              and document["leads"][0]["reason"] == "thin_book",
              str(document["leads"]))
        check("a craft that clears nothing is quiet, never ranked",
              [row["profession"] for row in document["quiet"]] == ["Enchanting"]
              and document["quiet"][0]["clearing"] == 0
              and not document["quiet"][0]["rankable"],
              str(document["quiet"]))
        check("a profession with no priced recipe is named, not dropped",
              document["unpriced"] == [])

        pair = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                   cli={"player.professions": ["Tailoring"]}, env={})
        restricted = build(dict(pair), args, db_path=fixture, kb_path=kb, now=moment)
        check("a visitor's pair restricts the screen",
              restricted["professions"] == ["Tailoring"]
              and [row["profession"] for row in restricted["ranking"]]
              == ["Tailoring"], str(restricted["professions"]))

        absent = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                     cli={"player.professions": ["Mining"]}, env={})
        check("a profession the index does not carry refuses by name",
              refusal("profession_not_indexed",
                      lambda: chosen_professions(absent, ["Mining"], kb)))

        losing = entry("Quiet", [{"net_min": -5, "net_median": -5, "name": "X",
                                  "spell_id": 1, "output": "Y", "output_count": 1,
                                  "cost": 10, "ah_min": 5, "book_units": 9,
                                  "listing_count": 3, "depth_crafts": 2}], 1)
        check("a negative best is no_positive_margin, never 'thin'",
              losing["reason"] == "no_positive_margin" and not losing["rankable"],
              str(losing))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(__doc__ or "profession_economics").splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ah_settings.add_arguments(parser)
    parser.add_argument("--no-cooldown", action="store_true",
                        help="drop recipes the game puts on a daily cooldown")
    parser.add_argument("--max-age-minutes", type=float, metavar="MIN",
                        help="refuse a stale snapshot (default $WOW_AUCTION_MAX_AGE_MIN or 180)")
    parser.add_argument("--now", metavar="STAMP",
                        help="replay instant for the freshness bound (a gate pins it)")
    parser.add_argument("--json", action="store_true",
                        help="print the document (wow-auction-professions/1) on "
                             "stdout and write nothing; the site dispatches this mode")
    parser.add_argument("--self-test", action="store_true",
                        help="run the fixture-driven projection self-test and exit")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail},
                         indent=2))
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0

    asked = list(args.professions) if args.professions else None
    try:
        kb = ah_settings.kb_db()
        chosen = chosen_professions(cfg, asked, kb)
        cfg = dict(cfg, player=dict(cfg["player"], professions=chosen))
        document = build(cfg, args, now=args.now, kb_path=kb)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail},
                         indent=2))
        return 3

    if args.json:
        print(json.dumps(document, indent=2, default=str))
        return 0

    scope = document["scope"]
    print(f"AH: market {scope['market_key']} | cut {int(scope['cut'] * 100)}% | "
          f"snapshot {document['freshness']['retrieved_at']} "
          f"({document['freshness']['age_seconds'] // 60}m old)")
    print(f"Recipe index: {document['recipe_index']['db']} | build "
          f"{document['recipe_index']['build']}")
    print(f"Ranked on gold only, one house's book. A book must hold "
          f"{MIN_CRAFTS} crafts' worth of the output to rank.")
    for label, rows in (("RANKED", document["ranking"]),
                        ("LEADS (thin book, not a market)", document["leads"]),
                        ("NO POSITIVE MARGIN", document["quiet"]),
                        ("NO PRICED RECIPE", document["unpriced"])):
        print(f"\n{label} — {len(rows)}")
        for row in rows:
            if row["reason"] == "no_priced_recipe":
                print(f"  {row['profession']}: {row['indexed']} indexed, none priced")
                continue
            print(f"  {row['profession']}: {row['clearing']}/{row['priced']} priced "
                  f"clear | best {row['best_recipe']} net "
                  f"{_money_line(row['best_net_copper'])}/"
                  f"{_money_line(row['best_median_copper'])} | book "
                  f"{row['book_units']} units ({row['listing_count']} listings), "
                  f"need {row['need_units']}, depth {row['depth_crafts']} crafts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
