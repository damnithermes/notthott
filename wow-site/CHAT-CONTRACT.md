# wow-site — CHAT-CONTRACT

The contract between the search/read model and any surface that draws it.
Phases 0-2 implement search, item pages and the tooltip. The dump upload and the
auction plan route ship on the same seams: a document in, blocks out. The intent
layer ships as `ask.py`, which maps a line to `(intent, slots)`, and `/ask`
serves it: a matched line is re-routed through the route that already answers
it, so the two doors cannot drift apart.

## The turn model

```
turn = (intent, slots, document)
```

Follow-ups are slot overrides on the last turn, not fresh parses. There is no
dialogue state beyond the triple. `ask.py` maps text to `(intent, slots)`;
downstream is deterministic. When nothing matches, the answer is the intent
menu, never a guess.

### A column of turns

`/chat` keeps the turns a visitor has asked, and the turn model above is what it
keeps — not a transcript. A turn is the line as typed plus the document the
route that line names already draws, served by the same renderer; the page nests
those blocks and drops only the answer's own question box, because the column
owns the one box.

`/chat?t=` is the conversation, one line per turn, newline-separated: the
**questions only**. The server answers each line in order, re-deriving every
answer, so a shared link needs no script and reconstructs the same conversation.
Because no slot travels in the URL, a turn boundary cannot carry a value into a
turn that did not say it. The one thing that crosses a boundary is the previous
turn's intent and the values typed for its open slot (`ask.resume`), which is
the same carry `/ask`'s reply form does:

| turn | line | resolution |
|---|---|---|
| 1 | `what next` | leveling, level missing — the menu asks for it |
| 2 | `43` | the carried leveling question, level 43 |
| 3 | `43` | a bare number again: item, quest and level, so the choice page |
| 4 | `what about 44` | after a pending level, level 44 |

A value said in turn 2 is not inherited by turn 3, and a follow-up's value does
not leak into turn 4's own question. `testing/site_gates.py` (`chat-boundary`)
holds both, and adds the cap: the column keeps its last 20 turns.

With no script the composer is a plain GET, so `/chat?q=` answers one question
with one document — the `/ask` behaviour the page falls back to. With the
script, `fragment=1` returns the newest turn alone and the column appends it;
`localStorage` keeps the conversation across a refresh, `?t=` mirrors it for
sharing, and one control clears both.

### Slot values

`ask.py` picks the intent; `wow-site/slots.py` decides what each slot holds, and
it reads a value from the line's own grammar rather than from the shape a page
wanted:

| Slot | Fills when | Never |
|---|---|---|
| `level` | the line cues it (`at 43`, `level 43`, `lvl 43`) and it is 1-60 | a bare number, a gold amount (`500g`, `50 gold`), or the low end of a range (`level 40 to 45` names a range, not level 40) |
| `id` / `ids` | the line carries digits with an entity cue, or as a follow-up | a number followed by a gold unit |
| `slug` / `character` | a word or three after `character`, `char` or `for`; case folded, spaces hyphenated, digits kept (`douglas-6796`) | an interface word, a bare number, a name longer than 24 characters |
| `professions` | every name in one conjunction run is one the `recipes` table carries, canonical or a shorthand (`alch`, `herb`) | a phrase that half-matches: `alchemy and baking` fills nothing |
| `realm` | the line says `realm`, `server` or `shard`, so a name may contain spaces | `on <word>` alone, which would read the rest of the sentence as a realm |
| `budget_g`, `faction` | optional: `CHAT-CONTRACT` names both as fields `/plan` and `/flips` take, so a stated purse or faction reaches the engine | a level, or a required slot the route string omits |

A number inside 1-60 with no cue is an item id, a quest id **and** a level at
once, so it is an explicit three-way ambiguity and `/ask` asks; it does not pick
a page. The profession list is the recipe database's own (`SELECT DISTINCT
profession FROM recipes`), recorded in
`testing/fixtures/chat-intent-corpus/professions.json` and checked against the
live table when one is present.

## Documents

A document is a plain dict with a schema id. Shapes shipped now:

| Schema id | Producer | Fields |
|---|---|---|
| `search-results` | `server.search_response` | `term`, `short`, `items`, `quests`, `npcs`, `total`, `counts`, `built_at` |
| `item-page` | `server.item_response` | `item`, `sources`, `counts`, `built_at`, `build` |
| `item-tooltip` | `server.tooltip_response` | `item` |
| `quest-page` | `server.quest_response` | `quest`, `objectives`, `rewards`, `requirements`, `chain`, `detail`, `header`, `counts`, `built_at` |
| `npc-page` | `server.npc_response` | `npc`, `detail`, `loot`, `vendor`, `quests`, `name_matches`, `counts`, `built_at` |
| `character-page` | `server.character_response` | `slug`, `name`, `identity`, `captured_at`, `captured_at_et`, `imported_at`, `outdated`, `armory_url`, `professions`, `reputation`, `quests` |
| `leveling-plan` | `server.leveling_plan_response` over `leveling.plan()` | `level`, `faction`, `character`, `route` (`status`, `chain`, `xp_needed_to_60`, `confidence`, `hours_reason`), `quests` (`status`, `guides`, `cleared`, `missing_guides`), `refusals` |
| `quest-endpoints` | `server.turnins_response` over `leveling.turnins()` | `ids`, `endpoints` (`id`, `title`, `level`, `accept`, `turnin`, `granted_in`, `zone_differs`), `unresolved`, `refusals` |
| `drafted-guide` | `server.drafted_guide_response` over `drafted.guide()` | `character`, `status`, `summary` (`level`, `race`, `class`, `faction`, `captured`, `lastsynced`, `age_days`, `quests_source`, `completed`, `known`, `steps`, `distinct_quests`, `guide_sha256`, `playtest`, `warnings`), `guides` (`id`, `zone`, `levels`, `quests`, `steps`, `lines`), `refusals` |
| `dump-plan` | `server.upload_response`, `server.upload_form_response` | `state` (`empty`/`plan`/`refusal`), `code`, `detail`, `refusal`, `characters`, `levels`, `limits` |
| `wow-auction-plan/1` | `server.plan_response` — the planner's own document, unmodified | `scope`, `snapshot.freshness`, `budget`, `totals`, `crafts`, `sales`, `depth`, `recipe_index`, `empty_reason`, `skipped`; a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-report/1` | `server.report_response` — the report's own document, unmodified | `headline`, `as_of`, `scope`, `player`, `totals`, `sales`, `liquidity`, `plan_schema`; a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-flips/1` | `server.flips_response` — `all_recipe_flips.py --json`, unmodified | `settings`, `snapshot.freshness`, `known_source`, `stats`, `budget`, `cut`, `learn_count`, `recipe_index`, `rows` (each with cost, both nets, the purse and market caps); a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-flip-scan/1` | `server.market_response` — `wow_blizzard_flip_scan.py --json`, unmodified, drawn as the flip section of the one market page (`/flip-scan`, and its alias `/vendor-watch`) | `matches`, `names`, `freshness`, `market`, `scope`, `sources`, `floor`; a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-vendor-watch/1` | `server.market_response` — `wow_vendor_watch.py --json`, unmodified, drawn as the vendor section of the same page | `rows`, `freshness`, `market`, `scope`, `cut`, `vendor.source`, `vendor.age`, `vendor.observed_at`, `limits`, `sources`; a refusal is `ok: false`, `refused`, `detail` |
| `ask-menu` | `server.ask_menu_document` over `ask.to_document` when no single answer fits | `line`, `status` (`menu`/`ambiguous`/`matched`), `intent`, `slots`, `missing` (each `slot`, `label`, `takes`, `say`), `candidates`, `intents`, `search` |
| `chat-page` | `server.chat_response` over `server.chat_document` | `turns` (each `line` and the answer document's own blocks, less the question box the column owns), `cap`. A turn's blocks are `view.blocks(schema, document)` for the line's route; the column adds no block of its own except the question and the one composer |
| `addon-install` | `server.addon_install_response` | no fields: the page is fixed text, so the document is `{}` and nothing on the request path is read |
| `about-page` | `server.about_response` | no fields: the prose is `wow-site/content/about.toml` verbatim and the portrait is the cached render; no database and no query string are read |
| `roadmap-page` | `server.roadmap_response` | `snapshot` (the committed `data/roadmap.json`, unmodified) and `doc` (`docs/roadmap.md` verbatim, `null` when the tree has none); the view joins them and adds no item of its own |
| `not-found` | `server.*_response` on a miss | `what`, `id`, `counts`, `built_at` |
| `unavailable` | `server.unavailable_response` | `notice`, `counts`, `built_at` |

`counts`, `built_at` and `build` come from `read_model_meta`, never from a live
count or the clock. A page rendered twice from the same database is byte-identical.

The five auction schemas are the *engine's* documents, drawn as they arrive.
The site does not recompute a spend, a price, a margin or a share of a book; it
dispatches a script in `wow-auction/router/scripts/` (`auction_plan.py` or
`auction_report.py` for the plan; `all_recipe_flips.py`,
`wow_blizzard_flip_scan.py` and `wow_vendor_watch.py` for the screens beyond it)
as a subprocess and maps the JSON to blocks. Their schema ids belong to the
producers, which is why they carry a slash and the others do not.

## Blocks

`view.py` maps every schema id to a list of blocks. Each block has a `kind` and
renderer-neutral fields; `render/html.py` maps every kind to HTML.

| Block | Fields |
|---|---|
| `page` | `title`, `heading`, `subhead`, optional `quality` |
| `search` | `action`, `name`, `value`, `placeholder`, `submit`; optional `hidden` (`name`/`value` pairs the form carries forward), `minlength` (default 3), and `label` — a visible accessible name, which replaces the placeholder-as-`aria-label`; the input's id is `id` or `action-name` |
| `notice` | `text`; optional `href`, which makes the sentence the link to the page that handles it |
| `prose` | `title`, `text`; optional `code` — a command or a path the prose named, drawn on its own line so it is copyable and never reflowed inside a sentence |
| `steps` | `title`, `items`: each `text`, optional `code` and optional `detail`. The number is CSS, so the block carries the order and a terminal renderer can number from the index |
| `section` | `title`, `columns`, `rows` (cells: `text`, optional `href`, `quality`, `item_id`) |
| `item-tooltip` | `compact`, `name`, `quality`, `quality_name`, `meta`, `damage`, `speed`, `dps`, `stats`, `effects`, `source`, `sell`, `wowhead` |
| `upload-form` | `action`, `name`, `label`, `submit`, `accept` |
| `refusal` | `code`, `text`, `detail` — renders `data-refusal="<code>"` |
| `footer` | `lines`: each a string, or `{text, href}` for the source offer; optional `release`: `{line}`, the projected release identity |

An unknown schema id or block kind raises. Dumping raw JSON is not a fallback.

### The three refusals

`/ask` has one refusal page and three states behind it. They are drawn apart
because they are different offers, and conflating them is how a page turns a
question into a guess:

| state | what the visitor sees | what keeps it honest |
|---|---|---|
| `menu` | every shipped capability, in `CAPABILITIES.md` order, each with a phrasing that reaches it | the rows are the manifest's shipped answers less `/ask` itself; `ask-menu` asserts that list against the manifest and that every phrasing parses back to its own intent |
| `ambiguous` | the candidates a tie fits, the line that picks each, and the search that turns a name into an id | nothing is dispatched (`ask_target` is `None`); a bare id fills both candidate routes, and a name fills neither, so `/search?q=` is offered beside them |
| `matched` with a slot missing | the one field the route needs, what that field takes, and a line that completes it | the form carries `intent` and `slots` as hidden fields, so the next line is the value only |

A line is only ever a candidate for `ambiguous` when it reads as a name: no
scaffolding word (the intent table's own vocabulary — `professions`, `respec`,
`layer`, `install`, `addon`, `quest`, `level`) and no question opener (`do`,
`how`, `can i`, `the`). A line that asks a question gets the menu, never a tie
between two pages one of which it never named. Quoting it (`"the deadmines"`) is
how a visitor says it is a name, and a scaffolding word rules it out either way.

A follow-up is a slot override on the last turn, not a fresh parse:
`ask.resume(document, line)` completes the carried intent when the line is that
slot's value, and lets a confidently matched different question start a new
turn. `GET /ask?q=43&intent=leveling&slots=%7B%7D` is what the missing-field
form submits, and a carried value the route would refuse (a level of `99`) is
dropped rather than trusted into a URL.

## Routes and refusals

`CAPABILITIES.md` in this directory is the authoritative inventory of what a
visit can reach, shipped or not. The table below is the route grammar for the
shipped ones; it does not claim to be complete.

| Route | Status | Shape |
|---|---|---|
| `GET /` | 200 | `search-results` with no term |
| `GET /search?q=TERM` | 200 / 400 | `search-results`; a term under 3 chars is a notice, not an error, and an unknown `?kind=` is a 400 naming every kind the site searches |
| `GET /suggest?q=TERM` | 200 / 503 | JSON `{term, rows}` for the search box: at most 8 rows, one per kind, each `kind`/`label`/`id`/`name`/`href`, ranked exact name then prefix then contains and tied by the kind order in `SEARCH_KIND_LABELS`. Rows come from the same read-model document `/search` renders, so a suggestion is always a page the site answers. A missing read model is a 503 with `refused` and no rows |
| `GET /ask?q=LINE` | the matched route's status, or 200 | a matched line is re-routed through its row's own route, so `/ask?q=what next at 43` is `/plan/leveling?level=43` under that route's schema id — the same blocks, byte for byte once the `answer` status region the ask door wraps them in is removed (one `<div class="answer" role="status" data-reason="…">` around the answer, so a screen reader hears it and a probe can name the outcome; the code is below). `ask-menu` with 200 when the line matches nothing, fits two intents, or omits a slot the matched route takes |
| `GET /item/<id>` | 200 / 404 | `item-page` — the knowledge base's card and sources, then what the game client itself answers (quality, item level, vendor prices, icon file id, build named) or its named absence — or `not-found`. The card draws the client's icon from `Item.csv` even when the client's text table has no row for the id; an id the client records no icon for draws the named placeholder |
| `GET /item/<id>/tooltip` | 200 / 404 | `item-tooltip` fragment, or a notice fragment. It is drawn from the knowledge base's document, so it carries no icon |
| `GET /icon/<fdid>.png` | 200 / 404 | the client's icon for one file data id, from the extraction cache: `image/png` with `X-Icon-Status: served`, or a named placeholder tile (`image/svg+xml`, `no-store`, `X-Icon-Status: missing`) when this host has not extracted it. One id per request: `/icon/` and anything that is not one id is a 404, and there is no listing, archive or bulk form |
| `GET /quest/<id>` | 200 / 404 | `quest-page`, or `not-found`; objectives, rewards, requirements and the chain from the read model |
| `GET /npc/<id>` | 200 / 404 | `npc-page` — identity from `r_npcs` plus the KB's `npcs` row, drops and vendor stock from `item_sources` read in reverse, and quests joined on the giver name the read model records — or `not-found`. A section with no rows says so instead of drawing an empty table; the synthesized `source_id = 0` world drop never appears as a creature's loot |
| `GET /character/<slug>` | 200 / 404 | `character-page`, or `not-found`; a slug that is not `first-last` is a 404, never a path |
| `GET /plan/leveling?level=N[&faction=F][&character=SLUG]` | 200 / 400 | `leveling-plan`. A missing or non-1-60 level, an unknown faction or a non-slug character is a 400 with a named code (`level_required`, `level_invalid`, `faction_invalid`, `character_invalid`). A refusal about the host — no route model, no quest log, no tool — is still a 200 page with the code rendered (`quest_state_required`, `route_faction_unsupported`, `no_route_levels`, `no_state_folder`, `leveling_tool_missing`, …) |
| `GET /plan/turnins?ids=1,2` | 200 / 400 | `quest-endpoints`. Missing, non-numeric or over-25 ids are 400s (`ids_required`, `ids_invalid`, `ids_too_many`); an unreadable data pack is a 200 page naming `quest_pack_unavailable` |
| `GET /plan/guide/<slug>` | 200 / 400 | `drafted-guide`, read from `wow-leveling/out/<slug>/` and never written. A non-slug is a 400 (`character_invalid`); a missing draft is a 200 page naming the host dependency (`node_missing`, `polestar_missing`) or the job that has not run (`guide_not_drafted`, `guide_unreadable`, `guide_failed`) |
| `GET /plan?character=…&professions=…&race=…` (or `faction=…`) | 200 / 409 / 503 | `wow-auction-plan/1`; 409 is a named engine refusal, 503 is a failed dispatch |
| `GET /plan?…&report=1` | 200 / 409 / 503 | `wow-auction-report/1`, same refusals |
| `GET /flips?character=…&professions=…&race=…` (or `faction=…`) | 200 / 409 / 503 | `wow-auction-flips/1`, same refusals as `/plan` |
| `GET /flip-scan` | 200 / 409 / 503 | `wow-auction-flip-scan/1`; no visitor fields, the market comes from settings |
| `GET /vendor-watch` | 200 / 409 / 503 | `wow-auction-vendor-watch/1`; no visitor fields, the vendor source is dated |
| `GET /static/<file>` | 200 / 404 | a whitelisted file only |
| `GET /upload` | 200 | `dump-plan` with the form |
| `GET /addon` | 200 | `addon-install` — how to install the addon: the README's own steps, no database and no query |
| `GET /about` | 200 | `about-page` — who runs this and why: one TOML file's prose beside the cropped armory render, with no database and no query |
| `GET /about/portrait.png` | 200 / 404 | the cached cropped render as `image/png`, or a named 404 when this host's armory sync has not filled the cache |
| `GET /how` | 200 | `how-page` — how an answer is made: the source ladder, what runs at request time, what is written versus generated, and how a wrong number gets fixed. Every claim names the file or the gate beside it, and the page links `/gaps`. No database and no query |
| `GET /gaps` | 200 | `gaps-page` — what this site cannot answer, and why: the capability matrix's `not-yet` rows read at request time with their reason and card, plus the data gaps no row can carry. No database and no query |
| `GET /roadmap` | 200 / 503 | `roadmap-page` — where this is going: the themes, their order and Not doing from `docs/roadmap.md`, each item in one of four public states from the committed snapshot. A snapshot that is missing, unparseable or empty is a named 503, never an empty roadmap. No database and no query |
| `POST /upload` | 200 / 400 / 408 / 413 / 422 | `dump-plan` with a plan, or a named refusal page; the body is capped from `Content-Length` |
| `GET /healthz` | 200 | `ok` |
| `POST` anywhere else | 405 | a plain text refusal, connection closed |
| anything else | 404 | `not-found` |
| database missing or unreadable | 503 | `unavailable` — a refusal page, never a traceback |

### The answer region's outcome code

`/ask` wraps whatever it hands back in one status region, and that region
carries the door's outcome as a machine code. The code rides *beside* the
sentence and never replaces it: a copy edit stays a copy edit, and a probe can
name the outcome without reading the words. `data-reason` is one of the closed
set in `wow-site/absence.py` (`ASK_REASONS`); `data-slot` names the facet where
the route has one.

| outcome | the page | `data-reason` | `data-slot` |
|---|---|---|---|
| answered by a route | that route's own page | `slot-missing` | the route's fields it filled from its own defaults, where it has any: `character,faction` on `/plan/leveling` |
| matched, a required field missing | `ask-menu` | `slot-missing` | the missing field(s), in route order (`level`; `character,professions,race,realm`) |
| nothing matched, or more than one fit | `ask-menu` | `unreadable` | — |
| handed to the search page | `search-results` | `no-route` | — |

`slot-missing` is one word for one fact: a slot of the matched intent was not in
the line. On the menu page the route refuses it by name; on an answered page the
route filled it from its own default, and that is worth naming — the operator's
default is not the visitor's character. A route with no such field draws the
code with no `data-slot`.

These codes are a second closed set, not phrases: nothing prints them. An
unknown code raises (`absence.ask_reason`), so a typo is a build failure rather
than an attribute no tool can read. A page that did not come through `/ask`
carries no region and no code — the attribute is the door's outcome, not the
answer's. `testing/site_gates.py` (`ask-reason`) walks all three surfaces, holds
every code to the module's set, and requires the answered page's words to be
exactly what its own route says; the gate's `--self-test` drops the refusal's
code and requires the case red.

### `/plan`: who supplies what, and what a refusal is

The query carries the visitor's own fields only: `character`, `professions`,
`realm`, and `faction` **or** `race` (a race derives the faction). An optional
`budget_g` overrides the server's default budget. `house`, `ruleset` and `cut`
are the server's: they come from the auction settings file named by
`--auction-settings` (default: the committed `wow-auction/router/settings/`), so
a visitor never picks an auction house. A request that omits `character`,
`professions` or both `faction` and `race` refuses `settings_incomplete` — the
engine's defaults are one operator's character, and filling a stranger's request
from them would price someone else's recipes.

Refusals are pages, and the vocabulary is not invented here: exit 3 from the
engine, with `refused` naming a code from `wow-auction/AH-CONTRACT.md`
(`bad_character`, `unknown_profession`, `unknown_race`, `faction_race_conflict`,
`stale_snapshot`, `missing_snapshot`, `no_player_snapshot`, `market_mismatch`,
`unknown_realm`, …), renders as a 409 `refusal` block carrying the code in
`data-refusal`. `stale_snapshot` is a legitimate rendered state: the page shows
the refusal, never a stale plan dressed as current. A dispatch that fails for
any other reason — exit 1, an unreadable document, a timeout — is a 503
`unavailable` page; the engine's stderr goes to the host's log and never to the
browser.

`server.py` runs the engine as a subprocess with a list argv (`--flag=value`
tokens, no shell), because the module boundary forbids importing a neighbour's
script. `--out` names the null device: the plan engine writes its document to a
file as well as stdout, and a request must write nothing.

### The screens beyond the plan

Three routes draw the other auction questions, each from the CLI's own `--json`
document:

| Route | Asks | Visitor fields |
|---|---|---|
| `/flips` | what every scoped recipe is worth per craft — cost, net at the floor and at the median, the purse cap, the reagent cap and the book's units | `character`, `professions`, `realm`, `faction` or `race`, optional `budget_g` |
| `/flip-scan` | which listings in this book are far under their median | none |
| `/vendor-watch` | which vendor-bought items resell on this book for a large net | none |

`/flip-scan` and `/vendor-watch` take no visitor fields because they do not
price a character's recipes: one reads a house's listings, the other compares
that book to vendor prices. Both take `house`, `ruleset` and `cut` from the
settings, so a visitor still cannot point a page at another house.

Their machine mode is `--json` alone: those three engines print a document and
write no file, so the dispatch passes no `--out`. The vendor watch reads a dated
vendor source (TSM SavedVariables in production; `--vendor-json` or
`$WOW_AUCTION_VENDOR_JSON` for a price file) and refuses `vendor_undated` rather
than letting a page age a price with the clock. A dispatch runs with
`PYTHONDONTWRITEBYTECODE=1`, so importing `db_paths` from the data root leaves
no `__pycache__` either.

Every refusal is the same shape as `/plan`: exit 3 with a named `refused` is a
409 page carrying the code, and any other failure is a 503 page whose stderr
stays in the host log. `stale_snapshot`, `market_mismatch`, `missing_snapshot`,
`unknown_profession`, `settings_shape` and `vendor_undated` can all appear; the
page never draws a table when the engine refused.

## Exit codes and fingerprints (gates)

`testing/site_gates.py` runs every case, prints one `FAIL` line per failing case
with `case`, `expected`, `got` and the artifact path for a mismatched golden,
then exits non-zero after the last case if any case failed. A clean run prints
one line per case plus the fingerprint: commit, read-model sha256, golden
sha256, Python version.

## Determinism invariants

- FTS results are ordered by exact name, prefix, length, name (NOCASE), id.
- `search.item_sources()` returns sources in a fixed order: grouped by kind,
  drops by chance descending (an unknown chance last), then name (NOCASE), then
  `source_id`; every other kind by name (NOCASE), then `source_id`. `view.py`
  groups them in the fixed order in `view.SOURCE_SECTIONS` and never re-sorts,
  so the document order is what every renderer sees.
- A source kind that `view.SOURCE_SECTIONS` does not name is never silently
  dropped: the item page says that kind is not displayed, and the gate fails
  when the database holds such a kind.
- The item page carries a second source beside the knowledge base: what the game
  client's `ItemSparse` export answers for the id, with the build named
  (`wow-site/clientdata.py` runs `client_items.py --document`; nothing is
  re-parsed or cached in the page). `unknown` (the table was read and has no row)
  and `unavailable` (this host could not read the table) are different sentences,
  a disagreement between the two sources names both sides instead of picking one,
  and an id the client cannot prove shows no client number at all — no
  placeholder icon, no borrowed name, no zero standing in for a price.
- No page contains a served-at timestamp; `built_at` is database metadata.
- A plan page dates itself from the snapshot: `snapshot.freshness.retrieved_at`
  and `age_seconds`, and a report from its own `as_of`. Neither reads the clock,
  so a page cannot call a stale book current. The gate pins `--now` through the
  dispatch config, which is why the frozen plan page can be byte-compared.
- The tooltip fragment is rendered by the same block as the item page card.
