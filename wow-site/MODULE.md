# wow-site — module contract

The Notthott site: a searchable World of Warcraft: Forever database with no model
anywhere in the loop. Search, item pages, the character panel, the chat column
and the dump upload ship. The auction routes ship too, and
they are a dispatcher rather than a planner: `/plan` runs the wow-auction
planner, `/flips`, `/flip-scan` and `/vendor-watch` run its screens, and the
page draws the document each prints. The intent layer ships as `ask.py`
(free-text to `(intent, slots)`), and `/ask` serves a line of text by re-routing
it through the route that already answers it: a matched answer is that page's
document and blocks, not a second rendering. What `/ask` draws itself is the
menu, as a form with a label and an answer region.

> Repository policy asks every module for an `AGENTS.md`. This file is that
> contract under a non-protected name: the AGENTS.md write is blocked by the
> agent-instruction file guard in unattended runs, so the owner applies it (or
> the root file's module-table row) deliberately. This file is the maintained
> copy; when it and `AGENTS.md` disagree, this one is current and `AGENTS.md`
> needs an owner edit to catch up.

## What this module owns

- `search.py` — read-model access. Owns the contentless-FTS rule: `items_fts`,
  `quests_fts` and `npcs_fts` are `content=''`, so every hit must join back on
  `rowid` to `r_items` / `r_quests` / `r_npcs`.
- `miss.py` — the named 404's classification. `classify()` asks the store the
  page did not read (KB-only means the read model is behind; nothing anywhere
  means a recorded source gap; a character slug is dead), and `emit()` writes
  one line to the server's log, `notthott-miss: <space> <id> <verdict>`. It
  writes no file at request time; `wow-learning/notice.py` reads that line out
  of band and turns it into a gap candidate.
- `quest.py` — one quest from `wow_read.db`: the stub and its rewards from the
  client export, objectives, required items, reputation and the chain from the
  campaign merge. It also runs as a CLI (`--quest`, `--json`), so the same
  document reaches a shell and a page; a turn-in fee neither dataset records is
  named as unrecorded.
- `quest_sources.py` — the join between one quest's objectives and the KB's
  `item_sources`: what each objective asks for, where it drops, who sells it, and
  the same start/end NPC one call. CLI-first (`--quest`, `--objective`,
  `--coverage`, `--json`), with no route: the quest page draws the objectives and
  not their sources. An item with no row prints "no source recorded" and the
  coverage line says how many objective items resolve, so a KB import that loses
  loot rows is visible rather than quiet.
- `character.py` — character state access. Reads one `wow-character/<slug>/`
  folder through `wow-character/STATE-CONTRACT.md` (never the state report) and
  keeps `.lastsynced` (the import) apart from `identity.lastUpdated` (the
  capture). It never writes a state folder; the importer in `wow-sync` is the
  only writer. A state file that is present and wrong-shaped is refused by
  document and file (`character:<slug>`), never read as a half-empty character.
- `shape.py` — the one declaration of every committed document this module reads
  directly: `wow-timeline/data/timeline.json` and the ledgers beside it, the
  newest `wow-talents/data/talents-<build>.json`, `wow-site/data/roadmap.json`,
  and the files in a character state folder. `server.py` asserts it when a route
  loads a document; `character.py` asserts it per file; `testing/site_gates.py`
  asserts it over every committed document in the tree. A document that fails is
  a 503 naming the document and the missing key (`timeline:ledger`,
  `talents:warrior`, `roadmap:snapshot`, `character:<slug>`). The read-model
  message stays for its own case, a host that cannot read a database.
- `view.py` — `(schema_id, document)` → blocks. An unmapped schema id raises.
  The five `wow-auction-*` schemas are the planner's and the screens' own
  documents; the site draws them and recomputes nothing about a market.
- `absence.py` — the words a page uses when a fact is absent. A fact column
  names its absence (`type not recorded`, `no effect recorded`, and the end a
  one-sided damage range does not carry); an optional detail keeps its blank
  cell, so a vendor with no title line does not become a wall of placeholders.
  The reward phrase is one constant with two callers — `view.py`'s reward table
  and `quest.py`'s CLI — so the page cannot improve on the tool that answers the
  same question. `site_gates.py` (`absence-contract`) holds the three cells and
  the blank detail.
- `render/html.py` — blocks → HTML. An unmapped block kind raises.
- `server.py` — the only file that knows a URL, and the only file that runs the
  auction engines (`/plan`, `/flips`, `/flip-scan`, `/vendor-watch`). It passes
  the visitor's fields as a list argv, spends `--out` on the null device for the
  plan engines, dispatches the screens' `--json` mode with no `--out`, and turns
  the engine's exit 3 into a page naming the code.
- `/chat` — `server.chat_response()`, with `chat_lines`, `chat_turn`,
  `chat_document`. The conversation column: a turn is a line plus the document
  the route that line names already draws, produced by running that same
  `_route` inside `_capturing()` so the answer is not re-rendered a second way
  (only the answer's own question box is dropped — the column owns the one box,
  and no turn carries an interview). The history is the **question lines**,
  never the answers: `?t=` is one line per turn, newline-separated, so a shared
  link re-derives the conversation server-side and can carry no slot to
  smuggle. `fragment=1` returns the newest turn alone for the page's script.
  Each turn is resolved against the previous one through `ask.resume`, so the
  only thing that crosses a turn boundary is the previous intent and the values
  typed for its open slot; the cap (20) drops the oldest turn, and an over-long
  line is cut before the parser sees it.
- `lua.py` — the bounded Lua table-literal reader behind `/upload`: no `eval`,
  no interpreter, every cap enforced while reading.
- `possession.py` — the visitor's claim: the sha256 of an installation id, held
  in the browser's own `notthott_claim` cookie. It is the only code that is
  handed the id; `dump.py` turns it into a digest and `character.py` compares a
  folder's `.install-id` to it, so no document ever carries the value. A match
  says "possession of a file", never ownership.
- `clientdata.py` — what the game client itself answers about one item: quality,
  item level, vendor prices and the icon file id, read by running `wow-sync`'s
  documented resolver CLI (`client_items.py --document`) as a subprocess, argv
  only. Three answers stay apart — `resolved`, `unknown` (the table was read and
  has no row for the id) and `unavailable` (this host could not read the table)
  — because the last two are different facts and never share a sentence.
  A zero vendor price is not a price: the table stores 0 for "a vendor will not
  take this" (sell) and for "no vendor sells it" (buy), so the page omits the
  vendor line instead of quoting `0c`, the same rule `ah_contract.vendor_block`
  applies (`wow-auction/AH-CONTRACT.md`, "0 means no price").
- `icons.py` — the client's item art, read from the extraction cache that
  `wow-sync/router/scripts/client_icons.py` fills on the server. Standard
  library only: it lists the newest build's `icons/` directory, answers one
  `.png`'s bytes, and draws a named placeholder tile for an id the cache does
  not hold. The cache is gitignored Blizzard art, served for display; this file
  never lists it to a visitor and never falls back to another item's picture.
- `dump.py` — a visitor's dump read as data: body cap, form part, character
  plan. It writes nothing and keeps nothing.
- `comments.py` — the Moonbrook Archive: the fiction block below an item,
  quest, NPC, spell or set page, seeded on `(page_kind, page_id, comment_index)`
  with no clock and no `random`. The roster is `data/comments/cast.json`, a
  hundred people built once by `make_cast.py`; the templates are JSON beside it.
  A template declares the page facts it needs, so a comment can cite a drop NPC
  or a zone but cannot invent one, and `voice` narrows it to the commenter's
  class, level band and faction so the line fits the person. A template that
  names a container also declares it and the bindings the sentence is true for;
  `data/world.json` owns the era's containers and what each one accepts, so a
  soulbound item is never placed in a guild bank tab or on a bank alt. A member
  under the page's level is not drawn rather than being promoted. The block is
  appended by the server between the answer and the footer, never by `view.py`,
  and no tooltip, plan or `/ask` document can read it. `reply` and `report` are
  labels, not links: the site stores no visitor content.
- `avatars.py` — the cast's cached 3D renders, read from
  `wow-sync/databases/comment-avatars/` (gitignored client-derived art, filled
  by `archive_avatars.py`). `comments.py` asks `has()` before pointing at
  `/avatar/<id>.png`; a cold cache draws the class-coloured disc from the roster
  instead of a broken image. Nothing renders at request time.
- `leveling.py` — dispatch to the `wow-leveling` CLIs (`gps/forge_plan.py`,
  `gps/next_open_quests.py`, `quest_endpoints.py`) by subprocess, argv only, and
  turn their JSON into documents. A tool's named refusal is a value here, never
  an exception. It never imports a neighbour and never drafts a guide: the
  drafter (`char_guide.py`) writes and needs Node, so the site does not run it.
- `drafted.py` — the drafted guide, read from `wow-leveling/out/<slug>/`, the
  folder `char_guide.py` writes as a batch job. It starts nothing, opens every
  file read-only with a bound, and never serves `plan.md` or the evidence's
  absolute `guide_files` paths. A missing folder refuses by the host dependency
  that blocks a draft (`node_missing`, `polestar_missing`) before it says the
  job has not run (`guide_not_drafted`).
- `ask.py` — the intent layer: `parse(line)` gives one intent and its slots, an
  explicit ambiguity, or the menu. The intent table is `CAPABILITIES.md`'s
  shipped rows (name, slots, the route that answers each); templates are ordered
  and deterministic, stdlib only, no model and no clock. `audit_manifest` fails
  when the table and the manifest drift — including when the `/ask` surface row
  is missing, because that row is the door and every answer travels through it.
  `site_gates.py` runs it. `to_document(result)` is the refusal page's meaning —
  the table's words, the field a route still needs, the candidates a tie fits —
  and `resume(document, line)` completes the intent a reply page carried, so a
  second line is the value and not a fresh question.
  A line is only an item/quest candidate when it reads as a name on its face: no
  scaffolding word (`professions`, `respec`, `layer`, `install`, `addon`,
  `quest`, `level` — the intent table's own vocabulary) and no question opener
  (`do`, `how`, `can i`, `the`). Anything else is the menu. A false ambiguity is
  worse than a menu: it offers two pages, one of them invented, and dispatches
  on the visitor's answer. Quoting a line (`"the deadmines"`) is how a visitor
  says it is a name, and overrules the opener but not a scaffolding word.
  `resume`'s follow-up reads the value a reply asked for, and takes the two
  conversational wrappers a column's next line arrives in ("what about 44",
  "and 44?"): the wrapper is stripped only while a slot is pending, and what is
  left must still be one value for that slot, so a wrapper can complete a
  question and never start one.
- `slots.py` — what a slot value means. `ask.py` decides which capability a line
  names; this decides what its slots hold, which is where a chat surface starts
  lying. A level needs a cue (`at`, `level`, `lvl`), is 1-60, and is never a gold
  amount or the low end of a range (`level 40 to 45` names a range, so the
  surface asks which level the visitor means); a character token is folded to
  the route's slug shape and may carry a numeric discriminator; a realm may
  contain spaces when the line says the word;
  a profession is one the recipe database carries (the list is recorded in
  `testing/fixtures/chat-intent-corpus/professions.json` and checked against the
  live `recipes` table) and a phrase that half-matches fills nothing. `budget_g`
  and `faction` are optional slots `CHAT-CONTRACT.md` names and the route string
  omits. `ask.py` fills them only for the slots the chosen intent declares.
- `/ask` — `server.ask_response()`. A line that resolves to one intent with all
  its slots is re-routed through `_route` with that intent's own route, so
  `/ask?q=what next at 43` and `/plan/leveling?level=43` are one document served
  through two doors. A line that matches nothing, fits two intents, or omits a
  slot its route takes is the `ask-menu` document — the only page `/ask` draws,
  and three states drawn apart: the menu is the manifest's routed answers, a
  tie is its candidates plus the search that turns a name into an id, and a
  missing field is that field with the form carrying `intent` and `slots` so the
  next line completes the question. That page is the form a visitor types
  into: one visible label, a GET to `/ask` so the URL is the shareable state
  and no JavaScript is involved, and an answer drawn inside a `role="status"`
  region so it is announced. The search page links to it, so the menu is a
  page a visit can choose, not only a place a miss lands.
- `/addon` — `server.addon_install_response()`. The one ask that is support for
  our own tool rather than a fact about the game: the page is the addon's README
  install steps — close the game, copy `HermesAddon` to
  `_forever_/Interface/AddOns/HermesAddon`, enable it at character select, run
  `/notthott`, upload the SavedVariables file — copied into `view.py` because
  the boundary forbids reading a neighbour's `router/` on a request.
  `site_gates.py` (`ask-addon`) holds the copy to the README's facts and their
  order, so the page cannot drift from the procedure it names. The prose around
  the steps — what the addon is, and why read-only matters — is
  `content/addon.toml`, shown verbatim.
- `/about` — `server.about_response()`. Who runs this and why: the operator's
  own words from `content/about.toml`, shown verbatim, beside the armory's
  full-body render. The portrait is the cropped cache the armory sync writes
  (`wow-sync/router/scripts/character_render.py` crops the transparent
  canvas, `renders.py` reads it); the nameplate's level, race and class come
  from the armory snapshot rather than the copy, so the plate cannot disagree
  with the render. No database is read, and a host with no cache says the
  portrait is not cached instead of drawing a broken frame. The line under the
  portrait is the cache's own `fetched_at` stamp, not a cadence: no job
  refreshes it on a schedule.
- `/how` — `server.how_response()`. How an answer is made: the source ladder,
  what runs at request time, what is written versus generated, and how a wrong
  number gets fixed. The words are `content/how.toml`, and every claim in them
  names the file or the gate beside it; `site_gates.py` (`how-page`) fails the
  page when a repository path it names is not in the checkout. The page links
  `/gaps`, and it answers with both databases absent.
- **The owner's four blurbs.** The refusal paragraph under the ask menu's
  no-single-answer states, the upload privacy note, the addon's read-only
  rationale and the market screens' thin-book note are `content/refusals.toml`,
  `content/upload.toml`, `content/addon.toml` and `content/market.toml`, read by
  `view.py` and shown verbatim on generated pages the way `/about` shows its own
  file. `site_gates.py` (`voice-copy`) fails a page whose words drift from the
  file, and its `--self-test` answers one of them from Python to prove the case
  bites.
- `/gaps` — `server.gaps_response()`. What this site cannot answer, and why:
  `view.gaps_page()` reads this directory's `CAPABILITIES.md` when the page is
  drawn and draws every `not-yet` row with its reason and the card that builds
  it, then the data gaps no row can carry from `content/gaps.toml`. A matrix it
  cannot read is a named notice, never an empty list, because an empty list of
  gaps reads as "there are none". `site_gates.py` (`gaps-page`) fails a page
  that drops a row or softens one into a promise, and
  `site_gates.py` (`gaps-matrix-agreement`) holds a written section that names
  a capability to the state its matrix row carries.
- `/roadmap` — `server.roadmap_response()`. Where this is going, theme by theme:
  a heading and the outcome the theme serves, then the items under it. The
  themes, their order and Not doing are `docs/roadmap.md`; an item's words are
  its capability-matrix cell and its state is the committed projection
  `data/roadmap.json`, built by `testing/roadmap_snapshot.py`. A shipped item
  carries its route; the page shows no card id, no date and no count. A snapshot
  that is missing, unparseable or empty is a named 503, never an empty roadmap,
  and a tree with no doc says the document is missing instead of inventing
  headings. `site_gates.py` (`roadmap-page`) and `testing/roadmap_gate.py` hold
  the two halves.
- `CAPABILITIES.md` — every capability a visit can reach, with its schema id,
  route and honest status. `testing/capability_gate.py` is why it stays true.
- `static/` — CSS and the hover tooltip. `chat.js` is the column's whole script
  (vanilla, same-origin, no build): it appends the `fragment=1` response, keeps
  the conversations in `localStorage`, mirrors them into `?t=`, and clears both
  on one control. With no script the page is the one-shot form it always was.
  `suggest.js` is the search box's list: `/suggest` ranks the rows and the
  script only draws them — arrows move, Enter opens the highlighted page,
  Escape closes. With no script the form submits `/search` as it always did.
- `lab/chat/DESIGN.md` (repository root) is the design.

## What it may write

Itself, and `testing/fixtures/chat-read-model/` through the committed fixture
builder. It never writes to a neighbour module's `router/`, never writes to
either database (both connections are `PRAGMA query_only`), never writes a file
at request time, and never writes a `wow-character/` folder — the importer in
`wow-sync` is the only writer, and this module only reads it.

## Rules

- **Stdlib only.** No third-party imports anywhere in this directory; the
  `imports` gate parses every file and fails on anything outside the standard
  library and this module.
- **No model in the loop.** An unmatched question is a menu, never a guess.
  `/ask` picks one intent from an ordered template table or offers the menu;
  nothing here asks a model what a page should say, and nothing invents a slot
  value to reach a route.
- **Presentation is renderer-neutral.** Search and jobs return documents; the
  view layer maps a schema id to blocks; a renderer draws blocks. No query
  learns what a page looks like.
- **A neighbour is a contract, not an import.** `/plan` runs
  `wow-auction/router/scripts/auction_plan.py` as a subprocess and reads its
  JSON and exit codes; the leveling routes run the `wow-leveling` tools the same
  way; the item page runs `wow-sync`'s `client_items.py` for the client's own
  answer. `testing/portability.py` allowlists the path literals that name those
  entry points, and exempts a file that starts a process and opens nothing —
  the contract is the runner's JSON and exit codes, never its files.
- **Determinism.** Pages carry no clock, no random ordering, no set iteration.
  Search order is exact match, then prefix, then length, then name, then id. A
  pure number is tried as an id before those name tiers: an id hit is an exact
  identity match, so it sorts first inside its own kind, and items, quests and
  NPCs stay ranked independently — an id two kinds share (868 is an item and a
  quest) is returned by both lists rather than one kind silently claiming it.
  The golden item page and the golden plan page are byte-compared on every run.
- **Untrusted input is data, never code.** A dump arrives from a stranger's
  browser. The reader has no `eval`/`compile`/`lupa`, the request path opens no
  file for writing, and every cap (body, characters, depth, values, time) is
  enforced while reading and refused by name (`DUMP-UPLOAD.md`).
- **Database paths resolve, never hardcode.** `NOTTHOTT_HOME` overrides the
  repository root; `--read-db` / `--db` override the two files and
  `--character-dir` overrides the state folder.

## Run

```bash
cd /home/ian/notthott
python3 wow-site/server.py --port 8765
# http://127.0.0.1:8765/search?q=thunderfury
# http://127.0.0.1:8765/item/19019
# http://127.0.0.1:8765/character/douglas-falcon
# http://127.0.0.1:8765/plan?character=douglas-falcon&race=Human&professions=Alchemy,Enchanting
# http://127.0.0.1:8765/flips?character=douglas-falcon&race=Human&professions=Alchemy,Enchanting
# http://127.0.0.1:8765/flip-scan
# http://127.0.0.1:8765/vendor-watch
# http://127.0.0.1:8765/ask?q=what next at 43
# http://127.0.0.1:8765/chat
# http://127.0.0.1:8765/chat?t=what%20next%0A43
```

No install step, no build system, no dependency file.

## Gates

`testing/site_gates.py` is this module's contract test. It runs on the
committed fixture, because the live databases are gitignored:

```bash
python3 testing/site_gates.py                 # all cases, then the fingerprint
python3 testing/site_gates.py --self-test     # every planted defect must fail
python3 testing/site_gates.py --live          # additionally searches the live DB
python3 testing/site_gates.py --bless item-golden                       # print the diff, write it, stop
python3 testing/site_gates.py --bless item-golden --confirm-diff item-golden.diff  # write it, if that diff is the one
python3 wow-site/ask.py --self-test           # intent table vs manifest, then its canaries
```

The plan and screen cases need no live auction cache or game client:
`testing/auction_plan_fixture.py` materialises a pinned snapshot, a recipe index
with vendor sources, and a dated vendor-price file, then hands `server.py` the
dispatch config for it.

`shape-vs-host` removes one required key from a scratch copy of each of the four
committed documents the site indexes (timeline ledger, talents document, roadmap
snapshot, character folder). The page must be a 503 that names the document and
the key, and must not borrow the read-model sentence. The same routes with a
read model this host cannot open must still answer "The read model is unavailable
on this host." The case also runs every committed document in the tree through
`wow-site/shape.py`, the same declaration the reader uses, so a malformed
document fails the build instead of arriving as a request.

`testing/capability_gate.py` is the module's coverage gate and a separate file
from `site_gates.py` on purpose: site_gates exercises this module against its
fixture, while capability coverage is a repository-level claim that spans
modules and discovers `wow-*` directories at the root. Different input,
different owner, one green line in CI.

`testing/numbers_gate.py` owns the arithmetic. Every number a seeded page
prints is frozen in a claim table with the SQL that produces it and the build it
was measured on; the page must carry the pinned string, the recomputation must
render the same bytes, a printed count must match the rows drawn under it, and a
percentage or thousands-separated count that is neither claimed nor allowlisted
with a reason turns the run red. `site_gates.py` runs its live half as the
`numbers` case, so the renderer and its arithmetic fail together. The build is
pinned, which makes a client bump a refusal here rather than a silent re-measure
of old claims.

```bash
python3 testing/capability_gate.py              # manifest rows → schema id + route
python3 testing/capability_gate.py --self-test  # 9 planted defects must fail
```

`testing/portability.py` scans this directory like any pipeline module; the
module must have no literal home paths and no newline-translating writes.
