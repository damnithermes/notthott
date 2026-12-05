# recipe: one purse -> the best mix of crafts the market can carry

`auction_plan.py` answers the question a flips screen cannot: **given this much
gold, what do I craft?** The budget is one pot spent across every profession in
scope, not a ceiling per recipe. Prices come from `ah_contract.py`; recipes and
reagents come from the KB index.

## One command

```bash
python3 wow-auction/router/scripts/auction_plan.py --budget-g 30
```

```
Plan: Alliance Normal house 111 (us) | market us:alliance:2:111 | snapshot 20261203T050846Z (10m old)
Budget 30g 0s 0c | cut 5% | index .../wow_forever.db (build 1.60.1.71139)
Recipes: 278 in scope, 233 not known, 9 planned

  [Alchemy] Minor Mageblood Elixir (spell 1250788): 203x -> 203 Minor Mageblood Elixir | spend 3g 24s 88c -> 9g 17s 56c = 5g 92s 68c
      reagents: 406 Mageroyal (3g 12s 70c), 203 Empty Vial (0g 12s 18c)
  ...
Spend 29g 99s 78c of 30g 0s 0c, left 0g 0s 22c | revenue 50g 36s 18c | profit 20g 36s 40c (67% on spend)
```

The summary is for a human. `--json` prints the whole report and nothing else,
for a frontend that does not need an AI to read it.

## Two ledgers, and why both exist

**depth** — one mutable book per reagent item. Every chosen craft is re-costed
against what is left of the book, so a 10-unit ore stack funds five 2-ore crafts
and then stops. The in-session knapsack rewrite this replaces priced each craft
against the untouched book, which let two crafts spend the same stack and let a
plan buy 276 units out of a 10-unit posting. The self-test keeps that failure as
a negative control.

**sales** — the units a plan may sell are capped at the book's fast band, the
cheapest 15% of units (the same band the market unit price is measured from).
Revenue is `units x market_unit x (1 - cut)`, never the floor: one 1-copper
posting must not price a 9,000-unit book. A listings-only snapshot shows what is
offered, not what will be bought, so the planner refuses to plan past the cheap
end it could actually undercut.

Selection is greedy by profit per copper, re-costed after every pick. It is not
an ILP optimum and does not claim to be; it is deterministic, bounded by depth,
and every invariant it emits is re-checked by `verify_plan()` before the report
is returned — a plan that spends past a book, sells past its band or overspends
the purse raises instead of printing.

Cooldown recipes are excluded (a daily transmute is not a 200-craft plan);
`--allow-cooldown` includes them and holds them to one craft each.

## The plan document

```json
{
  "schema": "wow-auction-plan/1",
  "scope": {"market_key": "us:alliance:2:111", "market": {...}, "player": {...}},
  "snapshot": {"freshness": {...}, "market": {...}, "sources": {...}},
  "recipe_index": {"db": "...", "build": "1.60.1.71139", "scoped_recipes": 278,
                   "unknown_recipes": 233, "unresolved_recipe_rows": 0},
  "budget": {"copper": 300000, "spent_copper": 299978, "left_copper": 22},
  "totals": {"crafts": 1275, "distinct_recipes": 9, "spent_copper": 299978,
             "revenue_copper": 503618, "profit_copper": 203640, "roi": 0.679},
  "crafts": [
    {"spell_id": 1250788, "recipe": "Minor Mageblood Elixir", "profession": "Alchemy",
     "crafts": 203, "units": 203, "spent_copper": 32488, "revenue_copper": 91756,
     "profit_copper": 59268, "sale_unit_after_cut": 452,
     "reagents": [{"item_id": 785, "name": "Mageroyal", "units": 406, "copper": 31270}]}
  ],
  "depth": {"785": {"item_id": 785, "name": "Mageroyal", "available_units": 8123,
                    "bought_units": 406, "left_units": 7717, "spent_copper": 31270}},
  "sales": {"250339": {"item_id": 250339, "name": "Minor Mageblood Elixir",
                       "units": 1348, "listings": 40, "fast_units": 203,
                       "planned_units": 203, "market_unit": 476, "floor_unit": 450,
                       "sale_unit_after_cut": 452, "revenue_copper": 91756,
                       "curve": [{"unit_price": 450, "units_at_or_below": 13}]}},
  "skipped": {"budget": 29, "cooldown": 3, "no_output_price": 4, "planned": 9},
  "candidates": [{"spell_id": 2334, "recipe": "Elixir of Minor Fortitude",
                  "status": "budget", "crafts": 0}]
}
```

Every candidate carries a `status`: `planned`, `cooldown`, `budget`,
`reagent_depth`, `sale_depth`, `not_profitable`, `no_reagent_price`,
`no_output_price`, `unresolved_reagent`. A frontend shows the reason instead of
an unexplained blank. `curve` is the price ladder up to the fast band (20 levels
max, `curve_truncated` says whether it was cut).

Same cache and same `--now` produce a byte-identical document. Without `--now`
only `snapshot.freshness.age_seconds` moves, because the age of a snapshot is
not a constant.

## Flags

| flag | use |
|---|---|
| `--budget-g N` | the purse, in gold (default from settings) |
| `--professions P...` | professions the purse may spend across |
| `--scope` | print the resolved scope with provenance and exit 0 |
| `--allow-cooldown` | include cooldown recipes, one craft each |
| `--max-age-minutes MIN` | refuse a snapshot older than this |
| `--now ISO8601` | evaluate freshness at that instant (replay/tests) |
| `--json` | print the plan JSON instead of the summary |
| `--out PATH` | where the JSON is written (always written) |
| `--self-test` | fixture checks, negative controls, refusal matrix |

## Refusals

Exit 3 with `{"ok": false, "refused": "<code>", "detail": "..."}`. The planner
never prices around a problem and never raises a traceback as its interface.

| code | when | fix |
|---|---|---|
| `missing_snapshot` | no cache, no tables, or no listings | `wow_ah_sync.py` |
| `stale_snapshot` | the oldest source is past the freshness bound | sync, or raise the bound deliberately |
| `market_mismatch` | the cache holds another `market_key` | sync for this scope |
| `no_player_snapshot` | no profession row for the slug | `wow_ah_sync.py --character <slug>` |
| `unknown_realm` | `--realm` names a realm the cache was not written for | sync for that realm, or drop the label |
| `no_known_recipes` | none of the scoped, indexed recipes is known to the character | check the slug and the profession scope |
| `refused_schema` | KB column drift, including `recipe_reagents.name` | rebuild the index |
| `missing_recipe_index` | no KB at the resolved path | build the index |
| `missing_dependency` | the gitignored DB namespace is absent | bootstrap wow-forever-db |

`unknown_realm` is a check on the cache's recorded realm label, not a filter:
Forever auction houses are per faction and ruleset, so two realms on one house
share one market and `--realm` only has to agree with what the sync wrote.

## Tests

```bash
python3 wow-auction/router/scripts/auction_plan.py --self-test
```

Fixture-driven, no DB tree needed (CI runs it on ubuntu, windows and macos). The
checks that matter:

1. one purse funds several professions, and every profitable craft appears, not
   only the best one;
2. a 10-unit ore stack funds five 2-ore crafts and stops — bought units equal
   listed units, never more;
3. one ore stack is drawn on by two professions with the total still equal to
   the units actually in the book;
4. the sale side stops at the fast band (2 widgets planned against a 15-unit
   book, not 15);
5. `--allow-cooldown` adds exactly one craft of a cooldown recipe;
6. the same planner with a fresh book per craft (the guard removed) produces a
   plan `verify_plan()` rejects — depth double-spent, sale depth invented, more
   than 100 crafts against a 10-unit stack;
7. `recipe_reagents.name` refuses `refused_schema` rather than raising
   `OperationalError`;
8. `unknown_realm`, `no_known_recipes`, `market_mismatch`, `stale_snapshot`,
   `missing_snapshot` and `no_player_snapshot` each refuse by name;
9. two plans from the same cache at the same `--now` are byte-identical.

Pass bar measured 2026-12-03 (live cache, house 111, `--budget-g 30`): 37
self-test checks green; the live plan spends 29g 99s 78c across 9 Alchemy
recipes, 1,275 crafts, for a projected 20g 36s 40c at the cheap 15% of each
book, with 13 reagent books drawn and no book overspent. `skipped` names the 3
cooldown recipes, the 4 outputs with no book, and the 29 recipes the purse could
not reach — data, not code.

## Boundaries

- **No persona.** Market, player and budget come from `ah_settings.py`; the
  canary self-test uses Horde, house 113 and `canary-player`.
- **One reader.** Prices come from `ah_contract.py`; this script contains no
  `ah_listings` SQL and the one-source gate fails the build if that changes.
- **Outputs are sold, not recycled.** A plan is one step deep: a crafted bar is
  not an input to a later craft in the same plan.
- **No AI.** Deterministic JSON, sorted keys, integer copper, stable exit codes.
