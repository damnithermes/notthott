# AH contract — market scope, player scope, one price source

This is the boundary every `wow-auction` tool reads through. Two rules hold the
whole module together:

1. **Identity and market are inputs, never constants.** A character slug, realm,
   faction, ruleset, house, cut or budget baked into source makes the tool work
   for exactly one player. Values live in `router/settings/defaults.json` (the
   committed operator defaults) and can be overridden per run.
2. **One price source, one reader.** Blizzard auction data in `ah_cache.db` is
   canonical, and `router/scripts/ah_contract.py` is the only code that reads
   it. Prices are never taken from the TSM CSV (that path is deleted) or from
   the dated `api_cache` archive (provenance for the KB build, not a market).

The product is the site. `wow-auction` is the plan engine behind it: a visitor
asks the site what to craft, the server answers with a plan for that visitor.
The CLIs are the harness the server and the operator drive that engine with,
not the product.

## Who supplies what

The committed settings are one operator's convenience, not the product's
identity: they name a character and a house so the harness runs out of the box.

| supplied by | fields | why |
|---|---|---|
| visitor | `character`, `realm`, `faction` *or* `race`, `professions` | these describe the person asking, not the server |
| server | `house`, `ruleset`, `cut` | one site prices one economy; a visitor does not pick an auction house |

`realm` is a display label the visitor states; it does not select the book (the
house does). `race` derives `faction` when the visitor gives no faction (#41),
because a Tauren cannot shop the Alliance house. A handler must not fill a
missing character from the committed default: that silently prices another
player's recipes.

**One market, one book.** A plan is computed against one house's snapshot for
one character's known recipes. It is not a cross-market or cross-character
figure. Two houses are two books, two characters are two recipe sets, and a
number that spans either one is not a plan.

## Scope model

| scope | supplied by | fields | source of truth | changes what |
|---|---|---|---|---|
| market | server | `region`, `faction`, `ruleset`, `ruleset_name`, `house`, `realm`, `cut` | public AH data; the house id encodes the real ruleset | which auctions are read, and what the cut does to net |
| player | visitor | `character`, `race`, `class`, `professions` | per-account OAuth (`/profile/wow/character/<slug>/professions`) | which recipes count as known |
| spend | visitor | `budget_g` | the visitor's request | how much a plan may spend |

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
| race | `--race` | `WOW_AUCTION_RACE` | `player.race` |
| class | `--class` | `WOW_AUCTION_CLASS` | `player.class` |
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
- `player.character` is a lowercase slug: `douglas-falcon` (operator default,
  worked example), never a display name (`Douglas Falcon`).
- `player.professions` is a JSON list; an empty list means "all professions" to
  the refresh job and "nothing to screen" to the flips screen. Names are
  case-folded to canonical spelling; an unknown one refuses `unknown_profession`.
- `player.race` and `player.class` are optional identity, not plan inputs. The
  race is the useful one: it **derives `market.faction`** when no faction is
  given (a Tauren cannot shop the Alliance house), and `sources` records the
  provenance as `derived:player.race`. Stating both a race and a faction that
  disagree refuses `faction_race_conflict`; an unknown race refuses
  `unknown_race`, an unknown class `unknown_class`.
- A race/class pair outside the vanilla matrix (`Tauren Paladin`) is a
  **warning**, never a refusal: the table is a convenience, and a server that
  deviates must not lock a real character out of its own plan. Nothing in the
  planner branches on class today — professions and the character's known
  recipes decide what can be crafted.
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
| `missing_snapshot` | no AH cache file, an unwritten cache, or a cache with no listings |
| `stale_snapshot` | the oldest source (houses, commodities or professions) is past the freshness bound |
| `no_player_snapshot` | no profession row for the resolved character slug |
| `known_recipes_not_recorded` | the profession cache lists no `known_recipes` for the character, so no recipe can be classified |
| `bad_max_age` | the freshness bound is not a number of minutes |
| `bad_now` | `--now` is not an ISO-8601 instant |
| `market_mismatch` | the cache holds a different `market_key` than the scope |
| `unknown_ruleset` / `unknown_house` | the Blizzard index does not list the scope |
| `missing_credentials` | Blizzard credentials are not visible to the process |
| `missing_dependency` | a script dependency is not installed |
| `api_failed` | a Blizzard call failed |

A refusal prints a JSON object with `ok: false`, `refused` and `detail`, and
exits 3. A traceback is never the interface. Operational failures (network
errors, disk errors) exit 1 with the error on stderr so cron still notifies.

`vendor_undated` and `vendor_unreadable` are the vendor watch's own refusals: a
vendor price file with no `observed_at`, a malformed timestamp, or a file that
cannot be read.

## Machine output (`--json`) for the site

`auction_plan.py` and `auction_report.py` print their document on stdout. The
three screens print human text by default, so each also has a document mode the
site dispatches:

| script | flag | schema | writes |
|---|---|---|---|
| `all_recipe_flips.py` | `--json` | `wow-auction-flips/1` | nothing (the human run writes `--out`) |
| `wow_blizzard_flip_scan.py` | `--json` | `wow-auction-flip-scan/1` | nothing |
| `wow_vendor_watch.py` | `--json` | `wow-auction-vendor-watch/1` | nothing: no report, log or alert state |

`--now` on any of the three pins the freshness instant, so a gate can replay a
snapshot's age instead of reading the clock. The vendor watch takes its prices
from `--vendor-json PATH` or `$WOW_AUCTION_VENDOR_JSON` when TSM SavedVariables
are not available:

```json
{"schema": "wow-auction-vendor-prices/1", "source": "a canary vendor price file",
 "observed_at": "2026-12-03T00:00:00Z", "items": {"5": 30}}
```

### The vendor watch ranks at the depth price

`wow-auction-vendor-watch/1` prices every row at the book's **depth price**, not
its cheapest ask: `market_unit` from `ah_contract.depth_block()` — the
qty-weighted price of the cheapest 15% of units — and

```
net_at_market  = int(market_unit * (1 - cut)) - vendor
ratio_at_market = market_unit / vendor
```

A single 2,000g unit therefore does not headline a 1,900g flip, and a book of ten
30g units plus one 2,000g ask prices near 30g. The document carries one
`sections[]` entry per screen (today one, `Vendor flips`) with `rank` (the field
the rows are ordered by, so a reader can recompute it), `rank_basis`, the
applied `depth_floor` in **units**, `rows`, `demoted` and `demote_counts`.

Every row carries: `rank`, `itemID`, `name`, the vendor price, `vendor_name` and
`vendor_zone` (or the literal marker `vendor unlocated`), `vendor_reachable`,
`book_source` (`c`, `h` or `c+h`), `cheapest_ask`, `units_at_cheapest`,
`ah_median`, `total_listings`, `total_units`, `market_unit` (the depth price
itself, so `int(market_unit * (1 - cut)) - vendor` recomputes from the page),
`net_at_market`, `ratio_at_market`, `stock` and `stock_state`.

Demote, never delete: a row that clears the money floor but has fewer than
`DEPTH_FLOOR` (3) units is `thin_depth`; one with no faction-reachable seller —
or an offer riding a source outside the ranking's book — is `foreign_source`.
Both land in `demoted` with `reasons` and a readable `reason_text`, and a row can
carry both. A located vendor the market's faction cannot use is a reachability
failure (`vendor_reachable: false`), not an unlocated one.

The vendor a row names is chosen deterministically — faction-reachable first,
then name, then NPC id — never by table order.

**Vendor stock** is `maxcount`/`incrtime` from the pinned Forever world dump,
exported per (vendor, item) pair by
`python3 wow-sync/router/scripts/loot_vendor_diff.py --stock-export wow-site/data/vendor-stock.json`
and rebuilt byte-identically by `--stock-check`. The export carries the dump's
own sha256 and the dump stays out of git. A pair the export does not hold is
`stock_state: "unlocated"` and the page says `vendor unlocated`; stock is never
inferred from a price. `0/0` is `unrecorded`: the server row exists but records
neither count nor restock.

**No aggregate total net exists** anywhere in the document or on the page. It is
what let one 2,000g ask read as 92% of a screen. Seller identity, realized sales
and listing age are named as unrecorded, never inferred.

`items` maps item id to integer copper; `observed_at` is required, because the
page renders the vendor price's age and it may not come from the clock.

## Absences: a null with a reason, never a plausible number

A figure this engine did not measure must not arrive at a page looking like one
it did. "0 recipes in scope" and "0% margin" are measurements, and a document
that never counted has no right to print either. The rule:

> a watched field carries a value, or it carries `null` and a reason code in
> the same block's `nulls` map — never a default.

`router/scripts/absent.py` is the one owner. `REASONS` is the closed set and
each code owns exactly one phrase:

| code | means | the site says |
|---|---|---|
| `not_computed` | this document's own producer never measured it | "not computed for this document" |
| `no_data` | the engine's input is missing (no known list, no observation) | "not recorded in this build" |
| `not_applicable` | the request makes the figure meaningless (a return on nothing spent) | "not applicable to this request" |

A fourth code is a decision, not a spelling: add it in `absent.py` and the
site's `ABSENT_TEXT` table, and `testing/site_gates.py --only absence-phrases`
holds the two tables equal.

The shape is a sibling map, not a wrapper object, so an existing value stays a
number:

```json
{"stats": {"Alchemy": {"total": 7, "priced": 6, "known": null,
                       "nulls": {"known": "no_data"}}}}
```

`watched(document)` is the contract as a table: which field of which block is a
watched measurement, its type, whether this build can measure it, and the code
a missing source earns. `check(document)` walks a document and returns every
violation — a watched field that is missing, null with no reason, null under a
code outside the set, a reason on a field that holds a value, or a value for a
figure whose source was never read.

What that means for each producer:

- **`known_recipes`.** A profession payload with no `known_recipes` key on a
  tier is the payload declining to answer, not the character knowing zero. The
  reader records `known_state: "recorded" | "absent"` and leaves every count
  null under `no_data`. `auction_plan.py` refuses `known_recipes_not_recorded`
  rather than pricing every recipe as unknown; `all_recipe_flips.py` carries
  null `known` flags and stats and says so in its text run.
- **A cap with no cost or no reagent list.** `max_crafts` and `depth_crafts`
  are null `not_applicable`: zero would be a limit nobody applied.
- **A return on nothing spent.** `totals.roi` and `totals.profit_per_gold` are
  null `not_applicable`, not `0.0`.
- **The floors.** `floor` (flip scan) and `limits` (vendor watch) always travel
  with the document, so the page can show the threshold that produced the rows;
  a page handed a document without one names what is missing instead of
  inventing `0%` or `25` minutes.

`absent.py --self-test` builds each schema's document from committed fixtures,
proves it passes, then breaks it one watched field at a time and requires the
check to name that field. CI runs it beside the other auction self-tests; the
site's `absence-phrases` case proves the page renders the phrase, not a number.


## Price source and the one reader

- `wow-sync/databases/recipes/wow-forever-db/ah_cache.db` is the canonical
  current state: `ah_listings(item_id, unit_price, qty, source)`, `meta` and the
  player tables. `source` is `h` (house auctions) or `c` (commodities).
- `router/scripts/ah_contract.py` is the only code that opens `ah_listings`.
  `--self-test` scans the module's own directory and fails the build when any
  other script contains `ah_listings`, imports `tsm_prices`, or globs
  `*_houses.json`/`*_commodities.json`; it plants all three in a temp tree to
  prove the scan is not blind.
- Dated Blizzard responses in `recipe-db/vendor/api_cache/` remain the
  provenance archive the KB build reads. They are Blizzard data, not a second
  market source, and no tool prices from them (`wow_api_refresh.py` reports
  them in `--dry-run` only).
- TSM CSV data was the deprecated fork: roughly a day old, a listing average
  rather than a sale, and it disagreed with the Blizzard book. The reader
  (`flips.py`) and the refresh step are deleted. TSM SavedVariables remain the
  vendor-price input for `wow_vendor_watch.py`; vendor prices are not AH prices.

`meta` written by `wow_ah_sync.py` carries `market_key`, `character`,
`retrieved_at`, the per-source stamps (`houses_`, `commodities_`,
`professions_retrieved_at`), per-source URLs, row and unit counts, `items_total`,
`fingerprint`, `cut` and the settings file's path/sha256. Freshness and depth
travel with the data: a cache without `retrieved_at` refuses `refused_schema`,
and a cache older than the bound refuses `stale_snapshot` rather than being
priced.

### What the reader returns

`ah_contract.py` prints one deterministic JSON document (sorted keys, integer
copper). Two reads of the same cache at the same `--now` are byte-identical.

```json
{
  "schema": "wow-auction-snapshot/1",
  "scope": {"market_key": "us:alliance:2:111", "market": {...}, "player": {...},
            "sources": {"market.house": "file", "...": "..."}},
  "freshness": {"retrieved_at": "20261203T050846Z", "age_seconds": 120,
                "max_age_seconds": 10800, "oldest_source": "houses",
                "now": "2026-12-03T05:08:48Z"},
  "sources": {
    "houses":      {"retrieved_at": "...", "url": "...", "age_seconds": 120,
                    "inherited": false, "listings": 187564, "units": 187564,
                    "items": 5823, "min_unit": 1, "max_unit": 100000100},
    "commodities": {"retrieved_at": "...", "url": "...", "...": "..."},
    "professions": {"retrieved_at": "...", "url": "...", "character": "...",
                    "known_recipes": 83,
                    "professions": [{"name": "Alchemy", "skill": 300,
                                     "max_skill": 300, "known_recipes": 35}]}
  },
  "market": {"listings": 310176, "units": 2936689, "items": 7213,
             "min_unit": 1, "max_unit": 100000100},
  "cache": {"path": "...", "meta": {"...": "..."}}
}
```

`inherited: true` means the writer did not stamp that source separately and the
shared `retrieved_at` was used — honest, not silent.

`--items` adds a block per item and `--item ID` a block per named item:

```json
{"item_id": 1081, "listings": 1381, "units": 9115, "min_unit": 45,
 "median_unit": 50, "market_unit": 49, "max_unit": 200000}
```

When the client's item table answers for that id, the block also carries a
**vendor** block. Vendor price is not market price: `market_unit` comes from
`ah_listings`, `vendor.sell_copper` is what an NPC vendor pays for the item.

```json
{"item_id": 2589, "listings": 12, "units": 240, "min_unit": 400,
 "median_unit": 400, "market_unit": 400, "max_unit": 400,
 "vendor": {"table_build": "1.60.1.71139", "quality": 1, "sell_copper": 13,
            "buy_copper": 55, "stackable": 20, "class_id": 7, "subclass_id": 5}}
```

A request for item rows also carries one `client_table` block saying where the
vendor numbers came from, or naming the refusal: `{"ok": true, "build":
"1.60.1.71139", "rows": 19377}` on a host that has the export, and `{"ok":
false, "refused": "client_table_unavailable", "detail": "..."}` where it cannot
read it. `ok: false` is a fact about the host; a missing `vendor` block on one
item is a fact about the item. The block is absent from a read that asked for no
item rows at all.

`market_unit` is the unit price of the cheapest 15% of units, weighted, not the
cheapest listing: one 1-copper posting does not set the price of a 9,115-unit
book. `median_unit` is the median listing price. Both are integer copper.
`ah_contract.cost_for(offers, need)` prices a reagent need against that book and
returns `None` when the depth cannot fill it; `depth_block(offers)` returns the
block above. Those two helpers plus `Snapshot.offers` are the planner's inputs.

The bound is a parameter: `--max-age-minutes`, or `$WOW_AUCTION_MAX_AGE_MIN`,
default 180. `wow_vendor_watch.py` deliberately passes 70: the snapshot sync
is hourly, so a bound shorter than one cycle refuses for part of every hour,
and 70 is one cycle plus slack. `--now` exists for replay and tests, not for
pretending a cache is fresh.

The canary is `testing/fixtures/ah-contract/snapshot-canary.json` — Horde, house
113, `canary-player`, a fixed stamp. `--fixture-db PATH` materialises it as a
SQLite cache for manual replay.

## Vendor economics (client ItemSparse)

The client carries what a vendor pays (`SellPrice`), what a vendor charges
(`BuyPrice`), the item's `OverallQualityID`, its `Stackable`, and its class and
subclass (joined from `Item.csv`). The auction module does not re-export that
table and does not import it either: it runs wow-sync's resolver,
`wow-sync/router/scripts/client_items.py`, as its documented command line, once
per page, and shapes one `vendor` block per item row.

That is the boundary rule, not a workaround. The contract between the two
modules is the CLI's JSON document and its exit code — `client_items.py
--document --id N` answers a batch in one object, and exit 3 with
`{"ok": false, "refused": "client_table_unavailable"}` when the table cannot be
read — so a moved or renamed `wow-sync/router/scripts` fails here as a named
`client_items_missing` rather than as a `ModuleNotFoundError` from an import
nobody can see. `router/scripts/client_table_cli.py` holds the one dispatch and
the run's cache; it opens no file, so `testing/portability.py` exempts it as a
dispatcher and no allowlist entry is needed. `client_items.py --self-test` and
`router/scripts/client_table_cli.py --self-test` pin both ends, and
`testing/auction_stress.py` proves the same three rows (a vendorable item, an
item whose vendor price is 0, an id the client cannot name) against the real CLI.

| key | meaning |
|---|---|
| `table_build` | the client build the answer came from |
| `quality` | `OverallQualityID`: 0 grey, 1 white, 2 green, 3 blue, 4 epic |
| `sell_copper` | what a vendor pays for the item |
| `buy_copper` | what a vendor charges for it |
| `stackable` | stack size, present only when the item stacks (`> 1`) |
| `class_id`, `subclass_id` | the client's item class and subclass |

Rules the block obeys:

- **0 means "no price".** The table stores 0 for "a vendor will not take this"
  and for "no vendor sells it", so a 0 is never a quote: the vendor block omits
  the key and a page omits the line (`0c` is not a price a vendor pays).
  `quality` can still be present: the item's colour is a fact even when its
  vendor price is not.
- **A miss is absent.** An id the table does not hold — including the 89 rows in
  the build's 15 TACT-encrypted chunks — gets no `vendor` block. Nothing is
  reconstructed from another source (`wow-sync/AGENTS.md`).
- **Missing reference data is not a market failure.** A checkout without the
  client-table export loses the vendor keys, never a plan or a snapshot.
- **It is labelled vendor everywhere it surfaces.** The plan document's `sales`,
  `depth` and craft-line `reagents` rows carry the same block, and the plan's
  text summary prints `vendor sell 1s 3c`, never a bare number that could be
  mistaken for the book's `market_unit`.

## Player scope

Profession state is per account, cached per player:

- `player_professions(character PRIMARY KEY, payload, retrieved_at, url)` is the
  slug-keyed cache written by `ah_players.py` during a `wow_ah_sync.py` run.
  `ah_contract.py` reads only this row, for the resolved slug, and refuses
  `no_player_snapshot` when it is absent. Unknown profession state is never
  guessed.
- `character_professions(id=1, ...)` keeps the legacy single-row shape for
  readers that have not moved yet; the contract does not use it, because a
  single row is exactly the shape that let one player's recipes price another
  player's screen (the old "newest file wins" bug).

Two players can be cached side by side; each keeps its own `known recipes`.
`ah_contract.py` reports the profession names, skill, cap and known-recipe
count per profession, so a screen can show which professions the snapshot
actually covers.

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

`ah_contract.py --self-test` adds the one-source gate: only the reader may
contain `ah_listings`, and no pipeline script may import `tsm_prices` or read
the dated archive as prices. The self-test plants one of each and requires the
scan to report them.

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
committed convenience — one worked example of a complete scope — and every field
in it is an override point. On the site, the visitor's request supplies the
player fields and the server supplies the market fields.

## Boundaries

- A module never calls another module's script by path. Auction code imports the
  shared DB namespace (`db_paths`, `ah_store`, `blizzard_forever`) under
  `wow-sync/databases/`, which is data/tooling, not another router. The one
  router reach is deliberate and named in `testing/portability.py`: the read
  model imports wow-sync's client-item resolver rather than duplicating the
  ItemSparse loader, and it imports a module, not a script it shells out to.
- No AI anywhere in this module: outputs are deterministic JSON, sorted keys,
  stable exit codes.
- Sell-price estimates are floor plus a liquidity curve (depth), never the floor
  alone. The planner phase owns that arithmetic; this contract owns its inputs.
  `router/scripts/auction_plan.py` spends the resolved budget across crafts with
  that model, capped by the same per-item depth.
