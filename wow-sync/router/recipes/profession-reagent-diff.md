# recipe: diff profession reagents against the client's spell tables

The profession database (`wow_forever.db`) carries `recipes` and
`recipe_reagents`: spell id, profession, output, and the items a craft consumes.
Its builder fills the reagent chain from a DB2 export of the same client tables,
fetched from wago.tools. This recipe is how that claim is checked instead of
assumed: export `SpellReagents` from the installed client and count the
agreement.

The tool is `wow-sync/router/scripts/profession_reagent_diff.py`. It reads the
build-keyed client tables under
`wow-sync/databases/polestar/data/sources/client-tables/<build>/`, diffs them
against `wow_forever.db` and `verified_recipes.db`, and prints reagent names
through `client_items` (ItemSparse) rather than repeating the database's own
`item_name`, which is the column under test.

```bash
cd /home/ian/notthott
python3 wow-sync/router/scripts/profession_reagent_diff.py --wago \
  --report /tmp/reagent-diff.md                 # summary + markdown report
python3 wow-sync/router/scripts/profession_reagent_diff.py --document   # JSON contract
```

Exit codes: 0 the chains agree, 1 a divergence was found, 3 the client tables
cannot be read, 2 anything else. A divergence is reported, never written back.

`--export` re-reads the tables from the client first. `forge` needs the WoWDBDefs
checkout, which wow-sync does not vendor:

```bash
python3 wow-sync/router/scripts/profession_reagent_diff.py --export --wago \
  --forge ../wow-leveling/router/polestar/polestar/rust/target/release/forge \
  --defs ../wow-leveling/router/polestar/polestar/data/sources/wowdbdefs
```

## What build 1.60.1.71139 actually carries

`forge gamedata list` reports 1,162 tables for `wowf 1.60.1.71139`. The command
needs `--defs`; without it forge exits 1 with `no WoWDBDefs checkout`, so the
bare form in a task description is not the form that runs.

The chain is all there:

| table | rows | what it gives |
|---|---|---|
| `SpellReagents` | 3,299 | `SpellID`, eight `Reagent` ids and `ReagentCount` slots |
| `SpellReagentsCurrency` | 0 | the currency half exists in the schema, and this build spends no currencies |
| `SpellName` | 32,143 | spell id -> name |
| `SpellEffect` | 43,075 | effect 24 carries the created item and count |
| `SkillLine` | 154 | skill line id -> profession display name |
| `SkillLineAbility` | 7,846 | spell -> skill line, trivial ranks, category |
| `TradeSkillItem` | 3,242 | item id -> item level for the trade-skill UI |
| `TradeSkillCategory` | 216 | category tree, including the `(PROTOTYPE)` rows |
| `CraftingReagent*`, `ModifiedCraftingReagent*` | — | retail-style quality/reagent classes, unused by classic recipes |

This build's `SpellReagents` layout is `ID, SpellID, Reagent[8],
ReagentCount[8], ReagentReCraftCount[8], ReagentSource[8]`. Every row has
`ReagentSource = 0` and `ReagentReCraftCount = 0`: no reagent source classes and
no recraft values, so a chain is just item plus count, up to eight slots.

Four BLTE sections of `SpellReagents` want TACT keys this install does not have:
38 records are skipped by the export and the affected chunks are left
zero-filled. None of them is a recipe — every one of the 2,349 database recipes
has a readable client row — but their reagent chains are not evidence of absence.

## Measured diff, 2026-12-04

| outcome | recipes |
|---|---|
| agree (same items, same counts) | 2,349 |
| disagree | 0 |
| client has no row for the recipe's spell | 0 |
| compared | 2,349 |
| reagent rows compared | 8,041 |

The other half of the chain agrees too: the crafted output (`output_item_id`,
`output_count` from `SpellEffect` effect 24) matches on 2,349 of 2,349 recipes.
The five Wowhead-sourced recipes in `verified_recipes.db` agree on 5 of 5.

Reagent names line up where the item table can speak: 7,869 of 8,041 rows carry
an `item_name` identical to the client's `ItemSparse` name, and none disagrees.
The remaining 172 rows (22 item ids, e.g. 211422, 220688, 234003) have a NULL
`item_name` in the database as well. Neither source names them, and the tool
prints `unresolved (client)` rather than borrowing a name.

## Where the client has more than the database

925 client spells carry reagents but no recipe row, and each has a reason:

| why | spells |
|---|---|
| no `SkillLineAbility` row (class spells, quest spells, summons) | 552 |
| named profession, creates no item (effect 54 and friends) | 372 |
| `Test` skill line | 1 |
| **a craft that passes the builder's tests and is still missing** | **0** |

The last row is the one that matters. The recipe index keeps a spell only when it
creates an item and its `SkillLineAbility` names a skill line; the client has no
craft that meets both tests and is absent from the database.

The 372 split by profession: Enchanting 180, Engraving 119, Engineering tinkers
3, Cooking 1, and the rest are class skill lines (Demonology summon spells,
Arcane teleports, Restoration reincarnations). Enchanting's 82 item-producing
crafts (wands, oils, rods) are in the database; the 180 missing ones are
enchant scrolls, which apply an effect and create no item. Engraving is the
exception worth naming: a Forever profession with 119 reagent-bearing crafts,
352 `SkillLineAbility` rows and a `db2_skill_lines` entry, and zero recipe rows,
because every one of its crafts is enchant-style. The recipe index cannot see it
by construction.

## The mirror is not a second opinion

The builder's wago.tools export for this build holds 3,319 spells. It contains
20 spells the local export cannot read (the encrypted sections), and none of them
is a database recipe. On the 3,299 spells both have, every reagent and count is
identical. So the diff above is not comparing two independent sources: it proves
the mirror the database is built from reproduces the installed client's own
table, which is the useful claim when the build has no client to ask.

## Wiring

`wow-sync/router/scripts/wow_kb_refresh.py` runs the diff after every recipe
index rebuild and records `client_reagent_agree`, `client_reagent_disagree` and
`client_reagent_client_missing` in the provenance counts, plus one report line:

```
client reagents: 2349/2349 agree, 0 disagree, 0 client has no row
```

A host without client tables gets `client reagents: skipped (client tables not
readable on this host)`, never a green pass. The refresh does not correct
anything: the diff is a report, and a future divergence is a finding about the
database or the mirror, not a licence to overwrite either.

The database build keeps reading the mirror rather than the client because the
KB refresh has to run on hosts that do not have a 49 GB client install. The
client check is what makes that choice safe, and it is cheap: the full diff runs
in under two seconds once the CSVs are on disk.

Tests: `python3 wow-sync/router/scripts/test_profession_reagent_diff.py` (clean
pair, changed count, missing client row, unknown reagent name, extras buckets,
report rendering, named refusal, clean and divergent exit codes).
