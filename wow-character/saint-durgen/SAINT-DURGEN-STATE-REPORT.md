# Saint Durgen — character-state availability report (armory source)

Retrieved 2026-12-02 from the Forever armory page `https://worldofwarcraft.blizzard.com/en-us/forever/us/armory/character/saint-durgen`.
All timestamps below are UTC; ET = UTC−5. Slug: `saint-durgen`, us Forever,
Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | Saint Durgen, level 60, Human Paladin, Alliance, guild Chosen | Armory character page | 2026-12-02T06:35:25Z |
| Specs | Retribution 31 / Holy 12 / Protection 8 | Armory `specs` | 2026-12-02T06:35:25Z |
| Gear | 17 slots: Cloak of the Fleshborer (Rare), Plate of the Shaman King (Rare), Worgbinder's Treads (Rare), Reiver Claws (Rare), Icemetal Barbute (Rare), Chivalrous Signet (Rare), Sanctified Orb (Rare), Elemental Rockridge Leggings (Rare), Sentimental Locket (Rare), Blackstone Ring (Rare), Blackhand's Breadth (Rare), Premo's Poise-Demanding Uniform (Common), Big Bad Pauldrons (Rare), Farholde Keep Tabard (Common), Lightforge Belt (Rare), Blackblade of Shahram (Epic), Battleborn Armbraces (Rare) | Armory `gear` | 2026-12-02T06:35:25Z |
| Professions | Mining 300/300, Blacksmithing 217/300, Cooking 194/225, Fishing 1/75, First Aid 162/225 | Armory `professions` | 2026-12-02T06:35:25Z |
| Stats | agility 71, critical-strike 14.2926, health 3996, intellect 150, mana 3482, spirit 96, stamina 193, strength 235 | Armory `stats.overview` | 2026-12-02T06:35:25Z |
| Armory freshness | lastUpdated 2026-12-02T03:46:11Z, outdated=False | Armory `lastUpdatedTimestamp` | 2026-12-02T06:35:25Z |

## Quest state
absent — the armory page carries no quest log; run `--dump` to fill it.

## Unavailable fields (with evidence)
- **Completed quests:** the armory payload keys are avatar, class, faction, gear, gender,
  guild, media, name, professions, pvp, race, region, ruleset, specs, stats, surname, url —
  no `quests` key. Quest state exists only in the addon dump.
- **Mail / auctions / currencies / macros:** not exposed by the character page.
- **Reputation:** has its own armory tab (`get_character_reputation`); not fetched here.

## Persisted data
Files in `wow-character/saint-durgen/`: `wow-armory-saint-durgen.json`, `wow-armory-saint-durgen.log`,
this report, `.quests-source` (armory), `.lastsynced`.
No completed-quests file yet: the quest gate cannot run until a dump lands.

Verification: every value above is read from the armory page payload; nothing is
filled from memory, and no field is asserted without a source.
