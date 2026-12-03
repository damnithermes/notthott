# Douglas Falcon — character-state availability report

Retrieved 2026-12-03 from `HermesAddon-37.lua` (dump block `Douglas-6796`), captured 2026-12-03 03:28:25Z. All timestamps below are UTC; ET = UTC−5. Character slug: `douglas-falcon`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Douglas Falcon, id 6796, level 50, Mage, Alliance, guild Chosen | HermesAddon.lua dump | 2026-12-03T03:28:25Z |
| Zone / bind | Dun Morogh (Gates of Ironforge); bind Gadgetzan; map 1426 | Dump `character` table | 2026-12-03T03:28:25Z |
| Money | 77g 34s 58c (773458 copper) | Dump `character` table | 2026-12-03T03:28:25Z |
| XP | 115585/147500 | Dump `character` table | 2026-12-03T03:28:25Z |
| Rested | restedXp 62 | Dump `character` table | 2026-12-03T03:28:25Z |
| Stats | armor 99, health 1365, strength 7, agility 8, stamina 46, intellect 117, spirit 65, melee dmg 16.8–25.3, dodge 3.1%, parry 0%, crit 4%, AP 0 | Dump `stats` | 2026-12-03T03:28:25Z |
| Equipment | 18 slots: Magister Cowl, Courier's Clasp, Inquisitor's Shawl, Blue Linen Shirt, Earth Warder's Vest, Violet Sash, Marshdweller's Pants, Glinteye Slippers, Spidertank Oilrag, Prisoner Handwraps, Snake Hoop, Ladimore Heirloom Ring, Worgenbane Talisman, Theka's Last Breath, Torn Cultist Cloak, Zum'rah's Vexing Cane, Noxious Shooter, Farholde Keep Tabard | Dump `equipment` | 2026-12-03T03:28:25Z |
| Professions | Alchemy 300/300, Enchanting 187/225, First Aid 183/225, Fishing 211/225, Cooking 250/300, Swords 1/250, Daggers 113/250, Staves 141/250, Unarmed 1/250, Defense 235/250 | Dump `professions` | 2026-12-03T03:28:25Z |
| Talents | spent 45, unspent 0 | Dump `talents` | 2026-12-03T03:28:25Z |
| Guild | Chosen, rank Initiate (index 8), online 78/296 | Dump `guild` | 2026-12-03T03:28:25Z |
| Reputation | Darnassus Friendly 7740/9000; Gnomeregan Exiles Friendly 7600/9000; Ironforge Honored 9250/21000; Stormwind Honored 17856/21000; Booty Bay Friendly 4107/9000; Everlook Friendly 3997/9000; Gadgetzan Friendly 5782/9000; Powderfuse Friendly 5325/9000; Ratchet Friendly 4222/9000; Argent Dawn Neutral 710/3000; Azeroth Commerce Authority Neutral 275/3000; Bloodsail Buccaneers Hated -7250/-6000; Brotherhood of the Horse Friendly 5796/9000; Cenarion Circle Neutral 300/3000; Darkmoon Faire Neutral 50/3000; Kirin Tor Neutral 2810/3000; Thorium Brotherhood Neutral 700/3000; Timbermaw Hold Unfriendly -2670/0 | Dump `reputation` | 2026-12-03T03:28:25Z |
| Auras | Well-Rested, Boosted Disenchanting, Resting, Campfire Nearby, Resurrection Sickness | Dump `auras` | 2026-12-03T03:28:25Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-03T03:28:25Z |
| Dungeons | 78 activities listed | Dump `dungeons` | 2026-12-03T03:28:25Z |
| Played | total 866087 s, level 34892 s | Dump `played` | 2026-12-03T03:28:25Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 6 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/douglas-falcon/`: `douglas-completed-quests.json`,
`wow-armory-douglas-falcon.json`, `wow-armory-douglas-falcon.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 630/632 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: 98289, 99582.

Verification: every value above is read from the dump block for `Douglas-6796`; no credential-like strings; no empty provenance fields.
