# Internal Cooldown — character-state availability report

Retrieved 2026-12-04 from `HermesAddon-43.lua` (dump block `Internal-6796`), captured 2026-12-02 20:57:38Z. All timestamps below are UTC; ET = UTC−5. Character slug: `internal-cooldown`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Internal Cooldown, id 6796, level 2, Shaman, Alliance, guild Chosen | HermesAddon.lua dump | 2026-12-02T20:57:38Z |
| Zone / bind | Elwynn Forest (Northshire Valley); bind Coldridge Valley; map 1429 | Dump `character` table | 2026-12-02T20:57:38Z |
| Money | 0g 0s 0c (0 copper) | Dump `character` table | 2026-12-02T20:57:38Z |
| XP | 180/900 | Dump `character` table | 2026-12-02T20:57:38Z |
| Rested | restedXp 380 | Dump `character` table | 2026-12-02T20:57:38Z |
| Quest log | 3 open, 0 ready to turn in | Dump `quests` | 2026-12-02T20:57:38Z |
| Stats | armor 142, health 504, strength 35, agility 20, stamina 30, intellect 28, spirit 27, melee dmg 8.3–10.3, dodge 4.6%, parry 0%, crit 4.6%, AP 54 | Dump `stats` | 2026-12-02T20:57:38Z |
| Equipment | 3 slots: Primitive Mantle, Primitive Kilt, Worn Mace | Dump `equipment` | 2026-12-02T20:57:38Z |
| Professions | Maces 1/10, Staves 1/10, Unarmed 1/10, Defense 1/10 | Dump `professions` | 2026-12-02T20:57:38Z |
| Talents | spent 0, unspent 0 | Dump `talents` | 2026-12-02T20:57:38Z |
| Guild | Chosen, rank Alt (index 7), online 50/295 | Dump `guild` | 2026-12-02T20:57:38Z |
| Reputation | Darnassus Friendly 3100/9000; Gnomeregan Exiles Friendly 3100/9000; Ironforge Friendly 4000/9000; Stormwind Friendly 3225/9000 | Dump `reputation` | 2026-12-02T20:57:38Z |
| Auras | Camp Benefits, Arcane Intellect, Mark of the Wild, Might of Stormwind, Boosted Rest | Dump `auras` | 2026-12-02T20:57:38Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-02T20:57:38Z |
| Dungeons | 75 activities listed | Dump `dungeons` | 2026-12-02T20:57:38Z |
| Played | total 1897 s, level 505 s | Dump `played` | 2026-12-02T20:57:38Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 4 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/internal-cooldown/`: `internal-completed-quests.json`,
`internal-reputations.json`, `wow-armory-internal-cooldown.json`, `wow-armory-internal-cooldown.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 3/3 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: none.

Verification: every value above is read from the dump block for `Internal-6796`; no credential-like strings; no empty provenance fields.
