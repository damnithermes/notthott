# Internal Cooldown — character-state availability report

Retrieved 2026-12-02 from `HermesAddon-24.lua` (dump block `Internal-6796`). All timestamps below are UTC; ET = UTC−5. Character slug: `internal-cooldown`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Internal Cooldown, id 6796, level 2, Shaman, Alliance, guild Chosen | HermesAddon.lua dump | 2026-12-02T06:30:13Z |
| Zone / bind | Elwynn Forest (Northshire Valley); bind Coldridge Valley; map 1429 | Dump `character` table | 2026-12-02T06:30:13Z |
| Money | 0g 0s 0c (0 copper) | Dump `character` table | 2026-12-02T06:30:13Z |
| XP | 180/900 | Dump `character` table | 2026-12-02T06:30:13Z |
| Rested | restedXp 360 | Dump `character` table | 2026-12-02T06:30:13Z |
| Stats | armor 142, health 504, strength 35, agility 20, stamina 30, intellect 28, spirit 27, melee dmg 8.3–10.3, dodge 4.6%, parry 0%, crit 4.6%, AP 54 | Dump `stats` | 2026-12-02T06:30:13Z |
| Equipment | 3 slots: Primitive Mantle, Primitive Kilt, Worn Mace | Dump `equipment` | 2026-12-02T06:30:13Z |
| Professions | Maces 1/10, Staves 1/10, Unarmed 1/10, Defense 1/10 | Dump `professions` | 2026-12-02T06:30:13Z |
| Talents | spent 0, unspent 0 | Dump `talents` | 2026-12-02T06:30:13Z |
| Guild | Chosen, rank Alt (index 7), online 60/290 | Dump `guild` | 2026-12-02T06:30:13Z |
| Reputation | Darnassus Friendly 3100/9000; Gnomeregan Exiles Friendly 3100/9000; Ironforge Friendly 4000/9000; Stormwind Friendly 3225/9000 | Dump `reputation` | 2026-12-02T06:30:13Z |
| Auras | Camp Benefits, Arcane Intellect, Mark of the Wild, Might of Stormwind, Boosted Rest | Dump `auras` | 2026-12-02T06:30:13Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-02T06:30:13Z |
| Dungeons | 75 activities listed | Dump `dungeons` | 2026-12-02T06:30:13Z |
| Played | total 1752 s, level 360 s | Dump `played` | 2026-12-02T06:30:13Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 4 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/internal-cooldown/`: `internal-completed-quests.json`,
`wow-armory-internal-cooldown.json`, `wow-armory-internal-cooldown.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 3/3 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: none.

Verification: every value above is read from the dump block for `Internal-6796`; no credential-like strings; no empty provenance fields.
