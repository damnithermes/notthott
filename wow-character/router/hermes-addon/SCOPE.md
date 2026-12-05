# Scope of the addon fork

What Notthott.bot Addon is for, what it may grow into, and which of its names
are frozen. Read this before working anywhere under
`wow-character/router/hermes-addon/`. It is repo-only: the release archive
carries `README.md`, `DUMP-FORMAT.md`, `NOTICE` and `LICENSE`, not this.

The addon is a fork of [`Piekario/wow-mcp`](https://github.com/Piekario/wow-mcp)
0.20.0, GPL-3.0-or-later. The fork has its own version line (the TOC's
`## Version`), its own capture code and its own release gate. `NOTICE` records the
lineage and the upstream-tracking rule: this fork is not merged from Piekasz's
tree automatically, and a future sync is a deliberate port, file by file.

## Purpose

The addon is the site's sensor. It reads the client's own API, writes
`SavedVariables/HermesAddon.lua` in the shape `DUMP-FORMAT.md` documents, and
stops there.

Every dump-backed fact the site shows arrives from that file through
`wow_character_sync.py`: level, gear, bags, professions, talents, reputation,
completed quests, and what the character has open. A site page that needs a
field the dump does not carry is a capture gap in this addon, not a reason for
the page to invent the value or for the addon to read the web. The armory path
in `wow-character/STATE-CONTRACT.md` is a fallback for a character with no
capture; it is not a second job for the addon.

It is not a player tool, not a planner, not a map. Its output is data for the
site, and the site is the product.

## In scope

- **Capture fidelity.** A field a site page needs and the dump lacks gets
  collected here, documented in `DUMP-FORMAT.md`, and imported.
- **Capture bugs.** Taint, frame-free reads, and nil paths on the Forever
  client: sections that fail on some characters, events the client refuses, a
  dump that omits a section it should have filled.
- **The dump contract.** A schema bump, the importer, `DUMP-FORMAT.md` and
  `wow-sync/NOTES-hermesaddon-dumps.md` move in one change. A schema that lands
  without the other three is a broken contract.
- **Licence compliance.** `NOTICE`, the SPDX and copyright headers, the TOC's
  author and licence lines, and the licence plus notice inside the release
  archive. `testing/addon_release.py` already fails a release that drops any of
  them.
- **The diagnostics and options panel that already exist.** `/notthott status`,
  `/notthott probe`, the panel, the options page, the minimap button.
- **Small read-only conveniences built from data already captured**, as long as
  they add no capture work and answer no question the site answers. A
  dump-completeness report, the age of the last dump, which sections are empty:
  all in scope, because each reads what a capture already holds.
- **The world-map spawn pin layer.** `/notthott map <creature id>` draws that
  NPC's recorded spawn points on the map the client already has open. It ships
  numbers only — no map art, no texture, no screenshot, nothing copied out of
  the client's files — and the geometry comes from the client's own map API, so
  a pin follows its zone onto the continent and the world map without the addon
  knowing a single pixel. It answers the question a player asks while standing
  in the zone, which is the one thing a browser page cannot do.

## Out of scope

- **New UI surfaces.** Route lines, auction tools, a planner: the site owns
  those, and an in-game copy is a second product with no second maintainer. The
  spawn pin layer above is the one exception, and it stays one: pins on the
  client's own map, no new frame the client does not already draw.
- **Anything that acts.** No automation, no clicks, no trades, no network, no
  credentials. Read-only is a promise the README makes to every player who
  installs it, and it does not relax for a feature.
- **Renaming the addon folder, the SavedVariables root or the dump file.**
  Branding the title costs nothing; renaming the key invalidates every capture
  already on disk and every imported character folder.
- **Porting site logic into Lua.** The planner, the price model and the guide
  drafter live in Python and stay there. An in-game calculator that duplicates
  one of them is the second renderer this project keeps refusing.
- **New dependencies** beyond the optional `QuestieDB`, `Questie`, `Guidelime`
  and `TomTom` the TOC already names.

## The frozen contract

These names are a licence or data break, not a rebrand. Renaming one is a
decision for the owner, not a card:

| Name | Value |
|---|---|
| addon folder | `HermesAddon` |
| SavedVariables root | `HermesAddonDB` |
| dump file | `HermesAddon.lua` |
| TOC attribution | the `## Author`, `## X-Fork-Of` and `## X-License` lines |
| source headers | the GPL-3.0-or-later SPDX line and the upstream copyright line in every `.lua` |
| lineage | the table in `NOTICE` |

Everything inside is ours to restructure: file layout, internals, section code,
panel code. The condition is that `testing/addon_release.py` stays green and the
dump schema stays versioned and documented in `DUMP-FORMAT.md`. Owning the
internals is the decision, so a refactor that keeps both can skip the argument;
one that renames a folder cannot skip it.

## What a public listing obliges

The listing on CurseForge/Wago happens with the site launch, not before. When
it does, the release has to carry:

- semver in the TOC, with a `CHANGELOG.md` entry for every release;
- the licence and `NOTICE` inside the archive (the release script enforces this);
- the upstream-author disclaimer — Piekasz did not write, review or endorse this
  fork, and bugs here are ours;
- an interface version for the pinned client build (the TOC's `## Interface`);
- a support URL, and no bundled third-party code outside the vendor registry.

## The rule for every later addon card

1. Its `Why` names the site page it serves or the bug it fixes. A card that can
   name neither does not get to touch the addon.
2. It bumps the TOC `## Version` and `ADDON_VERSION` together; the release gate
   fails on drift.
3. It runs `python3 testing/addon_release.py --build` and keeps
   `python3 testing/vendor_gate.py` green. The gate hashes every tracked file
   under this folder in `vendor/MANIFEST.json`, so an edited file's sha256, a
   new file's row and the recorded TOC version move in the same commit.
4. It updates `DUMP-FORMAT.md` when the schema changes, and the importer and
   `wow-sync/NOTES-hermesaddon-dumps.md` in the same change.
5. It says in the handoff which gate printed which count, and which file it
   touched in `vendor/MANIFEST.json`.
