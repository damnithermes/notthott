# Character state contract

What `wow-sync/router/scripts/wow_character_sync.py` guarantees about a folder
under `wow-character/<slug>/`, and what a consumer may rely on. Written for the
leveling pipeline (`wow-leveling/router/scripts/char_guide.py`) first; any other
consumer reads the same rules.

Applies from toolchain `0.2` (addon `0.23.1`). Toolchain `0.4` adds the
reputation document. The dump's own schema is a
different contract and is not described here.

**This document describes the exported files, not the storage behind them.**
The producer may keep its state in SQLite (see `lab/forever/DESIGN.md`) as long
as the rendered exports stay byte-identical; consumers depend on the files, and
a storage change that alters a byte of them is a contract change and takes the
same CHANGELOG and version bump.

## Folder

`wow-character/<slug>/`, slug = `first-last`, lowercased and ASCII-folded. The
importer owns the name: it moves a folder when a later capture resolves the
surname and records `migrated_from` in the run manifest. Never rename by hand.

The roster of every imported character is `wow-sync/router/characters.json`.

## Files

| file | required | content |
|---|---|---|
| `<given>-completed-quests.json` | dump-backed only | quest document, below. Prefix is the slug's first token |
| `<given>-reputations.json` | no | reputation document, below. Same prefix. Written when the dump carried a reputation table |
| `<given>-observed.json` | no | observed document, below. Same prefix. Written when the dump carried an `observed` section |
| `<given>-exploration.json` | dump-backed only | exploration document, below. Same prefix. Written on every dump import, including an explicit unknown |
| `<given>-completed-quests.json.prev` | no | previous quest document, written when the quest set changed |
| `.unresolved-quests` | yes | one quest id per line, empty file when none |
| `.quests-source` | no | `hermesaddon` or `armory`. Written by the import that wrote the quest file, so **absence means "unknown", not "armory"** |
| `.lastsynced` | yes | when the import ran, UTC ISO with `Z` and a trailing newline |
| `.install-id` | no | 32 lowercase hex characters naming the installation that wrote the capture; see below. Not an identity, not a credential, never rendered |
| `wow-armory-<slug>.json` | yes | identity, gear, professions, specs; below |
| `wow-armory-<slug>.log` | yes | one provenance line: dump name, dump key, capture time |
| `<SLUG>-STATE-REPORT.md` | yes | human-facing report. **Never parse it** |

An armory-only character (no dump ever imported) has no quest document, no
`.unresolved-quests` and no reputation document, and its `.quests-source` says
`armory`.

## Installation id

`.install-id` holds the dump's `NotthottInstall`: one random 128-bit value, 32
lowercase hex characters, which addon `0.25.0` and later write once per
installation and never change (`DUMP-FORMAT.md`).

It is a property of the **installation that produced the capture**, not of the
player. It is not an identity and not a credential: it proves nothing about who
owns a character, and a dump shared with somebody else carries the same value.
Its only consumer compares it with a possession claim the visitor already holds,
which is why every rule below is about keeping it out of sight.

Invariants:

- Written verbatim (lowercased) from the dump: only `--dump` writes it, and only
  when the capture carries a well-formed 32-hex value. A dump whose value is
  malformed is imported as if it carried none; the value is never repaired.
- The file follows the dump that wrote it, like the reputation table: a later
  dump with no `NotthottInstall` removes it, because that capture did not
  reconfirm an installation. `--armory` neither writes nor removes it.
- Absent is ordinary state, never damage: a dump from an addon build before
  `0.25.0`, an armory-only folder, or a hand-written exporter has none. Nothing
  may require it, invent one, or turn its absence into a refusal.
- Two dumps from one installation carry the same value; two installations do
  not share one. A consumer relies on that and on nothing else.
- It never leaves the folder: not in the state report, the armory document, the
  run manifest, the roster (`wow-sync/router/characters.json`), a log line, an
  error page or any HTML. `testing/site_gates.py` greps rendered output and the
  importer's own output for a known value and fails on a hit.

## Quest document

Required keys: `character`, `captured_from`, `completed_count`, `resolved`,
`unresolved_ids`, `quests`. Optional: `ignored_values` (present on newer
imports only; treat as 0 when absent).

Invariants:

- `quests[].id` are integers, unique, ascending.
- `completed_count == len(quests) + len(unresolved_ids)`.
- `resolved == len(quests)`.
- `unresolved_ids` are ids the dump reported but the polestar quest database
  does not know. They are kept separate and flagged, never dropped silently.
- A row is `{id, name, level, zone, route_note}`; only `id` is guaranteed
  meaningful. `zone` is a map id, not a name.
- `ignored_values` counts quest-table values that were not usable ids.

A character with an empty quest log is valid state, not a broken one: fresh
characters have no completed quests.

### Open quest log

`log` is the quests the character is **holding**: accepted, part-done, or
complete and waiting on a turn-in. Optional (an older addon build captures no
`quests` section; absence means "not captured", never "empty log").

```json
{"id": 5050, "name": "Good Luck Charm", "level": 52, "zone": "Western Plaguelands",
 "complete": true,
 "objectives": [{"text": "Return to Janice Felstone her Good Luck Half-Charm.",
                 "have": 1, "need": 1, "done": true}]}
```

Invariants:

- `log[].id` are integers, unique, ascending.
- `complete` is a bool and is the only progress signal guaranteed: a complete
  row is one turn-in from paying out.
- `level` is `null` when the capture did not carry it; `zone` is the dump's zone
  *name* (unlike `quests[].zone`, which is a map id), and `""` when absent.
- `objectives` keeps the capture's order. A row is `{text, done}` plus `have`
  and `need` when the capture carried integers.
- A row without a usable integer id is dropped and counted in `log_dropped`;
  a row with no objectives is kept, because a complete turn-in quest has none.

Why it is persisted at all: a consumer that only knows the completed set cannot
see a quest the player has already finished the work for. `Little Pamela` (5142)
sat complete in the log while its follow-on, `Pamela's Doll` (5149), was two
minutes away and outside every drafted zone.

## Reputation document

The dump's own reputation table, persisted so a consumer never has to parse the
state report. A mapping keyed by faction name; each value is the dump's record:

```json
{
 "Ironforge": {"name": "Ironforge", "standing": "Friendly", "value": 8888, "ceiling": 9000, "floor": 3000},
 "Stormwind": {"name": "Stormwind", "standing": "Honored", "value": 16913, "ceiling": 21000, "floor": 9000}
}
```

`name` repeats the key because a consumer accepts this table dict-keyed or as a
list of the same records. `floor` is copied when the capture has it; no other
key is written.

Invariants:

- `standing` is one of `Hated`, `Hostile`, `Unfriendly`, `Neutral`, `Friendly`,
  `Honored`, `Revered`, `Exalted`. A standing outside that list is kept verbatim
  rather than dropped: a newer client's tier is data, not a parse failure, and a
  consumer sorts what it does not recognise last.
- `value` and `ceiling` are the client's numbers, never clamped. `value <=
  ceiling` holds on a real capture; a violation is written as captured, so a
  client bug stays visible instead of turning into plausible progress.
- Keys are ordered by faction name, case-insensitively, so re-importing the same
  dump is byte-identical.
- A row with no usable `name`, or an entry that is not a record at all, is
  dropped and counted in the run manifest as `reputation_dropped`. Duplicate
  factions collapse to the last record.
- Only `--dump` writes this file. An armory import refreshes the armory document
  and leaves the table alone.
- The file follows the dump that wrote it: a later dump with no `reputation`
  section removes it, because the older table was not reconfirmed by that
  capture. Absence is missing data, not "no reputations". An empty table writes
  no file at all.

**Not required, deliberately.** An armory-only folder has no dump to take a
table from, and an addon build can capture a dump with the section disabled.
Requiring the file would turn those folders into contract violations when they
are something else: state the producer does not have. A consumer treats absence
as unknown and says so.

## Exploration document

What the character has revealed, as area ids, per world-map zone. Built at import
time from the dump's fog rectangles (`DUMP-FORMAT.md`, the `exploration` section)
joined to the client's `WorldMapOverlay` table on `(UiMapArtID, w, h, x, y)`. The
addon never carries that table; the join is the importer's.

```json
{
 "character": "Douglas-6796",
 "captured_from": "Notthott-39.lua",
 "exploration": {
  "status": "complete",
  "clientBuild": 70862,
  "overlayBuild": 70862,
  "zones": [
   {"uiMap": 1411, "artID": 2169, "build": 70862, "overlayBuild": 70862, "buildMatch": true,
    "status": "complete", "rectsExplored": 4, "rectsDefined": 11,
    "explored": [160, 164], "missing": [1519, 1520], "missingTrusted": true, "unresolved": 0}
  ]
 }
}
```

Top-level `status` is one of `complete` (every zone is `complete` or `no-fog`),
`partial`, `absent`, `unavailable`, or `join-unavailable`.

Invariants:

- `zones[]` is sorted by `uiMap`; `explored` and `missing` are sorted integer
  area ids. `missing` is the zone's overlay area set minus `explored` — a set
  difference, not a guess.
- **`unresolved` is a count of rectangles the join could not name**, never a
  silent drop. A rectangle with no overlay row is `no-overlay-row`; two rows that
  share one geometry key with different area sets make it `ambiguous-geometry`.
  The first 20 are listed under `unresolvedRects` with their geometry.
- **A zone with `unresolved > 0` never claims completeness.** Its `status` is
  `incomplete` and `missingTrusted` is `false`: `missing` is a lower bound.
  Candidate areas of an ambiguous key are removed from `missing`, because a
  rectangle that could be either area must not be called unexplored.
- **A zero is not an absence.** A map with no fog rectangles in the client table
  is `no-fog` with a reason; a fogged map with none revealed is `complete` with
  `explored: []`, `missing` = every area, and a reason. A failed read is
  `read-failed` with the client's error and no `explored` list at all.
- **Absent is not zero.** A dump with no `exploration` section writes
  `status: "absent"` with a reason and `zones: []`. A capture whose client has no
  `GetExploredMapTextures` writes `status: "unavailable"`. Neither is a character
  who has explored nothing.
- **The build is stamped, not assumed.** `clientBuild` comes from the capture and
  `overlayBuild` from the table's directory. When they differ, every zone's status
  is `build-mismatch` and no completeness is claimed: a shifted build would
  otherwise read as newly explored ground.
- **A missing table is a named refusal.** No `WorldMapOverlay.csv` for the capture
  (the normal fresh-checkout case — the table is client-derived and never
  committed) writes `status: "join-unavailable"`, every stored rectangle counted
  as unresolved, and `missing` absent rather than `[]`.
- The file follows the dump that wrote it: every dump import rewrites it, so a
  later capture that did not read exploration replaces an older answer with an
  explicit `absent`. Re-importing the same dump is byte-identical.

## Legacy points (not exported yet)

No file in `wow-character/<slug>/` carries Legacy state today. The dump does carry it
(`DUMP-FORMAT.md`, the `legacy` section), so a future document is a new file, not a shape change.

When one is written, these are the contract, because they are the numbers a reader will get
wrong:

- **balance** is the client's unspent total, taken from the dump's currency entry. It is never
  computed from `level`, from node ranks, or from a guide.
- **spent** carries its label: `client` when the capture carried the client's own counter,
  `ranks` when it was summed from `Σ nodes[].rank` (exact — every Legacy rank costs 1 point).
  Both are usable; an unlabelled spent is not.
- **earned** is always derived (`balance + spent`) and is always labelled derived.
- Absent is unknown. A capture with no `legacy` section is not a character with zero points, and
  a character's `level` says nothing about another character's class plate.

## Observed document

The dump's `observed` section (`DUMP-FORMAT.md`), persisted so a consumer never
has to parse the state report. The file is keyed and written with sorted keys so
re-importing the same capture is byte-identical. Build stamp: addon `0.28.0`,
client build **71139**, against the **1.60.1 (build 70862)** API index.

```json
{"xp": [{"time": 1796271377, "amount": 340, "level": 58, "zone": "Blackrock Depths",
         "subzone": "", "groupSize": 1, "targetLevel": 58, "kind": "kill"}],
 "units": [{"entryGUID": "Creature-0-1-0-230-1234-0000ABCD", "npcId": 1234,
            "level": 58, "classification": "elite", "elite": true,
            "mapID": 230, "zone": "Blackrock Depths"}],
 "drops": [{"npcId": 1234, "itemId": 287025, "count": 1, "time": 1796271400}],
 "totals": {"xp": 1, "units": 1, "drops": 1},
 "caps": {"xp": 4000, "units": 500, "drops": 500},
 "dropped": {"xp": 0, "units": 0, "drops": 0},
 "api": {}, "messages": {}, "mapsSeen": {}, "queries": {"requested": 0, "results": {}}}
```

An empty Lua table normalizes to `{}`, not `[]`: a session with no queries has
`queries.results == {}`.

Required keys: `xp`, `units`, `drops`, `totals`. Optional: `caps`, `dropped`,
`api`, `messages`, `mapsSeen`, `queries` (copied as the capture carried them).

Invariants:

- `totals[name] == len(name)` for each of the three lists.
- Every `xp` row carries `time`, `amount`, `level`, `zone`, `subzone`,
  `groupSize`, `targetLevel`, `kind`; every `units` row carries `entryGUID`,
  `npcId`, `level`, `classification`, `elite`, `mapID`, `zone`; every `drops`
  row carries `npcId`, `itemId`, `count`, `time`. Optional fields such as
  `groupSizeSource` are copied when the client named them. New XP captures also
  carry `partyMembers`, `groupCountRaw`, `npcId`, `entryGUID`, `mobLevel`,
  `classification`, `elite`, `expected`, `expectedSource`, `multiplier`, and
  matched turn-ins carry `questId`. These additive keys survive unchanged;
  legacy carried-forward rows may lack them (never backfill from loot).
  `partyMembers` excludes self and `groupSize` includes self, so solo is 0/1.
  `targetLevel` is the compatibility alias of target-time `mobLevel`, not a
  post-death API read. `multiplier` is amount / the documented unbonused solo
  baseline, not a rate or a model correction. Missing denominators are explicit
  `absent (api)`. The schema is unchanged. A row missing a
  required field is **dropped and counted** in the run manifest's
  `observed_dropped`, and the import refuses: an XP line with no group size is a
  broken oracle, not a smaller number. `testing/observed_capture_gate.py` plants
  that defect and requires the gate to fail on it.
- `"absent (api)"` in a numeric or boolean field is a client reader that did not
  answer. It is a **value**, never a 0 and never `false`; a consumer must not
  coerce, clamp or sum it. `api` names the missing readers.
- `caps`, `dropped` and `messages` are the bounded-buffer summary: when a list
  fills, the oldest capture falls off and `dropped` counts it. A truncated
  session is labelled, never silently shortened.
- `queries` is the one-query ledger. `requested` is at most 10 per session and
  every `results[].id` came from the operator's `ObservedIds.lua`; with no file
  the ledger is empty and the addon made zero requests.
- Only `--dump` writes this file. It follows the dump that wrote it: a later
  dump with no `observed` section removes it, because that capture did not
  reconfirm it. **Absence is unknown**, not "no XP lines": a capture with no
  instance time writes a document with three explicit empty lists.

## Armory document

Two producers write `wow-armory-<slug>.json`, and they do not guarantee the same
keys. Consumers must read the keys they need and tolerate the rest; an exact key
set is not part of this contract.

**Dump import** (`wow_character_sync.py --dump`) guarantees `captured_at_et`,
`gear`, `identity`, `professions`, `source`, `specs`.

**Armory page** (`wow_armory_snapshot.py --armory`) additionally writes
`armory`, `fingerprint`, `source_kind`, `stats`. Its `identity` carries `name`,
`level`, `slug`, `class`, `race`, `faction`, `guild`, `region`, `ruleset`,
`specsByPoints`, `isOutdated`, `lastUpdated` — but no `nameComplete`, and
`surname` is `null` even for a two-token name, because the page gives one name
string.

For a dump import, `identity` guarantees `name`, `level`, `class`, `race`,
`faction`, `ruleset`, `slug`, `nameComplete`. `surname` is `null` and
`nameComplete` is `false` when the capture could not resolve a two-token name;
consumers must handle that rather than invent a surname. For either producer
`guild` may be `null`.

`identity.lastUpdated` (UTC, `Z`) and `captured_at_et` (ET, with offset) are
**capture** times: when the game state was read. They are not the import time.

`gear` maps a slot to `{name, id, quality}` plus optional `subType` and `stats`.
`name` reads `id <n> (name unresolved)` when the capture ran against a cold item
cache (a login seed). That is unknown, not empty.

## Freshness

- Age of the state is `now - identity.lastUpdated`. `.lastsynced` records when
  the importer ran and must not be used as the age: a week-old dump imported
  today has a fresh `.lastsynced` and stale contents.
- Cold capture markers: `character.zone` absent (the report says
  `unknown at capture`), no `played` section, id-only gear names.

## What the leveling pipeline may read

`*-completed-quests.json` (`quests[].id`, `unresolved_ids`, and `log` for what
the character is holding), `identity` for level, race, class, faction and name,
and `.quests-source` to refuse a folder with no quest log. Nothing else. Gear,
reports and the manifest are outside its contract.

A dump-backed folder is the only kind that can satisfy it: an armory-only
character has no quest log at all, which is why it is refused rather than planned
from. The armory page's identity does carry class, race and faction, so a future
armory-only guide is a data question, not a shape one.

## Changing this contract

A new required key, a removed key, or a changed meaning of an existing field
bumps the toolchain version and gets a `CHANGELOG.md` entry naming the consumer
that had to change. Additive optional keys need only the CHANGELOG.

Not yet enforced by a checker; `wow-leveling/router/scripts/char_guide_fuzz.py`
carries the state mutations that exercise it.
