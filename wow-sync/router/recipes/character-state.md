# recipe: update character state (any character)

Character state lives in `~/wow-character/<char>/`. The pull flow refreshes it
so the state folder is the single source of truth for the leveling engine.

Folder contract: `wow-character/` holds character state folders only, plus
`router/` (module tooling: the render recipe, templates, and the `hermes-addon/`
addon-source fork). Import is dump- or armory-driven and never scans the
directory, so non-state folders are ignored; a character slug that would collide
with a reserved folder is refused.

Field contract: `wow-character/STATE-CONTRACT.md` states what every file in a
state folder guarantees. Change it in the same commit as the importer change
that alters a field, and bump the toolchain version.

## One command

```bash
wow-sync/router/scripts/wow_character_sync.py --dump <path>/HermesAddon.lua
```

The importer does the whole chain deterministically — no hand-assembly:

1. **Parse** the dump (pure stdlib; a HermesAddon.lua can hold **several
   characters**, every one is imported — see `../NOTES-hermesaddon-dumps.md`).
2. **Extract** per character into `wow-character/<firstname>-<lastname>/`:
   - `<first>-completed-quests.json` (quest log + gate results)
   - `wow-armory-<slug>.json` (identity, gear, professions, specs)
   - `<SLUG>-STATE-REPORT.md` (data-derived availability report)
   - `wow-armory-<slug>.log`, `.lastsynced`, `.unresolved-quests`
3. **Reflectance check** — identity, quest id set, counts, unresolved file and
   gear count are verified against the dump before writing; the reloaded quest
   file is re-checked after writing. Any failure exits non-zero.
4. **Gate** — every completed quest id is looked up in polestar's canonical
   quest DB (`wow-sync/databases/polestar/data/forever/quests.json`).
   Unresolved ids are carried forward and flagged, never silently dropped.
5. **Render** `router/char-state-into-polestar-spf.md` (level band derived from
   the character's level unless `--level-range` is passed).
6. **Reconcile quest XP** — every `questTurnedIn` event in the dump records the
   XP the game actually paid. Each is compared with the quest DB's base reward
   and the result is written beside the run manifest to
   `wow-sync/state/quest-xp-reconciliation-<UTC>.json`, listing every quest off
   by more than 5% (with its awarded, DB and delta values) and every quest the
   DB cannot price. The game pays 1-3% above the base at runtime, so that band
   is agreement, not drift. A mismatch is a **finding**: it never fails the
   import and never rewrites a DB row — one dump proves one quest, see
   `client-data-mining.md`. A delta the client cannot arbitrate is filed in
   `wow-sync/databases/polestar/data/forever/quest-xp-exceptions.json` and is
   counted under `accepted` instead of `mismatches` while its recorded award and
   row value still match; that file never rewrites a row either.
7. **Manifest** the run in `wow-sync/state/wow-character-sync-<UTC>.json` (which
   names the reconciliation file and its mismatch and accepted counts), then
   rebuild the roster (below).

## Armory-only import

```bash
wow-sync/router/scripts/wow_character_sync.py --armory "Saint Durgen"
wow-sync/router/scripts/wow_character_sync.py --armory https://worldofwarcraft.blizzard.com/en-us/forever/us/armory/character/saint-durgen
```

Use this when there is no dump yet, or to refresh identity/gear/professions
without touching quest state. It accepts a display name, a slug, or a page URL;
two-word names are slugified (`Saint Durgen` -> `saint-durgen`) because the site
404s on an encoded space.

The armory character page carries identity, specs, gear, professions and stats,
and **no quest log**. So an armory-only folder gets:

- `wow-armory-<slug>.json` (with `fingerprint`, `armory.lastUpdated`, `source_kind`)
- `wow-armory-<slug>.log`, `<SLUG>-STATE-REPORT.md`, `.lastsynced`
- `.quests-source` = `armory`

and no `<first>-completed-quests.json`, no `.unresolved-quests`, no quest gate.
A later `--dump` import adds the quest file and flips `.quests-source` to
`hermesaddon`. An armory refresh of a dump-backed folder keeps its quest file and
its dump-derived report; only the armory snapshot and `.lastsynced` move.

Armory modes: `new` (no armory file yet), `updated` (identity/gear/professions/
specs fingerprint changed), `unchanged` (only `.lastsynced` rewritten).

## Names — where the surname comes from

Forever characters are `Given Surname`, but the client's `UnitName()` returns the
given name only, and that is what the dump's character key (`Elan-6796`) and
`character.name` carry. `full_name_for()` resolves the rest, in order:

1. `character.nameFull` — the addon's own `UnitFullName("player")` call (0.21.0+),
   the character's real identity, guilded or not. Normalised so the client's
   surname separator becomes a space.
2. `guild.members` — the roster lists members by full name, so a guilded
   character resolves even on an older addon.
3. The given name alone, when neither is available.

A one-token resolution is not an error, but it is visible: the manifest entry and
the roster row carry `name_complete: false` (with `surname: null`) so an
unresolved surname cannot pass as a finished identity. When a later dump
resolves the surname, the importer **moves** the given-name folder to the
full-name slug (`wow-character/elan/` -> `wow-character/elan-falcon/`) and
records `migrated_from` in the manifest; it only moves a folder whose recorded
character key matches exactly, so two characters sharing a given name can never
swap folders. A dry run reports the move without touching the tree.

## Roster — `wow-sync/router/characters.json`

The roster is the one place to read "which characters exist and what is
unresolved". It is **generated**, never hand-edited: every non-dry run rewrites
it from the state folders (armory identity + `<first>-completed-quests.json` +
`.lastsynced`), so it cannot drift from the payloads it describes.

```bash
wow-sync/router/scripts/wow_character_sync.py --roster   # rebuild from disk, no dump needed
```

Shape: `{generated, source, note, count, characters[]}` where each row carries
`slug, character, realm, name, surname, name_complete, class, race, level,
faction, guild, region, ruleset, quests_source, completed, resolved, unresolved[],
folder, lastsynced`.
Armory-only characters are listed with `quests_source: "armory"` and
`completed`/`resolved` null.
Add a character by importing a dump — do not append rows by hand.

## Inputs

1. `HermesAddon.lua` dump via FTP (FileZilla, read-only) — saved vars incl.
   completed quests and the full addon storage. Pull it first
   (`~/scripts/fetch-hermesaddon.sh HermesAddon.lua`) and pass the resulting
   file to `--dump`.
2. The Forever armory page — `--armory <name|slug|url>` for identity/gear/
   professions/specs without a dump. No quest data.
3. Nothing else: when importing a dump, its armory snapshot is extracted from
   the same dump block.

## Modes

| mode | meaning | writes |
|---|---|---|
| `new` | no quest file yet | all files + render |
| `updated` | quest id set changed | `.prev` backup, all files, new `.lastsynced`, render |
| `unchanged` | same id set | `.lastsynced` only |

`added_ids` / `removed_ids` in the manifest record the delta for updates.
The dump's sha256 is cached in `wow-sync/state/hermesaddon-last-hash`; a repeat
run on the same file is silent unless `--force` is passed.

## Useful flags

- `--dry-run` — plan and print the manifest without writing.
- `--char <slug|key|name>` — limit to one character in a multi-character dump.
- `--force` — re-run even when the dump hash is unchanged.
- `--armory <name|slug|url>` — create or refresh one character from the armory
  page (no dump required, no quest gate).
- `--roster` — rebuild `wow-sync/router/characters.json` from disk and exit
  (no `--dump` required).

## Verification

Run `--dry-run` first on any new dump; every `checks[].ok` must be `true`.
Then run for real and confirm `mode` is `new`/`updated`/`unchanged` as expected.

## Resources

- `wow-sync/router/scripts/wow_character_sync.py` — the importer
- `wow-character/router/render-recipe.py` — router recipe renderer
- polestar quest DB: `wow-sync/databases/polestar/data/forever/quests.json`
- `wow-sync/router/scripts/armory_parse.py` — armory page -> snapshot (shared by
  the importer and `wow_armory_snapshot.py`)
