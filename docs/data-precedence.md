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

The Blizzard Forever API is an additional source, not a general authority tier
in this ladder. For item economics, the Forever item API exposes the same
item-level `purchase_price` and `sell_price` fields as client
`ItemSparse.BuyPrice` and `SellPrice`; neither identifies which NPC stocks an
item. Its static namespace reports build `1.60.1_70399`, older than the pinned
local client build `1.60.1.71139`, so use API-derived static rows only as
cross-checks until the build relationship is reconciled. Preserve each response's
namespace/build and retrieval timestamp. Judge dynamic auction and profile
responses by their scope and freshness contracts. An API miss, older namespace,
or stale cache does not prove Forever lacks the underlying fact.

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

## Absence claims against the census

The ladder is the authority on which tier owns a field;
`wow-sync/databases/polestar/data/sources/client-tables/index.json` is the
authority on what the pinned export holds. A sentence that says the export
lacks a table states a fact about the census, so it carries a citation
`census:<Table>` — the exact table name as the census spells it — and one of
four verdicts. `precedence_gate.py` rule 4 resolves each citation against that
index, and a claim with no citation is a finding rather than a default pass:

- `missing-table`: the client census holds no such table. Naming no table is the
  honest answer only here.
- `zero-rows`: the export holds the table with zero rows. An empty table is not a
  missing one; `absence_gate.py` renders this case beside the missing-table case.
- `holds-unread`: the export holds the table with its census row count and no
  reader reads it. The field is available, not impossible; wiring a reader is a
  migration card, not a sentence in this document.
- `holds-read`: the export holds the table with its census row count and a
  committed page or builder (named in the `reader` column) reads it.

The sentence in the register is the one a page may print. A rewording that
loses the row count, calls a held table absent, or calls an empty table missing
is red by claim name. `client_table_index.py --lookup <table>` answers the same
question for a person. A `no` in the matrix's client column says the site reads
no client row for that field today; the register says what the export holds,
and the ladder keeps the authority over which tier owns the field.

### The claim register

| claim | census | verdict | reader | sentence |
|---|---|---|---|---|
| `item.dps`, `item.damage` | `census:ItemDamageOneHand` | holds-unread | — | the export holds ItemDamageOneHand with 100 rows and no reader reads it |
| `item.damage` ammo variant | `census:ItemDamageAmmo` | holds-unread | — | the export holds ItemDamageAmmo with 1000 rows and no reader reads it |
| `item.armor` quality curve | `census:ItemArmorQuality` | holds-unread | — | the export holds ItemArmorQuality with 100 rows and no reader reads it |
| `item.armor` shield curve | `census:ItemArmorShield` | holds-unread | — | the export holds ItemArmorShield with 100 rows and no reader reads it |
| `item.armor` total curve | `census:ItemArmorTotal` | holds-unread | — | the export holds ItemArmorTotal with 100 rows and no reader reads it |
| `spell.grants`, `set.name`, `set.pieces`, `set.profession`, `set.bonuses` | `census:ItemSet` | holds-unread | — | the export holds ItemSet with 545 rows and no reader reads it |
| `set.bonuses` thresholds | `census:ItemSetSpell` | holds-unread | — | the export holds ItemSetSpell with 1505 rows and no reader reads it |
| spell and set availability prose | `census:Spell` | holds-read | `wow-sync/router/scripts/hotfix_sweep.py` | the export holds Spell with 32143 rows and a reader reads it |
| `quest.objectives` counted rows | `census:QuestObjective` | zero-rows | — | the export holds QuestObjective with zero rows |
| `quest.map_pin` POI blobs | `census:QuestPOI` | missing-table | — | the client census holds no QuestPOI table |
| `item.name` client block (control) | `census:ItemSparse` | holds-read | `wow-sync/router/scripts/client_items.py` | the export holds ItemSparse with 19377 rows and a reader reads it |

The register's row counts are the census's, not the ladder's estimate: the nine
`ItemDamage*` tables are eight with 100 rows and `ItemDamageAmmo` with 1,000.
No reader is wired by this document; a field that matters gets its own card.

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
| `item.repair_cost` | item-page | yes | yes | partial | yes | computed | computed>client>server>kb | floor(DurabilityCosts cost x max_durability x DurabilityQuality[2q+2]): 100 cost rows and 18 quality rows in client build 1.60.1.71139, the formula exact to the copper on five live Forever pages (868, 19019, 19972, 12414, 258882 hand-checked in `testing/fixtures/read-build-durability/expected.json`); max durability is the server extract's 8,163 rows joined onto the read model (#271), the multipliers and class/subclass are the client's, and item level/quality fall back to the KB when the client row lacks them. Every missing input is a named refusal beside the sell price, never `0c`. reason: no single tier holds the number — the bill is computed over client tables and a server extract, so the computed tier answers. |
| `item.buy_price` | item-page, npc-page | yes | yes | yes | no | client+kb | client>server>kb | 0 differ over 19,377; NPC vendor tables print the KB's column. |
| `item.icon` | item-page | yes | no | no | no | client | client>void | 18,448 of 19,377 ids carry an `IconFileDataID`; the icon cache is extracted from the client and keyed by build. A missing PNG is a named placeholder, never art from another item. |
| `item.bonding` | item-page, item-tooltip | yes | partial | yes | no | kb | client>server>kb | reason: the client holds the enum id (`Bonding` 1 = binds when picked up); wow-site has no id-to-sentence map, so the KB's sentence answers. |
| `item.unique` | item-page, item-tooltip | yes | no | yes | no | kb | client>kb>void | reason: `MaxCount` answers it in the export, but no client read is wired for this field on the card; the KB's flag answers. Measure agreement before flipping. |
| `item.slot` | item-page, item-tooltip, search-results | yes | partial | yes | no | kb | client>server>kb | reason: `InventoryType` is numeric and the slot sentence is the KB's. Same map gap as bonding. |
| `item.class` | item-page, item-tooltip, search-results | yes | partial | yes | no | kb | client>server>kb | reason: `Item.csv` carries `ClassID`/`SubclassID`; the names on the page are KB text and no ClassID map exists in wow-site. |
| `item.speed` | item-page, item-tooltip | yes | no | yes | no | kb | client>kb>void | reason: `ItemDelay` answers the delay in ms (1900 = 1.90); the page reads the KB's speed column. |
| `item.dps` | item-page, item-tooltip | partial | no | yes | yes | kb | computed>client>kb | reason: DPS needs the damage range, and `census:ItemDamageOneHand` is one of the nine ItemDamage tables the export holds with rows but no reader reads, so the computed tier cannot run on client rows yet. The KB marks its own estimate with `dps_approx`. |
| `item.damage` | item-page, item-tooltip | no | no | yes | yes | kb | computed>kb | reason: `census:ItemDamageOneHand`, `census:ItemDamageAmmo` and their seven siblings are held by the export with rows and no reader reads them; the KB's min/max answers. |
| `item.armor` | item-page, item-tooltip | no | no | yes | yes | kb | computed>kb | reason: `census:ItemArmorQuality`, `census:ItemArmorShield` and `census:ItemArmorTotal` are held by the export with 100 rows each and no reader reads them; the KB's armor answers. |
| `item.stats` | item-page, item-tooltip | partial | no | yes | yes | kb | computed>client>kb | reason: `ItemSparse` carries the stat slots (`StatModifier_bonusStat_N`) but no bonus amounts; the amounts are curve-derived and the curves are not exported. The KB's columns answer. |
| `item.effects` | item-page, item-tooltip | yes | no | yes | no | kb | client>kb>void | reason: `SpellEffect` has 43,075 rows across 32,136 spells; `db2_spell_effects` has 43,551 across 32,500 (364 spells only in the KB). The page reads the KB; no field-level diff has run, so flipping is a separate card. |
| `item.model` | item-page | yes | no | no | no | client | client>void | `ItemAppearance`/`ItemModifiedAppearance`; the same-model block is client-only and says how many ids it could not link. |
| `item.set` | — | yes | no | yes | no | void | client>kb>void | reason: `ItemSet` is an id in the export and a sentence in the KB; no page draws either today. |
| `spell.name` | spell-page, search-results | yes | partial | yes | no | kb | client>server>kb | `SpellName.csv` carries `ID, Name_lang` and names 32,143 spells on `1.60.1.71139`; `db2_spells` names 32,498 of 32,511 rows, and the hotfix overlay's `spell_name` names 517. The page reads the KB. reason: no name diff has run, so the flip is a provenance card. |
| `spell.subtext` | spell-page, search-results | no | no | yes | no | kb | kb>void | The pinned export carries `SpellName.csv` with `ID, Name_lang` only, so the rank line is the KB's `db2_spells.subtext` (4,776 rows carry one). |
| `spell.category` | spell-page, search-results | no | no | yes | no | kb | kb>void | `SpellName` has no category column; `census:Spell` is held by the export with 32,143 rows and the hotfix sweep reads it, but no page draws a spell category from it; the hotfix overlay's `spell_category` holds 1 row. The KB's `category_name` answers (2,704 rows). |
| `spell.description` | spell-page | no | no | yes | no | kb | kb>void | `SpellName` carries two columns, and neither the world dump nor the hotfix overlay has a `spell`/`spell_template` row set. 18,034 of 32,511 KB rows carry a description; the page fills the client's own template markers (`$d`, `$sN`, a referenced spell's duration or effect points, `$@spelldesc<id>`) from the same KB rows it already reads, names in words every construct no row answers, and never scales one to a caster or writes a generated summary. |
| `spell.level_band` | spell-page | no | no | yes | no | kb | kb>void | `base_level`/`max_level` are `db2_spells` columns (2,518 rows carry a base level); no client or server table in this build carries the spell level band. |
| `spell.duration` | spell-page | no | no | yes | no | kb | kb>void | 15,236 KB rows carry `duration_ms`; the hotfix overlay's `spell_duration` holds 0 rows and the world dump has none, and `SpellName` carries no timer. |
| `spell.cooldown` | spell-page | no | no | yes | no | kb | kb>void | 2,354 KB rows carry `cooldown_ms`; the hotfix overlay's `spell_cooldowns` holds 0 rows and the world dump has none. |
| `spell.dispel` | spell-page | no | no | yes | no | kb | kb>void | 2,862 KB rows carry `dispel`; no client table in the export and no server row set carries it. |
| `spell.mechanic` | spell-page | partial | no | yes | no | kb | client>kb>void | reason: `SpellEffect.EffectMechanic` is non-zero on 374 of 43,075 effect rows (15 distinct values) and is a per-effect column, not the spell row's; the page prints `db2_spells.mechanic` (1,266 rows). |
| `spell.effects` | spell-page | yes | partial | yes | no | kb | client>server>kb | reason: `SpellEffect` has 43,075 rows across 32,136 spells and `db2_spell_effects` 43,551; the hotfix overlay's `spell_effect` holds 30 rows. The page reads the KB; no effect-level diff has run. |
| `spell.grants` | spell-page | no | no | yes | no | kb | kb>void | `census:ItemSet` holds 545 rows and `census:ItemSetSpell` 1,505, with no reader for either; the hotfix overlay's `item_set`/`item_set_spell` hold 0 rows and the world dump has none. The 1,505 `db2_item_set_spells` rows answer. |
| `spell.references` | spell-page | no | no | yes | no | kb | kb>void | The spells a description's template names by id (`$25771d`, `$@spelldesc<id>`): their `duration_ms`, `description` and effect `base_points` come from the same `db2_spells`/`db2_spell_effects` rows the page already reads; neither the client export nor the world dump carries a resolved template. |
| `set.name` | set-page, search-results | no | no | yes | no | kb | kb>void | `census:ItemSet` holds 545 rows and no reader reads it, and the server's `item_set` holds 0 rows; all 545 `db2_item_sets` rows are named. |
| `set.pieces` | set-page, search-results | no | no | yes | no | kb | kb>void | `census:ItemSet` holds 545 rows and no reader reads it and the server's is empty; the piece list is `db2_item_sets.item_ids_json`, joined to the KB for each piece's name, quality, item level and slot. |
| `set.profession` | set-page, search-results | no | no | yes | no | kb | kb>void | Same export and server gap; `required_skill`/`required_skill_rank` name a `db2_skill_lines` row, and 4 of 545 sets carry a skill. |
| `set.bonuses` | set-page | no | no | yes | no | kb | kb>void | `census:ItemSetSpell` holds 1,505 rows and no reader reads it, and the server has 0 rows; the 1,505 `db2_item_set_spells` threshold rows answer, and 1,496 name their spell (the rest print the spell id). |
| `item.wowhead` | item-page, item-tooltip | no | no | yes | no | kb | kb>void | A URL the KB records; no client table carries it. |
| `item.source_summary` | item-page | no | yes | yes | yes | kb | server>kb | reason: the summary is composed from `item_sources`, which the KB builds from loot tables; the server owns the facts behind it (see `source.drop`). |
| `source.drop` | item-page, npc-page | no | yes | yes | no | kb | server>kb>void | reason: the flip's indexing work landed on card #231: `loot_vendor_diff.py --export` writes `index.json` beside the diff document, indexing every server drop pair — the 1,565,737 the KB never held included — with the chance drawn by its group semantics, the KB's displaced percentages (1,526 pairs) kept in `stale`, and the `QuestRequired`, count and comment columns recorded per row. Measured 2026-12-06, re-measured 2026-12-12 on the same pin: 24,587 of the KB's 24,649 pairs (99.75%) exist in the dump after reference expansion, 62 are KB-only. The page still draws the KB's rows until the read model consumes the index. |
| `source.chance` | item-page, npc-page | no | yes | yes | no | kb | server>kb>void | reason: the 2026-12-06 re-measurement ran the chance diff: 8,831 KB chances equal a server row, 15,696 are the KB's own arithmetic (`creature chance / rows in the reference group`, 14,230 reproduce exactly), 60 agree with nothing. Card #231's index draws the server's chance with those group semantics and keeps each displaced KB percentage in `stale`; the page still draws the KB's number until the read model consumes the index. |
| `source.vendor` | item-page, npc-page | no | yes | yes | no | kb | server>kb>void | reason: card #231's index carries every `npc_vendor` row — the 38,349 server pairs the KB never indexed included — with the `maxcount` (1,709 rows), `incrtime` (1,676) and `ExtendedCost` (17,640) columns the KB has no counterpart for, beside `type`. Measured 2026-12-06: 12,065 of 12,551 KB pairs (96.13%) exist in `npc_vendor`, 486 are KB-only. The page still draws the KB's rows until the read model consumes the index. |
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
| `quest.objectives` | quest-page | partial | yes | yes | no | kb | server>kb>void | reason: the cache carries objective prose for 614 records; `census:QuestObjective` is held by the export with zero rows, so it answers no counted row. The merge's counted rows answer. |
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
| `quest.map_pin` | — | partial | yes | yes | no | void | server>kb>client>void | reason: `census:QuestPOI` is not a table in the census; its blobs and points are `QuestPOIBlob` (57 rows) and `QuestPOIPoint` (121), so the client is thin; the pfQuest store holds pins; no page draws a map. |
| `npc.name` | npc-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: `Creature` carries names; the page reads `r_npcs`. No name diff has run. |
| `npc.level` | npc-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: not wired; KB detail answers. |
| `npc.classification` | npc-page | yes | partial | partial | yes | computed | client>computed>kb | reason: computed from the KB's detail and the loot count; the client's creature cache carries rank. |
| `npc.faction` | npc-page, search-results | yes | yes | yes | no | kb | client>server>kb | reason: not wired; KB detail answers. |
| `npc.friendly_to` | npc-page | no | partial | yes | no | kb | server>kb>void | reason: the KB's own classification; server faction templates exist but are not extracted. |
| `npc.zone` | npc-page | partial | yes | yes | no | kb | server>client>kb | reason: no spawn extraction on the site side; the KB's zone text answers. |
| `npc.title` | npc-page | yes | yes | yes | no | kb | client>server>kb | reason: `Creature` subname; not wired. |
| `npc.quests` | npc-page | partial | yes | yes | no | kb | server>kb>void | reason: the giver join is a name match on the read model, and the page says so when several NPCs share a name; the listed role, level and zone are the merge's. |
| `npc.spawn` | npc-page | no | yes | no | no | server | server>void | reason: the pinned Forever dump `TDB_full_world_forever_2026_10_14.sql` (sha256 `3357f624…76d341`) owns the spawn table — its `creature` table measures 79,422 rows over 7,950 creature ids and 39 maps, against 10,118 `npcs` rows — and the map surface (`t_0396ed2d`, `t_1a2c6248`) now renders it: `npc-page` draws the Map row from the host cache's pin state (the chart linked only when one was built for this creature, the not-built reason named otherwise), while positions themselves draw on the map page. The cmangos `classicdb` 1.12 pin (`22b51464`) feeds the leveling planner only and answers no Forever spawn question. |
| `npc.repair` | npc-page | no | yes | no | no | server | server>void | reason: the pinned Forever dump `TDB_full_world_forever_2026_10_14.sql` (sha256 `3357f624…76d341`) owns `creature_template.npcflag` — the UNIT_NPC_FLAG bitmask (vendor 0x80, repairer 0x1000). The KB `npcs`/`db2_creatures` rows carry no npcflag column, so the page prints the repair answer only from dump evidence recorded against this pin (queried 2026-12-07: NPC 1287 Marda Weller, npcflag 4224 = 0x1080), and otherwise prints the explicit unknown naming the searched KB columns/tables. |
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

The drops, chance and vendor-stock half was re-measured from the same dump on
2026-12-06 by a committed extractor rather than by hand; that half is under "What
the dump holds" below, and its numbers replace the four paragraphs it replaced.
The rest of this section is the 2026-12-04 measurement and has not been re-run.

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

### What the dump holds

Measured 2026-12-06 ET on the host by `wow-sync/router/scripts/loot_vendor_diff.py
--document`, reading `TDB_full_world_forever_2026_10_14.sql` (sha256
`3357f62451dcdef27123243c83c76a1a2e3251cf730aea01abf2f7f3d776d341`, whose own build
line reads `TrinityCore TDB 1210.26091 + all sql/updates + sql/custom`) against
`item_sources`. Nothing was switched.

| table | rows |
|---|---|
| `creature_loot_template` | 230,893 |
| `reference_loot_template` | 9,976 |
| `npc_vendor` | 50,775 |
| `creature` | 79,422 |

`creature_loot_template` holds 202,588 item rows and 28,305 reference rows; the
references expand through 621 entries to 1,388,954 item rows, so the dump answers
**1,590,324 (NPC, item) pairs** across 7,778 items and 4,275 creatures. Nineteen
reference rows point at another reference and are named, not expanded.

The extractor is committed with a fixture of a few rows per table
(`testing/fixtures/loot-vendor/`) and a hand-written expectation, so its
expansion runs in CI without the 600 MB dump; the numbers below come from the real
dump, which is the only thing that can answer this question. An `--export` run
writes the same document under `wow-sync/databases/server-loot/`, in a directory
keyed by the dump's stem and sha256 and gitignored: reproducible from the dump in
one command, never carried in a checkout. The same run writes `index.json` beside
it — the flip's indexed rows (card #231): every server drop pair by item and by
NPC with the chance drawn by its group semantics, the KB's displaced percentages
kept in `stale`, the quest-only, count and comment columns recorded, and every
vendor pair with its stock columns. `--check` byte-compares the index as well as
the document.

### Drops: the pairs agree, the coverage does not

| family | measured |
|---|---|
| KB pairs | 24,649 |
| server pairs | 1,590,324 |
| agree | 24,587 (99.75% of the KB's pairs) |
| KB-only pairs | 62, over 40 items and 16 NPCs |
| server-only pairs | 1,565,737, over 4,951 items and 4,211 NPCs |
| KB NPCs found in the loot table | 3,066 of 3,081 (99.5%) |
| KB drop items found in the loot table | 5,273 of 5,273 (100.0%) |
| server drop items with no KB row | 2,505 |
| KB aggregate world-drop rows (no NPC) | 4,002 |

```
source.drop · 720/3 · "Brawler Gloves / Flesh Eater" · no KB row · pair present (server) · differ
source.drop · 884/3 · "Ghoul Rib / Flesh Eater" · no KB row · pair present (server) · differ
source.drop · 3671/5776 · "Lifeless Skull / Evolving Ectoplasm (Red)" · pair present (kb), chance 24.880 · no server row · differ
source.drop · 13046/6109 · "Blanchard's Stout / Azuregos" · pair present (kb), chance 10.000 · no server row · differ
```

Fifteen KB NPCs have no pair in the loot table at all (314, 412, 572, 583, 643,
698, …), and the KB's 4,002 world-drop rows are one aggregate per item ("19
creatures"), which no server pair can match. The ladder's answer for a drop is the
server row; migrating means indexing 1.57 million pairs the KB never had, not
correcting the 62 — card #231 landed that indexing: the 2026-12-12 re-export
indexes 1,591,542 rows over the same 1,590,324 pairs, 7,778 items and 4,275
creatures, with 1,526 pairs carrying the KB's displaced percentage in `stale`.

### Chance: copied for one agreeing pair in three, derived for the rest

| chance family | pairs |
|---|---|
| KB chance equals a server row | 8,831 |
| KB chance is the group divided by its rows | 15,696, of which 14,230 reproduce `creature chance / rows in the group` exactly |
| neither | 60 |
| KB chance absent | 0 |

```
source.chance · 887/3 · "Pound of Flesh / Flesh Eater" · 10.210 (kb) · 10.21 (server) · agree
source.chance · 789/616 · "Stout Battlehammer / Chatter" · 1.293 (kb) · reference 30064 group 1: 100 over 59 rows (server) · derived
source.chance · 2624/2718 · "?" · 0.450 (kb) · 90 (server) · differ
```

A reference row's `Chance` is the group's share, so the per-item chance is the
creature row's chance divided by the rows in that reference group. The KB computed
that number rather than copying a column, which is why the `source.chance` row's
note used to be wrong. Card #231 landed the fix the note owed: the flip's index
draws the server's `Chance` with those group semantics and keeps the KB's derived
percentage in `stale` wherever it agrees with neither a server row nor a group
derivation, the way the quest facts keep a displaced description.

### Fields the KB has no column for

| field | server rows | KB column |
|---|---|---|
| `QuestRequired` | 2,770 rows, 2,766 pairs, of which 3 are in the KB's drop rows | none |
| `MinCount`/`MaxCount` | 4,989 rows where they are not 1/1 | none |
| `Comment` | 240,869 rows | none |

The upstream comment is the dump's own provenance: `VMaNGOS 1.12` on 236,928 rows,
`quest item of the creature query (drop not seen in the sniffs)` on 386, the
Captain Truman copy note on 122, and sniff counts (`sniff: 1 of 2 kills`, and 20
more wordings) on the rest. A flip that moves only the pair list would leave all
three unrecorded; card #231's index records all three per row — the quest-only
flag, the count where it is not 1/1, and the comment — beside the vendor side's
`maxcount`, `incrtime` and `ExtendedCost`.

### Vendor stock: agreement on the KB's own rows, a large unindexed rest

| family | measured |
|---|---|
| KB pairs | 12,551 |
| server pairs | 50,414 |
| agree | 12,065 (96.13% of the KB's pairs) |
| KB-only pairs | 486, over 311 items and 100 NPCs |
| server-only pairs | 38,349, over 12,529 items and 2,321 NPCs |
| KB NPCs found in `npc_vendor` | 906 of 913 (99.2%) |
| KB vendor items found in `npc_vendor` | 1,726 of 1,751 (98.6%) |
| server vendor items with no KB row | 11,816 |
| `maxcount` set | 1,709 rows |
| `incrtime` set | 1,676 rows |
| `ExtendedCost` set | 17,640 rows |

```
source.vendor · 2411/384 · "sold by" · sold by (kb) · not in npc_vendor (server) · differ
source.vendor · 2946/151 · "sold by" · no KB row · sold by (server) · differ
```

The comparison is bounded by the item set the KB carries: it indexes 1,751 vendor
items against the dump's 13,542, and it has no stock column at all.

### Quest-only drops: the coverage hole behind the 31.6%

`item_sources` has 2,947 `quest` rows across 2,138 items. Of the 2,837 distinct
quest-objective items the read model records, **897 (31.6%) have any source row**;
that count was measured 2026-12-04 and is not re-measured here.

The marker for quest-only loot in this dump is `QuestRequired`, not a negative
chance: `creature_loot_template` carries no negative `Chance` at all, and 2,770
rows (2,766 pairs) carry the flag, of which **3** appear in the KB's drop rows.
Server data owns the field and the KB has no column for it, so the builder drops
quest-only loot wholesale (card t_bcbc8fbd).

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
15 values) and `SpellReagents.csv`; `census:ItemSet`, `census:ItemSetSpell` and
`census:Spell` are also held by the census (545, 1,505 and 32,143 rows) but no
page draws their rows, so every set cell on the new pages is `no` for the client
and so is every spell cell but the name and the per-effect mechanic. The hotfix
overlay (`TDB_full_hotfixes_forever_2026_10_14.sql`) is thin where it is not empty:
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

1. **Drops and vendor stock from the server dump — the index has landed.**
   Card #231 carried the flip's indexing work: `loot_vendor_diff.py --export`
   writes `index.json` beside the diff document, indexing every server drop pair
   the KB never held (1,590,324 over 7,778 items and 4,275 creatures) and every
   `npc_vendor` row (50,775), with the chance drawn by its group semantics, the
   displaced KB percentages (1,526 pairs) in `stale`, and the quest-only, count,
   comment and stock columns recorded. What remains is the read model consuming
   the index — the page still draws the KB's rows — and correcting the KB-only
   pairs the diff counts (62 drop, 486 vendor), which are builder defects, not
   indexing work.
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
`python3 testing/precedence_gate.py`. Four rules, each with a planted defect:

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
4. **census-backed absence** — every `census:<Table>` citation in the claim
   register is resolved against `client-tables/index.json`: missing table, zero
   rows, rows present but unread, and rows present and read are four verdicts with
   four sentences. One planted contradiction per verdict, a wrong sentence and an
   uncited claim turn `--self-test` red by name. An absence claim in the ladder
   with no citation is a finding, not a default pass.
