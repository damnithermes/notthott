# recipe: one snapshot read -> prices, freshness, depth, provenance

Every auction tool answers from one place: `ah_contract.py` reads
`ah_cache.db` for the market and player that `ah_settings.py` resolved, and
refuses by name when the snapshot cannot be trusted. No tool globs the dated
archive, and none prices from the TSM CSV any more.

## One command

```bash
python3 wow-auction/router/scripts/ah_contract.py
```

Output is one deterministic JSON document (sorted keys, integer copper):

```json
{
  "schema": "wow-auction-snapshot/1",
  "scope": {"market_key": "us:alliance:2:111", "market": {"house": 111, "cut": 0.05, "...": "..."},
            "player": {"character": "douglas-falcon", "professions": ["Alchemy", "Enchanting"]}},
  "freshness": {"retrieved_at": "20261203T050846Z", "age_seconds": 120,
                "max_age_seconds": 10800, "oldest_source": "houses",
                "now": "2026-12-03T05:08:48Z"},
  "sources": {
    "houses":      {"retrieved_at": "20261203T050846Z", "url": "https://us.api.blizzard.com/data/wow/ruleset/2/auctions/111",
                    "age_seconds": 120, "inherited": false,
                    "listings": 187564, "units": 187564, "items": 5823,
                    "min_unit": 1, "max_unit": 100000100},
    "commodities": {"retrieved_at": "...", "url": ".../111/commodities", "age_seconds": 120,
                    "listings": 122612, "units": 2749125, "items": 1373},
    "professions": {"retrieved_at": "...", "url": ".../character/<slug>/professions",
                    "character": "<slug>", "known_recipes": 83,
                    "professions": [{"name": "Alchemy", "skill": 300, "max_skill": 300,
                                     "known_recipes": 35}]}
  },
  "market": {"listings": 310176, "units": 2936689, "items": 7213,
             "min_unit": 1, "max_unit": 100000100},
  "cache": {"path": ".../ah_cache.db", "meta": {"...": "..."}}
}
```

Now read it like a report, not like a database:

| field | meaning | what it protects you from |
|---|---|---|
| `freshness.age_seconds` | age of the **oldest** of houses, commodities, professions | quoting a 3-day-old price as live |
| `freshness.max_age_seconds` | the bound this read used | a reader that silently accepts anything |
| `sources.*.url` | the exact endpoint the data came from | "where did this number come from?" |
| `sources.*.inherited` | `true` = the sync did not stamp that source separately | a shared stamp pretending to be per-source |
| `sources.*.listings/units` | depth of that book | planning against a book too thin to fill |
| `scope.sources` | per-field origin (`cli`, `env:NAME`, `file`) | a surprising house id with no origin |
| `cache.meta` | the raw retrieval stamp, fingerprint and settings digest | hand-waved provenance |

## Item depth

```bash
python3 wow-auction/router/scripts/ah_contract.py --item 1081 --item 2585
```

```json
"items": [
  {"item_id": 1081, "listings": 1381, "units": 9115, "min_unit": 45,
   "median_unit": 50, "market_unit": 49, "max_unit": 200000},
  {"item_id": 2585, "listings": 45, "units": 45, "min_unit": 3500,
   "median_unit": 3900, "market_unit": 3500, "max_unit": 10000}
]
```

- `market_unit` is the weighted unit price of the cheapest **15% of units**,
  not the floor. One 1-copper posting must not price a 9,115-unit book.
- `median_unit` is the median listing price; `min_unit`/`max_unit` bound the
  spread. All integer copper.
- A missing item is an empty block (`listings: 0`), never an error.

`--items` prints a block for every item in the cache (7k rows on a live house).

## Using it from code

```python
import ah_contract, ah_settings

cfg = ah_settings.resolve()                 # or resolve_from_args(args)
snap = ah_contract.read(cfg, with_offers=True)

snap.offers[1081]      # [(45, 20, 'h'), (46, 300, 'c'), ...] sorted asc
snap.known             # {'transmute: arcanite': 17187, ...} folded name -> recipe id
snap['freshness']      # the freshness block above
snap.as_json()         # deterministic JSON
```

Cost and depth helpers are pure functions on those lists:

```python
ah_contract.cost_for(snap.offers.get(1234, []), 20)   # copper, or None past the book
ah_contract.depth_block(snap.offers.get(1234, []))    # the item block above
```

`read()` raises `ah_settings.Refusal` with a named code; the CLI turns that into
`{"ok": false, "refused": "...", "detail": "..."}` and exit 3.

## Flags

| flag | use |
|---|---|
| `--scope` | print the resolved scope with provenance and exit 0 |
| `--max-age-minutes MIN` | freshness bound (default `$WOW_AUCTION_MAX_AGE_MIN` or 180) |
| `--item ID` | include that item's depth block (repeatable) |
| `--items` | include a block for every item in the cache |
| `--db PATH` | read a specific cache (fixtures, a copy) |
| `--now ISO8601` | evaluate freshness at that instant (replay/tests) |
| `--fixture-db PATH` | materialise the committed canary as a SQLite cache |
| `--self-test` | fixture checks, negative controls and the one-source gate |

## Refusals

Exit 3 with a named code; the contract never prices around a problem.

| code | when | fix |
|---|---|---|
| `missing_snapshot` | no cache file, no tables, or no listings | `python3 wow_ah_sync.py` |
| `stale_snapshot` | the oldest source is past the bound | sync, or raise the bound deliberately |
| `market_mismatch` | the cache was written for another `market_key` | sync for this scope |
| `no_player_snapshot` | no profession row for this slug | `wow_ah_sync.py --character <slug>` |
| `refused_schema` | table/column/meta drift, bad stamp, no source url | re-run the sync (it rewrites meta) |
| `missing_dependency` | the gitignored DB namespace is absent | bootstrap wow-forever-db |
| `bad_max_age` / `bad_now` | malformed flag or env value | fix the value |

## Tests

```bash
python3 wow-auction/router/scripts/ah_contract.py --self-test
python3 wow-auction/router/scripts/all_recipe_flips.py --self-test
python3 wow-auction/router/scripts/wow_blizzard_flip_scan.py --self-test
python3 wow-auction/router/scripts/wow_ah_sync.py --self-test
```

All four are in CI (ubuntu/windows/macos) with no DB tree present, so they run
against `testing/fixtures/ah-contract/snapshot-canary.json`. The negative
controls that matter:

1. a stale snapshot must refuse `stale_snapshot` (and one stale source is
   enough);
2. an `ah_listings` table without `qty` must refuse `refused_schema`;
3. a cache with another `market_key` must refuse `market_mismatch`;
4. a cache without the player row must refuse `no_player_snapshot`;
5. the one-source gate must flag a planted `SELECT ... FROM ah_listings`, an
   `import tsm_prices` and a `*_houses.json` reader;
6. two reads of the same cache at the same `--now` must be byte-identical.

Pass bar measured 2026-12-03 (live cache, house 111): 44 self-test checks
green, `--item 1081` reports 1,381 listings / 9,115 units / market 49c, the
screen prices 196 Alchemy + 82 Enchanting recipes with 34/7 known, and the
Blizzard scan's match set is unchanged (350 on the same cache before and after
the conversion). A fresh sync at 05:08Z then moved the book to 310,176 listings
and 329 dislocations — data, not code.

## Boundaries

- **No persona.** The scope comes from settings; the canary fixture is Horde,
  house 113, `canary-player`, which shares nothing with the defaults.
- **One reader.** Only `ah_contract.py` opens `ah_listings`; the gate fails the
  build otherwise. The dated archive is provenance for the KB build, not a
  market.
- **Freshness is data.** It lives in `meta` and in the reader's output, never in
  a printed header somebody has to remember to read.
