# wow-timeline — how the ledger is built, and how the page is drawn

This module answers one question — *what changed, when* — for every client build
this tree can read. The answer has two halves and they live here:

- a **ledger** per build, `data/timeline/<build>.json`, computed from two
  exports and nothing else;
- a **document**, `data/timeline.json`, which is the ledgers plus the
  hand-written pre-history and the hotfix snapshots.

The page is the last step and it is not this module's: `wow-chat/view.py` maps
the document to `timeline` blocks and `wow-chat/render/html.py` draws them.
Nothing here knows what a page looks like.

## Where the inputs come from

```
wow-timeline/
  client-tables/<build>/     gitignored cache: <Table>.csv + source.json
  hotfixes/*.json            gitignored cache: the hotfix sweep's snapshots
  data/timeline/<build>.json committed ledger, one per build
  data/timeline/server.json   committed projection of the world dump's dated
                              `updates` log (the server side)
  data/timeline.json         committed document (builds + pre-history + hotfixes
                             + server log)
  data/prehistory.json       hand-written nodes before the first export
  tests/fixtures/builds/     two tiny synthetic exports for the contract test
  tests/golden/              the bytes those fixtures must produce
```

`client-tables/<build>/source.json` is the export's own record and the only
place a date may come from. A wago cache carries:

```json
{"product": "wowf", "build": "1.60.1.69913", "kind": "wago export",
 "url": "https://wago.tools/db2/{table}/csv?build=1.60.1.69913",
 "fetched": "2026-12-04", "tables": ["Item", "..."],
 "notes": ["the fetch date is this export's own stamp; it is not the release date"]}
```

The build fetches nothing. `https://wago.tools/db2/<Table>/csv?build=<version>`
is how a cache is filled (`curl -o client-tables/<build>/<Table>.csv '<url>'`),
and the twelve files for the two builds the committed ledgers cover are the
only network this module has ever needed. A fetch date is a fact about the
fetch; the page prints it as *export fetched*, never as a release date, because
this tree has no source that states when a build shipped — the pre-history file
is where a *reported* release date may appear, with its source named.

The two committed builds, `1.60.1.69913` and `1.60.1.71139`, each carry a
sha256 per table in their ledger, so a ledger names exactly the bytes it read.
Build `1.60.1.71139` was cross-checked against the operator's own client export
(`wow-sync/databases/polestar/data/sources/client-tables/1.60.1.71139`): same
columns, same rows, plus the 27 `Item` and 26 `ItemSparse` records the client
export had to skip because its TACT chunks are encrypted. The ledger uses the
wago side of both builds so the diff compares like with like.

## `build.py`

```
python3 wow-timeline/build.py --all                    # every cached build, then the document
python3 wow-timeline/build.py --build 1.60.1.71139     # one ledger, then the document
python3 wow-timeline/build.py --server <dump.sql>      # the server log, then the document
python3 wow-timeline/build.py --document               # document only, from committed ledgers
python3 wow-timeline/build.py --check                  # rebuild in a temp dir, compare bytes
```

`--tables-root` and `--data` move the inputs and outputs; the defaults are the
directories above. `--server` takes the path explicitly, because the dump is a
build-time cache and no module embeds a host path. A refusal exits 3 and names
its reason: `missing_source`, `missing_build`, `bad_build`, `missing_table`,
`ragged_row`, `duplicate_row_id`, `duplicate_column`, `bad_encoding`,
`empty_table`, `bad_hotfix`, `bad_prehistory`, `bad_ledger`, `missing_dump`,
`bad_dump`, `bad_server`. Nothing is invented: a row the
exporter could not decrypt is absent from the export, and treating that as a
removal would be a lie, which is why both sides of a diff come from the same
exporter.

### The diff

A table's rows are keyed on the first column (`ID` in every export). Rows in the
new build only are `added`; rows in the old build only are `removed`; rows in
both with any shared column different are `changed`, and a changed row carries
`columns` (the ones that moved, capped at `cap.columns_per_row`, default 6),
`columns_moved` (the full count) and `delta` (`{column: [before, after]}`).
Values stay strings end to end: a number is compared as the exporter wrote it,
so no float formatting can drift between builds.

The vocabulary the page prints `renamed` from is decided here, not guessed
there: a row counts as renamed when the only column that moved is `Display_lang`
in `ItemSparse`. Everything else is "changed".

A table present in one build and not the other is *not* diffed; it is named in
`tables_not_compared`. A column added or removed between builds is named in
`columns_added` / `columns_removed`, and only shared columns are compared.

`TABLES` is a tuple, not a directory listing: a new table becomes a ledger fact
when someone adds it and moves the goldens.

### The cap

Rows listed are capped **per kind** per table at `cap.per_kind` (default 8).
Per kind, because a table with 2,000 changed rows would otherwise list the ten
added rows that sort first and none of its changes. The full totals travel
beside the cap:

```json
{"table": "ItemSparse",
 "counts": {"added": 268, "removed": 36, "changed": 1980},
 "listed": {"added": 8, "removed": 8, "changed": 8},
 "cap": {"per_kind": 8, "columns_per_row": 6},
 "renamed": 40,
 "rows": [...]}
```

The listed rows are then ordered by entity id, the one order the ledger
promises; which kinds survived the cap is `listed`, never inferred from order.

### Determinism

- No clock. A build's `stamp` is `source.json`'s `fetched`, or `None` with a
  note saying there was no stamp. `--check` proves a rebuild is byte-identical.
- No randomness, no set iteration, no dictionary-creation order: builds sort by
  version tuple then build id, tables by name, rows by entity id, JSON keys with
  `sort_keys=True`.
- UTF-8, `\n`, two-space indent, one trailing newline. Non-ASCII item names are
  written as UTF-8, not escapes, so the diff of a golden is readable.
- `data/timeline.json` is a pure function of the committed ledgers, the
  pre-history and the hotfix snapshots, which is what lets a checkout re-derive
  it: `--document` into a temp dir, `cmp` with the committed file. The contract
  test does exactly that.

### Hotfixes

`hotfixes/*.json` are the hotfix sweep's snapshots. Each is
`{"kind": "hotfix", "id": ..., "stamp": "YYYY-MM-DD", "build": ..., "source":
..., "changes": [...]}`. Until the sweep writes one, the document carries
`{"snapshots": 0, "nodes": [], "note": "..."}` — zero because nothing is
cached, not a claim that the server overrode nothing. The note travels with the
number so the page can say which zero it is.

### The server layer

The client ledgers say what moved between builds. The server dump says what the
server itself applied, and it is the only dated source for vendor and loot
changes: `npc_vendor` and the `*_loot_template` tables are one snapshot, but the
dump's own `updates` table lists every SQL update it applied, named
`YYYY_MM_DD_NN_world_<subject>.sql`. `--server <dump.sql>` reads that table and
writes `data/timeline/server.json`; `assemble()` embeds it in the document, so a
page reader needs neither the dump nor a second file.

The projection carries the dump's own provenance (`dump`, bytes, sha256,
`db_version`, `core_revision`, the dump's completion date), the update totals
(`updates`, `released`, `archived`), a span, per-year totals, per-subject
counts, the released days, and the newest `SERVER_RECENT` release files. A
subject is read from the file name against a fixed keyword list, first match
wins; a name that carries none is counted as uncategorized, never guessed into
a category. `released` means applied by the server's updater after the base
dump; `archived` means folded into it. The date is the name's own date; the
table's `timestamp` column records when the dump loaded the file and is
deliberately not used as a ship date.

The hotfix sweep's snapshots stay separate: until it writes one, the document's
`hotfixes` section is the honest zero it already was.

## The page, as `wow-chat` draws it

`wow-chat/server.py` reads `wow-timeline/data/timeline.json` (the dataset
contract, read-only) and hands it to `view.blocks("timeline-page", document)`,
which produces one `timeline` block:

```
page        title, heading, subhead, scripts=["/static/timeline.js"]
timeline    builds[]   version, build id, stamp, baseline, tables[], notes[]
            prehistory[] nodes with a provenance mark
            hotfixes   the sweep's nodes and its zero-or-note
footer      the source line every page carries
```

Each build becomes a node with three densities:

1. **event line** — `patch · 1.60.1 · build 71139 · export fetched 4 December 2026`,
   the version as the headline, and a lede built from a fixed vocabulary over
   the counts (`40 items renamed; 1,980 ItemSparse rows changed; ...`);
2. **aggregate table** — one row per table: added, removed, changed;
3. **row diff** — the listed rows with `before → after`, the values a changed
   row moved, and a link to the item page where one exists. The hover card is
   the row's own detail; it is `:hover`/`:focus-within`, not a script.

Before the aggregate table the node draws its **patch notes**: the same counts
under `Items`, `Spells` and `Quests`, one sentence per table, so a reader who
does not know a `SpellEffect` from an `ItemSparse` can still see what moved.
The sentences are the ledger's numbers with fixed verbs; a table that did not
move says so. After the spine, the **server patch log** draws the dump's dated
`updates` projection: the provenance line, the subject table (`released` and
all applied), the newest release files, and the projection's own notes. No
count in either section is written by a model.

Everything above is server-rendered. `static/timeline.js` is an enhancement: it
tracks the node nearest the middle of the viewport, dims the ones further away,
moves the rail marker and updates the sticky readout. With JavaScript off the
page still carries every row, the readout names the newest build, and nothing is
missing. The gate asserts that: it renders the committed document, then requires
every listed row and every version in the static HTML.

No page sentence is written by a model. The lede, the counts and the cap lines
are templates over the ledger's numbers, so the same document always produces
the same sentence — `40 items renamed` is arithmetic, not prose.

## Tests and gates

```
python3 wow-timeline/tests/test_ledger.py            # the contract, green or red
python3 wow-timeline/tests/test_ledger.py --self-test # every planted defect must fail
python3 testing/chat_gates.py                        # the page, its golden and the no-JS rule
python3 testing/docs_gate.py                         # ATTRIBUTION.md rows for every source
python3 testing/portability.py                       # no home paths, no CRLF, no cross-module reach
```

The contract test rebuilds the fixture exports twice into two temp dirs, requires
identical bytes, and requires those bytes to equal `tests/golden/`. It then
re-assembles the committed document into a temp dir and requires it to equal
`data/timeline.json`, which is the part a checkout with no exports can still
prove. The server log has its own synthetic dump (`tests/fixtures/server/`), its
own golden (`tests/golden/server.json`) and the same two-builds-one-bytes rule;
a missing or malformed dump is refused by name. `--self-test` plants a clock, an
unordered ledger and a lying cap, and requires each check to go red.

## What this module does not do

- It does not parse prose into changes. A change is a cell that differs.
- It does not invent a build: no export directory, no `source.json`, no ledger.
- It does not read the clock for a date.
- It does not call a model, anywhere, at build time or at request time.
- It does not render HTML, own a route, or know a URL. `wow-chat` does that.
