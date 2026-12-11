# Data coverage: what answers each question, and what does not

The site answers 29 intents and the question corpus groups 63 real visitor
questions into 7 families. "Do we have the data for this?" used to be answered
from memory, which is how a page can ship over a table nobody read, and how a
missing fact can hide behind the word "gap".

This page answers it by lookup. Two halves:

- **What the client holds.** `index.json` (beside the pinned build's exports) is
  a committed index of every table in the installed client: name, fileDataID,
  row count and the export's column names. `wow-sync/router/scripts/client_table_index.py`
  rebuilds it, byte-identically, from the same client and the same WoWDBDefs
  checkout.
- **What answers each question.** The tables below map every `ask.py` intent and
  every corpus family to the tables and columns that answer it, or record
  `no data` with the reason. `testing/coverage_gate.py` fails when an intent or
  family has neither, and when a named table or column is not in the index.

## Asking the index

```bash
python3 wow-sync/router/scripts/client_table_index.py --lookup ItemSet
python3 wow-sync/router/scripts/client_table_index.py --lookup ItemSparse.ItemLevel
python3 wow-sync/router/scripts/client_table_index.py --lookup QuestObjective
```

`--lookup` exits 0 for a table or column the client holds, 1 with the reason when
it does not, and 2 when there is no index to read. A column answer is
`table.column`: the table is the client's own, the column is the export's header.

## What the index says about this build

| field | value | where it comes from |
|---|---|---|
| client | `wowf` 1.60.1.71139 | the first line `forge gamedata list` prints |
| tables | 1,160 indexed, 1 refused | `forge gamedata list` names 1,161 |
| rows | 1,960,903 across the indexed tables | the export's own per-table count |
| empty tables | 543 have a header and no rows | the export's count, not an inference |
| forge | 0.2.0 (`a6f9c4a6f`) | `forge --version` |
| WoWDBDefs | `2ee177f` | the checkout's `HEAD`, when it is a git clone |

The one table without a record is `ExteriorComponentGroup` (fileDataID 7280847):
the client's file has three stored fields where the pinned definitions describe
two, so `forge` refuses to decode it and reports the file holds 0 records. It is
recorded in the index's `failures` map with that refusal, not dropped, and not
guessed at. Every other table — including the 543 empty ones — carries its name,
row count and columns.

The index is a host tool: the client and the WoWDBDefs checkout are both too
large to commit and are absent from a fresh clone, so `--check` rebuilds from the
parts cache the sweep leaves behind and byte-compares, while CI runs the coverage
gate over the committed `index.json` alone.

## Intents

One row per `Intent` in `wow-site/ask.py`, in the order the manifest ships them.
`source` names the tree that actually answers the page today. `client tables /
columns` names the client tables the page reads — `mapped` — or records `no data`
with the reason in `note`. A mapped row may still carry a note, because a page
can read the client and get most of its answer elsewhere.

| id | source | client tables / columns | verdict | note |
|---|---|---|---|---|
| chat | session | no data | no data | The transcript is the visitor's own conversation history. No dataset answers it and the client holds nothing about it. |
| search | read-model | no data | no data | The ask door and `/go?q={q}` reuse the closed intent list. Entity cues resolve names with read-model SQL (exact, prefix, then search ranking); zero or tied best rows go to search with the entity term kept, never a silently chosen id. Unmatched or ambiguous intent lines go to `/search?q={q}`. Search queries the knowledge-base read model. The client holds item, spell and set names but this path reads none of them. |
| item | client + knowledge-base | `ItemSparse.ID`, `ItemSparse.Display_lang`, `ItemSparse.OverallQualityID`, `ItemSparse.ItemLevel`, `ItemSparse.InventoryType`, `ItemSparse.Stackable`, `ItemSparse.AllowableClass`, `ItemSparse.SellPrice`, `ItemSparse.BuyPrice`, `Item.ID`, `Item.ClassID`, `Item.SubclassID`, `Item.IconFileDataID`, `ItemModifiedAppearance.ItemID`, `ItemModifiedAppearance.ItemAppearanceID`, `ItemModifiedAppearance.OrderIndex`, `ItemAppearance.ID`, `ItemAppearance.ItemDisplayInfoID` | mapped | The KB supplies the name, source rows and links; the client supplies quality, item level, prices, the icon and the shared-model join. |
| item_model | client | `ItemModifiedAppearance.ItemID`, `ItemModifiedAppearance.ItemAppearanceID`, `ItemModifiedAppearance.OrderIndex`, `ItemAppearance.ItemDisplayInfoID`, `ItemDisplayInfo.ID`, `ItemDisplayInfo.ModelResourcesID_0`, `ItemDisplayInfo.ModelMaterialResourcesID_0`, `ModelFileData.ModelResourcesID`, `ModelFileData.FileDataID`, `TextureFileData.MaterialResourcesID`, `TextureFileData.FileDataID` | mapped | The display id is the client's, through the same appearance join the item page already draws. `lab/models/backfill.py` resolves the M2, its skin and its textures offline into the gitignored render cache, and the page reads those bytes plus the manifest's provenance — never the client install at request time. |
| item_tooltip | knowledge-base | no data | no data | The hover card is built from the read model and the KB row only; it does not read the client's item tables. |
| item_set | knowledge-base | no data | no data | The page says the KB has no item-set table. The client's `ItemSet` holds 545 rows with `Name_lang` and `ItemID_0`..`ItemID_16`, so an item-set page is buildable from client data. |
| spell | knowledge-base | no data | no data | Spell pages answer from the KB. The client holds `SpellName` (32,143 rows), `Spell` and `SpellEffect` (43,075) and the page reads none of them. |
| repair_cost | client + read model | `DurabilityCosts.ID`, `DurabilityQuality.ID`, `DurabilityQuality.Data`, `ItemSparse.ID`, `ItemSparse.ItemLevel`, `Item.ClassID`, `Item.SubclassID` | mapped | The bill is the client's own formula: item level and subclass pick the `DurabilityCosts` row's weapon/armor subclass cost cells, `DurabilityQuality.Data[2q+2]` the quality multiplier, and `max_durability` is the read model's CMaNGOS extract join (#271), which is not a client table. |
| quest | knowledge-base + quest-pack | no data | no data | Quests come from the KB and the Forever quest pack. The client's `QuestV2` carries 6,614 id/theme rows, and `QuestObjective` exists with 0 rows, so objectives are not buildable from the client. |
| npc | knowledge-base | no data | no data | NPCs come from the KB. The client's `Creature` table holds 179 name, title and display-id rows and the page does not read it. |
| npc_model | client + world dump | `CreatureDisplayInfo.ID`, `CreatureDisplayInfo.ModelID`, `CreatureDisplayInfo.TextureVariationFileDataID_0`, `ModelFileData.ModelResourcesID`, `ModelFileData.FileDataID`, `TextureFileData.MaterialResourcesID`, `TextureFileData.FileDataID` | mapped | The creature-to-display hop is the pinned world dump's `creature_template_model` table — server data the client never carries. The display row, model file and texture pages are the client's, rendered offline into the same gitignored cache the item page reads. |
| npc_map | world dump + map cache | `UiMap.ID`, `UiMap.Name_lang`, `UiMap.ParentUiMapID`, `UiMapAssignment.UiMapID`, `UiMapAssignment.MapID`, `UiMapAssignment.UiMin_0`, `UiMapAssignment.UiMin_1`, `UiMapAssignment.UiMax_0`, `UiMapAssignment.UiMax_1` | mapped | The page reads the read model for the NPC's name and the map cache for the chart and pins. The offline builder reads the client tables above for zone names, parents and world rectangles; the spawn coordinates themselves are server data (the pinned Forever dump), which the client never holds. |
| leveling | route-model | no data | no data | The planner reads the vendored polestar route model. The client carries no route or guide table. |
| turnins | route-model + quest-pack | no data | no data | Turn-in locations are the quest pack's. The client has no quest-giver coordinate table. |
| open_quests | route-model + character-state | no data | no data | The open-quest list is the route model's, filtered by the imported character state. |
| drafted_guide | route-model + character-state | no data | no data | The guide is drafted from the route model and the character's own completed quests. |
| auction_plan | auction-snapshot + knowledge-base | no data | no data | Prices are the Blizzard auction snapshot, recipes and items the KB. Neither is a client table. |
| auction_report | auction-snapshot | no data | no data | The report restates the plan and the snapshot it stood on. |
| recipe_flips | auction-snapshot + knowledge-base | no data | no data | Margins are snapshot prices joined to KB recipes. The client's `SpellReagents` holds reagent ids but not costs, so it cannot answer a margin. |
| profession_gold | auction-snapshot + knowledge-base | no data | no data | The answer is priced data over the KB's recipe index. |
| flip_scan | auction-snapshot | no data | no data | A scan of the auction snapshot; no client table is read. |
| vendor_watch | auction-snapshot + vendor price file | no data | no data | Vendor prices come from the dated vendor file and the KB; the client's `ItemSparse.SellPrice` is what a vendor pays, not what one charges. |
| addon_install | prose | no data | no data | Fixed prose and the addon release archive. No dataset answers it. |
| timeline | client | `Item.ID`, `ItemSparse.ID`, `ItemSparse.Display_lang`, `QuestXP.ID`, `SpellEffect.ID`, `SpellName.ID`, `SpellName.Name_lang`, `SpellReagents.ID` | mapped | Two pinned builds are diffed table by table; a row is named by `ID`, and the two text tables are named by their display column. |
| talents | client | `Talent.ID`, `Talent.TabID`, `Talent.TierID`, `Talent.ColumnIndex`, `Talent.SpellID`, `TalentTab.ID`, `TalentTab.Name_lang`, `ChrClasses.ID`, `ChrClasses.Name_lang`, `Spell.ID`, `SpellName.ID`, `SpellName.Name_lang`, `SpellEffect.ID`, `SpellEffect.Effect`, `NumTalentsAtLevel.ID`, `NumTalentsAtLevel.NumberOfTalents` | mapped | The client tables are read at build time into the module's committed data; the page reads that. |
| about | prose | no data | no data | One page of fixed prose from the site's own content. |
| thanks | prose | no data | no data | Credits are a committed list; nothing is looked up. |
| how | prose + code | no data | no data | The page describes the pipeline the code runs; it reads no dataset of its own. |
| prove | capability receipts | no data | no data | The page reads the committed construction receipts (`wow-site/data/receipts.json`, projected from `wow-site/CAPABILITIES.md` and `docs/design-system.md`), not game data. The client holds nothing about how a page is assembled, and the page claims construction only, never an individual game value. |
| gaps | gap ledger | no data | no data | The page reads the committed gap mirror and the board, not a client table. |
| stats | read-model | no data | no data | Counts live from the read model at its `read_model_meta.built_at` stamp: totals over `r_items`, `r_quests`, `r_npcs`, `r_spells`, `r_sets`, plus `r_items.quality`, `r_items.item_class`, `r_items.sell_price_copper`, `r_items.starts_quest` coverage and `r_sets.profession`; no client table is read. |
| roadmap | prose + board | no data | no data | The roadmap is the capability matrix and the board's card states. |
| pulse | loop record | no data | no data | The loop's own record of what it answered and refused. |
| dump_upload | addon-dump | no data | no data | The upload is the visitor's addon dump; the client is not read to parse it. |
| character | character-state | no data | no data | Professions, reputations and the quest log come from the addon dump and the armory snapshot. The client holds no character state. |

## Corpus families

The corpus (`testing/fixtures/question-corpus/questions.json`) files 63 real
visitor questions under seven families. The family is the question's subject, not
its route: `A10` sits in `route` because it asks about leveling and its own
recorded intent is `refuse`.

| id | source | client tables / columns | verdict | note |
|---|---|---|---|---|
| route | route-model + quest-pack | no data | no data | Twelve questions about where to level next. The answer is the polestar route model and the quest pack; the client holds no route, guide or level band. |
| item-source | knowledge-base + client | `ItemSparse.ID`, `ItemSparse.Display_lang`, `ItemSparse.OverallQualityID`, `ItemSparse.ItemLevel`, `ItemSparse.SellPrice`, `Item.ID`, `Item.IconFileDataID` | mapped | The item page's stats are the client's; where an item drops, who vendors it and which quest rewards it are KB rows. |
| quest-chain | quest-pack + knowledge-base | no data | no data | Chain membership, prerequisites and start NPCs are the quest pack's. `QuestV2` carries only an id and a theme; `QuestObjective` is empty in this build. |
| economy | auction-snapshot + knowledge-base | no data | no data | Seven of nine are gold questions answered by prices; one is a recipe-tier question. None is a client fact. |
| state | server rules | no data | no data | This family is the corpus's refusal bucket: respec costs, pet levels, drop rates and layering are server behaviour. Neither the client nor the KB carries them, and the site answers with a refusal rather than a guess. |
| profession | auction-snapshot + knowledge-base | no data | no data | Recipe margins and profession picks. The client's `SkillLine`, `SkillLineAbility` and `SpellReagents` name professions, spells and reagents, but prices and tier advice are not client facts. |
| character | character-state | no data | no data | What a player has done or can afford is the imported character state, not a client table. |

## Keeping this page true

`testing/coverage_gate.py` reads the intent table out of `wow-site/ask.py` and
the families out of the corpus, then this page:

- an intent or family with no row fails `missing-row`;
- a row whose verdict is neither `mapped` nor `no data` fails `unknown-verdict`;
- `mapped` with no table, or `no data` with no reason, fails `unrecorded`;
- a table or column the index does not hold fails `unknown-table` /
  `unknown-column`;
- a row naming something `ask.py` or the corpus no longer has fails `stale-row`.

`--self-test` plants each of those and requires it to turn red. The reasons are
the point: `no data` is a recorded state, and "we do not have a table for this"
is a different answer from "nobody wrote the row down".
