---
name: wow-forever-import
description: Dump attached? Run wow_character_sync; never hand-parse.
version: 1.3.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [wow, import, hermesaddon, character-state, wow-sync]
---

# Response contract
On a "ready to import a fresh Notthott.lua?" question, reply with exactly one line: `Yes, ready.` Nothing else.

An attached `Notthott*.lua`, or a bare "here's the dump", is an import request. Run the import procedure on that same turn. Do not summarize the dump, do not extract per-character stats, do not hand-parse it. No preamble, no "here's how", no dump path, no SHA, no test-data speculation, no "let me check", no "I'd be testing".

# Hard guards
- Do not volunteer the import procedure, dump layout, or a SHA-256 on a "ready?" question.
- Do not cite a dump path or SHA you have not just read from disk. A guessed path or hash is not evidence.
- Do not speculate whether a dump is test data; only the import itself settles that. Do not stall waiting to "verify" it first — the dry-run answers it in one command.
- Never re-implement dump parsing with regex or `json.loads`. The dump is Lua, and `wow_character_sync.py` already parses it.

# Import procedure (a dump arriving counts as asking)
1. Confirm the dump and its SHA from the filesystem.
2. `python3 wow-sync/router/scripts/wow_character_sync.py --dump <file> --force --dry-run`.
3. `--dump <file> --force`.
4. Verify `wow-character/<slug>/`, `.lastsynced`, `.unresolved-quests`, the rendered `char-state-into-polestar-spf.md`, and `wow-sync/router/characters.json`.

# Stress testing the importer

A dry-run of one real dump only proves that dump imports. Torture the parser and gate with mutated dumps instead: zero/dup/unsorted/nil/false/string/float quest ids, duplicate gear slots, non-table character blocks, two characters resolving to the same slug (realm-suffixed keys, accent-stripped names), reserved names, truncated files, invalid UTF-8, and 40 characters x 2000 quests for scale.

Always run mutations in a throwaway root: `--root <sandbox> --no-render`. `--no-render` is mandatory because `render-recipe.py` hardcodes the live ROOT for both input and output, so a sandboxed import with the renderer on reads and writes the real tree.

Harness: `python3 testing/import_stress.py` from `/home/ian/notthott` (`--with-real` adds every Notthott and legacy HermesAddon dump in dry-run). Any importer edit runs it before the real import: exit 0 or the change is not ready. Assertions that matter: exit code, `manifest.ok`, one folder per character, roster count equals character count, hash file absent on failure, no traceback, duplicate slugs refused rather than overwritten.

# Facts
- A `Notthott.lua` dump can hold several characters; never treat one dump as one character.
- **The surname is the second return value of the name accessors.** `UnitName`, `UnitFullName`, `UnitNameUnmodified` and `UnitNameFromGUID` all answer `("Elan", "Sleazebagano")`, and `GetPlayerInfoByGUID` returns `"Elan Sleazebagano"` in its name field with an empty realm. Verified from `who.nameProbe` in `HermesAddon-31.lua` (addon 0.21.3, client build 71139). The reference's `unitServer` label is misleading; do not reach for the who list first.
- Dumps from addon < 0.21.4 carry the **given name only**: the character key is `Elan-6796` and `character.name` is `Elan`, because every build up to 0.21.3 read only the first return value. Check the dump's `addonVersion` before blaming the importer.
- The importer resolves the full name itself and you must not fill the gap by hand: `character.nameFull` first, then `who.full`, then `guild.members`, then the given name.
- A one-token name still imports. It is flagged `name_complete: false` in the manifest entry and the roster row, with `surname: null` — report that as an unresolved surname, never invent one. When a later dump resolves it, the importer moves the folder to the full-name slug (`wow-character/elan/` -> `wow-character/elan-sleazebagano/`) and records `migrated_from`.
- Facts and citations: `wow-assistant/docs/wow-forever-lua-names.md`.
