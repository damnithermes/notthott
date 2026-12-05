# Data precedence: which source answers which field

This file is the authority on where an answer's value comes from. A page, a job or
a migration that contradicts it is wrong, and `testing/precedence_gate.py` is what
keeps the table below true as new fields arrive.

The one rule, in the owner's words, corrected by measurement: **the client build is
the primary source for every field the client carries, and for nothing else.** The
client does not carry a drop table, a vendor list or a spawn point in this era, so
"client first" is not a rule about answers; it is a rule about *this* list of fields.
The ladder below says what each tier owns. The matrix names every rendered field and
the tier that answers it. Where a lower tier is answering a field a higher tier can
also answer, the row carries a `reason:` and the reason is a migration card, not a
preference.

## The ladder

| # | tier | owns | cannot answer |
|---|---|---|---|
| 1 | **client build** — pinned export `1.60.1.71139` under `wow-sync/databases/polestar/data/sources/client-tables/`, the client quest cache, the icon cache, and a dated client-cache snapshot of the same family (older build, ranked below the installed build) | item identity, quality, item level, required level, prices, icons, bind/enum ids, weapon delay, quest identity and level, objectives, prose, flags, provided items, XP curve, quest links, creature names and levels, spell effects, profession reagents | drops, vendor stock, spawn positions, trainer lists, mail, instance resets, per-item durability caps; nothing that only the running server decides |
| 2 | **server data** — the Forever world dump `TDB_full_world_forever_2026_10_14.sql` (TrinityCore TDB 1210.26091, sha256 `3357f624…76d341`) and the cmangos `classicdb` pin `22b51464` for the 1.12 table shapes and route facts | drops and drop chance, vendor stock, object and container loot, spawn positions, trainer lists, quest template columns | numbers that are client-only (item quality, icon, item level), quest cache prose, anything the running client computes |
| 3 | **KB** — `wow-forever-db` (`items`, `item_sources`, `npcs`, `quests`) and the pfQuest/Questie campaign merge `data/forever/quests.json` | a field only where tiers 1 and 2 are silent, plus the joins that turn them into a page: source summaries, class and slot sentences, chain order, quest reward stubs | a field the client or the server already answers; it may copy that value, but the copy is not the authority |
| 4 | **computed** — joins and arithmetic over tiers 1–3, reproducible from the recipe | DPS from delay and damage, armor and stat curves, difficulty bands, classifications, eligibility arithmetic, source summaries | anything whose input is missing; an estimate carries `dps_approx`-style evidence or it is not a computed value |
| 5 | **unverified / void** — an explicit value | a field the site has decided not to draw, and every field a disagreement left unresolved | silence. A page prints the absence by name; it never omits the row and lets the reader assume zero |

The client's own census, measured with `forge gamedata list` on build `1.60.1.71139`
(2026-12-04): **1,161 tables**, of which **2** match `loot` (`ItemDisenchantLoot`,
`ItemSalvageLoot`), **0** are classic NPC vendor stock (`PerksVendor*` and
`CollectableSourceVendor` are modern cosmetic UI), **26** carry `quest` in the name,
**28** carry `creature`, and none carries a spawn position. That is why tier 2 owns
drops, vendor stock and spawns: no client table can answer them, and inferring a drop
from quest prose is the guess this document exists to forbid.

### The hotfix overlay

A hotfix is the server overriding its own shipped table, so it outranks the client
build for the field it touches, and the installed export becomes stale evidence
rather than an answer. `wow-sync/router/scripts/hotfix_sweep.py` records the three
verdicts (`server_wins`, `install_only`, `unreadable`) per row; a `server_wins` row
is a recorded tier-2 override inside the tier-1 field, and the row's note must say
so. `AGENTS.md` states the same order from the other side: a hotfix first, then the
installed game file.

## Tie-break rules

1. **A tier answers only the fields it owns.** A tier that does not own a field is
   silent, not a low-ranked answer. The matrix's `client`/`server`/`kb`/`computed`
   columns say *can answer*, and `no` is a fact about the source, not an opinion.
2. **Within a field, the higher tier wins.** Where two tiers can both answer, the
   page prints the higher tier's value.
3. **A lower-tier value that disagrees with a higher-tier value is a defect, not a
   variant.** It is never rendered as an alternative. The higher value is drawn and
   the loser is recorded in `stale` on the row (the quest facts already do this) or
   in the diff report, until the lower tier is corrected.
4. **A field's rank order may differ from the global ladder, and then the row says
   why.** Two overrides are already proven: a dated client-cache snapshot outranks
   the server's `quest_template` text because it is the same cache family one build
   earlier; a hotfix outranks the installed export. Each appears in the matrix with
   a `reason:`.
5. **Every answer prints which tier answered it.** A page that shows a value without
   naming its source is the bug `testing/precedence_gate.py` rule 3 exists to catch.
   The client section names its build; the quest footer names the cache, the snapshot
   build, or the server dump; the read model names its age.
6. **Void is a value.** "Not recorded by any tier", "the table was not read" and "the
   page does not draw this" are three different sentences and none of them is zero.
7. **No runtime inference from prose.** Quest text describing "blood elves along the
   cliffs" is evidence for a person, never a source row for a spawn or a drop.

## The field matrix

Columns: **field** is the identifier the gate maps from the renderer's document keys;
**surfaces** are `view.py` schema ids that draw it (`—` = the matrix names the field
but no page draws it yet); **client/server/kb/computed** say whether that tier *can*
answer the field (`yes`, `partial`, `no`); **answers today** is the tier the page's
value comes from right now (`client+kb` = both printed side by side); **order** is
this field's rank, highest first; **note** carries the measured evidence and any
`reason:` for a deviation from the global ladder.

| field | surfaces | client | server | kb | computed | answers today | order | note |
|---|---|---|---|---|---|---|---|---|
| `entity.id` | item-page, item-tooltip, quest-page, npc-page, spell-page, set-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: ids are the join key in every tier, and the read model carries KB ids; a cross-tier id diff is not observable until a server extract exists. |
| `item.name` | item-page, item-tooltip, search-results | yes | partial | yes | no | client+kb | client>server>kb | 19,377 named client rows against 32,011 KB rows; 0 differ over the intersection. The card draws KB; the client block prints the client row and its build. 12,634 KB ids have no client row (TACT chunks and ids the export never named). |
| `item.quality` | item-page, item-tooltip, search-results | yes | no | yes | no | client+kb | client>kb>void | 0 differ over 19,377. |
| `item.item_level` | item-page, item-tooltip | yes | no | yes | no | client+kb | client>kb>void | 0 differ over 19,377. |
| `item.required_level` | item-page, item-tooltip | yes | partial | yes | no | kb | client>server>kb | 0 differ over 19,377, and the client block does not print it. reason: the client block draws name, quality, item level, prices and icon only; adding required level is a display change with its own card, not a source flip. |
| `item.sell_price` | item-page, item-tooltip | yes | no | yes | no | client+kb | client>kb>void | 0 differ over 19,377; both values are printed. A client zero means no vendor transaction and is dropped, never quoted as `0c`. |
| `item.buy_price` | item-page, npc-page | yes | yes | yes | no | client+kb | client>server>kb | 0 differ over 19,377; NPC vendor tables print the KB's column. |
| `item.icon` | item-page | yes | no | no | no | client | client>void | 18,448 of 19,377 ids carry an `IconFileDataID`; the icon cache is extracted from the client and keyed by build. A missing PNG is a named placeholder, never art from another item. |
| `item.bonding` | item-page, item-tooltip | yes | partial | yes | no | kb | client>server>kb | reason: the client holds the enum id (`Bonding` 1 = binds when picked up); wow-site has no id-to-sentence map, so the KB's sentence answers. |
| `item.unique` | item-page, item-tooltip | yes | no | yes | no | kb | client>kb>void | reason: `MaxCount` answers it in the export, but no client read is wired for this field on the card; the KB's flag answers. Measure agreement before flipping. |
| `item.slot` | item-page, item-tooltip, search-results | yes | partial | yes | no | kb | client>server>kb | reason: `InventoryType` is numeric and the slot sentence is the KB's. Same map gap as bonding. |
| `item.class` | item-page, item-tooltip, search-results | yes | partial | yes | no | kb | client>server>kb | reason: `Item.csv` carries `ClassID`/`SubclassID`; the names on the page are KB text and no ClassID map exists in wow-site. |
| `item.speed` | item-page, item-tooltip | yes | no | yes | no | kb | client>kb>void | reason: `ItemDelay` answers the delay in ms (1900 = 1.90); the page reads the KB's speed column. |
| `item.dps` | item-page, item-tooltip | partial | no | yes | yes | kb | computed>client>kb | reason: DPS needs the damage range, and `ItemDamage` is not in this export, so the computed tier cannot run on client rows yet. The KB marks its own estimate with `dps_approx`. |
| `item.damage` | item-page, item-tooltip | no | no | yes | yes | kb | computed>kb | reason: `ItemDamage` and the damage curves are not in the export; the KB's min/max answers. |
| `item.armor` | item-page, item-tooltip | no | no | yes | yes | kb | computed>kb | reason: `ItemArmorQuality`/`ItemArmorShield` are not in the export; the KB's armor answers. |
| `item.stats` | item-page, item-tooltip | partial | no | yes | yes | kb | computed>client>kb | reason: `ItemSparse` carries the stat slots (`StatModifier_bonusStat_N`) but no bonus amounts; the amounts are curve-derived and the curves are not exported. The KB's columns answer. |
| `item.effects` | item-page, item-tooltip | yes | no | yes | no | kb | client>kb>void | reason: `SpellEffect` has 43,075 rows across 32,136 spells; `db2_spell_effects` has 43,551 across 32,500 (364 spells only in the KB). The page reads the KB; no field-level diff has run, so flipping is a separate card. |
| `item.model` | item-page | yes | no | no | no | client | client>void | `ItemAppearance`/`ItemModifiedAppearance`; the same-model block is client-only and says how many ids it could not link. |
| `item.set` | — | yes | no | yes | no | void | client>kb>void | reason: `ItemSet` is an id in the export and a sentence in the KB; no page draws either today. |
| `spell.name` | spell-page, search-results | yes | partial | yes | no | kb | client>server>kb | `SpellName.csv` carries `ID, Name_lang` and names 32,143 spells on `1.60.1.71139`; `db2_spells` names 32,498 of 32,511 rows, and the hotfix overlay's `spell_name` names 517. The page reads the KB. reason: no name diff has run, so the flip is a provenance card. |
| `spell.subtext` | spell-page, search-results | no | no | yes | no | kb | kb>void | The pinned export carries `SpellName.csv` with `ID, Name_lang` only, so the rank line is the KB's `db2_spells.subtext` (4,776 rows carry one). |
| `spell.category` | spell-page, search-results | no | no | yes | no | kb | kb>void | Same export gap: `SpellName` has no category column and no `Spell` table is extracted; the hotfix overlay's `spell_category` holds 1 row. The KB's `category_name` answers (2,704 rows). |
| `spell.description` | spell-page | no | no | yes | no | kb | kb>void | `SpellName` carries two columns, and neither the world dump nor the hotfix overlay has a `spell`/`spell_template` row set. 18,034 of 32,511 KB rows carry a description; the page fills the client's own template markers (`$d`, `$sN`, a referenced spell's duration or effect points, `$@spelldesc<id>`) from the same KB rows it already reads, names in words every construct no row answers, and never scales one to a caster or writes a generated summary. |
| `spell.level_band` | spell-page | no | no | yes | no | kb | kb>void | `base_level`/`max_level` are `db2_spells` columns (2,518 rows carry a base level); no client or server table in this build carries the spell level band. |
| `spell.duration` | spell-page | no | no | yes | no | kb | kb>void | 15,236 KB rows carry `duration_ms`; the hotfix overlay's `spell_duration` holds 0 rows and the world dump has none, and `SpellName` carries no timer. |
| `spell.cooldown` | spell-page | no | no | yes | no | kb | kb>void | 2,354 KB rows carry `cooldown_ms`; the hotfix overlay's `spell_cooldowns` holds 0 rows and the world dump has none. |
| `spell.dispel` | spell-page | no | no | yes | no | kb | kb>void | 2,862 KB rows carry `dispel`; no client table in the export and no server row set carries it. |
| `spell.mechanic` | spell-page | partial | no | yes | no | kb | client>kb>void | reason: `SpellEffect.EffectMechanic` is non-zero on 374 of 43,075 effect rows (15 distinct values) and is a per-effect column, not the spell row's; the page prints `db2_spells.mechanic` (1,266 rows). |
| `spell.effects` | spell-page | yes | partial | yes | no | kb | client>server>kb | reason: `SpellEffect` has 43,075 rows across 32,136 spells and `db2_spell_effects` 43,551; the hotfix overlay's `spell_effect` holds 30 rows. The page reads the KB; no effect-level diff has run. |
| `spell.grants` | spell-page | no | no | yes | no | kb | kb>void | No `ItemSet` table in the client export; the hotfix overlay's `item_set`/`item_set_spell` hold 0 rows and the world dump has none. The 1,505 `db2_item_set_spells` rows answer. |
| `spell.references` | spell-page | no | no | yes | no | kb | kb>void | The spells a description's template names by id (`$25771d`, `$@spelldesc<id>`): their `duration_ms`, `description` and effect `base_points` come from the same `db2_spells`/`db2_spell_effects` rows the page already reads; neither the client export nor the world dump carries a resolved template. |
| `set.name` | set-page, search-results | no | no | yes | no | kb | kb>void | No `ItemSet` table in the client export, and the server's `item_set` holds 0 rows; all 545 `db2_item_sets` rows are named. |
| `set.pieces` | set-page, search-results | no | no | yes | no | kb | kb>void | No `ItemSet` table in the pinned export and the server's is empty; the piece list is `db2_item_sets.item_ids_json`, joined to the KB for each piece's name, quality, item level and slot. |
| `set.profession` | set-page, search-results | no | no | yes | no | kb | kb>void | Same export and server gap; `required_skill`/`required_skill_rank` name a `db2_skill_lines` row, and 4 of 545 sets carry a skill. |
| `set.bonuses` | set-page | no | no | yes | no | kb | kb>void | No client `ItemSet` table and 0 server rows; the 1,505 `db2_item_set_spells` threshold rows answer, and 1,496 name their spell (the rest print the spell id). |
| `item.wowhead` | item-page, item-tooltip | no | no | yes | no | kb | kb>void | A URL the KB records; no client table carries it. |
| `item.source_summary` | item-page | no | yes | yes | yes | kb | server>kb | reason: the summary is composed from `item_sources`, which the KB builds from loot tables; the server owns the facts behind it (see `source.drop`). |
| `source.drop` | item-page, npc-page | no | yes | yes | no | kb | server>kb>void | reason: 24,649 KB pairs across 3,081 NPCs; with loot references expanded, 24,587 match the server (62 differ, 0.25%), all 5,273 KB drop items appear in the server table, and 2,505 server drop items have no KB row. Migration card is ordered first. |
| `source.chance` | item-page, npc-page | no | yes | yes | no | kb | server>kb>void | reason: chance is a column of the same server rows the KB copies; no separate chance diff has run. |
| `source.vendor` | item-page, npc-page | no | yes | yes | no | kb | server>kb>void | reason: 12,065 of 12,551 KB pairs (96.1%) and 1,726 of 1,751 KB items (98.6%) match `npc_vendor`; 25 KB-only items, and 11,815 vendor items the KB does not index. |
| `source.quest` | item-page | partial | yes | yes | no | kb | server>kb>void | reason: the KB's quest rows come from loot rows with a non-negative chance, so quest-only rows (`chance < 0`) are discarded (card t_bcbc8fbd). 897 of 2,837 quest-objective items (31.6%) have any source row. A builder defect under a server-owned field, not a ladder disagreement. |
| `source.object` | item-page | partial | yes | yes | no | kb | server>kb>void | reason: gameobject loot lives on the server (`gameobject_loot_template`); the KB's 12,267 rows have not been diffed. |
| `source.container` | item-page | no | yes | yes | no | kb | server>kb>void | reason: 4,046 KB rows; `item_loot_template` has not been diffed. |
| `source.crafted` | item-page | yes | no | yes | yes | kb | computed>client>kb | reason: 2,349 recipes compared against `SpellReagents`, 0 disagreements; the KB and the client already agree, so the tier flip is provenance, not numbers. |
| `source.level_band` | item-page, npc-page | yes | yes | yes | no | kb | server>client>kb | reason: creature level bands exist in both tiers; the KB copies them and no diff has run. |
| `source.zone` | item-page, npc-page | partial | partial | yes | no | kb | server>kb>void | reason: the client names areas (`AreaTable`) but carries no spawn; the server has spawns; the KB's zone text answers. |
| `source.extra` | item-page | no | partial | yes | no | kb | server>kb>void | reason: `extra` is the KB builder's own column; no client or server column matches it one for one. |
| `quest.name` | quest-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: `QuestV2` holds 6,614 ids and the read model 6,268 names from the merge and KB stubs; no name diff has run. |
| `quest.level` | quest-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: the cache holds 620 records (9.9% of 6,268), so it answers a sample; the merge answers the rest. |
| `quest.required_level` | quest-page | yes | yes | yes | no | kb | client>server>kb | reason: same cache coverage as `quest.level`. |
| `quest.faction` | quest-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: same cache coverage. |
| `quest.zone` | quest-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: same cache coverage. |
| `quest.place` | quest-page, item-page | no | yes | yes | no | kb | kb>void | reason: `r_quests.zone` is the QuestSort — an area for 3,260 of 4,243 live quests and a category ("Legendary", "Warlock", "Seasonal") for 983 — so the place is the KB's own `quests.end_where` (4,067 rows) or `start_where` (3,865), which the world dump also carries but no diff has run on: server>kb is unproven 2026-12-05. Every one of those values is a `db2_areas` name (0 outside the table). |
| `quest.category` | quest-page, item-page | no | no | yes | no | kb | kb>void | reason: the QuestSort word itself, drawn only where it is not an area of this build; no other tier carries it. |
| `quest.repeatable` | quest-page | yes | yes | yes | no | kb | client>server>kb | reason: same cache coverage. |
| `quest.start_npc` | quest-page | partial | yes | yes | yes | kb | server>computed>kb | reason: the cache carries no giver ids; `quest-entities.json` is computed over client creature and object names plus the merge's links; the page reads the merge's name. |
| `quest.end_npc` | quest-page | partial | yes | yes | yes | kb | server>computed>kb | reason: same as `quest.start_npc`. |
| `quest.objectives` | quest-page | partial | yes | yes | no | kb | server>kb>void | reason: the cache carries objective prose for 614 records; the counted rows (`QuestObjective`) are not extracted. The merge's counted rows answer. |
| `quest.objective_text` | quest-page | yes | yes | yes | no | client | client>snapshot>server>kb | The read model replaces the merge's wording with the facts record's and keeps the loser in `stale.objective_text`; the page quotes it in a notice. Client 614, snapshot 2,554, server 1,562. reason: a dated snapshot is the same cache family one build earlier, so it outranks the server's `quest_template` text. |
| `quest.description` | quest-page | yes | yes | yes | no | client | client>snapshot>server>kb | Client 614, snapshot 2,556, server 1,560. 574 records displaced a lower-tier description; 508 differ only in `$n`/`$N`, 66 substantively (server text still says "succubus" where the client says "sayaad"). reason: the snapshot is an older build of the same client cache. |
| `quest.completion_text` | quest-page | yes | yes | yes | no | client | client>snapshot>server>kb | Client 27, snapshot 105, server 86; the server answers 119 records where both caches are silent (`field_sources`). reason: the snapshot is an older build of the same client cache. |
| `quest.flags` | quest-page | yes | yes | yes | no | client | client>snapshot>server | Client 614, snapshot 2,557, server 1,564; bit 3 is "sharable", verified against quests 2, 3373 and 5501. reason: the snapshot is an older build of the same client cache. |
| `quest.difficulty` | quest-page | yes | no | no | yes | client | client>computed>void | Difficulty bands are arithmetic over the client's own level thresholds and the cache's difficulty columns; Quick Facts prints bands, not a source row. |
| `quest.provided_items` | quest-page | yes | no | no | no | client | client>snapshot>void | Client 83, snapshot 552; no server column carries "provided". reason: the snapshot is an older build of the same client cache. |
| `quest.rewards` | quest-page | yes | yes | yes | no | kb | client>server>kb | reason: the cache's `RewardItems` answers 620 records; the page reads `r_quest_rewards` from the merge and KB stubs. A migration is per record, not bulk. |
| `quest.xp` | quest-page | yes | yes | yes | yes | kb | client>computed>kb | reason: measured 2026-12-04 over the 620 cached records, 416 agree and 141 differ from the merge, 18 have no `QuestXP` row and 45 have no merge row. The mining recipe's 2026-12-04 count was 155 different of 620 because it set aside 61 rows a correction had priced. Three rows (4126, 4241, 4136) are already corrected from client evidence and one delta (6624) is accepted. |
| `quest.reputation` | quest-page | yes | yes | yes | no | kb | client>server>kb | reason: cache rewards carry reputation; the page reads the merge and no diff has run. |
| `quest.chain` | quest-page | yes | yes | yes | no | kb | client>server>kb | reason: 620 cached records carry `RewardNextQuest`; the page reads the merge's pre/next. |
| `quest.required_items` | quest-page | partial | yes | yes | no | kb | server>kb>void | reason: the cache's item objectives answer for 614 records; `QuestTemplate.RequiredItem*` answers the set; the page reads the merge. |
| `quest.eligibility` | — | yes | yes | partial | no | void | server>client>kb>void | reason: class and race requirements are in `AllowableClasses`/`AllowableRaces` and the merge, and no page draws them today. |
| `quest.map_pin` | — | partial | yes | yes | no | void | server>kb>client>void | reason: `QuestPOI` yields 57 blobs and 121 points in this build, so the client is thin; the pfQuest store holds pins; no page draws a map. |
| `npc.name` | npc-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: `Creature` carries names; the page reads `r_npcs`. No name diff has run. |
| `npc.level` | npc-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: not wired; KB detail answers. |
| `npc.classification` | npc-page | yes | partial | partial | yes | computed | client>computed>kb | reason: computed from the KB's detail and the loot count; the client's creature cache carries rank. |
| `npc.faction` | npc-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: not wired; KB detail answers. |
| `npc.friendly_to` | npc-page | no | partial | yes | no | kb | server>kb>void | reason: the KB's own classification; server faction templates exist but are not extracted. |
| `npc.zone` | npc-page | partial | yes | yes | no | kb | server>client>kb | reason: no spawn extraction on the site side; the KB's zone text answers. |
| `npc.title` | npc-page | yes | yes | yes | no | kb | client>server>kb | reason: `Creature` subname; not wired. |
| `npc.quests` | npc-page | partial | yes | yes | no | kb | server>kb>void | reason: the giver join is a name match on the read model, and the page says so when several NPCs share a name; the listed role, level and zone are the merge's. |
| `npc.spawn` | — | no | yes | no | no | server | server>void | reason: the pinned Forever dump `TDB_full_world_forever_2026_10_14.sql` (sha256 `3357f624…76d341`) owns the spawn table — its `creature` table measures 79,422 rows over 7,950 creature ids and 39 maps, against 10,118 `npcs` rows — and no page draws a location yet, so the map surface is pending (`t_0396ed2d`, `t_1a2c6248`) and the surfaces cell flips when one renders it. The cmangos `classicdb` 1.12 pin (`22b51464`) feeds the leveling planner only and answers no Forever spawn question. |
| `trainer.list` | — | no | yes | no | no | void | server>void | reason: no trainer tables in the client; `npc_trainer` on the server; not rendered. |
| `recipe.recipe` | wow-auction-flips/1 | yes | no | yes | no | kb | client>kb>void | reason: `SkillLineAbility` maps spells to professions; the KB's 2,349 recipes answer the auction screens. No diff has run. |
| `recipe.reagents` | wow-auction-flips/1 | yes | no | yes | no | kb | client>kb>void | reason: no reagent disagreement was found (2,349 recipes compared, 0 disagree); the page still reads the KB, so a flip is provenance and 172 reagent rows name an item the client cannot name. |
| `recipe.required_skill` | wow-auction-flips/1 | partial | no | yes | no | kb | client>kb>void | reason: the KB's `skill_tier` runs about 15 above the real requirement at artisan (`AGENTS.md` pitfall); `SkillLineAbility` can answer; the migration is separate. |

## Pages that name their tier

Every surface in the matrix prints a sentence naming the tier that answered it. The
gate checks that each backticked literal below is still in `wow-site/view.py`; a
renamed section title or a deleted footer line is a red gate, not a cosmetic edit.

| surface | what names the tier today | gap |
|---|---|---|
| `item-page` | the client block's title `From the game client (`, and the footer `Data from the WoW Forever database` with `Built ` + timestamp | the card's own KB numbers carry no per-field tier name; the footer names the database once for the page |
| `item-tooltip` | the footer `Data from the WoW Forever database` | no client tier by design: the tooltip is built from the KB document and must not query the client |
| `quest-page` | `outranks the campaign merge` (client and snapshot footers), `It ranks below the client's cache`, and the footer `Data from the WoW Forever database` | the merge's objective wording is named in a notice only when the client displaced it |
| `npc-page` | `Read model: ` and the footer `Data from the WoW Forever database` | no per-section tier; loot and vendor are KB rows and say so only in the footer |
| `spell-page` | `Read model: ` and the footer `Data from the WoW Forever database` | no per-section tier; the facts, effect and grant rows are KB rows and the footer names the database once for the page |
| `set-page` | `Read model: ` and the footer `Data from the WoW Forever database` | no per-section tier; pieces and thresholds are KB rows and the footer names the database once for the page |
| `search-results` | `Read model: ` and the footer `Data from the WoW Forever database` | a search hit names the read model, not the KB or the client |

The other schema ids in `wow-site/view.py` (`ask-menu`, `chat-page`, `addon-install`,
`thanks-page`, `about-page`, `timeline-page`, the auction screens, `not-found`,
`unavailable`) draw no tiered game-data field: the auction screens own prices that
carry their own snapshot age, and the rest carry prose. They are out of this
document's scope, and rule 3 of the gate does not require a label from them.

## The diff report

Taken 2026-12-04 ET on the host, with the pinned export `1.60.1.71139`, the KB
`wow-forever-db/wow_forever.db`, the read model `wow_read.db`, `quest-facts.json`
and the Forever world dump `TDB_full_world_forever_2026_10_14.sql`. Nothing below
was switched. The format per row is
`field · item/quest id · current value (tier) · ladder value (tier) · agree/differ`.

### Item fields: the ladder changes the tier, not the number

Over the 19,377 ids in both the client export and the KB, every field the client
carries agrees: name, quality, item level, required level, sell price, buy price and
`starts_quest` are **0 disagreements**. Examples:

```
item.item_level · 19019 · 80 (kb) · 80 (client) · agree
item.sell_price · 19019 · 255355 (kb) · 255355 (client) · agree
item.required_level · 19019 · 60 (kb) · 60 (client) · agree
item.starts_quest · 19019 · none (kb) · none (client) · agree
```

The client is the primary source for these fields because it is version-matched, and
the flip is a provenance change. Coverage is asymmetric: 12,634 KB ids have no
client row (89 rows sit in 15 TACT-encrypted chunks that read back zero-filled), and
18,448 of the 19,377 client ids carry an icon.

### Quest prose: the ladder is already answering

`quest-facts.json` holds 4,735 records: 2,557 answered by a dated snapshot, 1,564 by
the server dump, 614 by the installed client. 575 records had a lower-tier value
displaced and kept in `stale`:

```
quest.description · 1472 · "A succubus is a devourer of souls" (server) · "A sayaad is a devourer of souls" (client) · differ
quest.description · 1250 · "Jaina Proudmore" (server) · "Jaina Proudmoore" (client) · differ
quest.completion_text · 994 · "Help Volcor escape the cave" (server) · same text (snapshot) · agree
```

Of the 574 stale descriptions, **508 differ only in `$n`/`$N`** macro capitalisation
and **66 differ substantively**. That is the shape a healthy ladder produces: the
higher tier drawn, the loser recorded, never merged.

### Quest XP: the largest live disagreement

Method: `QuestXP[level][RewardXPDifficulty] × RewardXPMultiplier`, rounded by
`forge-data players::round_quest_xp`, against the merge's `xp`, over the 620 cached
records. 416 agree, 141 differ, 18 have no `QuestXP` row, 45 have no merge row.

```
quest.xp · 3528 · 7900 (kb) · 15400 (client) · differ
quest.xp · 3373 · 2800 (kb) · 5450 (client) · differ
quest.xp · 4201 · 5450 (kb) · 10900 (client) · differ
quest.xp · 2606 · 455 (kb) · 460 (client) · differ
```

Three rows (4126, 4241, 4136) are already corrected from client evidence; one delta
(6624) is accepted and recorded in `quest-xp-exceptions.json`. The page still prints
the merge's value for the rest, which is why `quest.xp` carries a `reason:`.

### Drops: server-owned, mostly a coverage gap

With `creature_loot_template`'s reference rows expanded through
`reference_loot_template`: 1,590,324 server (NPC, item) pairs across 7,778 items and
4,258 creatures; 24,649 KB pairs across 5,273 items and 3,081 NPCs.

```
source.drop · 1245/2589 · "Kogan Forgestone drops Linen Cloth" (kb) · same pair (server) · agree
source.drop · 1985/117 · pair present (kb) · pair present (server) · agree
source.drop · 3098/117 · pair present (kb) · pair present (server) · agree
source.drop · item 7076 · no KB row · drops from the server table (server) · differ
```

3,066 of the KB's 3,081 NPCs exist in the server loot table, 24,587 of 24,649 pairs
match (62 differ, 0.25%), every one of the KB's 5,273 drop items appears in the
server table, and **2,505 server drop items have no KB row**. The ladder's answer
for a drop is the server row; migrating means adding coverage, not correcting values.

### Vendor stock: agreement with a large unindexed remainder

```
source.vendor · 384/2411 · "sold by" (kb) · not in npc_vendor (server) · differ
source.vendor · 151/2946 · no KB row · sold by (server) · differ
```

12,065 of 12,551 KB pairs (96.1%) and 1,726 of 1,751 KB items (98.6%) match
`npc_vendor`; 25 KB-only items and 11,815 vendor items the KB does not index. The
comparison is bounded by the item set the KB carries.

### Quest-only drops: the coverage hole behind the 31.6%

`item_sources` has 2,947 `quest` rows across 2,138 items. Of the 2,837 distinct
quest-objective items the read model records, **897 (31.6%) have any source row**.
The missing rows are quest-only loot rows: the KB builder's `resolve()` discards any
row with `chance < 0`, which is how the server marks "this drops only for the quest"
(card t_bcbc8fbd). Server data owns that field; the builder, not the ladder, is
losing the rows.

### Recipes: no disagreement

`profession_reagent_diff.py --document`: 2,349 recipes compared, 2,349 agree, 0
disagree. 172 of 8,041 reagent rows name an item the client table cannot resolve;
those are KB-only item ids, not a reagent disagreement.

### Spell effects: a measured gap, not a decision

`SpellEffect` has 43,075 rows across 32,136 spells; `db2_spell_effects` has 43,551
across 32,500, with 364 spells only in the KB. No field-level diff has run, so
`item.effects` keeps KB as the answering tier with the gap recorded.

### Spell and set availability: counted, nothing switched

Taken 2026-12-04 ET on the host with the same sources as above. The export's 23
tables carry `SpellName.csv` (32,143 rows, `ID, Name_lang`), `SpellEffect.csv`
(43,075 rows across 32,136 spells, `EffectMechanic` non-zero on 374 of them across
15 values) and `SpellReagents.csv`; there is no `ItemSet`, `ItemSetSpell` or
`Spell` table, so every set cell on the new pages is `no` for the client and so is
every spell cell but the name and the per-effect mechanic. The hotfix overlay
(`TDB_full_hotfixes_forever_2026_10_14.sql`) is thin where it is not empty:
`spell_name` 517 rows, `spell_effect` 30, `spell_category` 1, `spell_cast_times` 1,
and `spell_duration`, `spell_cooldowns`, `item_set`, `item_set_locale` and
`item_set_spell` all 0; the world dump has none of these row sets at all. The KB
answers the rest: `db2_spells` 32,511 rows (32,498 named, 18,034 with a
description, 15,236 with a duration, 2,354 with a cooldown, 2,518 with a level
band, 4,776 with a rank, 2,862 with a dispel type, 1,266 with a mechanic and 2,704
with a category), `db2_item_sets` 545 (all named, 4 with a required skill),
`db2_item_set_spells` 1,505 (1,496 naming their spell) and `db2_spell_effects`
43,551. Nothing was switched: the spell and set pages keep KB as the answering
tier, and the two rows where a higher tier can answer carry the reason.

## What the diff report orders next

1. **Drops and vendor stock from the server dump.** The server owns both fields and
   the KB is a subset (0.25% pair disagreement on drops, 96.1% vendor agreement,
   thousands of missing rows). Build the extractor, then diff per item and per NPC
   before drawing a server answer.
2. **Numeric enums the client already carries**: required level, bind type, slot,
   class, speed, unique. Each is a display change (an id-to-sentence map for
   binding/slot/class, a new client cell for required level), not a data risk; the
   numbers agree.
3. **Quest XP from `QuestXP` × cache.** 141 of 620 cached records disagree with the
   merge. Migrate per record with the correction ledger, never by bulk rewrite.
4. **Quest rewards, reputation and chain for the 620 cached quests.** The client
   answers; the page reads the merge.
5. **Quest-only loot rows in the KB builder.** A defect fix, not a source flip, and
   it unblocks the 63.4% of quest-objective items with no source row.

## What this document forbids

- Using the client for a field it does not carry, especially a drop, a vendor list or
  a spawn. The export has no such table; the empty page that follows looks like
  "no data" rather than "wrong tier".
- Inferring a server-side fact from client prose at runtime. The text is evidence for
  a person running a one-off investigation, not a row.
- Flowing a lower-tier value onto a page because it was easier to read. A lower-tier
  disagreement is a defect; the higher value is drawn and the loser is recorded.
- Writing a new answer surface without a row in the matrix. Rule 1 of the gate reads
  the renderer's document keys and refuses a field that has no tier.

## How this stays true

`python3 testing/precedence_gate.py --self-test` then
`python3 testing/precedence_gate.py`. Three rules, each with a planted defect:

1. **field coverage** — every document key the item, quest, NPC, spell and set
   renderers read is mapped to a matrix field, and every mapped field is a matrix
   row. A new `item.get("...")` with no mapping is red; the module-level field lists
   (`STAT_LABELS`, `SOURCE_SECTIONS`) are read as field surfaces too, and so is a
   `(label, key)` table inside a renderer, because `_spell_facts` reads its timers
   through one.
2. **tier order** — a row whose answering tier ranks below an available tier in its
   own order must carry a `reason:`, and a row whose order deviates from the global
   ladder must carry one too. A silent downgrade is red.
3. **tier label** — every surface in the matrix is a `view.py` schema id, every
   label the page table promises is still in `view.py`, and the answer functions the
   rule-1 scan depends on still exist. A renamed section or a deleted function is
   red.
