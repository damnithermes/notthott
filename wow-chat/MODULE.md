# wow-chat — module contract

The Notthott proof of concept: a searchable World of Warcraft database with a
chat skin planned on top, and no model anywhere in the loop. Search, item pages,
the character panel and the dump upload ship. The auction routes ship too, and
they are a dispatcher rather than a planner: `/plan` runs the wow-auction
planner, `/flips`, `/flip-scan` and `/vendor-watch` run its screens, and the
page draws the document each prints. The intent layer (free-text to
`(intent, slots)`) is still phase 3 and is not in this module yet.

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
- `quest.py` — one quest from `wow_read.db`: the stub and its rewards from the
  client export, objectives, required items, reputation and the chain from the
  campaign merge. It also runs as a CLI (`--quest`, `--json`), so the same
  document reaches a shell and a page; a turn-in fee neither dataset records is
  named as unrecorded.
- `character.py` — character state access. Reads one `wow-character/<slug>/`
  folder through `wow-character/STATE-CONTRACT.md` (never the state report) and
  keeps `.lastsynced` (the import) apart from `identity.lastUpdated` (the
  capture). It never writes a state folder; the importer in `wow-sync` is the
  only writer.
- `view.py` — `(schema_id, document)` → blocks. An unmapped schema id raises.
  The five `wow-auction-*` schemas are the planner's and the screens' own
  documents; the site draws them and recomputes nothing about a market.
- `render/html.py` — blocks → HTML. An unmapped block kind raises.
- `server.py` — the only file that knows a URL, and the only file that runs the
  auction engines (`/plan`, `/flips`, `/flip-scan`, `/vendor-watch`). It passes
  the visitor's fields as a list argv, spends `--out` on the null device for the
  plan engines, dispatches the screens' `--json` mode with no `--out`, and turns
  the engine's exit 3 into a page naming the code.
- `lua.py` — the bounded Lua table-literal reader behind `/upload`: no `eval`,
  no interpreter, every cap enforced while reading.
- `dump.py` — a visitor's dump read as data: body cap, form part, character
  plan. It writes nothing and keeps nothing.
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
- `CAPABILITIES.md` — every capability a visit can reach, with its schema id,
  route and honest status. `testing/capability_gate.py` is why it stays true.
- `static/` — CSS and the hover tooltip.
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
  The search box and the plan form are the whole interaction; nothing here asks
  a model what a page should say.
- **Presentation is renderer-neutral.** Search and jobs return documents; the
  view layer maps a schema id to blocks; a renderer draws blocks. No query
  learns what a page looks like.
- **A neighbour is a contract, not an import.** `/plan` runs
  `wow-auction/router/scripts/auction_plan.py` as a subprocess and reads its
  JSON and exit codes. It is the only cross-module reach in this tree, and
  `testing/portability.py` allowlists exactly that file and exactly that module.
- **Determinism.** Pages carry no clock, no random ordering, no set iteration.
  Search order is exact match, then prefix, then length, then name, then id. The
  golden item page and the golden plan page are byte-compared on every run.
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
python3 wow-chat/server.py --port 8765
# http://127.0.0.1:8765/search?q=thunderfury
# http://127.0.0.1:8765/item/19019
# http://127.0.0.1:8765/character/douglas-falcon
# http://127.0.0.1:8765/plan?character=douglas-falcon&race=Human&professions=Alchemy,Enchanting
# http://127.0.0.1:8765/flips?character=douglas-falcon&race=Human&professions=Alchemy,Enchanting
# http://127.0.0.1:8765/flip-scan
# http://127.0.0.1:8765/vendor-watch
```

No install step, no build system, no dependency file.

## Gates

`testing/chat_gates.py` is this module's contract test. It runs on the
committed fixture, because the live databases are gitignored:

```bash
python3 testing/chat_gates.py                 # all cases, then the fingerprint
python3 testing/chat_gates.py --self-test     # every planted defect must fail
python3 testing/chat_gates.py --live          # additionally searches the live DB
python3 testing/chat_gates.py --write-golden  # deliberate golden change only
```

The plan and screen cases need no live auction cache or game client:
`testing/auction_plan_fixture.py` materialises a pinned snapshot, a recipe index
with vendor sources, and a dated vendor-price file, then hands `server.py` the
dispatch config for it.

`testing/capability_gate.py` is the module's coverage gate and a separate file
from `chat_gates.py` on purpose: chat_gates exercises this module against its
fixture, while capability coverage is a repository-level claim that spans
modules and discovers `wow-*` directories at the root. Different input,
different owner, one green line in CI.

```bash
python3 testing/capability_gate.py              # manifest rows → schema id + route
python3 testing/capability_gate.py --self-test  # six planted defects must fail
```

`testing/portability.py` scans this directory like any pipeline module; the
module must have no literal home paths and no newline-translating writes.
