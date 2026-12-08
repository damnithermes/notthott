### Changed

- **The addon is called Notthott on every surface.** The fork's package identity
  moves with the product name: `wow-character/router/notthott/Notthott/` holding
  `Notthott.toc`, the SavedVariables root `NotthottDB` and the dump
  `Notthott.lua`, replacing the `HermesAddon` folder, TOC, key and file. A capture
  taken before the rename still imports and still uploads — both readers take
  the first top-level table whatever the global in front of it is called — so
  `testing/fixtures/dumps/HermesAddon-fixture.lua` stays committed as the legacy
  capture, and `import_stress.py` and `site_gates.py` each carry a case that
  reads it. The game's own saved table is not migrated: an upgraded install
  starts with an empty `NotthottDB` and one `/reload` refills it.
  `wow_character_sync.py` now writes `captured_from` from the file it actually
  read instead of a fixed name, so an old import keeps saying what it was.
