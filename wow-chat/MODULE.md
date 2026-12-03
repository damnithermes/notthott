# wow-chat — module contract

The Notthott proof of concept: a searchable World of Warcraft database with a
chat skin planned on top, and no model anywhere in the loop. Phases 0-2 ship
the read model, the search page and the item page. Chat is phase 3 and is not
in this module yet.

> Repository policy asks every module for an `AGENTS.md`. This file is that
> contract under a non-protected name: the AGENTS.md write is blocked by the
> agent-instruction file guard in unattended runs, so the owner applies it (or
> the root file's module-table row) deliberately. Content is identical.

## What this module owns

- `search.py` — read-model access. Owns the contentless-FTS rule: `items_fts`,
  `quests_fts` and `npcs_fts` are `content=''`, so every hit must join back on
  `rowid` to `r_items` / `r_quests` / `r_npcs`.
- `view.py` — `(schema_id, document)` → blocks. An unmapped schema id raises.
- `render/html.py` — blocks → HTML. An unmapped block kind raises.
- `server.py` — the only file that knows a URL. Stdlib `http.server`.
- `static/` — CSS and the hover tooltip.
- `lab/chat/DESIGN.md` (repository root) is the design.

## What it may write

Itself, and `testing/fixtures/chat-read-model/` through the committed fixture
builder. It never writes to a neighbour module's `router/`, never writes to
either database (both connections are `PRAGMA query_only`), and never writes a
file at request time.

## Rules

- **Stdlib only.** No third-party imports anywhere in this directory; the
  `imports` gate parses every file and fails on anything outside the standard
  library and this module.
- **No model in the loop.** An unmatched question is a menu, never a guess.
  Phases 0-2 have no free-text answering at all; the search box is the whole
  interaction.
- **Presentation is renderer-neutral.** Search and jobs return documents; the
  view layer maps a schema id to blocks; a renderer draws blocks. No query
  learns what a page looks like.
- **Determinism.** Pages carry no clock, no random ordering, no set iteration.
  Search order is exact match, then prefix, then length, then name, then id.
  The golden item page is byte-compared on every run.
- **Database paths resolve, never hardcode.** `WOW_FOREVER_HOME` overrides the
  repository root; `--read-db` / `--db` override the two files.

## Run

```bash
cd /home/ian/wow-forever
python3 wow-chat/server.py --port 8765
# http://127.0.0.1:8765/search?q=thunderfury
# http://127.0.0.1:8765/item/19019
```

No install step, no build system, no dependency file.

## Gates

`testing/chat_gates.py` is this module's contract test. It runs on the
committed fixture, because the live databases are gitignored:

```bash
python3 testing/chat_gates.py                 # all cases, then the fingerprint
python3 testing/chat_gates.py --self-test     # plants four defects; each must fail
python3 testing/chat_gates.py --live          # additionally searches the live DB
python3 testing/chat_gates.py --write-golden  # deliberate golden change only
```

`testing/portability.py` scans this directory like any pipeline module; the
module must have no literal home paths and no newline-translating writes.
