#!/usr/bin/env python3
"""auction_plan.py — spend one budget across every craft the market can carry.

`all_recipe_flips.py` answers "what is each recipe worth per craft". This answers
the other question: given a purse, which mix of crafts should it buy? The budget
is one pot spent across every profession in scope, not a per-recipe ceiling.

Prices come from `ah_contract.py` — one reader over `ah_cache.db`, scoped by
`ah_settings.py`. Recipes and reagents come from the KB index, resolved through
its real columns (`recipe_reagents` carries `item_name`, not `name`); a drifted
index refuses `refused_schema` instead of raising `OperationalError` mid-plan.

Two ledgers make the plan honest:

  depth   one mutable book per reagent item. Every chosen craft is re-costed
          against what is left, so a 10-unit ore stack funds five 2-ore crafts
          and then stops. One stack is never spent twice.
  sales   the units a plan may sell are capped at the book's fast band (the
          cheapest 15% of units, the same band the market price is measured
          from). A plan cannot invent demand the snapshot does not show.

Selection is greedy by profit per copper, re-costed after every pick, with
cooldown crafts excluded unless `--allow-cooldown` (then one craft each). It is
not an ILP optimum and does not claim to be; it is deterministic, bounded by
depth, and every invariant it emits is re-checked before it is returned.

Usage:
  python3 auction_plan.py --budget-g 30
  python3 auction_plan.py --budget-g 30 --professions Alchemy Enchanting
  python3 auction_plan.py --character another-player --house 113 --budget-g 5
  python3 auction_plan.py --allow-cooldown --json
  python3 auction_plan.py --scope
  python3 auction_plan.py --self-test

Output is deterministic JSON (`wow-auction-plan/1`, sorted keys, integer copper):
two plans from the same cache at the same `--now` are byte-identical. Exit codes:
0 ok, 2 usage/self-test failure, 3 refused (named code in JSON), 1 operational.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import absent
import ah_contract
import ah_money
import ah_settings

PLAN_SCHEMA = "wow-auction-plan/1"
MAX_STEPS = 2000
CURVE_LEVELS = 20
FAST_BAND = ah_contract.DEPTH_SHARE
OUT_DEFAULT = Path.home() / ".hermes/cache/scratch/auction-plan.json"


# ------------------------------------------------------------------ liquidity
def fast_units(units, share=FAST_BAND):
    """Units in the cheapest `share` of a book, the band a seller can clear."""
    if not units:
        return 0
    return max(1, -(-int(units) * share[0] // share[1]))


def liquidity(offers, cut):
    """Sale-side model for one output item: price, absorbable volume, curve.

    The price is the contract's market unit price (cheapest 15% of units,
    weighted) after the AH cut — not the floor. The volume is that same band:
    a listings-only snapshot shows what is offered, not what will be bought, so
    a plan may only sell into the cheap end it can actually undercut.
    """
    if not offers:
        return None
    units = sum(int(qty) for _unit, qty, *_ in offers)
    market = ah_contract.market_unit(offers, FAST_BAND)
    if not units or market is None:
        # Listings that hold no units are not a book: same answer as no listings.
        # Without this the caller priced a None through int() and died with a
        # TypeError instead of planning nothing (found by lab/auction).
        return None
    curve, cumulative = [], 0
    for unit, qty, *_ in offers:
        cumulative += int(qty)
        curve.append({"unit_price": int(unit), "units_at_or_below": cumulative})
        if cumulative >= fast_units(units) or len(curve) >= CURVE_LEVELS:
            break
    return {
        "units": int(units),
        "listings": len(offers),
        "fast_units": fast_units(units),
        "floor_unit": int(offers[0][0]),
        "median_unit": ah_contract.median_int([int(u) for u, *_ in offers]),
        "market_unit": int(market),
        "sale_unit_after_cut": int(int(market) * (1 - cut)),
        "curve": curve,
        "curve_truncated": cumulative < units,
    }


# ---------------------------------------------------------------------- depth
def quote_rows(rows_by_item, need):
    """Copper for `need` units from the given books, or None past the book."""
    total, detail = 0, {}
    for item_id in sorted(need):
        left, cost = int(need[item_id]), 0
        for unit, qty in rows_by_item.get(item_id, ()):
            take = min(left, qty)
            cost += take * unit
            left -= take
            if left <= 0:
                break
        if left > 0:
            return None
        detail[item_id] = cost
        total += cost
    return total, detail


class DepthBook:
    """The one mutable per-item ledger every chosen craft spends from."""

    def __init__(self, offers, item_ids):
        self.rows = {int(item_id): [[int(unit), int(qty)]
                                    for unit, qty, *_ in offers.get(item_id, [])]
                     for item_id in sorted({int(i) for i in item_ids})}

    def available(self, item_id):
        return sum(qty for _unit, qty in self.rows.get(int(item_id), ()))

    def quote(self, need):
        return quote_rows(self.rows, need)

    def commit(self, need):
        """Consume the units a quoted craft needs; callers quote first."""
        for item_id in sorted(need):
            left = int(need[item_id])
            rows = self.rows.get(item_id, [])
            for row in rows:
                take = min(left, row[1])
                row[1] -= take
                left -= take
                if left <= 0:
                    break
            self.rows[item_id] = [row for row in rows if row[1] > 0]

    def pristine(self):
        """A copy that never gets spent — the negative control's missing guard."""
        clone = DepthBook.__new__(DepthBook)
        clone.rows = {item_id: [row[:] for row in rows]
                      for item_id, rows in self.rows.items()}
        return clone


# ----------------------------------------------------------------- KB recipes
def open_index(kb_path=None):
    path = Path(kb_path) if kb_path is not None else ah_settings.kb_db()
    if not path.is_file():
        raise ah_settings.Refusal(
            "missing_recipe_index",
            f"no recipe index at {path}; build it with the wow-sync recipe refresh")
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        ah_settings.check_kb_schema(con)
    except sqlite3.Error as exc:
        raise ah_settings.Refusal(
            "refused_schema", f"cannot read recipe index {path.name}: {exc}")
    except ah_settings.Refusal:
        raise
    return con, path


def load_recipes(con, professions):
    """Scoped recipe rows with resolved reagent needs, or a named refusal."""
    try:
        names = {row["id"]: row["name"] for row in con.execute("SELECT id, name FROM items")}
    except sqlite3.Error as exc:
        raise ah_settings.Refusal(
            "refused_schema", f"recipe index items unreadable: {exc}")
    by_name = {str(name).casefold(): item_id for item_id, name in names.items()}

    recipes, unresolved = [], 0
    try:
        for profession in professions:
            for row in con.execute("SELECT * FROM recipes WHERE profession=?",
                                   (profession,)):
                keys = set(row.keys())
                need, missing = {}, 0
                for reagent in con.execute(
                        "SELECT item_id, item_name, count FROM recipe_reagents "
                        "WHERE spell_id=?", (row["spell_id"],)):
                    item_id = reagent["item_id"]
                    if item_id is None:
                        item_id = by_name.get(str(reagent["item_name"] or "").casefold())
                    if item_id is None:
                        missing += 1
                        continue
                    need[int(item_id)] = need.get(int(item_id), 0) + int(reagent["count"] or 1)
                if missing:
                    unresolved += 1
                output_id = row["output_item_id"]
                recipes.append({
                    "spell_id": int(row["spell_id"]),
                    "name": row["name"],
                    "profession": profession,
                    "output_item_id": int(output_id) if output_id is not None else None,
                    "output_item_name": row["output_item_name"],
                    "output_count": int(row["output_count"] or 1),
                    "cooldown_ms": int(row["cooldown_ms"] or 0),
                    "skill_tier": row["skill_tier"] if "skill_tier" in keys else None,
                    "required_skill": (row["required_skill"]
                                       if "required_skill" in keys else None),
                    "need": need,
                    "unresolved_reagents": missing,
                })
        meta = {}
        try:
            keys = {key: value for key, value in con.execute("SELECT key, value FROM meta")}
            meta = {"build": keys.get("recipe_index_build") or keys.get("build"),
                    "generated_at": (keys.get("recipe_index_generated_at")
                                     or keys.get("generated_at"))}
        except sqlite3.Error:
            meta = {}
        if not meta.get("build"):
            try:
                row = con.execute("SELECT * FROM recipes LIMIT 1").fetchone()
                if row is not None:
                    present = set(row.keys())
                    meta = {"build": row["build"] if "build" in present else None,
                            "generated_at": (row["generated_at"]
                                             if "generated_at" in present else None)}
            except sqlite3.Error:
                meta = {}
    except sqlite3.Error as exc:
        raise ah_settings.Refusal(
            "refused_schema", f"recipe index drifted under the planner: {exc}")
    return recipes, names, unresolved, meta


# ---------------------------------------------------------------------- scope
def check_realm(cfg, snap):
    """A cache written for one realm label is not evidence for another."""
    asked = str(cfg["market"].get("realm") or "").strip()
    cached = str(snap["cache"]["meta"].get("realm") or "").strip()
    if asked and cached and asked.casefold() != cached.casefold():
        raise ah_settings.Refusal(
            "unknown_realm",
            f"AH cache holds realm {cached!r}, scope asks {asked!r}; run "
            f"wow_ah_sync.py for this realm or drop --realm (Forever houses are "
            f"realm-agnostic, so the label is only a check)")


# ----------------------------------------------------------------------- plan
def _with_vendor(block, item_id):
    """Attach the client's vendor facts to one item row, labelled `vendor`."""
    vendor = ah_contract.vendor_block(item_id)
    if vendor is not None:
        block["vendor"] = vendor
    return block


def _better(left, right):
    """Profit per copper, compared exactly on integers; deterministic ties."""
    if right is None:
        return True
    lhs, rhs = left[0] * right[1], right[0] * left[1]
    if lhs != rhs:
        return lhs > rhs
    if left[0] != right[0]:
        return left[0] > right[0]
    if left[1] != right[1]:
        return left[1] < right[1]
    return left[2] < right[2]


def plan(cfg, snap, kb_path=None, allow_cooldown=False, ledger="shared"):
    """Return the report for this scope. `ledger="fresh"` is the negative control."""
    check_realm(cfg, snap)
    con, index_path = open_index(kb_path)
    try:
        recipes, names, unresolved, index_meta = load_recipes(
            con, cfg["player"]["professions"])
    finally:
        con.close()

    known = snap.known
    if snap.known_state != "recorded":
        # Every recipe would count as unknown, and "no known recipe is priced"
        # would be this engine asserting a fact about the character that the
        # cache never answered. Refuse by name instead of planning a guess.
        raise ah_settings.Refusal(
            "known_recipes_not_recorded",
            f"the profession cache for {cfg['player']['character']} carries no "
            f"known_recipe entries, so this plan cannot tell a recipe the "
            f"character can craft from one it cannot; re-run "
            f"wow_ah_sync.py --character {cfg['player']['character']}")
    budget = int(cfg["budget_copper"])
    cut = cfg["market"]["cut"]

    candidates, unknown, no_output = [], 0, 0
    for recipe in recipes:
        if str(recipe["name"]).casefold() not in known:
            unknown += 1
            continue
        if recipe["output_item_id"] is None:
            no_output += 1
            continue
        recipe["status"] = None
        recipe["detail"] = None
        if recipe["unresolved_reagents"]:
            recipe["status"] = "unresolved_reagent"
        elif recipe["cooldown_ms"] and not allow_cooldown:
            recipe["status"] = "cooldown"
        candidates.append(recipe)

    if not candidates:
        scope = ", ".join(cfg["player"]["professions"]) or "scoped professions"
        indexed = (f"the index holds {len(recipes)} {scope} recipes and the character "
                   f"is known to have none of them" if recipes else
                   f"the index holds no {scope} recipe at all")
        raise ah_settings.Refusal(
            "no_known_recipes",
            f"{indexed}; check the character slug and the profession scope, then "
            f"re-run wow_ah_sync.py --character {cfg['player']['character']}")

    priced = [recipe for recipe in candidates if recipe["status"] is None]
    for recipe in priced:
        missing = [item_id for item_id in recipe["need"] if not snap.offers.get(item_id)]
        if missing:
            recipe["status"] = "no_reagent_price"
            recipe["detail"] = ", ".join(names.get(i, str(i)) for i in sorted(missing))
        elif not snap.offers.get(recipe["output_item_id"]):
            recipe["status"] = "no_output_price"

    reagent_ids = sorted({item_id for recipe in priced if recipe["status"] is None
                          for item_id in recipe["need"]})
    output_ids = sorted({recipe["output_item_id"] for recipe in priced
                         if recipe["status"] is None})
    # The vendor facts for this plan come from one client-table build: ask for
    # the whole set in one call, not one per row.
    ah_contract.vendor_prefetch(set(reagent_ids) | set(output_ids))
    book = DepthBook(snap.offers, reagent_ids)
    pristine = book.pristine() if ledger != "shared" else book
    liquid = {item_id: liquidity(snap.offers.get(item_id, []), cut)
              for item_id in output_ids}
    sale_left = {item_id: block["fast_units"] for item_id, block in liquid.items() if block}
    sale_after_cut = {item_id: block["sale_unit_after_cut"]
                      for item_id, block in liquid.items() if block}

    counts, lines = {}, {}
    bought, spent_by_item = {}, {}
    sold, revenue_by_item = {}, {}
    spent = revenue = 0
    left = budget
    steps = 0
    while steps < MAX_STEPS:
        steps += 1
        best = None
        for recipe in priced:
            if recipe["status"] is not None:
                continue
            if recipe["cooldown_ms"] and counts.get(recipe["spell_id"]):
                continue
            output_id = recipe["output_item_id"]
            per = recipe["output_count"]
            if sale_left.get(output_id, 0) < per:
                continue
            quoted = pristine.quote(recipe["need"])
            if quoted is None:
                continue
            cost, detail = quoted
            if cost > left:
                continue
            gross = per * sale_after_cut.get(output_id, 0)
            profit = gross - cost
            if profit <= 0:
                continue
            key = (profit, max(cost, 1), recipe["spell_id"])
            if best is None or _better(key, best[0]):
                best = (key, recipe, cost, detail, gross)
        if best is None:
            break
        _key, recipe, cost, detail, gross = best
        if ledger == "shared":
            book.commit(recipe["need"])
            sale_left[recipe["output_item_id"]] -= recipe["output_count"]
        spent += cost
        revenue += gross
        left -= cost
        counts[recipe["spell_id"]] = counts.get(recipe["spell_id"], 0) + 1
        line = lines.setdefault(recipe["spell_id"], {
            "spell_id": recipe["spell_id"], "recipe": recipe["name"],
            "profession": recipe["profession"],
            "output_item_id": recipe["output_item_id"],
            "output_item_name": recipe["output_item_name"],
            "output_count": recipe["output_count"],
            "crafts": 0, "units": 0, "spent_copper": 0, "revenue_copper": 0,
            "reagents": {},
        })
        line["crafts"] += 1
        line["units"] += recipe["output_count"]
        line["spent_copper"] += cost
        line["revenue_copper"] += gross
        for item_id, units in recipe["need"].items():
            entry = line["reagents"].setdefault(
                int(item_id), {"item_id": int(item_id),
                               "name": names.get(item_id, str(item_id)),
                               "units": 0, "copper": 0})
            _with_vendor(entry, item_id)
            entry["units"] += int(units)
            entry["copper"] += int(detail[item_id])
            bought[item_id] = bought.get(int(item_id), 0) + int(units)
            spent_by_item[item_id] = spent_by_item.get(int(item_id), 0) + int(detail[item_id])
        output_id = recipe["output_item_id"]
        sold[output_id] = sold.get(output_id, 0) + recipe["output_count"]
        revenue_by_item[output_id] = revenue_by_item.get(output_id, 0) + gross

    # classify what the greedy pass left on the table
    for recipe in priced:
        if recipe["status"] is not None:
            continue
        if counts.get(recipe["spell_id"]):
            recipe["status"] = "planned"
            continue
        output_id = recipe["output_item_id"]
        quoted = book.quote(recipe["need"])
        if sale_left.get(output_id, 0) < recipe["output_count"]:
            recipe["status"] = "sale_depth"
        elif quoted is None:
            recipe["status"] = "reagent_depth"
        elif quoted[0] > left:
            recipe["status"] = "budget"
        else:
            recipe["status"] = "not_profitable"

    crafts = []
    for line in lines.values():
        line["reagents"] = sorted(line["reagents"].values(), key=lambda r: r["item_id"])
        line["profit_copper"] = line["revenue_copper"] - line["spent_copper"]
        line["sale_unit_after_cut"] = sale_after_cut.get(line["output_item_id"])
        line["profit_per_gold"] = (round(line["profit_copper"] / line["spent_copper"], 4)
                                   if line["spent_copper"] else None)
        crafts.append(line)
    crafts.sort(key=lambda line: (-line["profit_copper"], line["spell_id"]))

    skipped = {}
    for recipe in candidates:
        skipped[recipe["status"] or "unpriced"] = skipped.get(recipe["status"] or "unpriced", 0) + 1

    depth = {}
    for item_id in reagent_ids:
        available = sum(int(qty) for _unit, qty, *_ in snap.offers.get(item_id, []))
        depth[str(item_id)] = _with_vendor({
            "item_id": item_id,
            "name": names.get(item_id, str(item_id)),
            "available_units": available,
            "bought_units": int(bought.get(item_id, 0)),
            "left_units": available - int(bought.get(item_id, 0)),
            "spent_copper": int(spent_by_item.get(item_id, 0)),
        }, item_id)

    sales = {}
    for item_id in output_ids:
        block = liquid.get(item_id)
        if block is None:
            continue
        sales[str(item_id)] = _with_vendor({
            "item_id": item_id,
            "name": names.get(item_id, str(item_id)),
            "units": block["units"],
            "listings": block["listings"],
            "fast_units": block["fast_units"],
            "planned_units": int(sold.get(item_id, 0)),
            "sale_unit_after_cut": block["sale_unit_after_cut"],
            "market_unit": block["market_unit"],
            "floor_unit": block["floor_unit"],
            "revenue_copper": int(revenue_by_item.get(item_id, 0)),
            "curve": block["curve"],
        }, item_id)

    empty_reason = None
    if not crafts:
        if not priced:
            empty_reason = "no_known_recipe_is_priced"
        elif not any(recipe["status"] == "not_profitable" for recipe in priced):
            empty_reason = "no_candidate_fits_budget_and_depth"
        else:
            empty_reason = "no_candidate_is_profitable"

    totals = {
        "crafts": sum(counts.values()),
        "distinct_recipes": len(counts),
        "spent_copper": int(spent),
        "revenue_copper": int(revenue),
        "profit_copper": int(revenue - spent),
        "roi": round((revenue - spent) / spent, 4) if spent else None,
        "profit_per_gold": round((revenue - spent) / (spent / 10000), 4) if spent else None,
        "stopped_at_step_limit": steps >= MAX_STEPS,
    }
    if not spent:
        # A return on nothing spent is not zero percent: there is no ratio.
        absent.null(totals, "roi", "not_applicable")
        absent.null(totals, "profit_per_gold", "not_applicable")

    report = {
        "ok": True,
        "schema": PLAN_SCHEMA,
        "ledger": ledger,
        "scope": {
            "market_key": ah_settings.market_key(cfg),
            "market": cfg["market"],
            "player": cfg["player"],
            "cut": cut,
            "sources": cfg["sources"],
            "settings_file": cfg["settings_file"],
            "warnings": cfg["warnings"],
        },
        "snapshot": snap.data,
        "recipe_index": {
            "db": str(index_path),
            "build": index_meta.get("build"),
            "generated_at": index_meta.get("generated_at"),
            "scoped_recipes": len(recipes),
            "unknown_recipes": unknown,
            "unresolved_recipe_rows": unresolved,
            "no_output_item": no_output,
        },
        "budget": {"copper": budget, "gold": cfg["budget_g"],
                   "spent_copper": int(spent), "left_copper": int(left)},
        "totals": totals,
        "empty_reason": None if crafts else empty_reason,
        "crafts": crafts,
        "depth": depth,
        "sales": sales,
        "skipped": skipped,
        "candidates": [
            {"spell_id": recipe["spell_id"], "recipe": recipe["name"],
             "profession": recipe["profession"], "status": recipe["status"],
             "detail": recipe["detail"], "cooldown_ms": recipe["cooldown_ms"],
             "skill_tier": recipe["skill_tier"],
             "required_skill": recipe["required_skill"],
             "crafts": counts.get(recipe["spell_id"], 0)}
            for recipe in sorted(candidates, key=lambda r: r["spell_id"])
        ],
    }
    if ledger == "shared":
        problems = verify_plan(report)
        if problems:
            raise RuntimeError("plan invariants failed: " + "; ".join(problems))
    return report


def verify_plan(report):
    """Every invariant the plan claims, re-checked on the emitted numbers."""
    problems = []
    budget = report["budget"]["copper"]
    spent = report["totals"]["spent_copper"]
    if spent > budget:
        problems.append(f"spent {spent} > budget {budget}")
    if report["budget"]["left_copper"] != budget - spent:
        problems.append("budget left does not equal copper minus spent")
    if sum(line["spent_copper"] for line in report["crafts"]) != spent:
        problems.append("craft costs do not sum to the spend total")
    if sum(line["revenue_copper"] for line in report["crafts"]) != report["totals"]["revenue_copper"]:
        problems.append("craft revenue does not sum to the revenue total")
    for block in report["depth"].values():
        if block["bought_units"] > block["available_units"]:
            problems.append(
                f"{block['name']}: bought {block['bought_units']} of "
                f"{block['available_units']} listed units — depth was double-spent")
        if block["left_units"] != block["available_units"] - block["bought_units"]:
            problems.append(f"{block['name']}: depth ledger does not add up")
    for block in report["sales"].values():
        if block["planned_units"] > block["fast_units"]:
            problems.append(
                f"{block['name']}: planned {block['planned_units']} units against a "
                f"{block['fast_units']}-unit fast band — demand was invented")
    if report["totals"]["crafts"] != sum(line["crafts"] for line in report["crafts"]):
        problems.append("craft counts do not add up")
    return problems


# -------------------------------------------------------------------- testing
def self_test():
    """Fixture-driven: the ledger, the sale cap, the budget and every refusal."""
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

    def make_kb(path, reagent_name_column="item_name"):
        con = sqlite3.connect(str(path))
        con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        con.execute("CREATE TABLE recipes (spell_id INTEGER PRIMARY KEY, name TEXT, "
                    "profession TEXT, output_item_id INTEGER, output_item_name TEXT, "
                    "output_count INTEGER, cooldown_ms INTEGER, skill_tier INTEGER, "
                    "required_skill INTEGER, build TEXT, generated_at TEXT)")
        con.execute("CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, "
                    "item_id INTEGER, %s TEXT, count INTEGER)" % reagent_name_column)
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        con.executemany("INSERT INTO items (id,name) VALUES (?,?)",
                        [(1, "Ore"), (2, "Bar"), (3, "Widget"), (4, "Gem"),
                         (5, "Herb"), (6, "Flask"), (7, "Trinket"),
                         (99, "Unlisted Dust")])
        con.executemany(
            "INSERT INTO recipes (spell_id,name,profession,output_item_id,"
            "output_item_name,output_count,cooldown_ms,skill_tier,required_skill,"
            "build,generated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
                (10, "Canary Potion", "Alchemy", 3, "Widget", 2, 0, 0, 1,
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (11, "Known Trinket", "Alchemy", 4, "Gem", 1, 0, 0, 50,
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (12, "Slow Brew", "Alchemy", 7, "Trinket", 1, 3600000, 0, 100,
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (13, "Dust Thing", "Alchemy", 4, "Gem", 1, 0, 0, 150,
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (20, "Canary Flask", "Tailoring", 6, "Flask", 1, 0, 0, 1,
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (21, "Staff Thing", "Tailoring", 4, "Gem", 1, 0, 0, 200,
                 "canary-build", "2026-12-01T00:00:00+00:00"),
                (22, "Unpriced Thing", "Tailoring", 999, "Missing Thing", 1, 0, 0, 250,
                 "canary-build", "2026-12-01T00:00:00+00:00"),
            ])
        con.executemany(
            "INSERT INTO recipe_reagents (spell_id,slot,item_id,%s,count) "
            "VALUES (?,?,?,?,?)" % reagent_name_column,
            [(10, 0, 1, "Ore", 2), (10, 1, 2, "Bar", 1),
             (11, 0, 1, "Ore", 1),
             (12, 0, 5, "Herb", 1),
             (13, 0, 99, "Unlisted Dust", 3),
             (20, 0, 5, "Herb", 2),
             (21, 0, 1, "Ore", 1), (21, 1, 5, "Herb", 1),
             (22, 0, 1, "Ore", 1)])
        con.execute("INSERT INTO meta (key,value) VALUES ('build','canary-build')")
        con.commit()
        con.close()

    def canary_document():
        """The committed canary cache plus the listings and known recipes above."""
        doc = ah_contract.load_fixture()
        doc["listings"] += [
            [1, 100, 1, "h"], [1, 120, 9, "c"],   # ore: 10 units, depth-priced
            [2, 500, 5, "h"],                     # bar: 5 units
            [3, 4000, 10, "h"],                   # widget: fast band = 2 units
            [4, 900, 5, "h"],                     # gem
            [5, 200, 4, "c"],                     # herb: 4 units
            [6, 3000, 3, "c"],                    # flask: fast band = 1 unit
            [7, 1000, 2, "h"],                    # trinket: fast band = 1 unit
        ]
        payload = doc["players"]["canary-player"]["payload"]
        alchemy = next(group for group in payload["primaries"]
                       if group["profession"]["name"] == "Alchemy")
        alchemy["tiers"][0]["known_recipes"] += [
            {"id": 112, "name": "Slow Brew"},
            {"id": 113, "name": "Dust Thing"},
        ]
        tailoring = next(group for group in payload["primaries"]
                         if group["profession"]["name"] == "Tailoring")
        tailoring["tiers"][0]["known_recipes"] += [
            {"id": 121, "name": "Staff Thing"},
            {"id": 122, "name": "Unpriced Thing"},
        ]
        return doc

    base = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    both = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                               cli={"player.professions": ["Alchemy", "Tailoring"]},
                               env={})
    moment = ah_contract.parse_now("2026-12-03T00:10:00Z")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        kb = tmp / "kb.db"
        make_kb(kb)
        doc = canary_document()
        cache = ah_contract.build_fixture(doc, tmp / "canary.db")

        wide = json.loads(json.dumps(doc))
        wide["listings"] += [[3, 4000, 1000, "h"]]    # open the widget sell side
        wide_cache = ah_contract.build_fixture(wide, tmp / "wide.db")

        deep = json.loads(json.dumps(wide))
        deep["listings"] += [[1, 120, 100, "c"]]     # a deep ore stack for both professions
        deep_cache = ah_contract.build_fixture(deep, tmp / "deep.db")

        def run(cfg, db, **kwargs):
            snap = ah_contract.read(cfg, db_path=db, now=moment, with_offers=True,
                                    max_age_minutes=kwargs.pop("max_age_minutes", None))
            return plan(cfg, snap, kb_path=kb, **kwargs)

        report = run(both, cache)
        by_spell = {line["spell_id"]: line for line in report["crafts"]}
        check("budget is one pot across the scoped professions",
              report["totals"]["spent_copper"] <= report["budget"]["copper"])
        check("every profitable craft is planned, not just the best one",
              sorted(by_spell) == [10, 20, 21], str(sorted(by_spell)))
        check("potions sell into the widget fast band only",
              by_spell[10]["units"] == 2
              and report["sales"]["3"]["planned_units"] == 2,
              json.dumps(report["sales"].get("3")))
        check("reagent cost fills from the cheapest listings",
              by_spell[10]["spent_copper"] == 100 + 120 + 500,
              str(by_spell[10]["spent_copper"]))
        check("revenue is the market unit price after the cut, times units",
              by_spell[10]["revenue_copper"] == 2 * int(4000 * (1 - 0.07)),
              str(by_spell[10]["revenue_copper"]))
        check("the shared ledger prices the second craft deeper in the book",
              by_spell[20]["spent_copper"] == 2 * 200,
              str(by_spell[20]["spent_copper"]))
        check("totals add up", report["totals"]["crafts"] == 3
              and report["totals"]["profit_copper"] ==
              report["totals"]["revenue_copper"] - report["totals"]["spent_copper"])
        check("the emitted plan passes its own invariant check", verify_plan(report) == [])
        check("a cooldown recipe is skipped by default",
              report["skipped"].get("cooldown") == 1, str(report["skipped"]))
        check("an unknown recipe is not planned",
              report["recipe_index"]["unknown_recipes"] == 1,
              str(report["recipe_index"]["unknown_recipes"]))
        check("a reagent with no listing is named, not crashed on",
              report["skipped"].get("no_reagent_price") == 1, str(report["skipped"]))
        check("an output with no listing is named, not crashed on",
              report["skipped"].get("no_output_price") == 1, str(report["skipped"]))

        allowed = run(base, cache, allow_cooldown=True)
        check("--allow-cooldown adds exactly one craft of it",
              {line["spell_id"]: line["crafts"] for line in allowed["crafts"]}.get(12) == 1,
              str([(l["spell_id"], l["crafts"]) for l in allowed["crafts"]]))

        wide_report = run(base, wide_cache)
        ledger = wide_report["depth"]
        check("one ore stack funds five crafts and then stops",
              {line["spell_id"]: line["crafts"] for line in wide_report["crafts"]}[10] == 5,
              str([(l["spell_id"], l["crafts"]) for l in wide_report["crafts"]]))
        check("every listed ore unit is bought exactly once",
              ledger["1"]["bought_units"] == ledger["1"]["available_units"] == 10,
              json.dumps(ledger["1"]))
        check("the bar book caps the same plan, not a second budget",
              ledger["2"]["bought_units"] == ledger["2"]["available_units"] == 5,
              json.dumps(ledger["2"]))
        check("depth spend is the real book, not the cheap listing",
              ledger["1"]["spent_copper"] == 100 + 9 * 120 and
              ledger["2"]["spent_copper"] == 5 * 500,
              f"{ledger['1']['spent_copper']} / {ledger['2']['spent_copper']}")

        mixed = run(both, deep_cache)
        check("a second profession spends the same budget",
              sorted({line["profession"] for line in mixed["crafts"]})
              == ["Alchemy", "Tailoring"],
              str(sorted({line["profession"] for line in mixed["crafts"]})))
        ore_from_lines = sum(entry["units"] for line in mixed["crafts"]
                             for entry in line["reagents"] if entry["item_id"] == 1)
        check("one ore stack is shared by both professions, never double-spent",
              mixed["depth"]["1"]["bought_units"] == ore_from_lines == 11
              and mixed["depth"]["1"]["left_units"] == 99,
              f"ledger {mixed['depth']['1']} vs craft lines {ore_from_lines}")
        check("herbs are shared by both professions too",
              mixed["depth"]["5"]["bought_units"] == 3
              and mixed["depth"]["5"]["left_units"] == 1,
              json.dumps(mixed["depth"]["5"]))

        # negative controls ------------------------------------------------
        broken = run(base, wide_cache, ledger="fresh")
        problems = verify_plan(broken)
        check("the guard removed: a fresh book per craft double-spends depth",
              any("double-spent" in problem for problem in problems), str(problems[:2]))
        check("the guard removed: the plan also invents sale depth",
              any("invented" in problem for problem in problems), str(problems[:3]))
        check("the guard removed: the plan runs past what supply can clear",
              broken["totals"]["crafts"] > 100, str(broken["totals"]["crafts"]))

        drifted = tmp / "drifted.db"
        make_kb(drifted, reagent_name_column="name")
        snap = ah_contract.read(base, db_path=cache, now=moment, with_offers=True)
        check("the old recipe_reagents.name shape refuses refused_schema",
              refusal("refused_schema", lambda: plan(base, snap, kb_path=drifted)))
        empty_kb = tmp / "empty.db"
        sqlite3.connect(str(empty_kb)).close()
        check("an index without the recipe tables refuses refused_schema",
              refusal("refused_schema", lambda: plan(base, snap, kb_path=empty_kb)))
        check("a missing recipe index refuses missing_recipe_index",
              refusal("missing_recipe_index",
                      lambda: plan(base, snap, kb_path=tmp / "absent.db")))

        strangers = json.loads(json.dumps(doc))
        strangers["players"] = {}
        stranger_cache = ah_contract.build_fixture(strangers, tmp / "no-player.db")
        check("a cache without this player's professions refuses",
              refusal("no_player_snapshot",
                      lambda: run(base, stranger_cache)))

        blacksmith = ah_settings.resolve(
            settings_path=ah_settings.CANARY_SETTINGS,
            cli={"player.professions": ["Blacksmithing"]}, env={})
        check("a profession the index does not carry refuses no_known_recipes",
              refusal("no_known_recipes", lambda: run(blacksmith, cache)))

        forgetful = json.loads(json.dumps(doc))
        for group in forgetful["players"]["canary-player"]["payload"]["primaries"]:
            for tier in group["tiers"]:
                tier["known_recipes"] = []
        forgetful_cache = ah_contract.build_fixture(forgetful, tmp / "forgetful.db")
        check("indexed recipes the character knows none of refuse no_known_recipes",
              refusal("no_known_recipes", lambda: run(both, forgetful_cache)))

        unrecorded = json.loads(json.dumps(doc))
        for group in unrecorded["players"]["canary-player"]["payload"]["primaries"]:
            for tier in group["tiers"]:
                tier.pop("known_recipes", None)
        unrecorded_cache = ah_contract.build_fixture(
            unrecorded, tmp / "unrecorded.db")
        check("a cache that never listed known recipes refuses by name",
              refusal("known_recipes_not_recorded",
                      lambda: run(both, unrecorded_cache)))

        other_realm = ah_settings.resolve(
            settings_path=ah_settings.CANARY_SETTINGS,
            cli={"market.realm": "Elsewhere"}, env={})
        check("a realm the cache was not written for refuses unknown_realm",
              refusal("unknown_realm", lambda: run(other_realm, cache)))
        same_realm = ah_settings.resolve(
            settings_path=ah_settings.CANARY_SETTINGS,
            cli={"market.realm": "canaryrealm"}, env={})
        check("the cache's own realm label still plans",
              run(same_realm, cache)["totals"]["crafts"] == 1)

        other_market = ah_settings.resolve(
            settings_path=ah_settings.CANARY_SETTINGS,
            cli={"market.house": 111}, env={})
        check("another market refuses instead of pricing this cache",
              refusal("market_mismatch", lambda: run(other_market, cache)))
        check("a stale cache refuses before planning",
              refusal("stale_snapshot",
                      lambda: run(base, cache, max_age_minutes=1)))
        check("a cache that was never written refuses missing_snapshot",
              refusal("missing_snapshot",
                      lambda: run(base, tmp / "never-written.db")))

        again = run(both, cache)
        check("same cache and --now plan byte-identically",
              json.dumps(again, sort_keys=True) == json.dumps(report, sort_keys=True))
        check("json output keeps integer copper and the plan schema",
              '"spent_copper": 1440' in json.dumps(report, sort_keys=True)
              and report["schema"] == PLAN_SCHEMA)
        check("a budget too small to buy anything plans nothing, not a refusal",
              run(ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                      cli={"budget_g": 0.01}, env={}),
                  wide_cache)["totals"]["crafts"] == 0)

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


# ------------------------------------------------------------------------ CLI
def vendor_note(block):
    """`vendor sell 1s 3c, quality 1` for a row, or '' when the client is silent.

    The word `vendor` is load-bearing: the auction row's market numbers come
    from the book, and this quote is what a vendor pays for the same item.
    """
    vendor = block.get("vendor") or {}
    bits = []
    if "sell_copper" in vendor:
        bits.append("vendor sell " + ah_money.format_copper(vendor["sell_copper"]))
    if "quality" in vendor:
        bits.append(f"quality {vendor['quality']}")
    if "stackable" in vendor:
        bits.append(f"stacks to {vendor['stackable']}")
    return ", ".join(bits)


def summarise(cfg, report):
    snapshot = report["snapshot"]
    scope = report["scope"]
    print(f"Plan: {ah_settings.label(cfg)} | market {scope['market_key']} | "
          f"snapshot {snapshot['freshness']['retrieved_at']} "
          f"({snapshot['freshness']['age_seconds'] // 60}m old)")
    print(f"Budget {ah_money.format_copper(report['budget']['copper'])} | cut "
          f"{int(scope['cut'] * 100)}% | index {report['recipe_index']['db']} "
          f"(build {report['recipe_index']['build']})")
    print(f"Recipes: {report['recipe_index']['scoped_recipes']} in scope, "
          f"{report['recipe_index']['unknown_recipes']} not known, "
          f"{len(report['crafts'])} planned")
    if not report["crafts"]:
        print(f"Nothing to craft: {report['empty_reason']}")
        for reason, count in sorted(report["skipped"].items()):
            print(f"  {count:>4}  {reason}")
        return
    print("")
    for line in report["crafts"]:
        def reagent_text(entry):
            note = vendor_note(entry)
            text = (f"{entry['units']} {entry['name']} "
                    f"({ah_money.format_copper(entry['copper'])})")
            return text + (f" [{note}]" if note else "")

        reagents = ", ".join(reagent_text(r) for r in line["reagents"])
        output = report["sales"].get(str(line["output_item_id"])) or {}
        note = vendor_note(output)
        print(f"  [{line['profession']}] {line['recipe']} (spell {line['spell_id']}): "
              f"{line['crafts']}x -> {line['units']} {line['output_item_name']}"
              + (f" ({note})" if note else "") +
              f" | spend {ah_money.format_copper(line['spent_copper'])} -> {ah_money.format_copper(line['revenue_copper'])} "
              f"= {ah_money.format_copper(line['profit_copper'])}")
        print(f"      reagents: {reagents}")
    totals = report["totals"]
    print(f"\nSpend {ah_money.format_copper(totals['spent_copper'])} of "
          f"{ah_money.format_copper(report['budget']['copper'])}, left "
          f"{ah_money.format_copper(report['budget']['left_copper'])} | revenue "
          f"{ah_money.format_copper(totals['revenue_copper'])} | profit {ah_money.format_copper(totals['profit_copper'])} "
          f"({int((totals['roi'] or 0) * 100)}% on spend)")
    print("Depth used: " + ", ".join(
        f"{block['name']} {block['bought_units']}/{block['available_units']}"
        for block in report["depth"].values() if block["bought_units"]))
    for reason, count in sorted(report["skipped"].items()):
        print(f"  skipped {count} x {reason}")


def main():
    parser = argparse.ArgumentParser(
        description=(__doc__ or "auction_plan").splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ah_settings.add_arguments(parser)
    parser.add_argument("--out", default=str(OUT_DEFAULT),
                        help="write the plan JSON here")
    parser.add_argument("--json", action="store_true",
                        help="print the plan JSON instead of the summary")
    parser.add_argument("--allow-cooldown", action="store_true",
                        help="include cooldown recipes (one craft each)")
    parser.add_argument("--max-age-minutes", type=float, metavar="MIN",
                        help="refuse a stale snapshot (default $WOW_AUCTION_MAX_AGE_MIN)")
    parser.add_argument("--now", metavar="ISO8601",
                        help="evaluate freshness at this UTC instant (replay/tests)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the planner self-test, negative controls included")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    try:
        cfg = ah_settings.resolve_from_args(args)
        if args.scope:
            sys.stdout.write(ah_settings.scope_json(cfg))
            return 0
        snap = ah_contract.read(cfg, now=args.now, with_offers=True,
                                max_age_minutes=args.max_age_minutes)
        report = plan(cfg, snap, allow_cooldown=args.allow_cooldown)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail},
                         indent=2, sort_keys=True))
        return 3
    except Exception as exc:  # noqa: BLE001 - cron needs a non-zero exit, not a traceback
        print(f"auction_plan failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.json:
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    else:
        summarise(cfg, report)
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8", newline="")
    if not args.json:
        print("\nwrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
