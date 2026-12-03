# Changelog

All notable changes to the WoW Forever assistant toolchain are recorded here.

The toolchain version is separate from the addon's own TOC version. Toolchain
`0.1` ships addon `0.21.4`; toolchain `0.2` ships addon `0.23.1`; toolchain
`0.3` ships the same addon `0.23.1`.

## [Unreleased]

### Added

- `char_guide.py --exclude-zone ZONE` (repeatable, comma-tolerant, case and
  apostrophe folded): drop a zone from the level-ordered chain and report the
  open quests and exact quest XP the plan will not cover. `--exclude-hard`
  keeps that accounting in `evidence.exclusions.forfeit` (`quest_xp: null`)
  and drops the warning. An unknown zone refuses `unknown_zone` with the known
  zones listed; excluding every guide refuses `nothing_to_plan`.
- `char_guide.py --self-test`: exclusion checks for name folding, ordering,
  relink, dangling links and forfeit math, wired into CI.
- `quest_endpoints.py --sweep`: classifies every quest in the pack by how its
  turn-in resolves and names the 1,192 of 5,849 resolvable quests (20.4%) that
  are handed in outside the zone they are granted in. `--write-fixture`
  regenerates the CI slice from the current pack.
- `quest_endpoints.py --self-test` now gates the class, not one instance: 30
  sampled trap quests from a self-contained fixture
  (`testing/fixtures/turnin-traps/`), a negative control that reinstates the
  zone-fallback and fails, a no-spawn case that must resolve to null rather
  than the quest zone, a determinism check for multi-zone NPCs, and a recipe
  lint that fails when the planning recipe stops naming the resolver.
- `turnin` in `quest_endpoints.py` reports `spawn_zones` and `ambiguous`, and
  picks a multi-zone NPC's zone by lowest zone id instead of dict order.

### Fixed

- The planning recipe places a turn-in from `quest_endpoints.py`, not from the
  quest's `zone` field, and says so in a required step (#10). The field is where
  a quest is granted; prose built from it named the wrong zone for one quest in
  five.
- `forge_plan.py` and `next_open_quests.py` moved from `wow-sync` to
  `wow-leveling/router/scripts/gps/` and resolve their inputs the way the rest
  of the toolchain does: the workspace root from `WOW_FOREVER_HOME` or the
  script's own tree, polestar at `wow-leveling/router/polestar/polestar`, and
  the completed set from `wow-character/<slug>/` per `STATE-CONTRACT.md`. Both
  used to crash on every invocation, on a `wow-sync/.../polestar` root and an
  invented `data/` quest file; a missing route model or state folder now
  refuses with a named code and exit 3 instead of a traceback.
  `next_open_quests.py` derives the forward chain from `route-levels.json`
  instead of a hand-kept list, so it includes Mount Hyjal and reads the guides
  the drafter reads. Both are gated in CI against the committed canary pack in
  `testing/fixtures/gps-canary/`, with `--self-test` canaries that fail when the
  gate is blinded.

## [0.3] - 2026-12-02

Third snapshot. The leveling pipeline enters version control and learns to read
the capture clock: an age now comes from when the game was read, not from when
the importer ran.

### Added

- `wow-leveling/` under version control: guide runner, recipes, fuzz and torture
  harness. The vendored polestar and shortest-path-forever clones and the
  generated `out/` tree stay out of history.
- `wow-character/STATE-CONTRACT.md`: what every file in a state folder
  guarantees, which keys are required and optional, which producer wrote the
  armory document, and which clock is the age.
- `plan.md` names the clock: `state: 0.04 d old at generation (captured …,
  imported …, aged from capture)`.
- Fuzz cases for both clocks, run on every character that can draft: no capture,
  capture three days old, capture in the future, unreadable stamps, id-only gear
  names, and a folder with no `.quests-source`. The matrix is 41 cases.

### Changed

- Age is measured from `identity.lastUpdated`, the capture time. `.lastsynced`
  is the fallback and warns when it is used, per the state contract.
- `evidence.json` records `captured`, `lastsynced`, `age_days` and `age_source`,
  so a reader can tell which clock produced the number.
- `evidence.json` reports `quests_source: "unknown"` for a folder with no
  `.quests-source` instead of claiming `hermesaddon`.

### Fixed

- A dump captured days ago but imported today reported an age of 0.00 and never
  tripped the one-day staleness warning.

### Known issues

- Torture class B (drafter content: objectives turned in early, item-started
  quests never acquired) varies by seed — 17 cases at seed 7 over 40 cases, 156
  at seed 31 over 200. Class A (state pipeline) and class C (missed data faults)
  are clean.
- Quest ids `93463`, `98289` and `99582` are still missing from the polestar
  quest database. They are flagged as unresolved, never dropped.
- The schema-3 export is written but unread; the importer still consumes the
  full block.
- Sub-projects are local git repositories with no remote; nothing is published.

## [0.2] - 2026-12-02

Second snapshot. The addon gains a lean export and a login seed; the importer
learns to keep gear its capture could not name, and stops reporting the
previous capture's numbers.

### Added

- Addon `0.23.1`: `Export.lua` writes a schema-3 fact-only view of the
  character (ids, ranks, counts, coordinates) beside the full block. Additive;
  nothing reads it yet, so a fault there cannot break a dump.
- Login seed (`AutoSave.seedBlock`): a login capture writes a block when the
  stored one is missing or hollow, with a single 3-second retry, so a character
  that dies before logout still has a save.
- Importer manifest field `snapshot_changed`, telling whether the report and
  armory file moved on this run.

### Changed

- Report rows and the armory `lastUpdated` cite the dump block's `dumpedAt`,
  not the import clock, so a report always names the capture it describes.
- Snapshot files rewrite only when their bytes differ; `.lastsynced` records
  every run. Re-importing the same dump is byte-identical.
- Gear rows with an id and no name are kept as `id N (name unresolved)`;
  `zone` and `played` read `unknown at capture` instead of `None`.
- `LogoutGuard` keeps a real previous block over a hollow login capture.

### Fixed

- A re-import whose quest set matched the previous one returned `unchanged` and
  left the old report in place, so a character captured in Tanaris still read
  Ironforge with the last capture's gold.
- A login capture (cold item cache) imported as `0 slots` with no zone and no
  played time.

### Known issues

- Quest ids `93463`, `98289` and `99582` are still missing from the polestar
  quest database. They are flagged as unresolved, never dropped.
- The schema-3 export is written but unread; the importer still consumes the
  full block.
- Sub-projects are local git repositories with no remote; nothing is published.

## [0.1] - 2026-12-02

First snapshot of the HermesAddon dump pipeline: the addon fork, the importer,
the skills that drive them, and the character state they produce.

### Added

- Addon `0.21.4`: `character.nameFull` and `character.nameSource`, resolved from
  the second return value of `UnitName`, `UnitFullName`, `UnitNameUnmodified`
  and `UnitNameFromGUID`, with `GetPlayerInfoByGUID` as fallback (`Who.lua`).
- `wow-sync/router/scripts/wow_character_sync.py`: parses every character in a
  dump, validates completed quest ids against the polestar quest database,
  writes `wow-character/<slug>/` and rebuilds `router/characters.json`.
- `testing/import_stress.py`: sandboxed mutation suite for the parser and gate
  (28 checks) plus `--with-real` for every dump on disk.
- `wow-assistant/skills/wow-forever-import`: routes any dump to the importer and
  requires the stress suite before an importer edit ships.
- `NOTICE` in the addon fork, keeping the upstream GPL-3.0 attribution.

### Changed

- Slug migration: a character imported under a one-token name moves to the
  full-name slug with `migrated_from` recorded, instead of being renamed by hand.
- Surname resolution now prefers `character.nameFull`; the who section and guild
  roster remain fallbacks.
- Addon archive layout documented: one top-level `HermesAddon/` folder, no loose
  files at the zip root.

### Fixed

- Dumps from addon builds before 0.21.4 carried the given name only and were
  flagged `name_complete: false`; 0.21.4 supplies the surname in the dump itself.

### Known issues

- Quest ids `98289` and `99582` are still missing from the polestar quest
  database, so Douglas Falcon shows 2 unresolved ids (619 of 621 resolved) and
  Money Bananastand 3. They are flagged, not dropped.
- Sub-projects are local git repositories with no remote; nothing is published.
