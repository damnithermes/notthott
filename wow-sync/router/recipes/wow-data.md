# recipe: refresh WoW data (non-auction)

Refresh the live WoW data the sync system consumes: Blizzard AH snapshots,
character professions, TSM prices, profession index and the blizzard index.
Auction data is deliberately out of scope (it lives in `~/wow-auction/`).

## Inputs
- Blizzard Forever API client id/secret (BLIZZARD_CLIENT_ID / WOW_CLIENT_SECRET)
- House 111 (Douglas's market, Alliance Normal) + commodity definitions
- TSM CSV for house 111 (old, ~1 day: use local AH DBMinBuyout for freshness)
- TSM CSV import tool `wow_tsm_import.py`

## Order (daily, ~06:15 ET, just after wow-kb-refresh at 06:00)
1. `wow_kb_refresh.py` — rebuild the vendor WoW Forever DB index namespaces
   (recipes / professions / quests). Runs every 6h anyway (wow-kb-refresh job);
   refresh this before the other steps.
2. `wow-auction/router/scripts/wow_api_refresh.py --dry-run` first; then live. Pulls:
   - professions index, auctions index,
   - House 111 `houses` + `commodities`,
   - Douglas's `char_professions` + specs,
   - TSM CSV through `wow_tsm_import.py` (12h-cache of TSM data).
3. `wow-auction/router/scripts/wow_blizzard_flip_scan.py` — recipe flips
   (`wow-auction/router/scripts/all_recipe_flips.py`) when a profession index
   change changes the flip candidates.
4. Log to `state/wow_api_refresh.log` (one-line summary only; no credentials).

## Verification
- Dry run exit 0 + call-volume table matches the plan.
- Live run: output + log line only; a failure exits non-zero so cron notifies.
- Do not touch the existing `wow-kb-refresh` job (a4e06969e186, `0 */6 * * *`
  America/New_York); refresh this script around it.

## Resources
- `/home/ian/.hermes/kanban/workspaces/t_933aa876/WOW-API-REFRESH-plan.md`
