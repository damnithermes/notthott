# Money Bananastand — character-state availability report

Retrieved 2026-12-04 from `HermesAddon-40.lua` (dump block `Money-6796`), captured 2026-12-02 21:12:34Z. All timestamps below are UTC; ET = UTC−5. Character slug: `money-bananastand`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Money Bananastand, id 6796, level 6, Warrior, Alliance, guild Chosen | HermesAddon.lua dump | 2026-12-02T21:12:34Z |
| Zone / bind | unknown at capture (); bind Thendal Village; map 1415 | Dump `character` table | 2026-12-02T21:12:34Z |
| Money | 0g 96s 2c (9602 copper) | Dump `character` table | 2026-12-02T21:12:34Z |
| XP | 540/3600 | Dump `character` table | 2026-12-02T21:12:34Z |
| Rested | restedXp 4960 | Dump `character` table | 2026-12-02T21:12:34Z |
| Quest log | 7 open, 0 ready to turn in | Dump `quests` | 2026-12-02T21:12:34Z |
| Stats | armor 270, health 520, strength 29, agility 31, stamina 29, intellect 28, spirit 21, melee dmg 18–22, dodge 6.1%, parry 4.6%, crit 5.3%, AP 56 | Dump `stats` | 2026-12-02T21:12:34Z |
| Equipment | 7 slots: id 271669 (name unresolved), id 263410 (name unresolved), id 271672 (name unresolved), id 257257 (name unresolved), id 264908 (name unresolved), id 257277 (name unresolved), id 258882 (name unresolved) | Dump `equipment` | 2026-12-02T21:12:34Z |
| Professions | Herbalism 3/75, Mining 11/75, First Aid 1/75, Fishing 4/75, Cooking 1/75, Swords 19/30, Two-Handed Swords 1/30, Maces 1/30, Two-Handed Maces 1/30, Daggers 1/30, Bows 1/30, Thrown 1/30, Unarmed 1/30, Defense 21/30 | Dump `professions` | 2026-12-02T21:12:34Z |
| Talents | spent 0, unspent 0 | Dump `talents` | 2026-12-02T21:12:34Z |
| Guild | Chosen, rank Alt (index 7), online 85/295 | Dump `guild` | 2026-12-02T21:12:34Z |
| Reputation | Darnassus Neutral 550/3000; Gnomeregan Exiles Neutral 2050/3000; Ironforge Neutral 2050/3000; Stormwind Friendly 3300/9000; High Order Friendly 3795/9000; Kirin Tor Friendly 3000/9000; Nightclaw Druids Neutral 0/3000 | Dump `reputation` | 2026-12-02T21:12:34Z |
| Auras | none | Dump `auras` | 2026-12-02T21:12:34Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-02T21:12:34Z |
| Dungeons | 0 activities listed | Dump `dungeons` | 2026-12-02T21:12:34Z |
| Played | unknown at capture (no played section in this dump) | Dump `played` | 2026-12-02T21:12:34Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 4 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/money-bananastand/`: `money-completed-quests.json`,
`money-reputations.json`, `wow-armory-money-bananastand.json`, `wow-armory-money-bananastand.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 42/45 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: 93463, 98289, 99582.

Verification: every value above is read from the dump block for `Money-6796`; no credential-like strings; no empty provenance fields.
