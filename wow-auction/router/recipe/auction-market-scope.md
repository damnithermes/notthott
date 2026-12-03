# recipe: market/player scope -> auction tool run

One settings file in, every wow-auction tool runs for the player and market it
names. No source edit, no persona, no AI: the resolver and the committed canary
do the work.

## One command

```bash
python3 wow-auction/router/scripts/all_recipe_flips.py --scope
```

Output is the resolved scope with provenance:

```json
{
  "budget_copper": 530000,
  "budget_g": 53.0,
  "market": {"cut": 0.05, "faction": "Alliance", "house": 111,
             "realm": null, "region": "us", "ruleset": 2, "ruleset_name": "Normal"},
  "player": {"character": "douglas-falcon", "professions": ["Alchemy", "Enchanting"]},
  "settings_file": {"path": ".../router/settings/defaults.json", "sha256": "..."},
  "sources": {"market.house": "file", "player.character": "file", ...}
}
```

Every script in `router/scripts/` takes the same flags, because they all call
`ah_settings.add_arguments`. `--scope` never touches the network or the DB.

## What it consumes

`wow-auction/router/settings/defaults.json` — the committed operator defaults.
Field-level guarantees are in `wow-auction/AH-CONTRACT.md`; this table is the
subset a run reads:

| field | use |
|---|---|
| `market.region/faction/ruleset/house` | which Blizzard auction endpoints are read; the cache `market_key` |
| `market.cut` | the fee subtracted from a sell price before net |
| `market.realm` | display label only; Forever houses are realm-agnostic |
| `player.character` | the profile slug the profession OAuth snapshot is cached under |
| `player.professions` | which professions a screen ranks |
| `budget_g` | spend ceiling for a plan |

Overrides, in order: CLI flag, `WOW_AUCTION_*` env, legacy `WOW_API_*` env, file.
A missing file refuses `missing_settings`; there is no built-in identity.

## Pipeline

1. **Resolve** the scope with `ah_settings.resolve` (or `resolve_from_args`).
   Per-field provenance is recorded, so a surprising house id can be traced to
   the flag or file that set it.
2. **Validate:** faction, positive ids, cut in `[0, 0.5)`, slug-shaped
   character, profession list, non-negative budget. Each failure is a named
   refusal, never a traceback.
3. **Check the KB shape** before querying: `recipes`, `recipe_reagents`
   (`item_name`, not `name`), `items`. Drift refuses `refused_schema`.
4. **Read the snapshot through `ah_contract.py`.** It checks the cache's
   `market_key` against the scope, the age of every source against the
   freshness bound, the schema, and the player row. Missing, stale, foreign or
   player-less data refuses `missing_snapshot` / `stale_snapshot` /
   `market_mismatch` / `no_player_snapshot` — the tool never prices around it.
5. **Run** the tool: sync writes `ah_cache.db` (market meta + slug-keyed player
   row), the flip screen prices the scoped recipes, the refresh job validates
   the house against the ruleset index.
6. **Report** with the scope, sources and cache age attached. No value is
   reported without its source.

## Flags

| flag | use |
|---|---|
| `--scope` | print the resolved scope with provenance and exit 0 |
| `--settings PATH` | settings file (default: committed defaults or `$WOW_AUCTION_SETTINGS`) |
| `--character SLUG` | player scope (profile OAuth cache key) |
| `--professions P...` | professions to screen |
| `--budget-g G` | spend ceiling in gold |
| `--faction`, `--region`, `--ruleset`, `--ruleset-name`, `--house`, `--realm`, `--cut` | market scope |
| `--self-test` | pure checks (settings, sync parsing, pricing) and exit |
| `--dry-run` | where the script has one: resolve and report without side effects |

## Exit codes and refusals

`0` ok · `2` usage · `3` refused · `1` operational failure (cron notifies).

The full refusal list lives in `AH-CONTRACT.md`. The ones this recipe exercises
directly: `missing_settings`, `settings_corrupt`, `settings_shape`,
`settings_incomplete`, `unknown_faction`, `bad_house`, `bad_cut`, `bad_budget`,
`bad_character`, `bad_professions`, `refused_schema`, `missing_snapshot`,
`stale_snapshot`, `no_player_snapshot`, `market_mismatch`.

## Tests

```bash
python3 wow-auction/router/scripts/ah_settings.py --self-test   # ~30 checks, no I/O
python3 wow-auction/router/scripts/no_hardcode.py --self-test   # includes the negative control
python3 wow-auction/router/scripts/no_hardcode.py               # scan the live tree
python3 wow-auction/router/scripts/wow_ah_sync.py --self-test
python3 wow-auction/router/scripts/ah_contract.py --self-test   # reader + one-source gate
python3 wow-auction/router/scripts/all_recipe_flips.py --self-test
python3 wow-auction/router/scripts/wow_blizzard_flip_scan.py --self-test
python3 wow-auction/router/scripts/wow_api_refresh.py --self-test
python3 wow-auction/router/scripts/ah_players.py --self-test      # temp-DB round trip
```

Two committed fixtures hold the gates down:

- `testing/fixtures/auction-settings/settings-canary.json` — a market and player
  that share nothing with the defaults (Horde, house 113, `canary-player`). A
  resolver that still reads a built-in identity fails on it.
- `testing/fixtures/auction-settings/hardcoded-canary.py.txt` — the exact shape
  `no_hardcode.py` bans. The gate must flag it.

The negative control that matters is in `no_hardcode.py --self-test`: it copies
`wow_ah_sync.py`, appends `HOUSE = 111`, and requires the scan to fail. Re-adding
the removed guard must break the build.

Pass bar measured 2026-12-03 (live cache, house 111): ah_settings 34/34 checks,
wow_ah_sync 12/12, ah_contract 44/44, all_recipe_flips 12/12, wow_blizzard_flip_scan
7/7, wow_api_refresh 4/4, ah_players 6/6, no_hardcode 8/8 (7 violations on the
planted canary, 0 on the live tree); all_recipe_flips prices 196 Alchemy + 82
Enchanting recipes (34/7 known) against the house-111 cache; the blizzard scan
reports 350 matches on that cache, unchanged from the pre-conversion code, and
329 after the 05:08Z sync moved the book.

## Boundaries

- **No persona.** The tool never derives a value from Douglas; `defaults.json`
  is a committed convenience, not a constraint.
- **One price source, one reader.** `ah_cache.db` is canonical and only
  `ah_contract.py` reads it; the TSM CSV path and the dated-archive price reads
  are removed, and the reader's self-test fails the build if either returns.
- **Per-player cache.** Profession snapshots are keyed by slug; a second player
  never overwrites the first.
