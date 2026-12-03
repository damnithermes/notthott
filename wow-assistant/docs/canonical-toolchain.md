# WoW Forever toolchain — canonical inventory & ownership (2026-12-01)

Decisions: cut duplication, name one canonical tool per capability, retire legacy.
Nothing here moves files; DB namespace is already clean (see below).

## DB layer — CANONICAL, no action

`/home/ian/wow-forever/wow-sync/databases/recipes/wow-forever-db/` is the single namespace, cut over
2026-11-30 (MANIFEST.json). `recipe-db/vendor/*.db` are symlinks to it — the
"duplicate" 53-byte files are the symlinks themselves, not real empties.

| DB | authority | writer |
|---|---|---|
| `wow_forever.db` | static client-DB2 KB | `wow_kb_refresh.py` (cron 6h ET) |
| `ah_cache.db` | current Blizzard house-111 listings | `wow_ah_sync.py` (cron 20m) |
| `tsm.db` | historical/benchmark TSM | `wow_tsm_import.py` |
| `verified_recipes.db` | Wowhead-verified provenance | `recipe_tool.py` |
| `wow_read.db` | derived query views (v_items/v_quests/v_npcs) | `wow_read_build.py` (cron) |

Rules: current prices come ONLY from `ah_cache.db` (house 111) with `meta.retrieved_at`
age ≤25 min for decision-grade. TSM = benchmark/context, never a live price answer.

## Script generations — THREE lives, not one

The confusion is that three tool layers coexist and the skills route to all three.

1. **`gps/`** (`wow-sync/router/scripts/gps/`) — planning & analysis from routes + addon dump.
   CANONICAL: `snapshot.py` (one-shot state read), `dungeon_scan.py`,
   `xp_estimate.py`, `price_detour.py`, `score_pending.py`, `verify.py`.
   `next_open_quests.py`, `forge_plan.py`, `deviation.py` and
   `refresh_completed_quests.py` moved to `wow-leveling/router/scripts/gps/`:
   they read the polestar route model, guides or quest pack directly, which is
   the leveling module's job, and the module boundary is not a suggestion.
   These are the planner's live toolset — keep.

2. **`recipe-db/`** (`recipe-db/`) — recipe facts + AH/craft engines + API clients.

3. **`~/.hermes/scripts/wow_*.py`** — operational cron layer (sync/watch/refresh/kb).
   CANONICAL for anything time-triggered. `wow_craft_watch_cached.py` is a thin
   `--cached-only` wrapper, NOT a duplicate engine.

## Duplication to resolve (the actual list)

### A. Flip/craft engines — THREE tools (this is the real cluster)
`all_recipe_flips.py`, `sniper.py` (recipe-db) and
`wow_blizzard_flip_scan.py` all answer "what should I flip."
SKILL routes to them. Proposed canonical mapping:

> resolved 2026-12-03: `flips.py` (TSM CSV) is deleted; `ah_cache.db` is the
> only AH price source and `wow-auction/router/scripts/ah_contract.py` the only
> reader. `sniper.py` still reads TSM in the gitignored recipe-db tree; it is
> not part of the shipped pipeline.

- **right-now, per-character wins** → `sniper.py` (live AH + known recipes, house 111)
- **every indexed recipe, known state** → `all_recipe_flips.py` (write to
  `all-recipe-flips.json`), the input the cron watcher reads
- **Blizzard-min-vs-median dislocation (no TSM)** → `wow_blizzard_flip_scan.py`
These ARE distinct in intent; the problem is the skill doesn't say which answers
the generic "what's a good flip." Reconcile the skill later — keep all four, label.

### B. TSM query — `tsm_ah.py` + `tsm_query.py` are LAYERED, not duplicated
Both touch the same `ah-cache.json` + AppData, but they are two layers, resolved
2026-12-01:
- `tsm_ah.py` = the PRIMITIVE: `parse_appdata()`/`decode()` turn AppData.lua into
  the ah-cache.json, and `--item/--search/--top/--by/--numeric/--all-fields` query it.
  Unique surface (NOT in tsm_query): `--top/--by/--numeric/--all-fields`.
- `tsm_query.py` = the HIGH-LEVEL surrogate: `refresh/price/search/inventory/ledger/
  craft/groups/deals/snipes/vendor/disenchant` from AppData + SavedVariables. It
  DELEGATES `refresh` (and cache-miss in `load_state()`) to `tsm_ah.py --refresh`.
The two overlap only on price+search. Do NOT delete either — `tsm_query` depends on
`tsm_ah` for its cache. Canonical mapping: use `tsm_ah` for raw row/top/by queries;
use `tsm_query` for the high-level surrogate. No fold needed.

### C. `ah_store.py` — CANONICAL (retire decision RETRACTED 2026-12-01)
`ah_store.py` is the canonical AH-cache read/write interface, NOT orphaned. It is
imported by `wow_ah_sync.py` (writer: `replace`/`status`) and by the four watchers
`wow_craft_watch.py`, `wow_buyout_watch.py`, `wow_vendor_watch.py`
(`meta_map`/`load_offers`/`character`). Deleting it would break the cron layer. Keep.

### D. `api_cache/` — catalog is INTENTIONAL; only legacy snapshot pairs derived (2026-12-01)
The 2,494 `*_recipe.json` are NOT a stamp-explosion — every one is a distinct
recipe-id: a complete Blizzard recipe catalog cache with zero redundancy. Deleting
them would force ~2,494 API re-fetches on the next index build. Keep the catalog.
The AGENTS rule ("keep only the newest house-111 pair for rollback") applies to the
*house snapshot pairs* — `*_houses.json`/`*_commodities.json` per house. As of
2026-12-01 only 5 house + 4 commodity legacy pairs (9 files) qualify for pruning;
the newer h111 pair is the readable one. Prune keep-newest-per-house only.

## Skills that route to both generations (cause of confusion)
- `auctionhouse/SKILL.md` cites both `wow_*.py` (cron) and `recipe-db/*` (analysis).
  That's correct (different layers) but should say "operational vs analysis" once.
- `hud` monolith (17k) still the largest per-lookup cost; split planned, not done.

## Recommended immediate actions (owner confirm)
1. ~~Retire `recipe-db/ah_store.py`~~ RETRACTED — it is the canonical AH-cache
   interface (writer `wow_ah_sync.py` + watchers). Do not delete.
2. ~~Fold `tsm_ah.py` into `tsm_query.py`~~ RESOLVED 2026-12-01 — they are layered, not
   duplicated. `tsm_ah` = primitive (parser + `--top/--by/--numeric/--all-fields`);
   `tsm_query` = high-level surrogate that delegates refresh to `tsm_ah`. Keep both;
   `tsm_query` depends on `tsm_ah` for the cache. Update the skill docstring only.
3. Prune the 9 legacy house/commodity snapshot pairs in `vendor/api_cache`
   (keep-newest-per-house). Do NOT delete the `_recipe.json` catalog — it is
   2,494 distinct ids, complete and intentional.
4. Rewrite `auctionhouse/SKILL.md` flip section to name the canonical tool per question
   (sniper = right-now, flips = profession/TSM, all_recipe_flips = index, flip_scan = Blizzard-only).
