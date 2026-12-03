# wow-auction/router — market engine tooling

Module tooling for the auction/market engine, per the wow-module convention:
recipes, scripts and cookbooks for this module live here.

- `scripts/` — market engines and jobs: `wow_ah_sync.py` (AH cache writer),
  `flips.py` (TSM profession flips), `all_recipe_flips.py` (indexed-recipe
  flips), `wow_blizzard_flip_scan.py` (Blizzard min-vs-median dislocation),
  `wow_vendor_watch.py`, `wow_tsm_refresh.sh` (TSM AppData refresh),
  `wow_api_refresh.py` (Blizzard AH snapshots + professions + TSM; draft job,
  not scheduled).
- `recipes/` — created when the first market recipe lands (not yet).

Shared data stays in `wow-sync/databases/` (`ah_cache.db`, `tsm.db`,
`wow_forever.db`); these scripts reference it by absolute path. Auction data
never lives in `wow-sync` itself.
