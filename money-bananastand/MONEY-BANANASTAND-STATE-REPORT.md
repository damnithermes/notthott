# Money Bananastand — character-state availability report

Retrieved 2026-12-02 from `HermesAddon-24.lua` (dump block `Money-6796`). All timestamps below are UTC; ET = UTC−5. Character slug: `money-bananastand`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Money Bananastand, id 6796, level 6, Warrior, Alliance, guild Chosen | HermesAddon.lua dump | 2026-12-02T06:30:13Z |
| Zone / bind | Stormwind City (Old Town); bind Thendal Village; map 1453 | Dump `character` table | 2026-12-02T06:30:13Z |
| Money | 0g 0s 21c (21 copper) | Dump `character` table | 2026-12-02T06:30:13Z |
| XP | 540/3600 | Dump `character` table | 2026-12-02T06:30:13Z |
| Rested | restedXp 4552 | Dump `character` table | 2026-12-02T06:30:13Z |
| Stats | armor 270, health 520, strength 29, agility 31, stamina 29, intellect 28, spirit 21, melee dmg 18–22, dodge 6.1%, parry 4.6%, crit 5.3%, AP 56 | Dump `stats` | 2026-12-02T06:30:13Z |
| Equipment | 6 slots: Thendal Warrior's Shirt, Watcher's Mail Chest, Thendal Warrior's Pants, Thendal Ranger's Shoes, Windblown Short Cloak, Worn Greatsword | Dump `equipment` | 2026-12-02T06:30:13Z |
| Professions | Herbalism 3/75, Mining 11/75, First Aid 1/75, Fishing 4/75, Cooking 1/75, Swords 19/30, Two-Handed Swords 1/30, Maces 1/30, Two-Handed Maces 1/30, Daggers 1/30, Bows 1/30, Thrown 1/30, Unarmed 1/30, Defense 21/30 | Dump `professions` | 2026-12-02T06:30:13Z |
| Talents | spent 0, unspent 0 | Dump `talents` | 2026-12-02T06:30:13Z |
| Guild | Chosen, rank Alt (index 7), online 60/290 | Dump `guild` | 2026-12-02T06:30:13Z |
| Reputation | Darnassus Neutral 550/3000; Gnomeregan Exiles Neutral 2050/3000; Ironforge Neutral 2050/3000; Stormwind Friendly 3300/9000; High Order Friendly 3795/9000; Kirin Tor Friendly 3000/9000; Nightclaw Druids Neutral 0/3000 | Dump `reputation` | 2026-12-02T06:30:13Z |
| Auras | Might of Stormwind, Mark of the Wild | Dump `auras` | 2026-12-02T06:30:13Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-02T06:30:13Z |
| Dungeons | 76 activities listed | Dump `dungeons` | 2026-12-02T06:30:13Z |
| Played | total 9643 s, level 1304 s | Dump `played` | 2026-12-02T06:30:13Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 4 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/money-bananastand/`: `money-completed-quests.json`,
`wow-armory-money-bananastand.json`, `wow-armory-money-bananastand.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 42/45 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: 93463, 98289, 99582.

Verification: every value above is read from the dump block for `Money-6796`; no credential-like strings; no empty provenance fields.
