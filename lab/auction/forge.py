#!/usr/bin/env python3
"""forge.py — seeded adversarial snapshots for the auction module.

`testing/auction_stress.py` replays one pinned cache and a hand-written refusal
matrix, so it can only catch shapes someone thought of. This generates the
shapes nobody thought of: empty reagent books, one-unit books, penny walls,
zero-quantity rows, duplicate listings across sources, output books with no
listings, 4,000-listing books, and a player who knows nothing.

Everything is seeded, so a failure is a fixture and not a mood: the same
`--scenario` and `--seed` rebuilds byte-identical files. The fixture document is
the same schema `ah_contract.py` already loads, and the cache is written by
`ah_contract.build_fixture`, so there is one definition of the on-disk shape.

Usage:
  python3 lab/auction/forge.py --list
  python3 lab/auction/forge.py --scenario healthy --seed 7 --out /tmp/auction-7
  python3 lab/auction/forge.py --all --out /tmp/auction-all

Exit codes: 0 ok, 2 usage.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "wow-auction/router/scripts"
sys.path.insert(0, str(SCRIPTS))

import ah_contract  # noqa: E402  - path is resolved above, deliberately

# One small item graph, shared by every scenario so a diff between two
# scenarios is the market and never the recipe book.
ORE_A, ORE_B, BAR, WIDGET, GEM = 5000, 5001, 5002, 5003, 5004
ITEMS = {
    ORE_A: "Forge Ore",
    ORE_B: "Cut Ore",
    BAR: "Forge Bar",
    WIDGET: "Forge Widget",
    GEM: "Cut Gem",
}
# spell_id, name, output, output_count, cooldown_ms, [(reagent, qty)]
RECIPES = [
    (9001, "Forge Widget", WIDGET, 1, 0, [(ORE_A, 2), (BAR, 1)]),
    (9002, "Cut Gem", GEM, 2, 0, [(ORE_A, 1), (ORE_B, 1)]),
    (9003, "Slow Widget", WIDGET, 1, 3_600_000, [(ORE_A, 1)]),
]
KNOWN = ["Forge Widget", "Cut Gem"]


def _rng(scenario: str, seed: int) -> random.Random:
    """Seeded from a digest: Random(str) would hash per process and drift."""
    digest = hashlib.sha256(f"{scenario}:{seed}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


# ------------------------------------------------------------------ scenarios
def healthy(_rng):
    """A realistic market: reagent ladders deep enough to matter, ~30% margins."""
    return [
        [ORE_A, 120, 200, "c"], [ORE_A, 132, 500, "c"],
        [ORE_B, 150, 300, "c"],
        [BAR, 300, 40, "c"],
        [WIDGET, 1000, 50, "h"],
        [GEM, 600, 40, "h"],
    ]


def empty_reagents(_rng):
    """Output books priced, no reagent is listed: every recipe is unpriced."""
    return [[WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]


def single_unit(_rng):
    """One unit of each reagent: `Forge Widget` needs two ore, so depth is zero."""
    return [[ORE_A, 10, 1, "c"], [ORE_B, 15, 1, "c"], [BAR, 100, 1, "c"],
            [WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]


def penny_wall(_rng):
    """A deep 1c floor: the cheapest tier is real and large."""
    return [[ORE_A, 1, 5000, "c"], [ORE_B, 1, 5000, "c"], [BAR, 1, 5000, "c"],
            [WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]


def output_empty(_rng):
    """Reagents priced, nothing to sell into: `no_output_price`."""
    return [[ORE_A, 10, 200, "c"], [ORE_B, 15, 300, "c"], [BAR, 100, 40, "c"]]


def zero_qty(_rng):
    """Rows that exist but hold no units: depth must not count the stack."""
    return [[ORE_A, 10, 0, "c"], [ORE_B, 15, 0, "c"], [BAR, 100, 0, "c"],
            [WIDGET, 1000, 0, "h"], [GEM, 2400, 40, "h"]]


def duplicate_sources(_rng):
    """The same listing reported under both sources: units may not double."""
    return [[ORE_A, 10, 100, "c"], [ORE_A, 10, 100, "h"],
            [BAR, 100, 40, "c"], [BAR, 100, 40, "h"],
            [WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]


def huge(_rng):
    """Four thousand listings: a per-craft re-cost loop has to stay bounded."""
    rows = [[ORE_A, 1 + (i % 40), 5, "c"] for i in range(4000)]
    rows += [[ORE_B, 15, 300, "c"], [BAR, 100, 40, "c"],
             [WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]
    return rows


def only_cooldown(_rng):
    """The only known recipe is on cooldown: no plan without --allow-cooldown."""
    return [[ORE_A, 120, 200, "c"], [WIDGET, 1000, 50, "h"]]


def no_known(_rng):
    """Prices everywhere, the character knows nothing: must refuse, not plan."""
    return [[ORE_A, 120, 200, "c"], [ORE_B, 150, 300, "c"], [BAR, 300, 40, "c"],
            [WIDGET, 1000, 50, "h"], [GEM, 600, 40, "h"]]


def zero_price(_rng):
    """A 0c listing: free reagents must not produce division by zero or infinity."""
    return [[ORE_A, 0, 200, "c"], [ORE_B, 0, 300, "c"], [BAR, 0, 40, "c"],
            [WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]


def deep_ladder(_rng):
    """Doubling prices, one unit each: the cost curve rises under you."""
    rows = [[ORE_A, 2 ** i, 1, "c"] for i in range(0, 12)]
    rows += [[ORE_B, 20, 4, "c"], [BAR, 100, 4, "c"],
             [WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]
    return rows


def thin_book(_rng):
    """One listing each: the classic small-server shape."""
    return [[ORE_A, 10, 3, "c"], [BAR, 100, 3, "c"], [WIDGET, 1000, 2, "h"],
            [GEM, 2400, 1, "h"]]


def band_limited_bait(_rng):
    """A high-ratio craft the band allows once, beside a pricier better one.

    Cut Gem returns 3.1 copper of profit per copper spent and the fast band
    allows exactly one craft (8 units, band 2, two units per craft); Forge Widget
    returns 1.8 but pays 948 on its own against the gem's 846. A 550c purse
    cannot buy both, so greedy's ratio-first pick loses to the widget alone: the
    integer-knapsack case, by construction.
    """
    return [[ORE_A, 120, 100, "c"], [ORE_B, 150, 100, "c"], [BAR, 300, 100, "c"],
            [WIDGET, 1600, 50, "h"], [GEM, 600, 8, "h"]]


def random_market(rng):
    """A seeded random market: the shape the soak walks over, not a canary.

    Every item gets 0-4 listings at prices and quantities drawn from ranges wide
    enough to reach the planner's edges (1c floors, single units, deep stacks).
    """
    rows = []
    for item_id in ITEMS:
        for _ in range(rng.randint(0, 4)):
            price = rng.choice([1, 5, 20, 60, 120, 300, 600, 1000, 1600, 2400])
            price = max(1, price + rng.randint(-price // 8, price // 8))
            qty = rng.choice([0, 1, 2, 3, 8, 20, 50, 200, 1000])
            rows.append([item_id, price, qty, rng.choice("ch")])
    return rows


def deep_output_thin_ore(_rng):
    """A deep output book over a three-unit reagent stack: depth binds, not demand.

    The fast band allows ~150 crafts, the reagent book funds one. A plan that
    stops consuming its stacks will claim hundreds of units from a three-unit
    listing, which is what makes the depth ledger observable.
    """
    return [[ORE_A, 120, 3, "c"], [BAR, 300, 3, "c"],
            [WIDGET, 1000, 1000, "h"], [GEM, 600, 1000, "h"]]


def unbeatable(_rng):
    """Reagents cost more than the output sells for: the only sane plan is none."""
    return [[ORE_A, 5000, 100, "c"], [ORE_B, 5000, 100, "c"], [BAR, 5000, 100, "c"],
            [WIDGET, 1000, 50, "h"], [GEM, 2400, 40, "h"]]


SCENARIOS = {
    "healthy": healthy,
    "empty_reagents": empty_reagents,
    "single_unit": single_unit,
    "penny_wall": penny_wall,
    "output_empty": output_empty,
    "zero_qty": zero_qty,
    "duplicate_sources": duplicate_sources,
    "huge": huge,
    "only_cooldown": only_cooldown,
    "no_known": no_known,
    "zero_price": zero_price,
    "deep_ladder": deep_ladder,
    "thin_book": thin_book,
    "deep_output_thin_ore": deep_output_thin_ore,
    "band_limited_bait": band_limited_bait,
    "random_market": random_market,
    "unbeatable": unbeatable,
}

# Scenarios that need a different known-recipe set than the default. A scenario
# named `no_known` that still knows two recipes is a lie the gate would inherit.
SCENARIO_KNOWN = {
    "no_known": (),
    "only_cooldown": ("Slow Widget",),
}


# -------------------------------------------------------------------- writers
def build_kb(path: Path, known=KNOWN) -> None:
    path = Path(path)
    if path.exists():
        path.unlink()          # rebuild idempotently: the same seed must overwrite
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        con.execute("CREATE TABLE recipes (spell_id INTEGER PRIMARY KEY, name TEXT, "
                    "profession TEXT, output_item_id INTEGER, output_item_name TEXT, "
                    "output_count INTEGER, cooldown_ms INTEGER, skill_tier INTEGER, "
                    "required_skill INTEGER, skill_source TEXT, build TEXT, "
                    "generated_at TEXT)")
        con.execute("CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, "
                    "item_id INTEGER, item_name TEXT, count INTEGER)")
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        con.executemany("INSERT INTO items (id, name) VALUES (?, ?)", ITEMS.items())
        for spell_id, name, output, count, cooldown, reagents in RECIPES:
            con.execute(
                "INSERT INTO recipes (spell_id, name, profession, output_item_id, "
                "output_item_name, output_count, cooldown_ms, skill_tier, "
                "required_skill, skill_source, build, generated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (spell_id, name, "Alchemy", output, ITEMS[output], count, cooldown,
                 0, 1, "trainer", "lab-build", "2026-12-03T00:00:00+00:00"))
            for slot, (reagent, qty) in enumerate(reagents):
                con.execute("INSERT INTO recipe_reagents (spell_id, slot, item_id, "
                            "item_name, count) VALUES (?,?,?,?,?)",
                            (spell_id, slot, reagent, ITEMS[reagent], qty))
        con.execute("INSERT INTO meta (key, value) VALUES ('build', 'lab-build')")
        con.execute("INSERT INTO meta (key, value) VALUES ('generated_at', "
                    "'2026-12-03T00:00:00+00:00')")
        con.commit()
    finally:
        con.close()


def fixture_doc(scenario: str, listings, known=KNOWN) -> dict:
    """The canary document with this scenario's listings and known recipes.

    Reusing the committed canary keeps the fixture schema in one place: the lab
    does not get its own idea of what a snapshot looks like.
    """
    doc = copy.deepcopy(ah_contract.load_fixture())
    doc["listings"] = [list(row) for row in listings]
    doc["_comment"] = f"lab/auction forge scenario={scenario}"
    rows = doc["meta"]
    rows["commodities_rows"] = sum(1 for row in listings if row[3] == "c")
    rows["commodities_units"] = sum(row[2] for row in listings if row[3] == "c")
    rows["houses_rows"] = sum(1 for row in listings if row[3] == "h")
    rows["houses_units"] = sum(row[2] for row in listings if row[3] == "h")
    rows["items_total"] = len({row[0] for row in listings})
    payload = doc["players"]["canary-player"]["payload"]
    payload["primaries"][0]["tiers"][0]["known_recipes"] = [
        {"id": spell_id, "name": name}
        for spell_id, name, *_rest in RECIPES if name in known]
    return doc


def _write_root(out: Path) -> None:
    """Make `out` a fake install root the auction tools will accept.

    `ah_settings` resolves the KB and cache paths through a `db_paths` module in
    the gitignored database tree, and derives every path from `NOTTHOTT_HOME`.
    A lab root therefore has to carry its own namespace: that is the same trick
    `testing/fixtures/gps-canary` uses, and it keeps the tools unmodified.
    """
    namespace = out / "wow-sync/databases/recipes/wow-forever-db"
    namespace.mkdir(parents=True, exist_ok=True)
    (namespace / "db_paths.py").write_text(
        '"""Lab db namespace: every path lands in the fake root beside this tree."""\n'
        "from pathlib import Path\n\n"
        "NS = Path(__file__).resolve().parent\n"
        "ROOT = NS.parents[3]\n"
        'KB_DB = ROOT / "kb.db"\n'
        'AH_DB = ROOT / "snapshot.db"\n'
        'READ_DB = ROOT / "wow_read.db"\n'
        'VERIFIED_DB = ROOT / "verified_recipes.db"\n'
        'TSM_DB = ROOT / "tsm.db"\n',
        encoding="utf-8", newline="")
    (out / "wow-sync/databases/recipes/recipe-db").mkdir(parents=True, exist_ok=True)
    settings = out / "testing/fixtures/auction-settings/settings-canary.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_bytes(
        (ROOT / "testing/fixtures/auction-settings/settings-canary.json").read_bytes())


def materialise(scenario: str, seed: int, out: Path, known=None) -> dict:
    """Write one fake install root: `<out>/snapshot.db`, `<out>/kb.db`, manifest."""
    if scenario not in SCENARIOS:
        raise SystemExit(f"unknown scenario {scenario!r}; pick from "
                         f"{', '.join(sorted(SCENARIOS))}")
    if known is None:
        known = SCENARIO_KNOWN.get(scenario, KNOWN)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    listings = SCENARIOS[scenario](_rng(scenario, seed))
    doc = fixture_doc(scenario, listings, known)

    snapshot = out / "snapshot.json"
    snapshot.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8", newline="")
    cache = out / "snapshot.db"
    ah_contract.build_fixture(doc, cache)
    kb = out / "kb.db"
    build_kb(kb, known)
    _write_root(out)

    manifest = {
        "schema": "wow-auction-lab-scenario/1",
        "scenario": scenario,
        "seed": seed,
        "listings": len(listings),
        "units": sum(row[2] for row in listings),
        "items": len({row[0] for row in listings}),
        "known_recipes": list(known),
        "notthott_home": str(out),
        "settings": str(out / "testing/fixtures/auction-settings/settings-canary.json"),
        "files": {path.name: _sha256(path)
                  for path in (snapshot, cache, kb, out / "wow-sync/databases/recipes/"
                               "wow-forever-db/db_paths.py")},
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n",
        encoding="utf-8", newline="")
    return manifest


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--scenario", default="healthy", choices=sorted(SCENARIOS))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default=None)
    parser.add_argument("--all", action="store_true",
                        help="materialise every scenario into <out>/<scenario>")
    parser.add_argument("--list", action="store_true", help="print scenario names")
    args = parser.parse_args(argv[1:])

    if args.list:
        for name in sorted(SCENARIOS):
            print(name)
        return 0
    out = Path(args.out or (ROOT / ".lab-auction"))
    if args.all:
        for name in sorted(SCENARIOS):
            manifest = materialise(name, args.seed, out / name)
            print(f"{name:20} {manifest['listings']:>5} listings "
                  f"{manifest['units']:>6} units")
        return 0
    manifest = materialise(args.scenario, args.seed, out)
    print(json.dumps(manifest, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
