# CMaNGOS classic-db — terms

This is the version-controlled copy of the terms. The data it governs lives in the
vendored Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/cmangos/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names this file
because a fresh clone has to be able to read the terms without the vendored pull.

Read from https://github.com/cmangos/classic-db at commit
`22b51464f1625f6ef6275771de1f5466c6f5d19e`, file `Full_DB/ClassicDB_1_12_1_z2815.sql.gz`,
sha256 `4f92db520868ab4e566726f68b5b2e380ae781209beaf22237b4f7f04600d0c0`. `forge data sources`
checks the dump against that hash before using it.

## Licence

GPL-3.0. The upstream `LICENSE.md` (the full GPL v3 text) is kept in this folder, with
`COPYRIGHT.md`, whose statement matters for the content:

- the World of Warcraft material the database carries is Blizzard's, kept by CMaNGOS as
  non-commercial fair-use demo content;
- the GPL-3.0 covers the database as a work; it is not Blizzard granting anything.

Both files were fetched from the pinned commit on 2026-12-04.

## What we take

Facts only, never the dump: creature and gameobject spawn heights and the ground a creature's
movement covers, quest objective counts, transport periods and teleport destinations, creature
templates and faction flags for the hostile-hubs layer, graveyards, training and transit extracts.
The dump stays a build-time cache under `data/sources/cmangos/`; the extracts beside it
(`spawnz.*.json`, `moves.*.json`, `transit.json`, `training.json`, `quest_counts.json`,
`gameobject_facts.json`, `graveyards.json`, `escort_paths.json`) are what the builders read.

Derived numbers reach the guides (a spawn's `z`) and, where the data pack ships facts, credit
"CMaNGOS classic-db, GPL-3.0, used as facts" there.

## Changing this

The pin is `DB_REV` in `rust/crates/forge-data/src/cmangos.rs`. A new dump means a new licence
check, a new sha256 and a new copy of the upstream licence here — never a silent update.
