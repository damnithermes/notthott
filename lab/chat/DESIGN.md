# lab/chat — design

**Notthot**: a searchable World of Warcraft database with a chat skin bolted on top,
and no model anywhere in the loop. A question goes in, a document comes out, a
renderer draws it.

This module owns the intent layer, the view layer and the web surface. It never
implements market, quest or routing logic — it dispatches to the commands that
already do, and reads SQLite tables that already exist.

Owner decisions this design encodes:

- **It is a website, not a desktop app.** Earlier planning specified a pywebview
  shell frozen with Nuitka. That is cut: a site removes the binary, the WebView2
  bootstrapper, the macOS notarisation and the SmartScreen warnings in one move.
  Users get a URL instead of an install.
- **Python stays.** The engine is hand-won: 21 module-root scripts plus 10 under
  `gps/`, zero third-party imports, invariants that took the canaries to earn
  (`auction_plan.py:820` already asserts a byte-identical plan for the same cache
  and `--now`). A port is a later decision, made against golden files.
- **No model in the loop.** When a question cannot be matched to a command the
  answer is a menu, never a guess.
- **Search is the product, chat is the overlay.** The database is why anyone
  arrives; the chat is how they stay.
- **Presentation is renderer-neutral.** Jobs emit documents; the view layer maps a
  schema id to blocks; a renderer draws blocks. No job learns what a page looks
  like.

## The seam

Two boundaries carry the whole design, and everything else is plumbing.

**Dispatch.** `ask.py` maps a line of text to `(intent, slots)`. That is the only
place in the system where ambiguity exists. Downstream of it every step is
deterministic: a command runs, a document comes back, a schema id names its shape.
A capability the intent file does not name is unreachable by design.

**View.** `view.py` maps `(schema_id, document)` to a list of blocks. Blocks name
intents — headline, metric row, table, refusal, item-tooltip — never widgets. A
renderer turns blocks into HTML or terminal text. Adding a surface adds a renderer
and touches nothing else.

The contract that holds them together: **a job's JSON is the interface, and its
exit code is its failure vocabulary.** `wow-auction/AH-CONTRACT.md` already
defines the scope resolution order and the refusal codes; this layer reads them
and must never invent a number the document does not contain.

## What already exists

The search engine is not a build item. It is on disk:

| Thing | Where | Count |
|---|---|---|
| `items` / `quests` / `npcs` | `wow-sync/databases/recipes/wow-forever-db/wow_forever.db` | 32,011 / 4,244 / 10,118 |
| `item_sources` — drops and vendors | same | **62,831** |
| `recipes` / `recipe_reagents` | same | 2,349 / 8,041 |
| `db2_spells` / `db2_spell_effects` | same | 32,511 / 43,551 |
| `items_fts` / `quests_fts` / `npcs_fts` | `…/wow-forever-db/wow_read.db` | 32,011 / 4,244 / 10,118 |

`item_sources` is the feature people used Thottbot for: who drops it, who sells it.

**Gotcha, verified.** Those FTS tables are `content=''` — contentless. Selecting a
column returns `NULL` on every row; a `MATCH` query returns hits but no text. The
name has to be joined back on `rowid` to `r_items` / `r_quests` / `r_npcs`. Any
endpoint that touches search must know this or it returns a list of blanks.

## Prices

`wow_ah_sync.py:207` fetches `us.api.blizzard.com/data/wow/ruleset/2/auctions/113`
— the official API, keyed by auction house id. Per-realm support is therefore a
table lookup, not a redesign: add a realm→AH-id map and run the existing job once
per market.

Market analysis is the only part of the site that needs per-user state, and it is
one dropdown. Everything else — items, quests, NPCs, drops, recipes — is
realm-independent and cacheable at the edge.

## A turn

```
turn = (intent, slots, document)
```

There is no dialogue state beyond that triple. Follow-ups are slot overrides on
the last turn, not fresh parses:

| said | resolution |
|---|---|
| "and with 50g?" | last intent `AuctionPlan`, set `budget_g=50`, re-run |
| "why not Alchemy?" | read `skipped`/`candidates` from the last document, no re-run |
| "show the cheap ones" | filter the last document's table |

This is a spreadsheet with a chat skin, and the design says so plainly. It covers
most real follow-ups, cannot fabricate, and needs no language model to work.

## Clarification

Clarification is where the thing feels conversational, and the jobs already supply
the fuel: exit codes, refusal codes and `--scope` output.

| trigger | offered |
|---|---|
| no intent match | the intent menu, as links |
| slot missing | two or three concrete values, not a free-text prompt |
| `missing_snapshot` | refresh now · show what is cached |
| stale snapshot | refresh · plan with stale data (labelled) |
| `unknown_realm` | pick a realm |

Every one of these is a closed question with a known answer set. That is a feature
of a closed domain, not a limitation to apologise for.

## The intent set

Derived from the commands that exist, not invented. Each entry names a command,
its arguments and the schema id of its output.

| Intent | Command | Kind |
|---|---|---|
| plan crafts | `auction_plan.py --budget-g N --json` | query |
| show flips | `all_recipe_flips.py` | query |
| scan dislocations | `wow_blizzard_flip_scan.py` | query |
| vendor watch | `wow_vendor_watch.py` | query |
| what to do next | `next_open_quests.py` | query |
| route cost | `forge_plan.py --level N` | query |
| quest turn-in | `quest_endpoints.py` | query |
| level deviation | `deviation.py` | query |
| what market am I on | `ah_settings.py --scope` | query |
| is my data stale | `wow_db_freshness_guard.py` | query |
| draft my guide | `char_guide.py --char SLUG` | action |
| import a dump | `wow_character_sync.py --dump F` | action |
| refresh prices | `wow_ah_sync.py` | action |

An action never runs without an explicit confirmation turn. A query may run
freely. Commands outside this table are marked `not_chat_facing` in the manifest
and the coverage gate fails if one is neither mapped nor marked, so the bot cannot
quietly ignore half the toolchain.

`recipe_tool.py` lives in `/home/ian/src/wow-tools/recipe-db/`, outside this tree.
v1 answers recipe questions from the `recipes` table and leaves `recipe_tool` as a
`not_chat_facing` row until it is imported.

## Layout

```
wow-chat/                    module dir by the AGENTS.md rule
  AGENTS.md                  what this module owns, and what it may write
  CHAT-CONTRACT.md           intents, blocks, refusals, the turn model
  intents.json               the table above, with example phrasings per intent
  ask.py                     text -> (intent, slots); template match, then fuzzy
  engine.py                  run the command, capture document, exit code, provenance
  view.py                    (schema_id, document) -> blocks
  search.py                  FTS5 queries; owns the contentless-join rule
  server.py                  stdlib http.server; /search, /item/<id>, /ask
  render/html.py             blocks -> HTML
  static/                    css, and the item tooltip component
```

`engine.py` is the only file that knows a command is a subprocess. It speaks JSON
and exit codes and nothing else, so the surface could be replaced without it.

## Toolchain

| Piece | Choice | Note |
|---|---|---|
| Server | `http.server` | stdlib; no framework until it hurts |
| Search | SQLite FTS5 | already built and populated |
| Intent parsing | `hassil` | Apache-2.0, template matcher, no model |
| Cards | `Pillow` | MIT-CMU, only if a shareable PNG is ever wanted |

No build system. No packaging. The release is a deployment, not an artifact, which
is the whole reason the desktop plan was dropped.

## Brand

Provisional — proof of concept, not final art.

- **Letters:** navy with a thin gold band across the cap top, then periwinkle, then
  deep navy, then near-black. Hard dark outline, offset hard shadow. Not chrome.
- Palette: `#080E28` `#16215E` `#37479F` `#A8B6EC` `#2B1A05` `#A06C14` `#D2A025`
  `#F0CF63` `#FDF3B0`
- **Type:** Anton or Archivo Black for the wordmark; Uncial Antiqua or MedievalSharp
  for the tagline. All OFL — webfont use requires shipping the licence text.
- **Tagline:** `World of Warcraft Database`, verbatim.
- The gold band must be pinned to the cap box or it paints above the glyphs:
  `background-size: 100% 0.7373em; background-position: 0 0.1483em`.
- **Ornament** (candidate, not shipped): ouroboros icon by Lorc from game-icons.net.
  The pack's SVGs are a white glyph on a black plate (`M0 0h512v512H0z`) — drop
  that path or the icon renders as a filled square.

```
Ouroboros icon by Lorc, from game-icons.net, CC BY 3.0.
```

## Rules the adversarial pass kept

| Gate | Earns its place because |
|---|---|
| `ask --self-test` | every example phrasing must resolve to its own intent; a deliberately broken template must fail |
| coverage | a command neither mapped nor `not_chat_facing` fails the build, so half the toolchain cannot be silently ignored |
| view completeness | every schema id in the manifest maps to blocks; an unmapped id raises rather than dumping raw JSON |
| search-join | a query for a known term returns that term's name, not `NULL` — the contentless-FTS trap, as a test |
| refusal actions | a headless POST of each refusal code asserts the offered actions match the code |
| golden pages | a fixed item id renders byte-identically, so "did I break the item page" is a diff — the pattern `lab/forever` already uses |

Cut after review, with reasons:

- **Desktop packaging.** Nuitka, pywebview, the WebView2 bootstrapper, macOS
  notarisation, $99/yr. A website needs none of it, and this was the entire reason
  the plan changed.
- **A language port.** 21 scripts plus 1,270 lines of gates. The divergence classes
  are real and enumerable (banker's rounding at `ah_settings.py:214`, unstable
  sorts at `all_recipe_flips.py:130`, dict order, Go's JSON HTML-escaping) and a
  parity harness would make it a checklist rather than a gamble — but it is a
  second implementation of logic that already works, bought before the first
  release exists. Recorded so it is not re-argued.
- **An embedding tier (T3).** `all-MiniLM-L6-v2` would add an arch-specific
  quantized blob and a native runtime; a static int8 table is ~8 MB but still buys
  only unenumerated phrasing for a closed domain. Revisit against measured miss
  rates.
- **Accounts, history, multi-user.** Nothing in the toolchain is per-user but the
  operator settings, which `ah_settings.py` already resolves.

## State at design time

- Zero third-party Python imports across the module trees. Stdlib only.
- 21 scripts at the module roots plus 10 under `gps/`. Every auction script has a
  `__main__` CLI, including `ah_settings.py`, `ah_contract.py` and `ah_players.py`
  — so every node has a process boundary and a dispatchable contract.
- `auction_plan.py:892` and `ah_contract.py:761` take `--now`, and
  `auction_plan.py:820` asserts two plans from the same cache are byte-identical.
  The determinism the chat layer relies on is already a tested invariant.
- `wow-leveling/tests/golden/douglas-falcon/` exists with `evidence.json`,
  `pack.json` and `plan.md`; `lab/forever` already runs goldens as a permanent
  parity gate. The pattern is not new here.
- CI runs Linux, Windows and macOS on Python 3.12 with no install step.
- `char_guide.py:349` shells out to `node tools/polestar.js`. The leveling path is
  already polyglot and stays so; the chat layer only dispatches to it.
- **None of the site exists yet.** No server, no routes, no templates.
- The repo is still `wow-forever` at `/home/ian/wow-forever`. Renaming the
  directory would break five cron jobs that reference it by absolute path; rename
  the remote and the docs first, and symlink later if at all.

## Build phases

Each phase ends with a green run or it does not land.

0. **Read model served.** One process, `/search?q=` over `wow_read.db`. Gate: a
   fixture term returns its rows with names, not `NULL`. Canary: a query missing
   the rowid join fails the search-join gate.
1. **Search page.** One form, one results list, links to item pages. The first
   thing a person can actually use, and the whole proof of concept.
2. **Item page.** Detail plus `item_sources` — the drops and vendors table — and
   the tooltip component. Gate: golden HTML for a fixed item id.
3. **Chat.** `intents.json` and `ask.py`, dispatching to existing commands. Gate:
   `--self-test`, the coverage canary, and refusal actions.
4. **Realm fan-out.** Realm→AH-id table; run `wow_ah_sync.py` per market. Gate: one
   run produces fresh snapshots for two realms.
5. **Hosting.** Tunnel or small VPS, TLS, the existing cron for refresh. Gate: a
   cold start serves search.

Phases 0–2 are the proof of concept. Chat is phase 3 because it is the fun part,
which is exactly why it should not come first.

## Non-goals

No free-text answer synthesis: an unmatched question produces a menu. No accounts,
no sync, no telemetry, no user writes. No overlay or global hotkey. No desktop
binary. No writes to a neighbour module's `router/` — `engine.py` dispatches to
commands and reads documents.

## Open question

**Redistribution.** The data is private-server derived and pulled through
Blizzard's API. Serving it publicly is a different legal posture than a personal
tool. Decide this deliberately before the site is reachable by strangers.

## Verdict format

Every gate exits non-zero on failure and prints `case`, `expected`, `got` and the
artifact path. A clean run prints one line per gate and the fingerprint: runner
commit, `intents.json` sha256, database build id, engine version.
