# recipe: one player's auction report, priced for a frontend with no AI

`auction_report.py` turns the planner's answer into one deterministic document:
who the player is, which market and snapshot the numbers came from, what to
craft with which reagents, and what each output is worth on **both** ends of its
book — the floor and the cheapest-15%-of-units market price — plus the price
ladder between them. A dashboard, a cron mailer or a HUD can render it without a
model in the loop, and two runs of the same cache at the same `--now` are
byte-identical.

It replaces the dashboard-shaped consumers that ended in `print()`: only a human
reading a terminal could use them, and each one re-derived prices on its own.
Prices now come from `ah_contract.py`, recipes from the KB index, and the plan
from `auction_plan.py`; this script adds the player block and the liquidity
index and checks the result before writing it.

## One command

```bash
python3 wow-auction/router/scripts/auction_report.py --budget-g 30
# wrote ~/.hermes/cache/scratch/auction-report.json — douglas-falcon @ us:alliance:2:111: craft, 1275 crafts, profit 20g 36s 40c
```

`--json` prints the report instead of the one summary line; `--out PATH` moves
the file. A frontend reads the file, not the console.

## What is in the document

```json
{
  "schema": "wow-auction-report/1",
  "plan_schema": "wow-auction-plan/1",
  "headline": {"verdict": "craft", "crafts": 2, "distinct_recipes": 2,
               "spend_copper": 840, "revenue_copper": 8275,
               "profit_copper": 7435, "roi": 8.8512, "empty_reason": null},
  "as_of": {"now": "2026-12-03T00:10:00Z", "retrieved_at": "20261203T000000Z",
            "age_seconds": 600, "max_age_seconds": 10800, "oldest_source": "houses"},
  "player": {"character": "canary-player", "known_recipes": 3,
             "professions": [{"name": "Alchemy", "skill": 300, "max_skill": 300,
                              "known_recipes": 2}]},
  "liquidity": {"3": {"item_id": 3, "name": "Widget", "units": 10, "listings": 1,
                      "fast_units": 2, "floor_unit": 4000, "median_unit": 4000,
                      "market_unit": 4000, "max_unit": 4000, "spread_copper": 0,
                      "sale_unit_after_cut": 3719,
                      "curve": [{"unit_price": 4000, "units_at_or_below": 10}],
                      "curve_truncated": false}}
}
```

Everything `auction_plan.py` emits (`scope`, `snapshot`, `recipe_index`,
`budget`, `totals`, `crafts`, `depth`, `sales`, `skipped`, `candidates`,
`empty_reason`) stays where it was. The report adds four things:

| block | why it exists |
|---|---|
| `headline` | one verdict a frontend can show without summing anything: `craft` or `no_craft`, then the money |
| `as_of` | the snapshot instant, its age and its bound, so a view can say "10 minutes old, bound 180" |
| `player` | the slug, the profession summary and the known-recipe count the plan was scoped to |
| `liquidity` | a per-output index with the floor, median, market price, spread, the fast band and the curve |

`sales` remains the plan's own sale view (planned units and revenue per output).
`liquidity` is the market view: it exists for every priced output, planned or
not, and it names `floor_unit` next to `market_unit` so a frontend never shows a
1-copper posting as the price of a deep book.

## Floor is not a price

`floor_unit` is the cheapest listing. `market_unit` is the weighted unit price of
the cheapest 15% of units, which is what a seller can clear. Revenue in the plan
is `units x market_unit x (1 - cut)`, and the fast band caps how many units a
plan may sell into that end. The curve is the ladder up to the fast band (20
levels max); `curve_truncated` says whether it stopped early.

## Refusals

Exit 3 with `{"ok": false, "refused": "<code>", "detail": "..."}`. The report
never emits a partial document.

| code | when |
|---|---|
| `missing_snapshot` | no cache, no tables, or no listings |
| `unknown_realm` | `--realm` disagrees with the realm label the cache was written for |
| `stale_snapshot` | the oldest source is past the freshness bound |
| `market_mismatch` | the cache holds another `market_key` |
| `no_player_snapshot` | no profession row for the slug |
| `no_known_recipes` | none of the scoped, indexed recipes is known to the character |
| `missing_recipe_index` | no KB at the resolved path |
| `refused_schema` | cache or KB column drift, including `recipe_reagents.name` |
| `report_invariant_failed` | the plan and the report disagree with themselves — never written |

## Flags

| flag | use |
|---|---|
| `--budget-g N` | the purse, in gold (default from settings) |
| `--professions P...` | professions the purse may spend across |
| `--db PATH` | read a specific cache instead of `db_paths.AH_DB` |
| `--kb PATH` | read a specific recipe index instead of `db_paths.KB_DB` |
| `--out PATH` | where the report JSON is written |
| `--json` | print the document instead of one summary line |
| `--allow-cooldown` | include cooldown recipes, one craft each |
| `--max-age-minutes MIN` | refuse a snapshot older than this |
| `--now ISO8601` | evaluate freshness at that instant (replay/tests) |
| `--self-test` | fixture checks and every refusal, negative controls included |

## Tests

```bash
python3 wow-auction/router/scripts/auction_report.py --self-test
python3 testing/auction_stress.py
```

Both are fixture-driven and need no DB tree, so CI runs them on ubuntu, windows
and macos. `--self-test` checks the plan the report wraps, the floor/market/curve
math, the shared depth ledger, the thin-book sale cap, determinism, and every
refusal above.

`testing/auction_stress.py` is the module's suite: it runs the real CLI against a
pinned snapshot and a pinned recipe index, walks the refusal matrix (exit 3, no
traceback), checks the document against invariants written outside the module,
and greps the module for the identity literals the settings layer removed
(`douglas-falcon`, `house 111`, `ruleset 2`). Three negative controls must fail
the suite when re-introduced:

1. the old `recipe_reagents.name` index must refuse `refused_schema` — this is
   the crash that `auction_plan.py` used to surface as `OperationalError`;
2. the report's invariant gate removed from a copy must let a double-spent plan
   through, and the suite's own invariants must still catch it;
3. the removed identity literals planted in a copy of a real module must be
   found by the scan.

## Boundaries

- **No AI.** Deterministic JSON, sorted keys, integer copper, stable exit codes.
- **No persona.** Market, player and budget come from `ah_settings.py`; the
  canary suite uses Horde, house 113 and `canary-player`.
- **One reader.** Prices only through `ah_contract.py`; the one-source gate
  fails the build if a script opens `ah_listings` itself.
- **The report cannot lie.** `verify_report()` re-checks the plan's budget,
  shared-depth and fast-band invariants plus the report's own copper, curve and
  cross-reference invariants before the file is written.
