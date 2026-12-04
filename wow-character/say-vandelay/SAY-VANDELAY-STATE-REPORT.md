# Say Vandelay — character-state availability report

Retrieved 2026-12-04 from `HermesAddon-40.lua` (dump block `Say-6796`), captured 2026-12-02 20:55:41Z. All timestamps below are UTC; ET = UTC−5. Character slug: `say-vandelay`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Say Vandelay, id 6796, level 1, Hunter, Horde, guild None | HermesAddon.lua dump | 2026-12-02T20:55:41Z |
| Zone / bind | Durotar (Valley of Trials); bind Valley of Trials; map 1411 | Dump `character` table | 2026-12-02T20:55:41Z |
| Money | 0g 0s 0c (0 copper) | Dump `character` table | 2026-12-02T20:55:41Z |
| XP | 0/400 | Dump `character` table | 2026-12-02T20:55:41Z |
| Rested | restedXp None | Dump `character` table | 2026-12-02T20:55:41Z |
| Quest log | 0 open, 0 ready to turn in | Dump `quests` | 2026-12-02T20:55:41Z |
| Stats | armor 44, health 91, strength 23, agility 20, stamina 23, intellect 17, spirit 24, melee dmg 4.6–6.6, dodge 8.5%, parry 0%, crit 4.2%, AP 25 | Dump `stats` | 2026-12-02T20:55:41Z |
| Equipment | 5 slots: Trapper's Shirt, Trapper's Pants, Trapper's Boots, Worn Axe, Worn Shortbow | Dump `equipment` | 2026-12-02T20:55:41Z |
| Professions | Axes 1/5, Daggers 1/5, Bows 1/5, Unarmed 1/5, Defense 1/5 | Dump `professions` | 2026-12-02T20:55:41Z |
| Talents | spent 0, unspent 0 | Dump `talents` | 2026-12-02T20:55:41Z |
| Guild | None, rank None (index None), online None/None | Dump `guild` | 2026-12-02T20:55:41Z |
| Reputation | Darkspear Trolls Friendly 3100/9000; Orgrimmar Friendly 4000/9000; Thunder Bluff Friendly 3100/9000; Undercity Neutral 500/3000 | Dump `reputation` | 2026-12-02T20:55:41Z |
| Auras | none | Dump `auras` | 2026-12-02T20:55:41Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-02T20:55:41Z |
| Dungeons | 75 activities listed | Dump `dungeons` | 2026-12-02T20:55:41Z |
| Played | total 7 s, level 7 s | Dump `played` | 2026-12-02T20:55:41Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 4 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/say-vandelay/`: `say-completed-quests.json`,
`say-reputations.json`, `wow-armory-say-vandelay.json`, `wow-armory-say-vandelay.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 0/0 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: none.

Verification: every value above is read from the dump block for `Say-6796`; no credential-like strings; no empty provenance fields.
