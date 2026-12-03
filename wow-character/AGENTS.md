This folder is for organizing and storing state for WoW Forever characters.

Character folders are named by the convention {firstname}-{lastname}. Each folder contains a .lastsynced file that
records when the import last ran; the capture time itself is `identity.lastUpdated` in the armory file, and that is
what an age calculation must use.

The field-level contract for a state folder is `STATE-CONTRACT.md` here. It is what consumers such as the
`wow-leveling` pipeline rely on, so a change to it moves with an importer change and gets a CHANGELOG entry.

Forever names are `Given Surname`, but the client's `UnitName()` returns the given name only, so the dump's
character key and `character.name` carry `Elan`, not `Elan Falcon`. The importer resolves the full name itself
(`character.nameFull`, else the `who` section's `WhoInfo.fullName`, else the guild roster's full member names, else the given name) and
flags a one-token result as `name_complete: false` in the roster. Never rename a folder by hand to add a surname:
a later dump that resolves it moves the folder and records `migrated_from`.

There is also a router folder for the recipes and scripts for loading and refreshing character state.
Non-state folders here: `router/` (module tooling: render recipe, templates, and the
`hermes-addon/` addon-source fork). The importer is dump-driven and never scans this folder,
so neither is treated as a character.

A HermesAddon.lua dump can contain several characters; import all of them with
`wow-sync/router/scripts/wow_character_sync.py --dump <file>` (see
`wow-sync/router/recipes/character-state.md`). Do not hand-build character folders.
