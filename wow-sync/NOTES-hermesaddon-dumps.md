# HermesAddon.lua dumps can contain multiple characters

The format itself is documented for readers and exporters in
`wow-character/router/hermes-addon/DUMP-FORMAT.md`. This note is the
**importer-side** companion: what the pipeline must do when a dump lands.

## Shape, in one line

```
HermesAddonDB = { ["schema"] = 2, ["characters"] = { ["<Name>-<realmId>"] = {...}, ... }, ["last"] = "<Name>-<realmId>" }
```

A single `HermesAddon.lua` capture (including numbered copies like
`HermesAddon-23.lua`) may contain **more than one character**: every character
that ran the addon and dumped on that account lands under `characters`.

The trailing `["last"]` key names only the most recent character — it is **not**
the only entry, so never treat a dump as one-character input.

The addon is now called **Notthott.bot Addon** in game. The SavedVariables root
`HermesAddonDB` and the file `HermesAddon.lua` keep their fork-time names on
purpose, so nothing downstream of the file name changed; do not "fix" the key to
match the brand.

## Pipeline rule

When a dump lands, iterate **every** key under `characters` and run each
character through the extraction chain (extract -> reflectance -> parameterize
-> gate), one `wow-character/<firstname>-<lastname>/` folder per character.

## Example

`HermesAddon-23.lua` (captured 2026-12-02) contained two characters
(`Douglas-6796` Douglas Falcon, 49 Mage, Felwood; `Money-6796` Money
Bananastand, 6 Warrior, Stormwind City), and `HermesAddon-24.lua` added a
third (`Internal-6796` Internal Cooldown, 2 Shaman, Northshire Valley). All
share realm id 6796. The dump's `["last"]` names only the most recent one —
extracting only that character would have silently dropped the others.

The newest capture on hand (`HermesAddon-39.lua`) holds five. Character count is
whatever the player has logged in since the file was last written; a reader that
assumes 1 is wrong and a reader that assumes a fixed number is also wrong.

## Field absence is not zero

The importer relies on the absence rules in `DUMP-FORMAT.md`:

- absent `nameFull` -> resolve the surname from `who.full`, else the guild
  roster, else keep the given name (`name_complete: false` in the roster);
- absent section -> not captured, report unknown rather than "none";
- absent `dumpedAt` -> fall back to import time, and say so in the report;
- absent `export` -> addon older than 0.22.0; the full dump is the source.

Do not keep a hand-written character list in prose: the live roster is
`wow-sync/router/characters.json`, regenerated from the state folders on every
import (`--roster` rebuilds it from disk).

## Tooling

Use the importer instead of hand-assembling folders:

```bash
wow-sync/router/scripts/wow_character_sync.py --dump <path>/HermesAddon.lua
```

It iterates every character, reflectance-checks the extraction, gates completed
quests against the polestar DB, renders the router recipe and writes a manifest
under `wow-sync/state/`. See `recipes/character-state.md`.

The parser is stdlib only (`parse_dump`, no `lupa`, no `eval`), and
`testing/import_stress.py` mutation-tests it against malformed dumps.
