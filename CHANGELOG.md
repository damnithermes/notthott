# Changelog

All notable changes to the WoW Forever assistant toolchain are recorded here.

The toolchain version is separate from the addon's own TOC version. Toolchain
`0.1` ships addon `0.21.4`; toolchain `0.2` ships addon `0.23.1`.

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
