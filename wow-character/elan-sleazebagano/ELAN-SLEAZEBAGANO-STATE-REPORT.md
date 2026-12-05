# Elan Sleazebagano — character-state availability report

Retrieved 2026-12-04 from `HermesAddon-43.lua` (dump block `Elan-6796`), captured 2026-12-02 20:54:54Z. All timestamps below are UTC; ET = UTC−5. Character slug: `elan-sleazebagano`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Elan Sleazebagano, id 6796, level 1, Rogue, Horde, guild None | HermesAddon.lua dump | 2026-12-02T20:54:54Z |
| Zone / bind | Tirisfal Glades (Shadow Grave); bind Shadow Grave; map 1420 | Dump `character` table | 2026-12-02T20:54:54Z |
| Money | 0g 0s 0c (0 copper) | Dump `character` table | 2026-12-02T20:54:54Z |
| XP | 0/400 | Dump `character` table | 2026-12-02T20:54:54Z |
| Rested | restedXp 6 | Dump `character` table | 2026-12-02T20:54:54Z |
| Quest log | 0 open, 0 ready to turn in | Dump `quests` | 2026-12-02T20:54:54Z |
| Stats | armor 46, health 75, strength 20, agility 21, stamina 22, intellect 18, spirit 25, melee dmg 3.6–4.6, dodge 18.1%, parry 0%, crit 9%, AP 23 | Dump `stats` | 2026-12-02T20:54:54Z |
| Equipment | 5 slots: Thug Shirt, Thug Pants, Thug Boots, Worn Dagger, Small Throwing Knife | Dump `equipment` | 2026-12-02T20:54:54Z |
| Professions | Daggers 1/5, Thrown 1/5, Unarmed 1/5, Defense 1/5 | Dump `professions` | 2026-12-02T20:54:54Z |
| Talents | spent 0, unspent 0 | Dump `talents` | 2026-12-02T20:54:54Z |
| Guild | None, rank None (index None), online None/None | Dump `guild` | 2026-12-02T20:54:54Z |
| Reputation | Darkspear Trolls Neutral 2000/3000; Orgrimmar Neutral 2000/3000; Thunder Bluff Neutral 500/3000; Undercity Friendly 4000/9000 | Dump `reputation` | 2026-12-02T20:54:54Z |
| Auras | none | Dump `auras` | 2026-12-02T20:54:54Z |
| PVP | honor 0/5500, honorLevel 1, 0 kills | Dump `pvp` | 2026-12-02T20:54:54Z |
| Dungeons | 75 activities listed | Dump `dungeons` | 2026-12-02T20:54:54Z |
| Played | total 367 s, level 367 s | Dump `played` | 2026-12-02T20:54:54Z |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has 0 entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** 4 stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/elan-sleazebagano/`: `elan-completed-quests.json`,
`elan-reputations.json`, `wow-armory-elan-sleazebagano.json`, `wow-armory-elan-sleazebagano.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: 0/0 completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: none.

Verification: every value above is read from the dump block for `Elan-6796`; no credential-like strings; no empty provenance fields.
