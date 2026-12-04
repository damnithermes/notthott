# Douglas Falcon — character-state availability report

Retrieved 2026-12-04 from `HermesAddon-40.lua` (dump block `Douglas-6796`), captured 2026-12-04 03:50:56Z. All timestamps below are UTC; ET = UTC−5. Character slug: `douglas-falcon`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Douglas Falcon, id 6796, level 51, Mage, Alliance, guild Chosen | HermesAddon.lua dump | 2026-12-04T03:50:56Z |
| Zone / bind | Ironforge (Ironforge); bind Gadgetzan; map 1455 | Dump `character` table | 2026-12-04T03:50:56Z |
| Money | 80g 81s 59c (808159 copper) | Dump `character` table | 2026-12-04T03:50:56Z |
| XP | 78934/153900 | Dump `character` table | 2026-12-04T03:50:56Z |
| Rested | restedXp 1246 | Dump `character` table | 2026-12-04T03:50:56Z |
| Quest log | 33 open, 5 ready to turn in | Dump `quests` | 2026-12-04T03:50:56Z |
| Stats | armor 444, health 2163, strength 28, agility 32, stamina 77, intellect 203, spirit 148, melee dmg 70.5–104.5, dodge 4.4%, parry 0%, crit 4.5%, AP 18 | Dump `stats` | 2026-12-04T03:50:56Z |
| Equipment | 18 slots: Magister Cowl, Courier's Clasp, Inquisitor's Shawl, Blue Linen Shirt, Earth Warder's Vest, Violet Sash, Marshdweller's Pants, Glinteye Slippers, Spidertank Oilrag, Prisoner Handwraps, Snake Hoop, Ladimore Heirloom Ring, Worgenbane Talisman, Theka's Last Breath, Torn Cultist Cloak, Zum'rah's Vexing Cane, Noxious Shooter, Farholde Keep Tabard | Dump `equipment` | 2026-12-04T03:50:56Z |
| Professions | Alchemy 300/300, Enchanting 187/225, First Aid 271/300, Fishing 212/225, Cooking 250/300, Swords 1/255, Daggers 113/255, Staves 142/255, Unarmed 1/255, Defense 241/255 | Dump `professions` | 2026-12-04T03:50:56Z |
| Talents | spent 46, unspent 0 | Dump `talents` | 2026-12-04T03:50:56Z |
| Guild | Chosen, rank Initiate (index 8), online 78/297 | Dump `guild` | 2026-12-04T03:50:56Z |
| Reputation | Darnassus Friendly 7905/9000; Gnomeregan Exiles Friendly 7765/9000; Ironforge Honored 9490/21000; Stormwind Honored 18441/21000; Booty Bay Friendly 4107/9000; Everlook Friendly 3997/9000; Gadgetzan Friendly 5782/9000; Powderfuse Friendly 5325/9000; Ratchet Friendly 4222/9000; Argent Dawn Neutral 1355/3000; Azeroth Commerce Authority Neutral 275/3000; Bloodsail Buccaneers Hated -7250/-6000; Brotherhood of the Horse Friendly 5796/9000; Cenarion Circle Neutral 300/3000; Darkmoon Faire Neutral 50/3000; Kirin Tor Neutral 2810/3000; Thorium Brotherhood Neutral 700/3000; Timbermaw Hold Unfriendly -2670/0 | Dump `reputation` | 2026-12-04T03:50:56Z |
| Auras | Well-Rested, Might of Stormwind | Dump `auras` | 2026-12-04T03:50:56Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-04T03:50:56Z |
| Dungeons | 79 activities listed | Dump `dungeons` | 2026-12-04T03:50:56Z |
| Played | total 914900 s, level 35349 s | Dump `played` | 2026-12-04T03:50:56Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 6 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/douglas-falcon/`: `douglas-completed-quests.json`,
`douglas-reputations.json`, `wow-armory-douglas-falcon.json`, `wow-armory-douglas-falcon.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 647/649 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: 98289, 99582.

Verification: every value above is read from the dump block for `Douglas-6796`; no credential-like strings; no empty provenance fields.
