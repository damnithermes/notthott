# Notthott.bot Addon

A World of Warcraft: Forever addon that writes your character's state to a
file so Notthott.bot can read it: level, gear, bags, professions, talents,
reputation, completed quests, and what you have open right now.

It is **read-only**. It reads the client's own API, writes one Lua file to
`SavedVariables`, and stops there. It clicks nothing, trades nothing, sends
nothing to any server, and never touches your credentials. No automation.

Notthott.bot Addon is a fork of the [wow-mcp](https://github.com/Piekario/wow-mcp)
addon by **Piekasz** (GitHub: `Piekario`), used and modified under
GPL-3.0-or-later. See [NOTICE](NOTICE) and [LICENSE](LICENSE). The upstream
author does not maintain or endorse this fork.

## Scope

The addon is the site's sensor: it reads the client's own API, writes the dump,
and stops. What it may grow into, which names are frozen, and what a public
listing will oblige are written down in [SCOPE.md](SCOPE.md), in the project
repository (it is not part of the release archive). A change that cannot name a
site page it serves or a bug it fixes does not touch this addon.

## Install

1. Close the game. The client reads the TOC at startup only, so `/reload` after
   a fresh copy is not enough.
2. Copy the `HermesAddon` folder into:

   ```
   World of Warcraft/_forever_/Interface/AddOns/HermesAddon
   ```

   The folder must keep the name `HermesAddon` (see *Why the folder name* below).
3. Start the game and enable **Notthott.bot Addon** in the addon list at
   character select.

Requirements: none. Optional: Questie (with QuestieDB) for in-game quest lookup,
Guidelime and TomTom for guide text and clickable map coordinates.

## Use

In game, on each character you want captured:

```
/notthott
```

That takes a dump. It reaches the disk on your next `/reload` or logout. To do
both in one step:

```
/notthott reload
```

Log in to each alt once and run it there too — the file holds every character
you have captured, not just the last one.

Then copy this file to Notthott.bot:

```
World of Warcraft/_forever_/WTF/Account/<YOUR ACCOUNT>/SavedVariables/HermesAddon.lua
```

## Commands

`/mcp`, `/wmcp` and `/hermes` all answer the same as `/notthott`. `/mcp` is kept
because the upstream addon used it and it may already be in a macro.

| command | what it does |
|---|---|
| `/notthott` | dump now; reaches the disk on next `/reload` or logout |
| `/notthott reload` | dump and `/reload` immediately (the usual one) |
| `/notthott status` | last dump time for this character, disabled sections, errors |
| `/notthott panel` | panel with dump age and a Save button |
| `/notthott options` | the same switches as a page in the game's options |
| `/notthott note <text>` | attach a note to the dump; bare command removes it |
| `/notthott quest <id or name>` | where a quest starts and ends, from your Questie DB |
| `/notthott map <creature id>` | that NPC's recorded spawn points as pins on the world map; bare command clears them |
| `/notthott off <section>` / `on <section>` | stop or resume collecting one section |
| `/notthott minimap on\|off` | minimap button |
| `/notthott compact on\|off` | one-line panel |
| `/notthott ahtip on\|off` | auction-house price in item tooltips |
| `/notthott autosave on\|off` | dump and flush on loading screens (on by default) |
| `/notthott probe` | diagnostics: client API surface and events the client accepted |

Windows you open are captured automatically and enriched: bank, mail, vendor,
trainer, stable, flight paths, professions, the auction house, inspect, and NPC
quest dialogs. Deaths, your own loot and XP gains are recorded continuously.
Everything is captured from client memory; the addon asks the server for
nothing beyond what the client already has.

### Spawn pins

`/notthott map 240` puts Marshal Dughan's recorded spawn points on the world
map: open Elwynn Forest, Eastern Kingdoms or Azeroth and the pins follow, using
the client's own map rectangles. The points are the server's world data, drawn
over the map picture the client already has — the addon carries no map art and
copies nothing out of the client's files. An NPC the world data never placed
says so instead of showing a guessed spot; 2,796 of them, mostly quest-only
templates, have no recorded spawn at all.

## What it saves

One account-wide file: `WTF/Account/<ACCOUNT>/SavedVariables/HermesAddon.lua`.
It grows with alts — around 1 MB after a few days of play — which is why each
dump also writes a lean `HermesAddonDB.export` beside the full capture.

The file is a plain Lua table, `HermesAddonDB`, keyed by character
(`<Name>-<realmId>`). It is documented field by field in
[DUMP-FORMAT.md](DUMP-FORMAT.md) — shipped in this archive beside this README —
which is written for anyone who needs to write a compatible exporter. The
importer-side notes are `wow-sync/NOTES-hermesaddon-dumps.md` in the project
repository.

Anything you tell the game in a note (`/notthott note`) goes into the dump, so
do not put anything there you would not hand to a website.

## Why the folder name is still `HermesAddon`

The addon's display name is Notthott.bot Addon. The folder, the SavedVariables
root `HermesAddonDB` and the file `HermesAddon.lua` keep their fork-time names
on purpose: the importer and every capture already on disk key on them.
Renaming them would invalidate existing dumps for zero user benefit. The public
contract is the **file**, not the key.

## Build a release

From the repository root:

```bash
python3 testing/addon_release.py --build
```

That writes `dist/Notthott.bot-Addon-<version>.zip` and refuses to write it
until every check passes: the TOC's file list matches the tree, attribution is
intact in the TOC, `NOTICE`, `LICENSE` and every source header, and the archive
holds the addon folder plus exactly `NOTICE`, `LICENSE`, `README.md` and
`DUMP-FORMAT.md`.

The archive layout matters — the client rejects a zip whose files sit loose at
the root:

```
Notthott.bot-Addon-0.24.0.zip
├── HermesAddon/          (the TOC and every file it lists, nothing else)
├── NOTICE
├── LICENSE
├── README.md
└── DUMP-FORMAT.md
```

`python3 testing/addon_release.py` without `--build` runs the checks only, which
is what CI does. `--contract` additionally extracts the example from this
archive's `DUMP-FORMAT.md` and imports it through the real importer, so the
documented format is proven sufficient rather than merely asserted.
`--self-test` plants defects (a missing file, a dropped credit, a stray file in
the archive, a file that does not parse) and requires each to be caught.
