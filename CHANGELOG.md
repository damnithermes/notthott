# Changelog

All notable changes to the WoW Forever assistant toolchain are recorded here.

The toolchain version is separate from the addon's own TOC version. Toolchain
`0.1` ships addon `0.21.4`.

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
