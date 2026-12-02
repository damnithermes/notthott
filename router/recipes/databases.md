# recipe: update existing databases

Refresh the existing databases that the sync system and the leveling engine
consume: the recipe DB (vendor database), the polestar client-map data, and the
Wowhead enrichment store. Ownership stays local (recipe-db) except where this
system is the designated owner.

## Databases in scope (non-auction)
- `wow-sync/databases/recipes/vendor/wow_forever.db` — recipes, professions,
  quests, items, factions, skill tiers. The gate DB for character-state
  verification (589/589 resolved in the 49->60 run).
- `wow-sync/databases/polestar/` — canonical quest DB and overlay data the
  engine consumes directly.
- `wow-sync/databases/wowhead_enrichment.db` — enriched Wowhead item rows
  (tooltip-level verification of hidden items).

## Steps
1. Snapshot the source DB (`_prev` file conventions: wow_forever.db.prev).
2. Run the normal build/refresh path without changing schema or job schedules:
   - `recipe_tool.py audit` — proof the vendor DB is sane before refresh.
   - `build_blizzard_index.py` (normal invocation) — refreshes API-derived
     `api_*` tables. API-derived rows stay read-only/proofed: this namespace
     build is older than the vendor/DB2 build, so API rows are
     cross-check-only, never the source of truth.
   - `build_reference_tables.py` — only if this build regenerates them.
   - `xcheck_blizzard_api.py --strict` (--json writes the difference report)
     — report differences; clear on failure.
3. `woohead_enrichment` enrichment rows: re-run the hidden-item scan only when
   the source list changed (inventory of the gap changes), via the
   wowhead enrichment tool, 5-credit Alexandria `news/tooltip` calls.
4. Backup state: on failure, restore from the `_prev` snapshot + abort
   (diff vs checkpoint before closing out).

## Double-check
- `xcheck --strict` (zero unexplained differences) or re-run.
- Audit `recipe_tool.py audit` after every DB change.
- Every DB write is owned by a run with a timestamped manifest in `state/`.
