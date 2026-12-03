# AH contract — market scope, player scope, one price source

This is the boundary every `wow-auction` tool reads through. Two rules hold the
whole module together:

1. **Identity and market are inputs, never constants.** A character slug, realm,
   faction, ruleset, house, cut or budget baked into source makes the tool work
   for exactly one player. Values live in `router/settings/defaults.json` (the
   committed operator defaults) and can be overridden per run.
2. **One price source.** Blizzard auction data in `ah_cache.db` is canonical.
   The TSM CSV (`flips.py`) is deprecated; it is not a price source and its
   readers are removed in the next phase.

## Scope model

| scope | fields | source of truth | changes what |
|---|---|---|---|
| market | `region`, `faction`, `ruleset`, `ruleset_name`, `house`, `realm`, `cut` | public AH data; the house id encodes the real ruleset | which auctions are read, and what the cut does to net |
| player | `character`, `professions` | per-account OAuth (`/profile/wow/character/<slug>/professions`) | which recipes count as known |
| spend | `budget_g` | operator input | how much a plan may spend |

`realm` is a label, not a filter: Forever auction houses are per faction and
ruleset, so `market_key` is `region:faction:ruleset:house` (for example
`us:alliance:2:111`). Two realms on the same house share one market.

## Resolution order

Resolved **per field**, first non-empty value wins:

1. CLI flag (`--house`, `--cut`, `--character`, ...)
2. `WOW_AUCTION_*` environment variable
3. legacy `WOW_API_*` alias (`WOW_API_HOUSE`, `WOW_API_RULESET`,
   `WOW_API_CHARACTER`, `WOW_API_PROFESSIONS`)
4. the settings file

The settings file is `wow-auction/router/settings/defaults.json` unless
`--settings PATH` or `WOW_AUCTION_SETTINGS` names another one. There is no
built-in fallback: a missing file refuses `missing_settings`. `--scope` prints
the resolved scope and exits 0; every script supports it.

| field | CLI | env | file key |
|---|---|---|---|
| region | `--region` | `WOW_AUCTION_REGION` | `market.region` |
| faction | `--faction` | `WOW_AUCTION_FACTION` | `market.faction` |
| ruleset id | `--ruleset` | `WOW_AUCTION_RULESET` | `market.ruleset` |
| ruleset name | `--ruleset-name` | `WOW_AUCTION_RULESET_NAME` | `market.ruleset_name` |
| house | `--house` | `WOW_AUCTION_HOUSE` | `market.house` |
| realm label | `--realm` | `WOW_AUCTION_REALM` | `market.realm` |
| cut | `--cut` | `WOW_AUCTION_CUT` | `market.cut` |
| character | `--character` | `WOW_AUCTION_CHARACTER` | `player.character` |
| professions | `--professions P...` | `WOW_AUCTION_PROFESSIONS` (comma-split) | `player.professions` |
| budget | `--budget-g` | `WOW_AUCTION_BUDGET_G` | `budget_g` |

## Settings file

```json
{
  "schema": "wow-auction-settings/1",
  "market": {
    "region": "us",
    "faction": "Alliance",
    "ruleset": 2,
    "ruleset_name": "Normal",
    "house": 111,
    "realm": null,
    "cut": 0.05
  },
  "player": {
    "character": "douglas-falcon",
    "professions": ["Alchemy", "Enchanting"]
  },
  "budget_g": 53
}
```

Rules the loader enforces:

- `schema` must be `wow-auction-settings/1` (or absent).
- `market.house` and `market.ruleset` are positive integers; `market.cut` is in
  `[0, 0.5)`; `budget_g` is `>= 0`.
- `market.faction` is `Alliance` or `Horde` (case-folded to canonical spelling).
- `player.character` is a lowercase slug (`douglas-falcon`), never a display
  name (`Douglas Falcon`).
- `player.professions` is a JSON list; an empty list means "all professions" to
  the refresh job and "nothing to screen" to the flips screen.
- Unknown keys are reported in `warnings[]`, not silently dropped: a typo such
  as `houseid` would otherwise leave the real `house` at its default.

The resolved JSON carries `sources` (per field: `cli`, `env:NAME`, or `file`)
and `settings_file.sha256`. A number without a source is not a number.

## Refusals (exit 3, named code, JSON)

| code | when |
|---|---|
| `missing_settings` | no settings file at the resolved path |
| `settings_corrupt` | the file is not JSON |
| `settings_shape` | wrong JSON type/shape (string house, boolean, non-object section) |
| `settings_incomplete` | a required field has no value from any layer |
| `unknown_faction` | faction is not Alliance/Horde |
| `bad_ruleset` | ruleset id is not a positive integer |
| `bad_house` | house id is not a positive integer |
| `bad_cut` | cut is outside `[0, 0.5)` |
| `bad_budget` | budget is negative |
| `bad_character` | character is not a lowercase slug |
| `bad_professions` | professions is not a list of names |
| `refused_schema` | the KB index drifted (`recipes`/`recipe_reagents`/`items` columns) |
| `missing_snapshot` | no AH snapshot for the resolved market |
| `no_player_snapshot` | no cached profession snapshot for the resolved player |
| `market_mismatch` | the cache holds a different `market_key` than the scope |
| `unknown_ruleset` / `unknown_house` | the Blizzard index does not list the scope |
| `missing_credentials` | Blizzard credentials are not visible to the process |
| `missing_dependency` | a script dependency is not installed |
| `api_failed` | a Blizzard call failed |

A refusal prints a JSON object with `ok: false`, `refused` and `detail`, and
exits 3. A traceback is never the interface. Operational failures (network
errors, disk errors) exit 1 with the error on stderr so cron still notifies.

## Price source

- `wow-sync/databases/recipes/wow-forever-db/ah_cache.db` is the canonical
  current state: `ah_listings(item_id, unit_price, qty, source)`, `meta` and the
  player tables. `source` is `h` (house auctions) or `c` (commodities).
- Dated Blizzard responses in `recipe-db/vendor/api_cache/` remain the
  provenance archive the KB build reads. They are Blizzard data, not a second
  market source; the reader phase consolidates them behind one API.
- TSM CSV data (`flips.py`, `tsm.db`) is **deprecated**. It is roughly a day
  old, is a listing average rather than a sale, and forked the results. Phase
  P1 removes the last consumer; `flips.py` already prints a deprecation warning
  and refuses if its module is absent.

`meta` written by `wow_ah_sync.py` carries `market_key`, `character`,
`retrieved_at`, `fingerprint`, per-source URLs, row counts, `cut` and the
settings file's path/sha256. Freshness and depth travel with the data; a reader
must not treat a cache without `retrieved_at` as live.

## Player scope

Profession state is per account, cached per player:

- `player_professions(character PRIMARY KEY, payload, retrieved_at, url)` is the
  slug-keyed cache written by `ah_players.py` during a `wow_ah_sync.py` run.
- `character_professions(id=1, ...)` keeps the legacy single-row shape for
  readers that have not moved yet.
- `all_recipe_flips.py` selects the newest profession snapshot whose URL names
  the resolved player, and refuses `no_player_snapshot` rather than silently
  using another character's recipes (the old "newest file wins" bug).

Two players can be cached side by side; each keeps its own `known recipes`.

## No hardcodes, enforced

`router/scripts/no_hardcode.py` fails the build on:

- an assignment of a literal to a scope name (`HOUSE = 111`, `CUT = 0.05`,
  `PROFESSIONS = [...]`, `CHARACTER = "..."`),
- an argparse default that bakes a scope value (`--house`, `default=111`),
- the operator's character slug anywhere in pipeline source.

Derived values (`HOUSE = cfg["market"]["house"]`) pass: that is the parameter
layer working. The gate's `--self-test` re-adds `HOUSE = 111` to a copy of
`wow_ah_sync.py` and requires the scan to fail — a gate that cannot be shown to
fail is decoration. CI runs both the self-test and the live scan.

## Adding a second player or market

```bash
# another player, same market, cached side by side
python3 wow-auction/router/scripts/wow_ah_sync.py --character say-vandelay

# a different market, all tools at once
python3 wow-auction/router/scripts/all_recipe_flips.py \
  --faction Horde --house 113 --ruleset 2 --cut 0.07 \
  --character canary-player --budget-g 10

# or commit it: copy defaults.json to another file and pass --settings
WOW_AUCTION_SETTINGS=/path/to/horde.json python3 wow-auction/router/scripts/all_recipe_flips.py
```

Nothing in the module derives from a persona. `defaults.json` is the operator's
committed convenience, and every field in it is an override point.

## Boundaries

- A module never calls another module's script by path. Auction code imports the
  shared DB namespace (`db_paths`, `ah_store`, `blizzard_forever`) under
  `wow-sync/databases/`, which is data/tooling, not another router.
- No AI anywhere in this module: outputs are deterministic JSON, sorted keys,
  stable exit codes.
- Sell-price estimates are floor plus a liquidity curve (depth), never the floor
  alone. The planner phase owns that arithmetic; this contract owns its inputs.
