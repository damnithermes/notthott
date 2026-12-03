# HermesAddon.lua dumps can contain multiple characters

A single `HermesAddon.lua` capture (including numbered files like
`HermesAddon-23.lua`) may contain **more than one character**. Every character
that ran the addon and dumped during the capture window lands in:

```
HermesAddonDB = { ["characters"] = { ["<Name>-<realmId>"] = { ... }, ... } }
```

The trailing `["last"] = "<Name>-<realmId>"` key names only the most recent
character — it is **not** the only entry, so never treat a dump as
one-character input.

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
