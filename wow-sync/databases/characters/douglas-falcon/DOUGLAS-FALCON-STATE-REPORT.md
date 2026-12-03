# Douglas Falcon — character-state availability report

Retrieved 2026-11-28. All timestamps below are UTC as stored in the raw responses; EDT = UTC−4. Character slug: `douglas-falcon`, US Forever, Normal ruleset.

## Available fields

| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Douglas Falcon, id 4984471, level 45, Human Mage, Alliance, guild Chosen | Blizzard profile `/profile/wow/character/douglas-falcon` (`profile-forever-us`) | 2026-11-28T08:15:10Z |
| Last login / armory update | 2026-11-28T07:34:36Z | Same profile + Blizzard Armory page state | 08:15:10Z / 08:14:43Z |
| Known recipes | 73 IDs across 5 professions (see `api_known_recipes`) | Blizzard profile `/character/douglas-falcon/professions` | 2026-11-28T08:11:37Z |
| Profession skill | Alchemy 300/300, Enchanting 187/225, Cooking 248/300, Fishing 210/225, First Aid 183/225 | Same professions endpoint; corroborated by armory page | 08:11:37Z / 08:14:43Z |
| Reputation | 15 factions from profile API (Stormwind Honored 7505/12000, Ironforge Friendly 5198/6000, Bloodsail Buccaneers Hated 34750/36000, etc.) | `/character/douglas-falcon/reputations` | 2026-11-28T08:15:11Z |
| Reputation (armory) | 9 factions in 2 categories (Alliance 4, Steamwheedle Cartel 5) | Blizzard Armory `/reputation` page state | 2026-11-28T08:14:43Z |
| Equipment | 18 equipped items, 18 distinct item IDs, slot + quality + item level | `/character/douglas-falcon/equipment` | 2026-11-28T08:15:11Z |
| Specs / talents | Arcane 30 pts, Fire 7, Frost 3 (talent lists stored) | Blizzard Armory character page state | 2026-11-28T08:14:43Z |
| Combat stats | health 1345, mana 3513, damage 70.28–104.28, attack power 17, attack speed 2, movement speed 0 | Blizzard Armory character page state | 2026-11-28T08:14:43Z |
| PvP | 0 honorable kills, rank 0 | Blizzard Armory character page state | 2026-11-28T08:14:43Z |

## Unavailable fields (with evidence)

- **Gold: not exposed.** The character profile response at 08:15:10Z has no gold/money/currency key (key list stored in `api_character_absence`); `GET /profile/wow/character/douglas-falcon/currencies?namespace=profile-forever-us` returned **HTTP 404** at 08:15:11Z; the armory character/reputation page states have no character-level gold or currency key. The only `gold`/`silver`/`copper` values in the armory page are per-item `sell_price.display_strings` on gear, not wallet contents. No value invented. Independent corroboration: the Forever API documentation/community probes list no character currency endpoint, and the Home Assistant WoW integration notes gold exists only for Retail account data, not Forever/Classic.
- **Bags / inventory: not exposed.** `GET /profile/wow/character/douglas-falcon/bags?namespace=profile-forever-us` returned **HTTP 404** at 08:15:11Z; armory character state has no bag/inventory key. Equipped items are available; bag contents are not.
- **Currencies endpoint: HTTP 404** at 08:15:11Z (raw response saved).

## Persisted data

Database: `/home/ian/wow-forever/wow-sync/databases/recipes/recipe-db/vendor/wow_forever.db`

| Table | Rows | Provenance |
|---|---:|---|
| `api_character_state` | 38 | field, value, source URL, retrieved_at, raw_file, namespace_note |
| `api_character_reputations` | 24 (15 API + 9 armory) | faction/standing/value, source_kind, source URL, retrieved_at, raw_file |
| `api_character_equipment` | 18 | slot, item ID/name, quality, item level, quantity, source URL, retrieved_at, raw_file |
| `api_character_specs` | 3 | spec, points, talent JSON, source URL, retrieved_at, raw_file |
| `api_character_absence` | 4 | field, status, evidence, source URL(s), retrieved_at(s), raw_file(s) |
| `api_character_professions` / `api_known_recipes` | 5 / 73 | existing tables from `build_blizzard_index.py`; 08:11:37Z source retained |

Raw responses: `/home/ian/wow-forever/wow-sync/databases/recipes/recipe-db/vendor/api_cache/character/` (probe JSONs with their own `retrieved_at`, armory HTML with `.meta.txt` records, original MCP spill, parsed armory JSON). Rebuild script: `build_character_state.py` in this workspace; verifier: `verify_character_state.py`.

**Namespace caveat carried on every new API-derived row:** `static-1.60.1_70399-forever-us` is older than the vendor DB build `1.60.1.71139`; do not treat these IDs as from the same build. Armory-derived rows are marked as page state, not API namespace.

Verification: `PRAGMA integrity_check` = ok; all `raw_file` paths exist; no empty provenance fields; no credential-like strings in any new row; 73 known-recipe rows match the saved raw response. No credentials were printed or stored.
