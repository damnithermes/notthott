#!/usr/bin/env python3
"""auction_report.py — the per-player report a no-AI frontend reads.

`auction_plan.py` answers "what should this purse craft". This wraps that plan in
one deterministic document: the player, the scope, the snapshot's freshness, the
plan itself, and a liquidity index for every output it prices — floor, median,
market unit, the sale price after the cut, and the price ladder up to the fast
band. The floor alone is not a price (one 1-copper posting must not value a
9,000-unit book), so the frontend gets both ends and the curve between them.

The report is a strict superset of the plan document: every plan key stays where
`auction_plan.py` put it, plus `headline`, `as_of`, `player` and `liquidity`.
Before it is returned, `verify_report()` re-checks the plan's invariants (budget,
shared depth, sale band) and the report's own (copper is integer, curves are
monotone, every sale has a liquidity block). A document that contradicts itself
refuses `report_invariant_failed` instead of being written.

No AI and no clock: the document is JSON with sorted keys and integer copper.
The same cache at the same `--now` is byte-identical, so it can be diffed,
cached and served. Exit codes: 0 ok, 2 usage/self-test failure, 3 refused (named
code in JSON), 1 operational.

Usage:
  python3 auction_report.py --budget-g 30
  python3 auction_report.py --json --out /tmp/report.json
  python3 auction_report.py --db testing/fixtures/ah-contract/snapshot-canary.db
  python3 auction_report.py --professions Alchemy Tailoring --allow-cooldown
  python3 auction_report.py --self-test
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import ah_contract
import ah_settings
import auction_plan

REPORT_SCHEMA = "wow-auction-report/1"
ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "testing/fixtures/auction-report"
SNAPSHOT_FIXTURE = FIXTURES / "snapshot-canary.json"
THIN_FIXTURE = FIXTURES / "snapshot-thin-sales.json"
RECIPE_FIXTURE = FIXTURES / "known-recipes.json"
OUT_DEFAULT = Path.home() / ".hermes/cache/scratch/auction-report.json"

REQUIRED_KEYS = (
    "ok", "schema", "plan_schema", "ledger", "headline", "as_of", "scope",
    "player", "snapshot", "recipe_index", "budget", "totals", "empty_reason",
    "crafts", "depth", "sales", "liquidity", "skipped", "candidates",
)


# --------------------------------------------------------------- fixtures
def load_fixture(path=None):
    path = Path(path or SNAPSHOT_FIXTURE)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ah_settings.Refusal("missing_fixture", f"cannot read fixture {path}: {exc}")
    except ValueError as exc:
        raise ah_settings.Refusal("missing_fixture", f"fixture {path} is not JSON: {exc}")


def build_kb(doc, path, reagent_name_column="item_name"):
    """Materialise a known-recipes fixture as the KB index the planner reads.

    `reagent_name_column="name"` builds the old, drifted shape on purpose: the
    negative control requires that to be a named refusal, not a traceback.
    """
    if reagent_name_column not in ("item_name", "name"):
        raise ValueError("reagent_name_column must be item_name or name")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        con.execute(
            "CREATE TABLE recipes (spell_id INTEGER PRIMARY KEY, name TEXT, "
            "profession TEXT, output_item_id INTEGER, output_item_name TEXT, "
            "output_count INTEGER, cooldown_ms INTEGER, skill_tier INTEGER, "
            "required_skill INTEGER, skill_source TEXT, build TEXT, "
            "generated_at TEXT)")
        con.execute(
            "CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, "
            "item_id INTEGER, %s TEXT, count INTEGER)" % reagent_name_column)
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        # The vendor watch reads item_sources; a fixture KB carries the table so
        # a gate can plant a vendor row, empty or not.
        con.execute("CREATE TABLE item_sources (item_id INTEGER, kind TEXT, "
                    "name TEXT, zone TEXT, extra TEXT)")
        con.executemany(
            "INSERT INTO item_sources (item_id, kind, name, zone, extra) "
            "VALUES (?, ?, ?, ?, ?)",
            [(int(source["item_id"]), str(source.get("kind") or "vendor"),
              source.get("name"), source.get("zone"), source.get("extra"))
             for source in doc.get("item_sources") or []])
        con.executemany("INSERT INTO items (id, name) VALUES (?, ?)",
                        [(int(item_id), str(name)) for item_id, name in doc["items"]])
        columns = ("spell_id", "name", "profession", "output_item_id",
                   "output_item_name", "output_count", "cooldown_ms",
                   "skill_tier", "required_skill", "skill_source")
        con.executemany(
            "INSERT INTO recipes (" + ", ".join(columns) + ", build, generated_at) "
            "VALUES (" + ", ".join("?" * (len(columns) + 2)) + ")",
            [tuple(recipe.get(column) for column in columns)
             + (doc.get("build"), doc.get("generated_at"))
             for recipe in doc["recipes"]])
        con.executemany(
            "INSERT INTO recipe_reagents (spell_id, slot, item_id, %s, count) "
            "VALUES (?, ?, ?, ?, ?)" % reagent_name_column,
            [(int(recipe["spell_id"]), slot, int(item_id), str(name), int(count))
             for recipe in doc["recipes"]
             for slot, (item_id, name, count) in enumerate(recipe["reagents"])])
        con.executemany("INSERT INTO meta (key, value) VALUES (?, ?)",
                        [("build", str(doc.get("build"))),
                         ("generated_at", str(doc.get("generated_at")))])
        con.commit()
    finally:
        con.close()
    return path


# ------------------------------------------------------------- liquidity
def liquidity_window(offers, cut):
    """Floor-to-fast-band view of one book: both ends, the spread and the ladder.

    The plan's curve is per listing, so several listings at the same unit price
    produce repeated rungs. The ladder a frontend shows is per price: keep the
    last cumulative count for each run of equal prices, which leaves a strictly
    ascending curve that still starts at the floor.
    """
    block = auction_plan.liquidity(offers, cut)
    if block is None:
        return None
    prices = [int(unit) for unit, *_ in offers]
    ladder = []
    for level in block["curve"]:
        price, units = int(level["unit_price"]), int(level["units_at_or_below"])
        if ladder and ladder[-1]["unit_price"] == price:
            ladder[-1]["units_at_or_below"] = units
        else:
            ladder.append({"unit_price": price, "units_at_or_below": units})
    return {
        "units": block["units"],
        "listings": block["listings"],
        "fast_units": block["fast_units"],
        "floor_unit": block["floor_unit"],
        "median_unit": block["median_unit"],
        "market_unit": block["market_unit"],
        "max_unit": max(prices),
        "spread_copper": int(block["market_unit"] - block["floor_unit"]),
        "sale_unit_after_cut": block["sale_unit_after_cut"],
        "curve": ladder,
        "curve_truncated": block["curve_truncated"],
    }


# ------------------------------------------------------------------ report
def compose(cfg, snap, plan_doc):
    """Build the report document around an already-planned plan."""
    cut = cfg["market"]["cut"]
    professions = snap["sources"]["professions"]
    totals = plan_doc["totals"]
    liquidity = {}
    # One client-table call for every sale row this report quotes a vendor price
    # on, instead of one call per row.
    ah_contract.vendor_prefetch({int(key) for key in plan_doc["sales"]})
    for key, sale in plan_doc["sales"].items():
        block = liquidity_window(snap.offers.get(int(key), []), cut)
        if block is None:
            continue
        block["item_id"] = int(key)
        block["name"] = sale["name"]
        vendor = ah_contract.vendor_block(int(key))
        if vendor is not None:
            block["vendor"] = vendor
        liquidity[key] = block

    crafts = plan_doc["crafts"]
    return {
        "ok": True,
        "schema": REPORT_SCHEMA,
        "plan_schema": auction_plan.PLAN_SCHEMA,
        "ledger": plan_doc["ledger"],
        "headline": {
            "verdict": "craft" if crafts else "no_craft",
            "empty_reason": plan_doc["empty_reason"],
            "crafts": totals["crafts"],
            "distinct_recipes": totals["distinct_recipes"],
            "spend_copper": totals["spent_copper"],
            "revenue_copper": totals["revenue_copper"],
            "profit_copper": totals["profit_copper"],
            "roi": totals["roi"],
        },
        "as_of": {
            "now": snap["freshness"]["now"],
            "retrieved_at": snap["freshness"]["retrieved_at"],
            "age_seconds": snap["freshness"]["age_seconds"],
            "max_age_seconds": snap["freshness"]["max_age_seconds"],
            "oldest_source": snap["freshness"]["oldest_source"],
        },
        "scope": plan_doc["scope"],
        "player": {
            "character": cfg["player"]["character"],
            "professions": professions["professions"],
            "known_recipes": professions["known_recipes"],
        },
        "snapshot": plan_doc["snapshot"],
        "recipe_index": plan_doc["recipe_index"],
        "budget": plan_doc["budget"],
        "totals": totals,
        "empty_reason": plan_doc["empty_reason"],
        "crafts": crafts,
        "depth": plan_doc["depth"],
        "sales": plan_doc["sales"],
        "liquidity": liquidity,
        "skipped": plan_doc["skipped"],
        "candidates": plan_doc["candidates"],
    }


def _copper_leaks(value, path="", leaks=None):
    """Every key ending in _copper must hold an int, never a float or bool."""
    leaks = [] if leaks is None else leaks
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}" if path else str(key)
            if str(key).endswith("_copper") and not (
                    isinstance(item, int) and not isinstance(item, bool)):
                leaks.append(f"{where}={item!r}")
            _copper_leaks(item, where, leaks)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _copper_leaks(item, f"{path}[{index}]", leaks)
    return leaks


def _curve_problems(block):
    problems = []
    curve = block.get("curve") or []
    if not curve:
        return [f"{block.get('name')}: liquidity curve is empty"]
    if int(curve[0]["unit_price"]) != int(block["floor_unit"]):
        problems.append(f"{block['name']}: curve does not start at the floor")
    last_price = last_units = -1
    for level in curve:
        price, units = int(level["unit_price"]), int(level["units_at_or_below"])
        if price <= last_price:
            problems.append(f"{block['name']}: curve prices are not ascending")
        if units < last_units:
            problems.append(f"{block['name']}: curve depth goes backwards")
        last_price, last_units = price, units
    if last_units > int(block["units"]):
        problems.append(f"{block['name']}: curve counts more units than the book")
    return problems


def verify_report(doc):
    """Every invariant the report claims, re-checked on the emitted document."""
    problems = list(auction_plan.verify_plan(doc))
    if doc.get("ok") is not True:
        problems.append("report is not ok")
    if doc.get("schema") != REPORT_SCHEMA:
        problems.append(f"schema is {doc.get('schema')!r}, expected {REPORT_SCHEMA!r}")
    if doc.get("plan_schema") != auction_plan.PLAN_SCHEMA:
        problems.append(f"plan_schema is {doc.get('plan_schema')!r}")
    missing = [key for key in REQUIRED_KEYS if key not in doc]
    if missing:
        problems.append("missing report keys: " + ", ".join(missing))
        return problems

    scope = doc["scope"]
    player = doc["player"]
    if player["character"] != scope["player"]["character"]:
        problems.append("player block names another character than the scope")
    if not player["professions"]:
        problems.append("player block has no professions")
    if not isinstance(player["known_recipes"], int):
        problems.append("player.known_recipes is not an integer")

    totals = doc["totals"]
    headline = doc["headline"]
    if headline["verdict"] not in ("craft", "no_craft"):
        problems.append("headline verdict is not craft/no_craft")
    if (headline["verdict"] == "craft") != bool(doc["crafts"]):
        problems.append("headline verdict disagrees with the craft list")
    for key in ("crafts", "spend_copper", "revenue_copper", "profit_copper", "roi"):
        total_key = "spent_copper" if key == "spend_copper" else key
        if headline[key] != totals[total_key]:
            problems.append(f"headline.{key} disagrees with totals.{total_key}")
    if headline["empty_reason"] != doc["empty_reason"]:
        problems.append("headline empty_reason disagrees with the report")

    as_of = doc["as_of"]
    if as_of["age_seconds"] > as_of["max_age_seconds"]:
        problems.append("as_of carries a snapshot past its own bound")
    freshness = doc["snapshot"]["freshness"]
    if as_of["now"] != freshness["now"] or as_of["retrieved_at"] != freshness["retrieved_at"]:
        problems.append("as_of disagrees with the snapshot freshness block")

    cut = scope["cut"]
    for line in doc["crafts"]:
        if line["profit_copper"] != line["revenue_copper"] - line["spent_copper"]:
            problems.append(f"{line['recipe']}: profit does not equal revenue minus spend")
        if sum(entry["copper"] for entry in line["reagents"]) != line["spent_copper"]:
            problems.append(f"{line['recipe']}: reagent copper does not sum to the craft spend")
        if line["sale_unit_after_cut"] != int(line["sale_unit_after_cut"]) or \
                line["sale_unit_after_cut"] <= 0:
            problems.append(f"{line['recipe']}: sale unit is not a positive integer")

    for key, block in doc["liquidity"].items():
        if block["sale_unit_after_cut"] != int(block["market_unit"] * (1 - cut)):
            problems.append(f"{block['name']}: sale unit is not the market price after the cut")
        if block["fast_units"] != auction_plan.fast_units(block["units"]):
            problems.append(f"{block['name']}: fast band does not match the book's units")
        if not block["floor_unit"] <= block["market_unit"] <= block["max_unit"]:
            problems.append(f"{block['name']}: floor/market/max are out of order")
        if block["spread_copper"] != block["market_unit"] - block["floor_unit"]:
            problems.append(f"{block['name']}: spread does not equal market minus floor")
        problems.extend(_curve_problems(block))

    for key in doc["sales"]:
        if key not in doc["liquidity"]:
            problems.append(f"sales[{key}] has no liquidity block")

    leaks = _copper_leaks(doc)
    if leaks:
        problems.append("non-integer copper: " + ", ".join(leaks[:3]))
    return problems


def report(cfg, snap, kb_path=None, allow_cooldown=False, ledger="shared"):
    """The report for this scope, or a named refusal. `ledger` is test-only."""
    doc = compose(cfg, snap, auction_plan.plan(
        cfg, snap, kb_path=kb_path, allow_cooldown=allow_cooldown, ledger=ledger))
    problems = verify_report(doc)
    if problems:
        raise ah_settings.Refusal(
            "report_invariant_failed",
            "the report contradicts its own plan: " + "; ".join(problems))
    return doc


# ----------------------------------------------------------------- testing
def self_test():
    """Pinned fixtures: the plan, the liquidity index, and every refusal."""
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

    base = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    both = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                               cli={"player.professions": ["Alchemy", "Tailoring"]}, env={})
    moment = ah_contract.parse_now("2026-12-03T00:10:00Z")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        kb = build_kb(load_fixture(RECIPE_FIXTURE), tmp / "kb.db")
        cache = ah_contract.build_fixture(load_fixture(SNAPSHOT_FIXTURE),
                                          tmp / "canary.db")
        thin = ah_contract.build_fixture(load_fixture(THIN_FIXTURE), tmp / "thin.db")

        def run(cfg, db, **kwargs):
            snap = ah_contract.read(cfg, db_path=db, now=moment, with_offers=True,
                                    max_age_minutes=kwargs.pop("max_age_minutes", None))
            return report(cfg, snap, kb_path=kb, **kwargs)

        doc = run(base, cache)
        lines = {line["spell_id"]: line for line in doc["crafts"]}
        check("report keeps the plan schema and names its report schema",
              doc["schema"] == REPORT_SCHEMA
              and doc["plan_schema"] == auction_plan.PLAN_SCHEMA)
        check("report names the player and both professions from the snapshot",
              doc["player"]["character"] == "canary-player"
              and [entry["name"] for entry in doc["player"]["professions"]]
              == ["Alchemy", "Tailoring"], json.dumps(doc["player"]))
        check("headline says there is a plan, and agrees with the totals",
              doc["headline"]["verdict"] == "craft"
              and doc["headline"]["profit_copper"] == doc["totals"]["profit_copper"])
        check("the potion is planned at the depth-priced reagent cost",
              10 in lines and lines[10]["spent_copper"] == 100 + 120 + 500,
              json.dumps(lines.get(10)))
        check("potion revenue is the market unit after the cut, times units",
              10 in lines and lines[10]["revenue_copper"] == 2 * int(4000 * (1 - 0.07)),
              str(lines.get(10, {}).get("revenue_copper")))
        check("the second craft is re-costed deeper in the ore book",
              11 in lines and lines[11]["spent_copper"] == 120,
              json.dumps(lines.get(11)))
        check("the plan totals add up across both crafts",
              doc["totals"]["crafts"] == 2 and doc["totals"]["spent_copper"] == 840
              and doc["totals"]["revenue_copper"]
              == sum(line["revenue_copper"] for line in doc["crafts"])
              and doc["totals"]["profit_copper"]
              == doc["totals"]["revenue_copper"] - 840, json.dumps(doc["totals"]))

        widget = doc["sales"]["3"]
        check("a sale block carries the floor, not only the market price",
              widget["floor_unit"] == 4000 and widget["market_unit"] == 4000
              and widget["planned_units"] == 2 and widget["fast_units"] == 2,
              json.dumps(widget))
        check("the sale price is the market unit after the cut",
              widget["sale_unit_after_cut"] == int(4000 * (1 - 0.07)),
              str(widget["sale_unit_after_cut"]))
        check("the liquidity index adds median, max and spread to the sale block",
              doc["liquidity"]["3"]["median_unit"] == 4000
              and doc["liquidity"]["3"]["max_unit"] == 4000
              and doc["liquidity"]["3"]["spread_copper"] == 0,
              json.dumps(doc["liquidity"]["3"]))
        check("the curve starts at the floor and covers the whole thin book",
              doc["liquidity"]["3"]["curve"]
              == [{"unit_price": 4000, "units_at_or_below": 10}],
              json.dumps(doc["liquidity"]["3"]["curve"]))
        check("depth is drawn once: bought units equal the craft lines",
              doc["depth"]["1"]["bought_units"] == 3
              and doc["depth"]["1"]["left_units"] == 7
              and doc["depth"]["2"]["bought_units"] == 1,
              json.dumps(doc["depth"]))
        check("the report passes its own invariant check", verify_report(doc) == [],
              str(verify_report(doc)[:2]))
        check("an indexed recipe the player does not know is counted, not planned",
              doc["recipe_index"]["unknown_recipes"] == 1,
              json.dumps(doc["recipe_index"]))
        check("the same cache and --now produce a byte-identical report",
              json.dumps(run(base, cache), sort_keys=True)
              == json.dumps(doc, sort_keys=True))

        shared = run(both, cache)
        check("a second profession spends the same purse",
              sorted({line["profession"] for line in shared["crafts"]})
              == ["Alchemy", "Tailoring"],
              str(sorted({line["profession"] for line in shared["crafts"]})))
        check("a shared herb stack is never double-spent",
              shared["depth"]["5"]["bought_units"] == 2
              and shared["depth"]["5"]["left_units"] == 2,
              json.dumps(shared["depth"]["5"]))

        thin_doc = run(base, thin)
        statuses = {entry["spell_id"]: entry["status"] for entry in thin_doc["candidates"]}
        check("a thin sale book parks the potion at sale_depth",
              statuses.get(10) == "sale_depth" and 10 not in
              {line["spell_id"] for line in thin_doc["crafts"]}, str(statuses))
        check("the thin book still plans the craft that fits it",
              [line["spell_id"] for line in thin_doc["crafts"]] == [11],
              str([line["spell_id"] for line in thin_doc["crafts"]]))

        # refusals ---------------------------------------------------------
        check("a cache that was never written refuses missing_snapshot",
              refusal("missing_snapshot", lambda: run(base, tmp / "never.db")))
        check("a realm the cache was not written for refuses unknown_realm",
              refusal("unknown_realm", lambda: run(
                  ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                      cli={"market.realm": "Elsewhere"}, env={}),
                  cache)))
        check("another market refuses market_mismatch",
              refusal("market_mismatch", lambda: run(
                  ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                      cli={"market.house": 111}, env={}), cache)))
        check("a stale cache refuses stale_snapshot",
              refusal("stale_snapshot",
                      lambda: run(base, cache, max_age_minutes=1)))
        check("a cache without the player row refuses no_player_snapshot",
              refusal("no_player_snapshot", lambda: run(
                  base, ah_contract.build_fixture(
                      {**load_fixture(SNAPSHOT_FIXTURE), "players": {}},
                      tmp / "no-player.db"))))
        check("a missing recipe index refuses missing_recipe_index",
              refusal("missing_recipe_index",
                      lambda: report(base, ah_contract.read(
                          base, db_path=cache, now=moment, with_offers=True),
                          kb_path=tmp / "absent.db")))
        check("a profession the index does not carry refuses no_known_recipes",
              refusal("no_known_recipes", lambda: run(
                  ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                      cli={"player.professions": ["Blacksmithing"]},
                                      env={}), cache)))

        # negative control: the recipe_reagents.name crash that started this.
        drifted = build_kb(load_fixture(RECIPE_FIXTURE), tmp / "drifted.db",
                           reagent_name_column="name")
        snap = ah_contract.read(base, db_path=cache, now=moment, with_offers=True)
        check("the old recipe_reagents.name shape refuses refused_schema",
              refusal("refused_schema", lambda: report(base, snap, kb_path=drifted)))

        # negative control: the invariant gate removed is a plan that lies.
        check("the guard removed: a double-spent plan refuses report_invariant_failed",
              refusal("report_invariant_failed",
                      lambda: run(base, cache, ledger="fresh")))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


# -------------------------------------------------------------------- CLI
def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(__doc__ or "auction_report").splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ah_settings.add_arguments(parser)
    parser.add_argument("--db", metavar="PATH",
                        help="AH cache to read (default: db_paths.AH_DB)")
    parser.add_argument("--kb", metavar="PATH",
                        help="recipe index to read (default: db_paths.KB_DB)")
    parser.add_argument("--out", default=str(OUT_DEFAULT),
                        help="write the report JSON here")
    parser.add_argument("--json", action="store_true",
                        help="print the report JSON instead of one summary line")
    parser.add_argument("--allow-cooldown", action="store_true",
                        help="include cooldown recipes (one craft each)")
    parser.add_argument("--max-age-minutes", type=float, metavar="MIN",
                        help="refuse a stale snapshot (default $WOW_AUCTION_MAX_AGE_MIN)")
    parser.add_argument("--now", metavar="ISO8601",
                        help="evaluate freshness at this UTC instant (replay/tests)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the fixture suite, negative controls included")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        cfg = ah_settings.resolve_from_args(args)
        if args.scope:
            sys.stdout.write(ah_settings.scope_json(cfg))
            return 0
        snap = ah_contract.read(cfg, db_path=args.db, now=args.now,
                                with_offers=True,
                                max_age_minutes=args.max_age_minutes)
        doc = report(cfg, snap, kb_path=args.kb,
                     allow_cooldown=args.allow_cooldown)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail},
                         indent=2, sort_keys=True))
        return 3
    except Exception as exc:  # noqa: BLE001 - cron needs a non-zero exit, not a traceback
        print(f"auction_report failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    text = json.dumps(doc, indent=2, sort_keys=True) + "\n"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="")
    if args.json:
        sys.stdout.write(text)
    else:
        head = doc["headline"]
        print(f"wrote {out} — {doc['player']['character']} @ "
              f"{doc['scope']['market_key']}: {head['verdict']}, "
              f"{head['crafts']} crafts, profit {auction_plan.money(head['profit_copper'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
