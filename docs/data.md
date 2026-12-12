# Data: what the site reads, and how it stays fresh

The site is read-only over seven data trees and one code namespace. This page
lists those request-time dependencies, plus a separate source discovery index
for tools used to answer WoW questions but not read directly by the site. The
question "which data is stale right now" should be answerable from a document,
not from a 409 message on a page.

`testing/data_census.py` is the live answer and the gate that keeps this table
true:

```bash
python3 testing/data_census.py            # every dependency, its age, its status
python3 testing/data_census.py --check-doc # this page vs the code (CI)
```

## The loop

One dependency can refuse a page: `ah-cache`, the current-state auction
snapshot. It is fresh for **180 minutes** and then it refuses, on purpose. The
refresh is one command and it is silent on success:

```bash
python3 wow-auction/router/scripts/wow_ah_sync.py
```

Exit 0 means the cache was swapped in one transaction and a line was appended to
the sync log under the operator state directory. Exit 3 is a named refusal in
JSON (`missing_credentials`, `auth_failed`, `api_failed`, `missing_dependency`)
and nothing was written. `--dry-run` resolves the scope and prints the endpoints
without a network call or a write; `--self-test` proves the scope resolution
against a canary settings file with no network at all.

Market scope (region, faction, ruleset, house, cut) and player scope (character
slug, professions) come from `ah_settings.py`: CLI, then `WOW_AUCTION_*`
environment, then the committed defaults. The refresh script names no house, no
character and no ruleset, which is why it can be re-pointed at another market
with a flag instead of an edit.

**The command lives in the repo, and that is the fix.** It used to live outside
the tree at `~/.hermes/scripts/wow_ah_sync.py` with two hardcoded paths into a
directory that no longer exists (`wow-tools`), so it died on
`ModuleNotFoundError: db_paths` and nothing had refreshed the snapshot for a
day. The first symptom was a 409 on two pages, which is exactly backwards: the
refresh path rotted silently and the page reported it. The canonical script now
resolves the repo root from `NOTTHOTT_HOME` or its own location, derives the
scope from `ah_settings`, and imports the DB client by explicit path — so the
next directory move breaks a named refusal inside CI, not a cron job nobody
watches.

A compatibility file remains at `~/.hermes/scripts/wow_ah_sync.py` because the
hourly job invokes it by name. It is a dispatcher and nothing else: it resolves
the repo root (`$NOTTHOTT_HOME`, then the deploy checkout `~/notthott-live`,
then a dev tree), prefers the deploy checkout that tracks `origin/main`, and
`exec`s the in-repo script. There is exactly one implementation of the refresh,
and the scheduled run uses released code. It must not grow logic; if it ever
disagrees with the in-repo file, the in-repo file wins and the dispatcher is the
bug.

**The schedule is an hourly cron job**: `0 * * * *`, `--no-agent`,
`--deliver telegram`, running that dispatcher. Its live id is whatever
`hermes cron list` reports for script `wow_ah_sync.py`; the id is bookkeeping and
rotates when the job is re-created, so it is not written down here. It was
created on the owner's standing permission that synced cache data may always be
refreshed, and the 180-minute bound leaves a 3x margin at hourly. The page does
not own the interval: change that job in place, never by adding a second one.

## What a stale snapshot looks like

Past the bound, the four auction routes answer `409 stale_snapshot` and the page
names the snapshot id, its age and the bound. That is correct behaviour and it
must not be relaxed: a page that serves old prices behind a warning is a page
that prices a wrong decision. The defect is the stale data, never the refusal.
The same routes answer `409 settings_incomplete` for a bare request, because a
visitor supplies their own character, professions and faction or race — that
refusal is also correct and is not a data problem.

## The dependencies

| id | what | source | refresh | bound | when stale |
|---|---|---|---|---|---|
| `ah-cache` | the auction snapshot every price is read from | Blizzard Forever auction API, house scoped by ah_settings | `python3 wow-auction/router/scripts/wow_ah_sync.py` | 180 min | 409 stale_snapshot on /professions, /flip-scan and /flips, and on a scoped /plan; the page names the snapshot id, its age and the bound |
| `knowledge-base` | items, quests, spells and sets | the gBlaku Forever KB, refreshed from upstream | `python3 wow-sync/router/scripts/wow_kb_refresh.py --force` | none | the page renders what the KB carries and no age claim; a thin or unreadable KB is a 503, not a priced page |
| `read-model` | the derived search and quest façade | built from the KB, the quest merge and the pinned quest dataset | `python3 wow-sync/router/scripts/wow_read_build.py` | none | search and quest pages answer from the previous read model; a missing one refuses by name |
| `character-state` | quest log, reputations and the armory snapshot | an in-game addon dump, imported by the character importer | `python3 wow-sync/router/scripts/wow_character_sync.py --dump <HermesAddon.lua> --force` | none | the page prints the capture stamp it was built from; a stale character is stale in the open, never silently fresh |
| `client-tables` | item stats, icons and appearance | the client export for one pinned build | `python3 wow-sync/router/scripts/client_build_probe.py` | none | names resolve against the pinned build; an unlisted id renders as (name unresolved), which is the client's answer, not a guess |
| `route-model` | the leveling planner's route and levels | the vendored polestar checkout (gitignored, host-local) | `git -C wow-leveling/router/polestar/polestar pull` | none | the planner refuses by name when the route model is absent; it never plans from a guess |
| `quest-pack` | quest titles, zones and objectives | the Forever quest dataset the importer resolves ids against | `python3 wow-sync/router/scripts/wow_kb_refresh.py --force` | none | an unresolved quest renders as a bare id rather than a title |
| `auction-engines` | the pricing code itself, not data | wow-auction's scripts, reached through ah_settings.tools_dir() | `git pull (tracked code, no refresh command)` | none | a missing engine refuses missing_dependency; this row is code and has no age |

## Source discovery index (not site request dependencies)

`testing/data_census.py` lists what the site reads at request time. It is not a
catalog of every source that can answer a WoW question. For an apparent data gap,
search the relevant source below before saying the data is missing. This table
records discovery paths; it does not promote a source above the field ownership
rules in `docs/data-precedence.md`.

| source | use it for | how to inspect | version / freshness / limits |
|---|---|---|---|
| Local `wow-client` + Forge | build-scoped DB2 fields, hotfixes, client caches | `python3 wow-sync/router/scripts/client_table_index.py --lookup <table.column>`; `python3 wow-sync/router/scripts/client_items.py --document --id <id>`; `forge gamedata hotfix --table <name>` | Local install is `wowf` build `1.60.1.71139`; table facts age by build, not wall clock. Some TACT-encrypted rows are unreadable. `wow-client/` is gitignored and absent from a fresh clone. |
| Blizzard Forever API | item, recipe, profession, ruleset, auction and profile endpoints | `python3 wow-sync/databases/recipes/recipe-db/blizzard_forever.py catalog`; `get <endpoint> ...`; `wow-auction/router/scripts/wow_ah_sync.py` for auction snapshots | Static item namespace reports build `1.60.1_70399`, older than the local client; use as a cross-check for static data until reconciled. Saved responses carry `retrieved_at`; dynamic market/profile data needs its own scope and freshness check. API endpoint coverage is not the same as server-only vendor stock. |
| WoW API reference | client function, event and widget definitions | `wow_api.search_api`, `lookup_api`, `get_event`, `get_namespace` | Documents addon API behavior; does not provide in-game data values. |
| Forever world dump + KB | server-owned vendor stock, drops, spawns and related source rows | `python3 wow-sync/router/scripts/loot_vendor_diff.py --document`; inspect the pinned `TDB_full_world_forever_2026_10_14.sql` and the KB through `db_paths.py` | Server dump is a dated pin; it carries server-specific fields the client does not. KB coverage is incomplete: compare against the dump before calling a missing KB row a game absence. /vendor-watch` has a different input contract: the vendor price is the client's own ItemSparse `BuyPrice`, projected into the KB's `items.buy_price_copper` at build time (1,749 of the 1,751 vendor-source ids in build 1.60.1.71139), joined to the KB vendor-source rows; a dated `--vendor-json`/`$WOW_AUCTION_VENDOR_JSON` file overrides it and TSM SavedVariables (`tsm_vendor.py`) is the last resort for a KB built before that column existed. `wow_vendor_watch.py` refuses when the source is missing, empty or undated. Item DB2 sell-back values are not a substitute. |
| Addon dump + Armory | player-specific state and observed in-game values | `wow-sync/router/scripts/wow_character_sync.py --dump <HermesAddon.lua>` or `--armory <slug>` | Dump values are capture-time evidence; Armory is a refreshable profile snapshot and lacks some player state such as quest log, wallet gold and bags. |
| Alexandria / Wowhead / ForeverDB / web retrieval | external corroboration and research when project sources need comparison | Alexandria `wowhead-com` with `data_env: 16`; `web_search` / `web_extract`; ForeverDB provider; Wowhead MCP as a limited verification oracle | External pages can be stale or describe another client flavor; providers may fail or have incomplete coverage. Wowhead MCP has an hourly quota and is not a runtime source. Record the provider/page and observation time; verify field semantics before using it. |

**Negative-result rule:** report exactly which source, endpoint or field was
checked and what it returned. Distinguish a source miss, an unavailable or
incomplete source, and an unresolved game fact. A missing row in one index is
not proof that the data does not exist in Forever.

**Maintenance:** update this index and the owning source recipe when a source,
lookup tool, endpoint, build caveat or freshness contract changes. This is the
reusable map for future investigations, not just session notes.

### Why only one row carries a bound

A time bound is a claim that the data goes wrong with age. It is true of prices,
which move, and it is not true of the rest: a quest title does not rot, an item
table is pinned to a client build, and the route model is versioned by its own
commit. Giving those rows a time bound would produce a page that refuses
correct-not-new data, which trains an operator to ignore refusals. So each of
them carries the check that actually stands in its place — a content floor (the
KB must hold at least 30,000 items and 4,000 quests), a shipped table for the
pinned build, or the named refusal the loader already raises.

The freshness watchdog (`wow_db_freshness_guard.py`) runs on the host with
tighter warn/stale thresholds than the site's serving bound. Those are operator
alerts, deliberately early; they are not the site's contract and a WARN from the
watchdog does not mean a page is refusing.

### Character state is the one dependency an operator cannot refresh alone

`character-state` is written by the importer from an addon dump captured in the
running game. The armory import can refresh identity, gear, professions and
stats without the client, but it carries no quest log, so a quest-log refresh
needs a dump. That is the one row in this table whose refresh command has a
prerequisite only the account holder can produce. Everything else on this page
runs unattended.

## Measured before the v0.9.1 tag

Taken with `python3 testing/data_census.py` on the serving host, 2026-12-05 at
17:35Z. Ages are against the snapshot's own stamp, not a directory mtime.

| id | age at that moment | verdict |
|---|---|---|
| `ah-cache` | 34 min, snapshot `20261205T160302Z`, 134,691 house rows over 5,827 items and 91,598 commodity rows over 1,367 items | inside the 180-minute bound |
| `knowledge-base` | 23.5 h | content floor met |
| `read-model` | 13.5 h | present |
| `character-state` | 83.0 h, the oldest of six character folders | no bound; the page prints the stamp |
| `client-tables` | 11.5 h | pinned build present |
| `route-model` | 64.3 h | no bound |
| `quest-pack` | 64.3 h | no bound |
| `auction-engines` | 43.4 h since the last code change | no bound |

## Two trees that are not dependencies

`wow-sync/databases/characters/` looks like character state and is not: the site
reads `wow-character/<slug>/`, and nothing reads the database copy. It is a
stale duplicate that a census driven by an eyeballed directory list would report
as a 43-hour-old dependency. This page is generated from what the code resolves
for that reason.

`wow-sync/databases/recipes/recipe-db/` inside the same tree holds code as well
as a vendored KB copy; only its code is a dependency (`auction-engines`), and its
age means nothing.

## Adding a dependency

Add the row to `testing/data_census.py`'s manifest with a resolver that goes
through the module the site already reads through, then add the matching row
here. `--check-doc` refuses a row the code does not read and a dependency the
page forgets; changing a reader's bound without changing this table is the same
red. The self-test plants each of those four disagreements and requires the
catch, so the gate cannot pass by finding nothing.

## The client tables

`wow-sync/databases/polestar/data/sources/client-tables/<build>/` holds what was
read off the game client for one build. The site reads it through
`wow-sync/router/scripts/client_items.py` (the documented CLI), never by
importing it.

A build directory is read in one of two shapes, and both are the same table:

| File in `<build>/` | What it is |
|---|---|
| `ItemSparse.csv`, `Item.csv` | the export (a fresh `forge` run) |
| `client_items.sqlite3` | the export, parsed once: `items`, `icon`, `models` and a `meta` table |
| `icons/<fileDataId>.png` | the client art for the icon ids the table records |
| `source.json` | product, build and the exporter's notes |

**The SQLite is the record.** The export CSVs are inputs: after a build has been
cached, the CSVs are pruned to reclaim disk, and the site answers from
`client_items.sqlite3` instead. `meta` keeps the provenance of the export the
cache was built from (`sha256`, `sparse_size`, `stats`), so the cache still says
which export it describes. `client_items.py --cache-build` writes the cache from
the CSVs; `--stats` prints the build, the file that answered and whether that
was `csv` or `cache`.

A directory with neither a CSV nor a usable cache is a named refusal
(`client_table_unavailable`, exit 3), not "the client has no row for this item" —
and never a page that prints the path it looked in.

### The index of every table

`wow-sync/router/scripts/client_table_index.py` without `--lookup` walks `forge
gamedata list` and writes
`wow-sync/databases/polestar/data/sources/client-tables/index.json` (schema
`notthott-client-table-index/1`): every table with its fileDataID, its columns
and its row count, plus the forge build and the WoWDBDefs commit that produced
the reading. That file is tracked, and `testing/coverage_gate.py` checks the
committed index. Check before saying a field is missing from the client:
`--lookup <table.column>` names the table and column that carries it, or proves
neither does.

Coverage at build `1.60.1.71139`: 1,160 of 1,161 tables. The failure is
`ExteriorComponentGroup` — a zero-record table whose WoWDBDefs definition stores
two fields where the file has three, a definition bug rather than absent data.

**Currency.** `forge gamedata check --wow wow-client --defs <defs>` compared 71
maps and 22,055 files against the CDN index and found two undownloaded files
(`Test Dungeon` 857697, `Manor Mistmantle` 7937200); every other file matched.
So the local reading tracks the CDN for DB2 data.

**Hotfixes are not readable on this host.** The client copy carries no
`Cache/ADB/<locale>/DBCache.bin`, and `forge gamedata hotfix` refuses with "no
client folder whose .flavor.info names wowf" while `gamedata list` opens that
same folder. Until a client session writes that cache (or it is copied from the
install), a hotfix override cannot be told apart from a table row, and the index
carries no hotfix column — treat hotfix state as unknown, never as "no
overrides".

`testing/site_gates.py`'s `client-block` case asserts the agreement: it builds
the cache from the committed fixture export, deletes the CSVs, renders the item
page, and requires the same client section the export produced, with the reader's
reported file present. `testing/provenance_gate.py` owns the build id: every
place that names a build must name `meta.build`.
