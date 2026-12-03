# wow-auction/router — market engine tooling

Module tooling for the auction/market engine, per the wow-module convention:
recipes, scripts and cookbooks for this module live here.

- `AH-CONTRACT.md` (module root) — market scope vs player scope, the settings
  resolution order, refusal codes and the one-price-source rule.
- `settings/defaults.json` — the committed operator defaults. Every value is an
  override point (CLI > `WOW_AUCTION_*` env > file); nothing in the scripts is a
  constant.
- `scripts/` — market engines and jobs: `ah_settings.py` (the settings/param
  layer every script imports), `wow_ah_sync.py` (AH cache writer),
  `ah_contract.py` (the one snapshot reader: prices, freshness, depth and
  per-source provenance), `all_recipe_flips.py` (indexed-recipe flips),
  `wow_blizzard_flip_scan.py` (Blizzard min-vs-median dislocation),
  `wow_vendor_watch.py`, `wow_tsm_refresh.sh` (TSM vendor AppData refresh),
  `wow_api_refresh.py` (Blizzard AH snapshots + professions; draft job, not
  scheduled), `no_hardcode.py` (the CI gate that refuses baked-in
  identity/market values).
- `recipe/` — `auction-market-scope.md` (scope resolution: one command, flags,
  refusals, tests) and `ah-snapshot-reader.md` (the snapshot read: freshness,
  depth, provenance, item blocks).

Shared data stays in `wow-sync/databases/` (`ah_cache.db` is canonical,
`tsm.db` is deprecated, `wow_forever.db` is the recipe/reagent index); these
scripts reference it through `db_paths`, not by literal home paths. Auction data
never lives in `wow-sync` itself.
