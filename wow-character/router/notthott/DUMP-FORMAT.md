# The dump format

The file Notthott.bot Addon writes, documented so that anyone can read it, or
write a compatible exporter without touching this addon.

This is a **data contract**. It describes the shape of `NotthottDB` after the
game flushes `SavedVariables`. It says nothing about how the addon collects the
data, and nothing about what the importer writes into `wow-character/` — that
is a different contract (`wow-character/STATE-CONTRACT.md`).

Everything below was read off the source and confirmed against a real capture
(addon `0.23.1`, client build 71139, five characters). Where a field can be
absent, the reason is stated; an absent field is **never** a zero.

## Where the file is

```
World of Warcraft/_forever_/WTF/Account/<ACCOUNT>/SavedVariables/Notthott.lua
```

One file for the whole account. The client writes it on `/reload`, on logout,
and (with autosave on, the default) when a loading screen finishes. Nothing
inside the game writes it at any other time, so the file is as fresh as the
last of those events.

There are no per-character files. `## SavedVariablesPerCharacter` is ignored by
this client — a test build declared it and no `<Character>/SavedVariables/*.lua`
ever appeared.

## File name

The name comes from the TOC's `## SavedVariables:` key, so it is `Notthott.lua`.
Through 0.25.0 the key — and therefore the file — were called `HermesAddon`;
0.26.0 renamed the folder, the TOC, the key and the file together.

A file written before that keeps the old name and still imports. The readers
look at the table, never at the assignment in front of it: whatever the global is
called, the first top-level table is the dump. Consumers accept `Notthott*.lua`
and the older `HermesAddon*.lua` alike, which is what keeps a visitor's existing
capture working; `testing/fixtures/dumps/` holds one of each and the gates read
both.

Copies that people make get derived names — `Notthott-39.lua`,
`Notthott (1).lua`, `hermesaddon-copy.lua`. A dump's identity is its
**content**, not its filename.

## Top level

The file is one Lua global assignment:

```text
NotthottDB = {
  ["schema"] = 2,
  ["characters"] = {
    ["Douglas-6796"] = { ...one character... },
    ["Money-6796"]   = { ... },
  },
  ["last"] = "Douglas-6796",
  ["settings"] = { ["panelHidden"] = false, ["autosaveDebug"] = false },
  ["export"] = { ["schema"] = 3, ["Douglas-6796"] = { ...lean projection... } },
  ["NotthottInstall"] = "9f2c41d7b0a85e63c1d4f7a20b93e685",
}
```

| key | required | meaning |
|---|---|---|
| `characters` | **yes** | map `"<Name>-<realmId>"` → character block. Empty or missing means the file is not a usable dump. |
| `last` | no | the character captured most recently. **Never** treat this as the only character. |
| `schema` | no | dump schema number (`2` on every current build). Absent on older files. |
| `settings` | no | the player's addon settings, saved per account. Not character state; ignore it. |
| `export` | no | the lean projection (schema `3`), written since addon `0.22.0`. Additive: readers may use it, nothing requires it. Absent on older dumps. |
| `NotthottInstall` | no | the installation id, written once by addon `0.25.0` and later and never changed. See below. |

`characters` is the only key a reader must understand. Every other key is
additive: a reader that meets one it does not know ignores it, and a dump
written by an older build simply lacks the newer keys.

## The installation id (`NotthottInstall`)

Addon `0.25.0` and later write one random 128-bit id — 32 lowercase hex
characters — into the top level on first run, then never change it. It names
the **installation**, not the player: it is not an account identity, not a
character identity and not a credential, and nothing in the game reads it back.

The importer copies it into each character folder as `.install-id`
(`wow-character/STATE-CONTRACT.md`), which is how the site tells a folder that
the visitor's own installation wrote from one that it did not. That is evidence
of **possession of a file**, never proof of ownership: a dump shared with
somebody else carries the same id.

A dump without the key is a first-class dump. Addon builds before `0.25.0`
wrote none, a hand-written exporter may omit it, and a reader must never
require it, invent one, or treat its absence as damage.

## Multiple characters

A dump holds **every character that ran the addon**, not one. Real captures have
carried three and five. `last` names one of them.

So: iterate every key under `characters`. Importing only `last` silently drops
the rest — which is exactly the bug this note exists to prevent. The key is
already `Name-realmId`; two characters with the same given name on two realms
never collide, because the realm is part of the key.

## A character block

A map of section name → value. Sections come from files in TOC order:

- **always collected** on every dump, and always present:
  `character`, `stats`, `auras`, `quests`, `completedQuests`, `bags`,
  `equipment`, `spells`, `talents`, `legacy`, `professions`, `pet`,
  `actionBars`, `reputation`, `macros`, `currencies`, `cooldowns`, `played`,
  `exploration`, `group`, `dungeons`, `equipmentSets`, `pvp`, `guide`, `questDb`.
- **window sections** — collected when the player opens the matching window, and
  carried over from the previous dump otherwise:
  `trainer`/`trainers`, `vendor`/`vendors`, `buyback`, `stable`, `questOffer`,
  `questTurnIn`, `bank`, `flightPaths`, `recipes`, `mail`, `auctions`,
  `inspect`, `friends`, `guild`, `probe`, `who`, `deaths`, `loot`, `xpGains`,
  `observed`, `eventLog`, `note`, `questLookups`.
- **envelope fields**: `dumpedAt`, `dumpedAtText`, `reason`, `addonVersion`,
  `timings`, `errors`, and sometimes `disabledSections`, `lastSkippedLogoutAt`,
  `clientUnloaded`.

Window sections and continuous data (deaths, loot, XP, notes) survive a plain
dump by being copied forward. A section the player turned off with
`/notthott off <section>` is not collected, its saved data is dropped, and its
name appears in `disabledSections`.

## The `character` section

Confirmed fields (build 71139, addon 0.23.1):

```
name, nameFull, nameSource, surnameDisplayed,
level, class, classToken, race, raceToken, faction,
zone, subZone, mapID, x, y, bindLocation,
moneyCopper, xp, xpMax, restedXp, resting, questGreenRange, maxQuests,
locale, realmId, clientVersion, clientBuild, clientInterface, addonVersion
```

| field | notes |
|---|---|
| `name` | **given name only** — `"Elan"`, not `"Elan Sleazebagano"`. This is what `UnitName` returns on this client. |
| `nameFull` | the full name including surname. **Absent** when the client answers with the given name alone, and absent on addon builds before `0.21.4`. Fall back to `who.full`, then the guild roster, then the given name. |
| `nameSource` | which accessor produced `nameFull` (`"who"` or the client's own full name). Absent when `nameFull` is. |
| `level`, `class`, `race`, `faction` | display strings as the client renders them. |
| `classToken`, `raceToken` | the stable identifiers (`"MAGE"`, `"Human"`). Prefer these over display strings. |
| `zone`, `subZone` | localized text of where the player stands. |
| `mapID`, `x`, `y` | zone map id and position in percent of the map, as the world map shows it. Absent on a client without `C_Map`. |
| `moneyCopper` | wallet, in copper. |
| `xp`, `xpMax`, `restedXp` | experience within the level. |
| `bindLocation` | where the Hearthstone returns. |
| `questGreenRange` | below this level the player's quests are grey. |
| `maxQuests` | quest-log capacity. |
| `locale` | client language (`enUS`, `deDE`, …). Text fields follow it. |
| `realmId` | numeric realm id, also the suffix of the character key. |
| `clientVersion`, `clientBuild`, `clientInterface` | what produced the capture. |

## The `legacy` section

The Forever Legacy system: account-wide Legacy Points, the per-tree perk configs and the
challenge achievements that pay the points out. Collected on every dump
(`Sections/Legacy.lua`), read from `C_Traits` only — nothing is staged, learned, refunded or
applied.

The Legacy config is named by **tree id**, not by config type. The three perk trees are
**1187, 1188, 1189**; every rank in them costs exactly one Legacy Point (`TraitCurrency` 4225,
`TraitCost` "1 Legacy Point" in the client tables). A config whose `treeIDs` contain one of the
three is the Legacy config, whatever `type`/`typeName` it reports.

```lua
["legacy"] = {
  ["source"] = "traits",          -- "traits" when a config was read, "none" when none was found
  ["configs"] = { {               -- usually one; more only if the client splits the system
    ["configID"] = 0, ["type"] = 3, ["typeName"] = "Generic", ["name"] = "…",   -- as the client reports them
    ["trees"]    = { { ["name"] = "tree 1187", ["treeID"] = 1187, ["points"] = 3, ["nodes"] = 9 } },
    ["nodes"]    = { { ["nodeID"] = 110284, ["tree"] = "tree 1187", ["name"] = "Dedicated Study",
                       ["rank"] = 1, ["maxRank"] = 1, ["canPurchase"] = false, ["available"] = true,
                       ["requires"] = { "Bartering" } } },
    ["currencies"] = { { ["currencyID"] = 4225, ["treeID"] = 1187,
                         ["available"] = 7, ["spent"] = 9, ["max"] = 18 } },
    ["challenges"] = { ["matchedBy"] = "achievement category title contains Legacy", ["list"] = { } },
  } },
  ["configErrors"] = { }, ["challengesError"] = "…"
}
```

| field | direct or derived | meaning |
|---|---|---|
| `currencies[].available` | **direct** | `C_Traits.GetTreeCurrencyInfo(configID, treeID, false)[i].quantity` — unspent points as the client reports them. The points are account-wide, so every tree reports the same balance; a difference is written as captured, not reconciled. |
| `currencies[].spent` | **direct when present** | `…[i].spent`. When the client does not carry it the field is absent and spent is **derived** from `Σ nodes[].rank`, which is exact here because every Legacy rank costs 1 point. |
| `currencies[].max` | direct | `…[i].maxQuantity`. |
| `nodes[].rank`, `nodes[].maxRank` | direct | the character's purchased rank and the node's ceiling. |
| **earned** | **derived** | `available + Σ spent` across the trees. The client never reports it as a number. |

Rules:

- **Absent is not zero.** The currency carries no `currencyTypesID`, so `C_CurrencyInfo` is not a
  fallback: a currency entry without `available` means the tree-currency read failed, and the
  capture says so instead of writing 0.
- `trees[].name` is `tree <id>` unless the client supplies a display name. The Legacy UI's tab
  names are UI strings, not client data; do not invent them in the dump.
- `nodes[]` is the only input a reader needs to recompute `spent`, and the only one that shows
  which perks were bought.
- **Not captured yet:** `nodes[].nextRankCost` (`C_Traits.GetNodeCost`) and a top-level `points`
  rollup (`{currencyID, balance, spent, earned, balanceSource, spentSource, earnedSource}`). An
  addon build without them writes neither, and their absence means "this capture did not carry
  it", never zero.
- `challenges` is matched by achievement category title and **misses the Legacy point sources**
  (they sit in the Classes, Tradeskills, Player vs. Player, Raids and Adventure categories).
  Treat it as a partial list, never as the earn list.

## The `observed` section

Build stamp: written for client build **71139**, verified against the client's own
API index **1.60.1 (build 70862), Interface 16001** (`reference/api.json`), which
is two builds behind. `Sections/Observed.lua` registers the events that the
index documents as `ChatMsgCombatXpGain`, `ChatMsgLoot`, `QuestTurnedIn`,
`PlayerTargetChanged`, `LootOpened` and `LootReady`; the literal event names are
`CHAT_MSG_COMBAT_XP_GAIN`, `CHAT_MSG_LOOT`, `QUEST_TURNED_IN`,
`PLAYER_TARGET_CHANGED`, `LOOT_OPENED` and `LOOT_READY`. `GetNumGroupMembers` is
**not** in the index, so the section names whichever group reader the client does
have in `groupSizeSource`; with none it writes `absent (api)` rather than 0.

What the client is told all session long and throws away, held on to. Three
passive captures, all event listeners, **zero requests to the server**. No id
scanning, no function replacement, no automation of play, no loot automation.

```
observed = {
  xp = { {time, amount, level, zone, subzone, partyMembers, groupSize, npcId, mobLevel, elite, multiplier, targetLevel, kind}, ... },
  units = { {entryGUID, npcId, level, classification, elite, mapID, zone}, ... },
  drops = { {npcId, itemId, count, time}, ... },
  caps = {xp, units, drops}, dropped = {xp, units, drops},
  messages = {xpSeen, xpParsed, xpSecret, lootSeen, lootParsed, lootSecret},
  api = { ... "absent (api)" ... }, mapsSeen = { ... }, queries = {requested, results},
}
```

| list | one row | meaning |
|---|---|---|
| `xp` | `time` (epoch), `amount`, `level` (player), `zone`, `subzone`, `partyMembers`, `groupSize`, `groupSizeSource`, `groupCountRaw`, `npcId`, `entryGUID`, `mobLevel`, `classification`, `elite`, `targetLevel` (compatibility alias), `kind`, `expected`, `expectedSource`, `multiplier`; `questId` on matched turn-ins | One row per parsed XP line. Hostile identity is buffered at `PLAYER_TARGET_CHANGED`, before instance/dedup filters, not read after death. It never comes from loot. No readable hostile means `absent (api)`. Quest events match a nameless payout in either event order within three seconds. |
| `units` | `entryGUID`, `npcId`, `level`, `classification`, `elite`, `mapID`, `zone` | one row per hostile guid targeted inside one of the five instance maps, **once per session per guid**. `elite` is true for `elite`, `rareelite`, `worldboss`. `mapID` is the eighth return of `GetInstanceInfo`. |
| `drops` | `npcId`, `itemId`, `count`, `time` | one row per own `CHAT_MSG_LOOT` item. `npcId` is the last hostile creature guid the client named. |

The five instance maps are `{229, 230, 289, 329, 429}` by `GetInstanceInfo`'s
map id, declared in `Observed.INSTANCE_MAPS`: the same five behind the 3,490
spawn rows in `wow-leveling/router/dungeon-plan/README.md`. The gate pins this
set against that source. A unit row carries its `mapID` and `mapsSeen` counts
every instance in which a target was considered, so a build that names a
different map is visible, not silent. The client's `UiMap` table on 71139 has
**no instance maps** (61 rows, all world zones), which is why the gate uses
`GetInstanceInfo` and not `C_Map.GetBestMapForUnit`.

XP diagnostic additions (regression reported on client **71346**, offline replay
verified; live recapture still required):

- `partyMembers` excludes self; `groupSize = partyMembers + 1`, including solo
  `0 + 1 = 1`. Party/subgroup APIs already exclude self; group/raid totals are
  normalised before writing `partyMembers`. `groupCountRaw` and
  `groupSizeSource` preserve the unmodified reader answer and its name. No
  group reader means explicit `absent (api)`, never zero or an invented solo.
- `npcId`, `mobLevel`, `classification`, `elite` come only from the session's
  one-slot hostile target buffer. Empty target events after death retain it;
  the next hostile replaces it. This is target-time attribution, **not a combat
  log kill match**: target switches and untargeted/AoE kills remain ambiguous.
  `units[]` stays restricted to the five instance maps; XP buffering is not.
- `expected` is an unbonused solo diagnostic denominator. Kills use the shipped
  Forever level-gap rule, JS rounding and elite x2; group/rested/bonus effects
  remain in the ratio, not silently corrected. Quests use a bundled numeric
  `{questId -> {level, xp}}` baseline (`ObservedQuestXp.lua`), reduced by the
  shipped level-gap share. Its source SHA256 travels in `expectedSource`.
  It is generated offline by `testing/build_observed_xp.py --source <quest.jsonl>`
  from the pinned polestar Forever quest table; no runtime queries or model
  changes. Missing/zero denominators produce `absent (api)`, never a divide by
  zero. In particular quest 8464 at level 58: `amount=6386`, `expected=6200`,
  `multiplier=1.03`; the cause of the bonus remains unexplained.
- `multiplier = amount / expected` is a diagnostic ratio, **not a drop or XP
  rate**, and not a claim that the model is correct. Old carried-forward rows
  lack these additive fields; do not backfill them from loot or mark them fixed.
  Dump schema remains 2 / lean export 3. The importer already preserves extra
  row keys unchanged; the capture gate verifies exact row round-trip.

Rules:

- **Absent is never zero.** A field the client did not answer is the string
  `"absent (api)"`, never 0 or `false`; `api` names each missing reader and that
  capture path stops rather than guessing. An addon build with no `observed`
  section leaves it absent, which reads as "not captured", not "nothing happened".
  A character with no instance time writes explicit empty `xp`, `units`, `drops`
  tables, not a missing section.
- **`drops` is an observed sample, not a rate.** It carries what one character
  saw the client print; nothing derives a percentage from it, and `npcId` is the
  last hostile guid the client named rather than a proven loot-source link. A
  rate needs a denominator from a larger population, which this section does not
  pretend to be.
- **Buffers bounded.** `caps` gives the limits (4000 / 500 / 500). When a buffer
  fills the oldest row falls off and `dropped[name]` counts it; `messages` says
  how many chat lines arrived, parsed, or were hidden by the client. A truncated
  session is labelled, never silently shortened.
- **Loot slot readers are absent.** `GetNumLootItems` / `GetLootSlotLink` are not
  in the 70862 index, so `api.lootSlots = "absent (api)"`, the loot window is
  never enumerated, and `drops` come only from the chat message the client shows.
  `LOOT_READY` / `LOOT_OPENED` only refresh which creature was last named.
- **The one query.** `queries = {requested, results}` is the ledger for
  `GetItemInfo` on **known ids only**, from `NOTTHOTT_OBSERVED_IDS` in
  `ObservedIds.lua`, a file the operator supplies (the three Forever-custom ids
  are 287025, 274641, 275042). The shipped file is empty. With no file, zero
  requests; with ids, at most ten per session, at least two seconds apart, never
  in a loop over a range. A bigger sweep needs its own card, risk note and opt-in.
## The `exploration` section

The fog rectangles the client has revealed, per world-map zone, and the build they
were read on. Collected on every dump (`Sections/Exploration.lua`) with one
read-only `C_MapExplorationInfo.GetExploredMapTextures` call per zone map — the 24
Kalimdor and 26 Eastern Kingdoms maps. No grid scan, no per-rectangle call, and no
copy of the client's overlay table in the addon.

```lua
["exploration"] = {
  ["build"] = 70862,          -- client build at capture (GetBuildInfo)
  ["available"] = true,       -- false only when the client has no GetExploredMapTextures
  ["zones"] = {
    ["1411"] = { ["artID"] = 2169,
                 ["exploredRects"] = { { 160, 210, 382, 281 }, { 315, 256, 101, 247 } } },
    ["1454"] = { ["artID"] = 2176, ["exploredRects"] = {},
                 ["reason"] = "the client returned no explored fog rectangles for this map" },
    ["1412"] = { ["artID"] = 2170, ["error"] = "GetExploredMapTextures failed: …" },
  },
  ["reason"] = "…"            -- only when ["available"] = false
}
```

| field | meaning |
|---|---|
| `build` | the client build the geometry was read on. Rectangle offsets are build-coupled, so this stamp is what lets a reader tell a shifted build from newly explored ground. |
| `available` | `false` only when the client has no `GetExploredMapTextures`; the top-level `reason` says so. |
| `zones["<uiMapID>"]` | one record per queried map, keyed by the zone's map id as a string. |
| `zones[…].artID` | `C_Map.GetMapArtID(uiMapID)` — the join key. Absent with `artIDError` when the client has no `C_Map`. |
| `zones[…].exploredRects[]` | one explored rectangle as `{textureWidth, textureHeight, offsetX, offsetY}`, in client order. **Geometry only**: the client's call names no areas. |
| `zones[…].unreadableRects` | count of entries that did not carry four numbers. Absent means none; they are counted, never silently dropped. |
| `zones[…].reason` | present when the call succeeded and returned no rectangles. A city drawn unfogged and a zone with nothing revealed yet both land here; the import decides which, because it owns the overlay table. |
| `zones[…].error` | present when the call failed. There is no rectangle list in that record — a failed call is not an empty one. |

Rules:

- **No area ids in the dump.** The addon cannot name a rectangle without a grid
  scan (rejected: ~1,000× the call volume) or a bundled `WorldMapOverlay`
  (rejected: duplicates a table the repository already pins). The import joins
  each rectangle to `WorldMapOverlay` on `(artID, the same four numbers)` and
  reads `AreaID_0..3`.
- **A zero is a fact with a reason, an absence is not a zero.** A successful call
  that returns nothing writes `exploredRects = {}` plus a `reason`. A section that
  is absent means the capture did not read exploration (`/notthott off
  exploration`, or an addon older than `0.29.0`) — never "nothing explored".
- **The import refuses ambiguity.** Two overlay rows may share one geometry key
  (the shipped table has five rows at `0|0|0|0` on art 2031). Such a rectangle is
  counted as unresolved, not named from whichever row was written last, and a
  zone with unresolved rectangles never claims completeness. The resolved view
  lives in `wow-character/<slug>/`, not in this dump (`STATE-CONTRACT.md`).

## Envelope fields

| field | meaning |
|---|---|
| `dumpedAt` | capture time, Unix epoch seconds (client clock, UTC). Use this for age; it is the only field that says when state was read. |
| `dumpedAtText` | the same moment as the client formats it, for humans. Never parse it. |
| `reason` | `"manual"`, `"reload"`, `"logout"`, `"logoutStart"`, `"login"`, `"probe"`. |
| `addonVersion` | addon version that produced this block. Different characters in one file can carry different versions. |
| `errors` | list of one-line strings: sections that raised. A non-empty list means that section's data is suspect, not that the dump is unusable. |
| `timings` | `totalMs` and the slowest sections; diagnostics. |
| `disabledSections` | list of section names the player turned off. **Absent means nothing is disabled.** |
| `clientUnloaded` | `true` when the client had no character data at logout and nothing usable could be kept. Treat the block as stale. |
| `lastSkippedLogoutAt` | set when a logout capture was discarded because the client had already unloaded; the previous dump was kept on purpose. |

## What a missing field means

Never invent a value, and never read absence as zero:

- **absent section** → that data was not captured. Either the window never
  opened, the player disabled the section, or the addon that produced the block
  was too old to have it. Say "unknown", not "none".
- **absent `completedQuests`** → the quest log was not read. That is different
  from a character with no completed quests, which writes an empty table.
- **absent `nameFull`** → the client gave the given name only. Resolve the
  surname elsewhere or keep the short name.
- **absent `export`** → addon older than `0.22.0`. Use the full dump.
- **absent `disabledSections`** → nothing was disabled.
- **absent `legacy`** → the capture did not read the Legacy config (`/notthott off legacy`, or an
  addon build without the section). It is not a character with zero Legacy points.
- **absent `observed`** → the addon build that wrote the block had no `observed`
  section, or the player disabled it. It is not a session with zero XP lines:
  `xp`, `units` and `drops` are explicit empty tables on a capture with none.
  A row whose field is the string `"absent (api)"` names a client reader that did
  not answer; it is never a 0 and never a `false`.
- **absent `exploration`** → the capture did not read exploration (`/notthott off exploration`, or
  an addon build before `0.29.0`). It is not a character who has explored nothing.
- **absent `settings`** → not a character fact; ignore.

A character with an empty quest log, no guild, no bank and no auctions is valid
state. Absence of *content* is not absence of *capture*: the sections are there,
holding empty tables.

## Writing a compatible exporter

The minimum a reader needs is a `NotthottDB` with a non-empty `characters`
map whose keys are `"<Name>-<realmId>"` and whose blocks are tables. Everything
else degrades: a block with only `character.name` and `character.level` imports
as a character with a level and no captured sections.

A minimal, honest exporter:

```lua
NotthottDB = {
  ["schema"] = 2,
  ["characters"] = {
    ["Elan-6796"] = {
      ["character"] = {
        ["name"] = "Elan",            -- given name only, as UnitName returns
        ["nameFull"] = "Elan Sleazebagano",
        ["level"] = 60,
        ["class"] = "Mage",
        ["classToken"] = "MAGE",
        ["race"] = "Human",
        ["raceToken"] = "Human",
        ["faction"] = "Alliance",
        ["realmId"] = 6796,
      },
      ["quests"] = {},                 -- open quest log; {} is "none open", not "not read"
      ["completedQuests"] = { 867, 868, 869 },  -- quest ids, positional or keyed
      ["inventory"] = {},
      ["equipment"] = {
        { ["slot"] = "head", ["id"] = 19019, ["name"] = "Thunderfury", ["quality"] = 4 },
      },
      ["professions"] = {
        { ["skillID"] = 171, ["name"] = "Alchemy", ["rank"] = 300, ["maxRank"] = 300 },
      },
      ["dumpedAt"] = 1796271377,       -- Unix epoch seconds
      ["reason"] = "manual",
      ["addonVersion"] = "0.24.0",
      ["errors"] = {},
    },
  },
  ["last"] = "Elan-6796",
  ["NotthottInstall"] = "9f2c41d7b0a85e63c1d4f7a20b93e685",  -- optional: this installation, written once
}
```

Rules that follow from the format itself:

1. Write the whole `NotthottDB` global; SavedVariables are flushed as one
   chunk, so a partial write replaces the previous capture.
2. Key characters `"<Name>-<realmId>"`. The name is the given name; the id comes
   from the player GUID (`Player-<id>-…`) when the client exposes no realm name.
3. Use plain tables with string keys. The reader normalizes dense 1..n integer
   keys to lists, so a positional array is fine — but a **hole** in it truncates
   the list. Never leave gaps.
4. Emit numbers as numbers, booleans as booleans. A quest id as a string is
   accepted by the importer but counted as a malformed value; a boolean is not
   an id.
5. Do not write anything but data here. The file is parsed as a Lua literal by a
   hand-written reader; no code in it is executed.
6. Set `dumpedAt` on every capture. Without it a reader falls back to import
   time and every age you report is a lie.

## How Notthott.bot reads it

`wow-sync/router/scripts/wow_character_sync.py --dump <file>`:

```bash
python3 wow-sync/router/scripts/wow_character_sync.py --dump Notthott.lua --dry-run   # plan only
python3 wow-sync/router/scripts/wow_character_sync.py --dump Notthott.lua             # import
```

It parses the file with a stdlib Lua-table reader (no `eval`, no `loadstring`,
no `lupa`), iterates every character, builds one `wow-character/<slug>/` folder
per character, and validates every completed quest id against the polestar quest
database — unresolved ids are flagged, never dropped. `testing/import_stress.py`
mutation-tests that parser against malformed dumps.

The importer-side notes live in `wow-sync/NOTES-hermesaddon-dumps.md`.
