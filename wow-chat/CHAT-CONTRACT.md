# wow-chat — CHAT-CONTRACT

The contract between the search/read model and any surface that draws it.
Phases 0-2 implement search, item pages and the tooltip. The dump upload and the
auction plan route ship on the same seams: a document in, blocks out. The intent
layer and free-text dispatch are still phase 3 and are named here so the seam
does not get invented differently later.

## The turn model (phase 3, not implemented)

```
turn = (intent, slots, document)
```

Follow-ups are slot overrides on the last turn, not fresh parses. There is no
dialogue state beyond the triple. `ask.py` maps text to `(intent, slots)`;
downstream is deterministic. When nothing matches, the answer is the intent
menu, never a guess.

## Documents

A document is a plain dict with a schema id. Shapes shipped now:

| Schema id | Producer | Fields |
|---|---|---|
| `search-results` | `server.search_response` | `term`, `short`, `items`, `quests`, `npcs`, `total`, `counts`, `built_at` |
| `item-page` | `server.item_response` | `item`, `sources`, `counts`, `built_at` |
| `item-tooltip` | `server.tooltip_response` | `item` |
| `quest-page` | `server.quest_response` | `quest`, `objectives`, `rewards`, `requirements`, `chain`, `detail`, `header`, `counts`, `built_at` |
| `character-page` | `server.character_response` | `slug`, `name`, `identity`, `captured_at`, `captured_at_et`, `imported_at`, `outdated`, `armory_url`, `professions`, `reputation`, `quests` |
| `leveling-plan` | `server.leveling_plan_response` over `leveling.plan()` | `level`, `faction`, `character`, `route` (`status`, `chain`, `xp_needed_to_60`, `confidence`, `hours_reason`), `quests` (`status`, `guides`, `cleared`, `missing_guides`), `refusals` |
| `quest-endpoints` | `server.turnins_response` over `leveling.turnins()` | `ids`, `endpoints` (`id`, `title`, `level`, `accept`, `turnin`, `granted_in`, `zone_differs`), `unresolved`, `refusals` |
| `drafted-guide` | `server.drafted_guide_response` over `drafted.guide()` | `character`, `status`, `summary` (`level`, `race`, `class`, `faction`, `captured`, `lastsynced`, `age_days`, `quests_source`, `completed`, `known`, `steps`, `distinct_quests`, `guide_sha256`, `playtest`, `warnings`), `guides` (`id`, `zone`, `levels`, `quests`, `steps`, `lines`), `refusals` |
| `dump-plan` | `server.upload_response`, `server.upload_form_response` | `state` (`empty`/`plan`/`refusal`), `code`, `detail`, `refusal`, `characters`, `levels`, `limits` |
| `wow-auction-plan/1` | `server.plan_response` — the planner's own document, unmodified | `scope`, `snapshot.freshness`, `budget`, `totals`, `crafts`, `sales`, `depth`, `recipe_index`, `empty_reason`, `skipped`; a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-report/1` | `server.report_response` — the report's own document, unmodified | `headline`, `as_of`, `scope`, `player`, `totals`, `sales`, `liquidity`, `plan_schema`; a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-flips/1` | `server.flips_response` — `all_recipe_flips.py --json`, unmodified | `settings`, `snapshot.freshness`, `known_source`, `stats`, `budget`, `cut`, `learn_count`, `recipe_index`, `rows` (each with cost, both nets, the purse and market caps); a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-flip-scan/1` | `server.flip_scan_response` — `wow_blizzard_flip_scan.py --json`, unmodified | `matches`, `names`, `freshness`, `market`, `scope`, `sources`, `floor`; a refusal is `ok: false`, `refused`, `detail` |
| `wow-auction-vendor-watch/1` | `server.vendor_response` — `wow_vendor_watch.py --json`, unmodified | `rows`, `freshness`, `market`, `scope`, `cut`, `vendor.source`, `vendor.age`, `vendor.observed_at`, `limits`, `sources`; a refusal is `ok: false`, `refused`, `detail` |
| `not-found` | `server.*_response` on a miss | `what`, `id`, `counts`, `built_at` |
| `unavailable` | `server.unavailable_response` | `notice`, `counts`, `built_at` |

`counts` and `built_at` come from `read_model_meta`, never from a live count or
the clock. A page rendered twice from the same database is byte-identical.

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
| `search` | `action`, `name`, `value`, `placeholder`, `submit` |
| `notice` | `text` |
| `prose` | `title`, `text` |
| `section` | `title`, `columns`, `rows` (cells: `text`, optional `href`, `quality`, `item_id`) |
| `item-tooltip` | `compact`, `name`, `quality`, `quality_name`, `meta`, `damage`, `speed`, `dps`, `stats`, `effects`, `source`, `sell`, `wowhead` |
| `upload-form` | `action`, `name`, `label`, `submit`, `accept` |
| `refusal` | `code`, `text`, `detail` — renders `data-refusal="<code>"` |
| `footer` | `lines`: each a string, or `{text, href}` for the source offer |

An unknown schema id or block kind raises. Dumping raw JSON is not a fallback.

## Routes and refusals

`CAPABILITIES.md` in this directory is the authoritative inventory of what a
visit can reach, shipped or not. The table below is the route grammar for the
shipped ones; it does not claim to be complete.

| Route | Status | Shape |
|---|---|---|
| `GET /` | 200 | `search-results` with no term |
| `GET /search?q=TERM` | 200 | `search-results`; a term under 3 chars is a notice, not an error |
| `GET /item/<id>` | 200 / 404 | `item-page`, or `not-found` |
| `GET /item/<id>/tooltip` | 200 / 404 | `item-tooltip` fragment, or a notice fragment |
| `GET /quest/<id>` | 200 / 404 | `quest-page`, or `not-found`; objectives, rewards, requirements and the chain from the read model |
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
| `POST /upload` | 200 / 400 / 408 / 413 / 422 | `dump-plan` with a plan, or a named refusal page; the body is capped from `Content-Length` |
| `GET /healthz` | 200 | `ok` |
| `POST` anywhere else | 405 | a plain text refusal, connection closed |
| anything else | 404 | `not-found` |
| database missing or unreadable | 503 | `unavailable` — a refusal page, never a traceback |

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

`testing/chat_gates.py` runs every case, prints one `FAIL` line per failing case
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
- No page contains a served-at timestamp; `built_at` is database metadata.
- A plan page dates itself from the snapshot: `snapshot.freshness.retrieved_at`
  and `age_seconds`, and a report from its own `as_of`. Neither reads the clock,
  so a page cannot call a stale book current. The gate pins `--now` through the
  dispatch config, which is why the frozen plan page can be byte-compared.
- The tooltip fragment is rendered by the same block as the item page card.
