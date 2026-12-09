# Douglas Falcon — character-state availability report

Retrieved 2026-12-09 from `HermesAddon-53.lua` (dump block `Douglas-6796`), captured 2026-12-09 14:04:50Z. All timestamps below are UTC; ET = UTC−5. Character slug: `douglas-falcon`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Douglas Falcon, id 6796, level 55, Mage, Alliance, guild Chosen | HermesAddon-53.lua | 2026-12-09T14:04:50Z |
| Zone / bind | Ironforge (Ironforge); bind Summit of Eternity; map 1455 | Dump `character` table | 2026-12-09T14:04:50Z |
| Money | 68g 98s 5c (689805 copper) | Dump `character` table | 2026-12-09T14:04:50Z |
| XP | 78858/180800 | Dump `character` table | 2026-12-09T14:04:50Z |
| Rested | restedXp 12996 | Dump `character` table | 2026-12-09T14:04:50Z |
| Quest log | 38 open, 3 ready to turn in | Dump `quests` | 2026-12-09T14:04:50Z |
| Stats | armor 512, health 1905, strength 29, agility 18, stamina 69, intellect 281, spirit 265, melee dmg 35.8–65.8, dodge 3.6%, parry 0%, crit 4%, AP 19 | Dump `stats` | 2026-12-09T14:04:50Z |
| Equipment | 19 slots: Bonecaster's Crown of the Elder, Courier's Clasp, Kentic Amice, Blue Linen Shirt, Vestments of the Atal'ai Prophet, Elegant Belt of the Elder, Senior Designer's Pantaloons, Elunarian Boots, Elegant Bracers of the Elder, Arcane Gloves, Obsidian Band of the Elder, Quicksilver Ring of the Elder, Worgenbane Talisman, Theka's Last Breath, Elegant Cloak of the Elder, Valiant Shortsword, Lapidis Tankard of Tidesippe, Glowstar Rod of the Elder, Farholde Keep Tabard | Dump `equipment` | 2026-12-09T14:04:50Z |
| Professions | Alchemy 300/300, Enchanting 187/225, First Aid 300/300, Fishing 212/225, Cooking 250/300, Swords 1/275, Daggers 120/275, Staves 153/275, Unarmed 1/275, Defense 260/275 | Dump `professions` | 2026-12-09T14:04:50Z |
| Talents | spent 51, unspent 0 | Dump `talents` | 2026-12-09T14:04:50Z |
| Guild | Chosen, rank Initiate (index 8), online 15/313 | Dump `guild` | 2026-12-09T14:04:50Z |
| Reputation | Darnassus Friendly 8615/9000; Gnomeregan Exiles Friendly 8535/9000; Ironforge Honored 10267/21000; Stormwind Honored 19998/21000; Booty Bay Friendly 4232/9000; Everlook Friendly 4147/9000; Gadgetzan Friendly 5907/9000; Powderfuse Friendly 5450/9000; Ratchet Friendly 4347/9000; Argent Dawn Neutral 2825/3000; Azeroth Commerce Authority Neutral 475/3000; Bloodsail Buccaneers Hated -7250/-6000; Brotherhood of the Horse Friendly 5796/9000; Cenarion Circle Neutral 375/3000; Darkmoon Faire Neutral 50/3000; Kirin Tor Neutral 2910/3000; Thorium Brotherhood Neutral 700/3000; Timbermaw Hold Unfriendly -2670/0 | Dump `reputation` | 2026-12-09T14:04:50Z |
| Auras | none | Dump `auras` | 2026-12-09T14:04:50Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-09T14:04:50Z |
| Dungeons | 79 activities listed | Dump `dungeons` | 2026-12-09T14:04:50Z |
| Played | total 1075017 s, level 11203 s | Dump `played` | 2026-12-09T14:04:50Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 9 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/douglas-falcon/`: `douglas-completed-quests.json`,
`douglas-reputations.json`, `wow-armory-douglas-falcon.json`, `wow-armory-douglas-falcon.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 732/734 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: 98289, 99582.

Verification: every value above is read from the dump block for `Douglas-6796`; no credential-like strings; no empty provenance fields.
