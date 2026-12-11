# dungeon-plan — params in, ranked plan out

A parameterised dungeon planner for WoW: Forever. Give it a character and a
dungeon-set rule in `params.json`; get back XP per run, XP per hour, and expected
gear value per slot for every instance the rule selects. Stdlib Python, no build
step, no model, no network at request time, deterministic (same inputs → same
bytes). Every number traces to a key in `params.json`, and every key carries a
`source` string.

Home: `wow-leveling/router/dungeon-plan/`. The card (`t_ba07a0d2`) proposed this
home; `wow-leveling/router/scripts/` is the existing scripts directory, but this
is a module with its own params, CLI, gate and docs page, so it sits beside the
scripts rather than inside them. Nothing else in the tree was restructured.

## Run

```bash
cd /home/ian/notthott
python3 wow-leveling/router/dungeon-plan/dungeon_plan.py            # text plan
python3 wow-leveling/router/dungeon-plan/dungeon_plan.py --json     # full document
python3 wow-leveling/router/dungeon-plan/dungeon_plan.py \
    --params <another-params.json> --json                          # any character
python3 wow-leveling/router/dungeon-plan/gate.py                   # contract gate
python3 wow-leveling/router/dungeon-plan/gate.py --self-test       # planted defects
```

Exit codes: `0` plan printed, `2` usage, `3` a named refusal on stderr
(`unreadable_source`, `talents_unreadable`, `no_dungeons`,
`unknown_weights_row`, `client_table_unreadable`, …). A missing or unreadable
required source refuses by name; no remembered value is substituted. Paths in
params are relative to `NOTTHOTT_HOME` (default: the repo root derived from the
script's own location), or `~`-expanded, or absolute.

Legs, in order: **XP** (`xp_per_run`, `xp_per_hour`, `xp_to_next`,
`needed_to_max`), **loot EV** (`loot_ev_per_slot` in gold from the item DB's
`sell_price_copper`), **weights** (`weighted_ev_per_slot` from
`weights(class, spec, level, talents)` applied to item stats, plus
`upgrade_ev_per_slot` against the equipped item's weighted score). The ranking
is `xp_per_hour` desc, then `loot_ev_gold`, then `weighted_ev`; ties break by map
id. `weights()` takes talents even though the shipped `SpecData.lua` table
ignores them: `weights.implementation` can switch to `spec_data_talent_deltas`,
which applies `weights.talent_deltas` per rank. The talent ranks themselves come
from the addon dump's `talents` block (`trees[].points`, `nodes[].rank`) and are
reported with a digest, so a changed talent point changes the answer document.

By default `loot.ev_enabled=false` (the owner's declared-gap decision, comment
630): where the `loot EV g` / `weighted` columns and their totals used to print,
the CLI prints the gap text `no live-realm sample; rates are VMaNGOS-derived and
unverified`, and every dump-derived figure carries a provenance label
(`dump_id`, `dump_date=2026-10-14`, `unverified against live realm`). The model
still computes the numbers; they are opt-in via that flag.

## The `weighted` figure

`weighted` (JSON `weighted_ev` / `weighted_ev_per_slot`, the opt-in `weighted`
column) is a **stat-weighted item expectation in weight points — not gold, and
not XP**. For one dungeon:

    weighted_ev = Σ_items expected_occurrences(item) × stat_score(item.stats, weights.stat_map, W)

where `W = weights(class, spec, level, talents)` is the `SpecData.lua` band row
and `stat_score` maps each stat to its `WEIGHT_BANDS` alias and sums
`amount × weight` (see `weights.stat_map`). `weighted_ev_per_slot` is the same
sum bucketed by `items.slot`; `upgrade_ev_per_slot` subtracts the equipped
item's score (`loot.upgrade_vs_equipped`).

`expected_occurrences` comes from the dump's `Chance` / `GroupId` / `MinCount` /
`MaxCount` rolls — a percentage with no live-realm denominator. Per the owner's
decision on this card, `loot.ev_enabled=false` by default renders every loot
expectation as a declared gap with its reason instead of a number; the
`weighted` figure is only printed when that flag is on. `weighted` is **not** a
composite of XP and gold.

## Inputs read at run time

| input | source |
|---|---|
| character class/race/level/spec/dump key | `params.json` keys, sourced in the armory identity and `SpecData.lua` |
| talent ranks | `sources.talents_dump` → `HermesAddonDB.characters[key].talents`, bounded Lua table-literal reader (no `eval`/`compile`) |
| gear item ids | `sources.armory` → `gear` (STATE-CONTRACT.md); equipped stats set the upgrade baseline |
| `GroupFinderActivity` (`MinLevel`, `MaxLevelSuggestion`, `MaxPlayers`) | `forge gamedata export --table GroupFinderActivity --defs … --wow …` (build 1.60.1.71139) |
| `LevelExperience` | `forge gamedata export --table LevelExperience …` |
| entrance coordinates | `sources.entrances` (codex `entrances.json`, keyed by `instance`) |
| spawns, mob levels, rank, XP modifier | `sources.world_dump`: `creature.map`, `creature_classic_level`, `creature_template` |
| loot | `sources.world_dump`: `creature_loot_template`, `reference_loot_template` (`GroupId`, `Chance`, `MinCount`, `MaxCount`, `QuestRequired`, `LootMode`, `ItemType`) |
| item slot, sell price, stats | `sources.item_db` (`wow_forever.db` `items` table) |
| spec weights | `sources.spec_data` (`Gear.WEIGHT_BANDS[CLASS][spec][band upTo level]`) |
| travel | `sources.travel_inns` hub `wx/wy`, `sources.ui_map_assignment` region bounds, codex x/y, polestar sim speed/detour params |
| fallbacks | pfQuest percentages in `sources.item_kb_fallback`, **only** when `loot.use_fallback` is true (default false) |

## Acceptance 2: this turn's numbers, reproduced

Exact commands (run from `/home/ian/notthott`; `--params` copies are the shipped
`params.json` with only the named key changed):

```bash
python3 wow-leveling/router/dungeon-plan/dungeon_plan.py
# character: Mage Human level 58 (arcane) talents 51 spent
# level curve: xp_to_next=202,300 needed_to_60=412,100
# dungeon set: floor=52 top=60 max_players=5; 3,490 spawn rows
# total: xp per full clear of the set = 411,507
```

| card's number | computed | how |
|---|---|---|
| 3,490 spawns across maps 230/229/289/329/429 | **3,490** (`230:1094, 229:620, 289:419, 329:494, 429:863`) | `creature` rows grouped by `map`, filtered by the client's `GroupFinderActivity` floor/top/max-players rule plus an entrance and spawn rows |
| 412,100 needed to reach 60 | **412,100** | client `LevelExperience`: 202,300 (58→59) + 209,800 (59→60) |
| 409k–477k XP per member for a full clear at 58 | **411,507 – 478,336** | `group_rate=0.28`, `elite_multiplier=2`, `mob_level_rule=min`, `ExperienceModifier`, `xp.elite_rule=classification` (411,507) and `=all` (478,336, the upper bracket) |
| 266k–310k at a 65% clear | **267,479 – 310,919** | `dungeon_set.clear_fraction_default=0.65` with the same two elite rules |

The upper bracket is the elite assumption: `xp.elite_rule=all` prices every spawn
as an elite; `xp.elite_rule=classification` uses
`creature_template.Classification >= 1`. The band matches the card's
thousand-rounded figures to 0.6% / 0.3% (full clear) and 0.6% / 0.3% (65%
clear) under the documented defaults, and each end is reachable by changing one
params key rather than any code — so neither the card's numbers nor the model is
contradicted. The remaining difference is the mob-level rule (`level_min` of
`creature_classic_level`) and the elite bracket; both are listed as assumed in
the parameter table with what would settle them.

Verification commands for the bracket:

```bash
python3 ... --params <params with xp.elite_rule="all">                    # 478,336
python3 ... --params <params with dungeon_set.clear_fraction_default=0.65> # 267,479
python3 ... --params <both changes>                                        # 310,919
```

The group rate is `0.28` (Classic `1.4/5`,
`polestar/tools/lib/sim/params.js:75`) and the kill formula is
`polestar/rust/crates/forge-sim/src/xp.rs mob_xp` with the Forever
below-player base — where `wow-sync/router/scripts/gps/xp_estimate.py` differs
(`round()` vs `js_round`), `xp.rs` wins, as the card's inventory comment
requires. Its constants are reused where they agree; nothing is duplicated in
code that lives in params.

## Acceptance 3: another character, no code edit

The same `dungeon_plan.py`, with only a params diff (a level-40 Orc Hunter using
the `Say-6796` talents block and Say Vandelay's armory as its gear source —
illustrative only, that character is level 1 in the tree):

```diff
- "character.class": "Mage",        + "character.class": "Hunter",
- "character.race": "Human",        + "character.race": "Orc",
- "character.level": 58,            + "character.level": 40,
- "character.spec": "arcane",       + "character.spec": "marksmanship",
- "character.dump_key": "Douglas-6796", + "character.dump_key": "Say-6796",
- "sources.armory": "wow-character/douglas-falcon/…",
+ "sources.armory": "wow-character/say-vandelay/wow-armory-say-vandelay.json",
- "dungeon_set.floor": 52,          + "dungeon_set.floor": 20,
```

```text
character: Hunter Orc level 40 (marksmanship) talents 0 spent
level curve: xp_to_next=90,700 needed_to_60=2,930,300
weights: HUNTER/marksmanship upTo=49
dungeon set: floor=20 top=60 max_players=5; 6,756 spawn rows
```

Nine ranked dungeons instead of five (Blackrock Depths, Dire Maul, Lower
Blackrock Spire, Maraudon, Stratholme, Sunken Temple, Zul'Farrak, Scholomance,
Uldaman), different `xp_per_run`, different weights row, different equipped-gear
baseline. `gate.py`'s `character-switch` case runs exactly this comparison and
refuses if the character, level curve, weights, dungeon-set floor or spawn rows
do not move.

## Acceptance 4: the gate

```
python3 wow-leveling/router/dungeon-plan/gate.py
ok   sources
ok   character-switch
ok   no-hardcoded-level
ok   docs
ok   ev-default-off
ok   dump-provenance
ok   weighted-defined
PASS 7 cases: sources, character-switch, no-hardcoded-level, docs, ev-default-off, dump-provenance, weighted-defined

python3 wow-leveling/router/dungeon-plan/gate.py --self-test
ok   planted source-less key: sources: param 'xp.group_rate' has no source
ok   planted hard-coded level: no-hardcoded-level: hardcoded-level.py:1132: LEVEL = 58
ok   planted EV column prints with ev_enabled=false: ev-default-off: an EV column/total still prints ('loot EV g') with loot.ev_enabled=false
ok   planted dump-derived figure without provenance: dump-provenance: dump-derived figure without dump_id=, dump_date=2026-10-14, unverified against live realm
ok   planted undefined weighted composite: weighted-defined: planner emits a `weighted` composite but README does not define its formula
self-test: 13/13 checks passed; 5 planted defects died
```

`--self-test` plants a source-less params key, a `LEVEL = 58` assignment and one
defect per comment-632 regression (an EV column with `ev_enabled=false`, a
dump-derived figure without the provenance label, an undefined `weighted`
composite) in throwaway copies, requires each case to fail on them, and requires
the clean controls to pass. `no-hardcoded-level` is an AST scan like
`wow-auction/router/scripts/no_hardcode.py`; `character-switch` is behavioural;
`docs` checks that every params key has a row with a kind and a settlement note.

## Provenance labels

The world dump is `TDB_full_world_forever_2026_10_14.sql` (TrinityCore `TDB_`
prefix, dated 2026-10-14), while the client is build `1.60.1.71139` from
December. **Every spawn count and loot rate derived from it is labelled
`unverified against live realm`**: it is evidence about an emulator's
reconstruction, not a Blizzard realm export (see card `t_df8290ff`, Probe 1).
`dump_id`, `dump_date=2026-10-14` and the label above are printed on the CLI's
`provenance:` line, appended to every dump-derived figure (spawn counts, xp/run,
xp/hour, totals and, when enabled, the loot columns), and carried in the plan's
top-level `provenance` block for `--json`. They are derived from
`sources.world_dump`'s own filename, so they move with the dump param. The
client tables are read through `forge`, which reports the build on stdout. No
output carries a clock, a random order, or an unordered set.

## Parameters

One row per `params.json` key: `measured` (read from a named source), `derived`
(computed from a documented rule), or `assumed` (a choice with no measurement
yet). The last column says what would settle the assumed ones; the gate checks
that a params key without a source fails.

| key | kind | value | source | what would settle it |
|---|---|---|---|---|
| `character.class` | measured | Mage | wow-character/douglas-falcon/wow-armory-douglas-falcon.json identity.class (STATE-CONTRACT.md); card t_ba07a0d2 | n/a — read from the named source; settle by re-exporting that source |
| `character.dump_key` | measured | Douglas-6796 | addon dump HermesAddon-57.lua HermesAddonDB.characters key matching Douglas Falcon | n/a — read from the named source; settle by re-exporting that source |
| `character.level` | measured | 58 | wow-character/douglas-falcon/wow-armory-douglas-falcon.json identity.level (STATE-CONTRACT.md); 32/16/3 in identity.specsByPoints | n/a — read from the named source; settle by re-exporting that source |
| `character.race` | measured | Human | wow-character/douglas-falcon/wow-armory-douglas-falcon.json identity.race (STATE-CONTRACT.md) | n/a — read from the named source; settle by re-exporting that source |
| `character.spec` | measured | arcane | addon/Polestar/Gear/SpecData.lua Gear.WEIGHT_BANDS.MAGE spec keys; identity.specsByPoints[0].name = Arcane at 32 points | n/a — read from the named source; settle by re-exporting that source |
| `dungeon_set.clear_fraction_default` | assumed | 1.0 | card t_ba07a0d2: clear fraction is a per-dungeon parameter, default 1.0, to be replaced by measured values | Measured clear fractions from players' recordings (the card asks for these) |
| `dungeon_set.clear_fractions` | assumed | {} | card t_ba07a0d2: per-dungeon clear fraction overrides keyed by instance map; empty means every map uses the default | Measured clear fractions per map from players' recordings |
| `dungeon_set.floor` | measured | 52 | card t_ba07a0d2: the client's LFG floor at 52; filter on GroupFinderActivity.MinLevel | n/a — read from the named source; settle by re-exporting that source |
| `dungeon_set.max_players` | measured | 5 | client GroupFinderActivity.MaxPlayers; polestar tools/lib/sim/params.js:75 partyShare comment names a 5-player group | n/a — read from the named source; settle by re-exporting that source |
| `dungeon_set.require_entrance` | assumed | true | card t_ba07a0d2: entrance coordinates from polestar/data/codex/entrances.json; an activity with no entrance cannot be travelled to | A codex entrance for every selected activity; settle by extending entrances.json |
| `dungeon_set.require_spawns` | assumed | true | card t_ba07a0d2: kill counts are spawn rows per instance map from the world dump; a map with none cannot be priced | Spawn rows for every selected activity's map; settle with a newer world dump |
| `dungeon_set.top` | measured | 60 | client GroupFinderActivity.MaxLevelSuggestion ceiling; MAX_LEVEL from forge-sim/src/xp.rs | n/a — read from the named source; settle by re-exporting that source |
| `kill.level_table` | measured | creature_classic_level | world dump creature_classic_level (entry, level_min, level_max): 'Classic 1.60 fixed vanilla creature levels' | n/a — read from the named source; settle by re-exporting that source |
| `kill.spawn_table` | measured | creature | card t_ba07a0d2: spawn rows per instance map from the world dump (creature, creature_classic_level, creature_template); creature.map is the instance … | n/a — read from the named source; settle by re-exporting that source |
| `kill.template_table` | measured | creature_template | world dump creature_template (entry, Classification, ExperienceModifier) | n/a — read from the named source; settle by re-exporting that source |
| `loot.copper_per_gold` | assumed | 10000 | WoW currency convention: 100 silver = 1 gold, 100 copper = 1 silver; item_db sell_price_copper is copper | The client's currency display; conventional, settle from ItemSparse SellPrice |
| `loot.count_rule` | assumed | mean | world dump *_loot_template.MinCount/MaxCount; expectation of a uniform count in [MinCount, MaxCount] is their mean | Recorded stack sizes from drops; a uniform [MinCount,MaxCount] mean is an assumption |
| `loot.creature_table` | measured | creature_loot_template | card t_ba07a0d2: creature_loot_template from the world dump | n/a — read from the named source; settle by re-exporting that source |
| `loot.ev_enabled` | assumed | false | card t_ba07a0d2 comment 632 + comment 630 owner decision: drop rates are a declared gap, not a modelled number; loot EV/weighted columns are default-off and render the gap text instead | A live-realm drop sample with a denominator (n); until one exists the flag stays false and the gap text renders |
| `loot.fallback_path` | assumed | drops.npc | wow-leveling/router/polestar/polestar/data/forever/items.json key; only read when loot.use_fallback is true | The item KB schema; settle by reading data/forever/items.json |
| `loot.group_chance_cap` | assumed | 100 | TrinityCore loot template: Chance is a percentage; a GroupId>0 group's roll probability is min(sum(Chance), 100)/100 | Server loot generator behaviour for a group whose chances sum above 100 |
| `loot.include_quest_required` | assumed | false | card t_ba07a0d2: honour QuestRequired; a run without the quest cannot take a quest-only drop | The character's active quest log at run time |
| `loot.loot_mode` | assumed | 1 | world dump *_loot_template.LootMode default 1; only rows whose bitmask includes this mode count | The server's loot mode for the run (normal/heroic flags) |
| `loot.reference_depth` | assumed | 3 | bounded resolution of ItemType=1 reference chains; no cycle may be counted twice (README.md assumption) | A full reference-chain walk on this dump; no cycle has been observed |
| `loot.reference_table` | measured | reference_loot_template | card t_ba07a0d2: reference_loot_template from the world dump | n/a — read from the named source; settle by re-exporting that source |
| `loot.upgrade_vs_equipped` | assumed | true | card t_ba07a0d2: expected gear value per slot; the armory gear ids name the equipped item whose weighted score is the baseline | The character's equipped stats at run time (armory dumps carry them) |
| `loot.use_fallback` | assumed | false | card t_ba07a0d2: pfQuest percentages in the polestar item KB are a fallback, never the default | A pfQuest percentage for an in-scope creature with no loot-template rows |
| `run.high_level_anchor` | assumed | 55 | polestar tools/lib/sim/evaluate.js:716 runMin interpolation span 40 = 55 - 15 | The same timed clears, fitted rather than assumed |
| `run.instances_per_hour_cap` | assumed | 5 | card t_ba07a0d2: the 5-instances-per-hour cap sets a 12-minute floor per run (60 / 5) | A client/server measurement of the instance cap; 5/hour is the card's stated cap |
| `run.low_level_anchor` | assumed | 15 | polestar tools/lib/sim/evaluate.js:716 runMin interpolation anchor (mid - 15) / 40 | The same timed clears, fitted rather than assumed |
| `run.minutes_high` | assumed | 60 | polestar tools/lib/sim/params.js:72 dungeonRunHigh 'minutes per dungeon clear at dungeon level 55' | Timed level-55 dungeon clears in recordings |
| `run.minutes_low` | assumed | 35 | polestar tools/lib/sim/params.js:71 dungeonRunLow 'minutes per dungeon clear at dungeon level 15' | Timed low-level dungeon clears in recordings |
| `sources.armory` | assumed | wow-character/douglas-falcon/wow-armory-douglas-falcon.json | card t_ba07a0d2: wow-character/<slug>/wow-armory-<slug>.json; STATE-CONTRACT.md gear section | The character's own armory snapshot (STATE-CONTRACT.md) |
| `sources.client_command` | measured | forge gamedata export | installed client DB2 at build 1.60.1.71139, read through forge gamedata export (wow-sync/router/recipes/client-data-mining.md); no network | n/a — read from the named source; settle by re-exporting that source |
| `sources.entrances` | measured | wow-leveling/router/polestar/polestar/data/codex/entrances.json | card t_ba07a0d2: polestar/data/codex/entrances.json; each entry names its own source | n/a — read from the named source; settle by re-exporting that source |
| `sources.item_db` | assumed | wow-sync/databases/recipes/wow-forever-db/wow_forever.db | docs/data.md knowledge-base row; items table carries slot, sell_price_copper and per-stat columns | A refreshed knowledge base; the dump's own item stats would be a cross-check |
| `sources.item_kb_fallback` | assumed | wow-leveling/router/polestar/polestar/data/forever/items.json | pfQuest percentages in items.json drops.npc; FALLBACK ONLY, never the default (loot.use_fallback) | A pfQuest refresh; only read when loot.use_fallback is true |
| `sources.sim_params` | measured | wow-leveling/router/polestar/polestar/tools/lib/sim/params.js | polestar sim params, transcribed into this file by line: runSpeed:14 mountLevel:15 mountMul:16 detour0:17 dungeonRunLow:71 dungeonRunHigh:72 dungeonF… | n/a — read from the named source; settle by re-exporting that source |
| `sources.spec_data` | measured | wow-leveling/router/polestar/polestar/addon/Polestar/Gear/SpecData.lua | card t_ba07a0d2: shipped addon/Polestar/Gear/SpecData.lua (generated by forge data gear); header names Weights.lua and wowsims | n/a — read from the named source; settle by re-exporting that source |
| `sources.talents_dump` | assumed | ~/.hermes/attachments/HermesAddon-57.lua | card t_ba07a0d2: the addon dump's talents block; HermesAddon-57.lua carries Douglas-6796 at 32/16/3 with nodes[].rank | The dump the character actually came from; a different character needs its own dump key/file |
| `sources.travel_inns` | assumed | wow-leveling/router/polestar/polestar/data/forever/travel.json | polestar data/forever/travel.json inns[]: location, wx, wy, map, x, y; header names the client builds behind it | The polestar travel build; a recorded hub point would replace the inn |
| `sources.ui_map_assignment` | assumed | wow-sync/databases/polestar/data/sources/client-tables/1.60.1.71139/UiMapAssignment.csv | client export for build 1.60.1.71139, UiMapAssignment.csv Region_0..Region_5 bounds; testing/fixtures/client-build/README.md | The UiMapAssignment export for the pinned client build |
| `sources.world_dump` | measured | wow-sync/databases/server-loot/_dumps/TDB_full_world_forever_2026_10_14.sql | card t_ba07a0d2; wow-sync/databases/server-loot/_dumps (TDB 1210.26091 + forever updates, dump dated 2026-10-14) | n/a — read from the named source; settle by re-exporting that source |
| `sources.wow_client` | assumed | wow-client | wow-client/.build.info (product wowf, build 1.60.1.71139); client_table_index.py defaults() names the same directory | The installed client build; a new build means a new export, never an in-place edit |
| `sources.wowdbdefs` | assumed | wow-leveling/router/polestar/polestar/data/sources/wowdbdefs | vendored wowdev/WoWDBDefs checkout used by forge gamedata export --defs; client_table_index.py defaults() names the same path | The WoWDBDefs commit pinned by the client build |
| `travel.detour_factor` | measured | 1.35 | polestar tools/lib/sim/params.js:17 detour0 'walking detour factor, Eastern Kingdoms (path / straight line)' | n/a — read from the named source; settle by re-exporting that source |
| `travel.form_up_minutes` | assumed | 15 | polestar tools/lib/sim/params.js:73 dungeonFormUp 'minutes to form a group and reach the instance portal' | Measured LFG form-up times from players' recordings |
| `travel.hub` | assumed | Stormwind City | polestar data/forever/travel.json inns[] location Stormwind City (wx -8867.8, wy 673.9); Alliance default hub, an assumption | A recorded hearth/inn point for the character, or a hub chosen per plan |
| `travel.mount_level` | measured | 40 | polestar tools/lib/sim/params.js:15 mountLevel 'level the mount is bought' | n/a — read from the named source; settle by re-exporting that source |
| `travel.mount_multiplier` | measured | 1.6 | polestar tools/lib/sim/params.js:16 mountMul 'mounted speed multiplier' | n/a — read from the named source; settle by re-exporting that source |
| `travel.run_speed_yards_per_second` | measured | 7 | polestar tools/lib/sim/params.js:14 runSpeed 'run speed, yd/s' | n/a — read from the named source; settle by re-exporting that source |
| `travel.y_axis_inverted` | assumed | true | assumed uiMap convention: map Y percent grows downward while world Y grows upward; README.md says what would settle it | One recorded in-game walk from a codex entrance compared with its UiMapAssignment region |
| `weights.armory_stat_map` | assumed | {"Agility": ["agi"], "Armor": ["armor"], "Attack Power": ["ap"], "Intellect": ["int"], "Mana Regeneration per… | wow-character/douglas-falcon/wow-armory-douglas-falcon.json gear[*].stats labels mapped to the same WEIGHT_BANDS keys; STATE-CONTRACT.md gear section | The armory stat labels actually present in a dump, cross-checked against the addon scanner |
| `weights.implementation` | assumed | spec_data | card t_ba07a0d2: default implementation reads the shipped SpecData.lua row for the spec and level band; 'spec_data_talent_deltas' applies weights.tal… | A computed weights model with a talent term, swapped in without changing callers |
| `weights.slot_map` | assumed | {"back": "Back", "chest": "Chest", "finger2": "Finger", "foot": "Feet", "hand": "Hands", "head": "Head", "leg… | STATE-CONTRACT.md gear slot keys mapped to wow_forever.db items.slot (InventoryType names); an assumption for weapon hands, README.md says what would… | InventoryType per equipped item; the weapon-hand choice is the loose one |
| `weights.stat_map` | assumed | {"agility": ["agi"], "armor": ["armor"], "attack_power": ["ap"], "block": ["block"], "block_value": ["blockVa… | wow_forever.db items columns mapped to addon/Polestar/Gear/SpecData.lua WEIGHT_BANDS weights keys; aliases tried in order, first present wins (README… | The addon's stat scanner / a validated column-to-weight-key crosswalk |
| `weights.talent_deltas` | assumed | {} | card t_ba07a0d2: today's SpecData table ignores talents; this hook is for a computed model, keyed by dump talents.nodes[].name with a per-rank weight… | A calibrated per-talent weight model; empty today because SpecData ignores talents |
| `xp.elite_classification_min` | measured | 1 | wow-sync/router/scripts/gps/xp_estimate.py DB.mob_rank docstring: 1=elite,2=rare elite,3=boss -> elite x2 | n/a — read from the named source; settle by re-exporting that source |
| `xp.elite_multiplier` | measured | 2.0 | polestar/rust/crates/forge-sim/src/xp.rs mob_xp: js_round(v) * if elite { 2.0 } else { 1.0 } | n/a — read from the named source; settle by re-exporting that source |
| `xp.elite_rule` | assumed | classification | world dump creature_template.Classification (0 normal, 1 elite, 2 rare elite, 3 boss, 4 rare); 'all' is the card's upper bracket | A measured elite flag per spawn (client creature cache or sniffs); 'all' is the card's upper bracket |
| `xp.experience_modifier_column` | measured | ExperienceModifier | world dump creature_template.ExperienceModifier column (CREATE TABLE creature_template); card t_ba07a0d2 | n/a — read from the named source; settle by re-exporting that source |
| `xp.forever_base` | measured | true | polestar/rust/crates/forge-sim/src/xp.rs mob_xp forever branch: a mob below the player uses (mob*5+45) as its base | n/a — read from the named source; settle by re-exporting that source |
| `xp.grey_level_rule` | measured | xp.rs grey_level | polestar/rust/crates/forge-sim/src/xp.rs grey_level(l); card t_ba07a0d2 grey rule parameter | n/a — read from the named source; settle by re-exporting that source |
| `xp.group_rate` | derived | 0.28 | polestar tools/lib/sim/params.js:75 partyShare 'share of solo kill XP each of 5 party members gets (Classic: 1.4 / 5)' | n/a — computed from the named rule; settles with its inputs |
| `xp.level_curve_table` | measured | LevelExperience | card t_ba07a0d2: level curve from the client's LevelExperience export (58->59 202300; 59->60 209800) | n/a — read from the named source; settle by re-exporting that source |
| `xp.max_level` | measured | 60 | polestar/rust/crates/forge-sim/src/xp.rs MAX_LEVEL; LevelExperience row 60 ends the level curve | n/a — read from the named source; settle by re-exporting that source |
| `xp.mob_level_rule` | assumed | min | world dump creature_classic_level.level_min / level_max; min is the conservative bound, an assumption (README.md) | Player recordings of mob levels on these maps (or the dump's ContentTuning rows); then replace min with a measured level distribution |
| `xp.round` | measured | js_round | polestar/rust/crates/forge-sim/src/xp.rs forge_core::js_round(v) (half up); wins over xp_estimate.py's round() | n/a — read from the named source; settle by re-exporting that source |
| `xp.zero_diff_table` | derived | {"11": 7, "15": 8, "19": 9, "29": 11, "39": 12, "44": 13, "49": 14, "54": 15, "59": 16, "7": 5, "9": 6, "inf"… | polestar/rust/crates/forge-sim/src/xp.rs zero_diff(l) upper-bound table; inf is the l > 59 case | n/a — computed from the named rule; settles with its inputs |

## Gaps and trade-offs

- **Not registered in CI.** `testing/gates.py` is a frozen registry and
  `.github/workflows/ci.yml` / `docs/intent/ci-rebuild/ruleset.json` are a signed
  set; adding a lane would edit signed payloads and fail
  `testing/signed_set_check.py`. The gate is a host-run module gate, invoked by
  the commands above. Wiring it into CI is a ruleset decision for Hermes/Ian.
- **The model is host-data-bound.** A fresh clone has no 616 MB dump, no client
  install and no `wow_forever.db`; the planner refuses by name instead of
  computing from a fixture. Nothing in the module writes to those trees.
- **Travel is straight-line.** Hub world coords → entrance world coords (via
  `UiMapAssignment` bounds) × detour factor ÷ mounted run speed, plus polestar's
  form-up minutes. No flight paths or zone routing; the codex entrance is the
  walk-in point only. LFG has no summon/teleport, so travel is in the XP/hour
  denominator. The 5/hour cap derives a 12-minute run floor.
- **Talents.** The shipped `SpecData.lua` bands ignore talents; the signature
  accepts them, the digest reports them, and `weights.talent_deltas` +
  `weights.implementation=spec_data_talent_deltas` is the swap-in hook. No
  invented talent coefficients ship.
- **pfQuest fallback** is implemented (`loot.use_fallback`) for creature entries
  with no loot-template rows; at this dump/KB pair, 54 in-scope entries have no
  template rows and none of them has a pfQuest percentage, so it changes no
  number today. It is off by default as the card requires.
- **Clear fractions** default to 1.0 with an empty per-map override map; they
  are the card's "to be replaced by measured values" inputs.
