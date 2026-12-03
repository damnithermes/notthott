# wow-chat — CHAT-CONTRACT

The contract between the search/read model and any surface that draws it.
Phases 0-2 implement search, item pages and the tooltip. The intent layer,
dispatch and the refusal matrix arrive in phase 3; they are named here so the
seam does not get invented differently later.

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
| `character-page` | `server.character_response` | `slug`, `name`, `identity`, `captured_at`, `captured_at_et`, `imported_at`, `outdated`, `armory_url`, `professions`, `reputation`, `quests` |
| `leveling-plan` | `server.leveling_plan_response` over `leveling.plan()` | `level`, `faction`, `character`, `route` (`status`, `chain`, `xp_needed_to_60`, `confidence`, `hours_reason`), `quests` (`status`, `guides`, `cleared`, `missing_guides`), `refusals` |
| `quest-endpoints` | `server.turnins_response` over `leveling.turnins()` | `ids`, `endpoints` (`id`, `title`, `level`, `accept`, `turnin`, `granted_in`, `zone_differs`), `unresolved`, `refusals` |
| `dump-plan` | `server.upload_response`, `server.upload_form_response` | `state` (`empty`/`plan`/`refusal`), `code`, `detail`, `refusal`, `characters`, `levels`, `limits` |
| `not-found` | `server.*_response` on a miss | `what`, `id`, `counts`, `built_at` |
| `unavailable` | `server.unavailable_response` | `notice`, `counts`, `built_at` |

`counts` and `built_at` come from `read_model_meta`, never from a live count or
the clock. A page rendered twice from the same database is byte-identical.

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
| `footer` | `lines` |

An unknown schema id or block kind raises. Dumping raw JSON is not a fallback.

## Routes and refusals (phases 0-2)

`CAPABILITIES.md` in this directory is the authoritative inventory of what a
visit can reach, shipped or not. The table below is the route grammar for the
shipped ones; it does not claim to be complete.

| Route | Status | Shape |
|---|---|---|
| `GET /` | 200 | `search-results` with no term |
| `GET /search?q=TERM` | 200 | `search-results`; a term under 3 chars is a notice, not an error |
| `GET /item/<id>` | 200 / 404 | `item-page`, or `not-found` |
| `GET /item/<id>/tooltip` | 200 / 404 | `item-tooltip` fragment, or a notice fragment |
| `GET /character/<slug>` | 200 / 404 | `character-page`, or `not-found`; a slug that is not `first-last` is a 404, never a path |
| `GET /plan/leveling?level=N[&faction=F][&character=SLUG]` | 200 / 400 | `leveling-plan`. A missing or non-1-60 level, an unknown faction or a non-slug character is a 400 with a named code (`level_required`, `level_invalid`, `faction_invalid`, `character_invalid`). A refusal about the host — no route model, no quest log, no tool — is still a 200 page with the code rendered (`quest_state_required`, `route_faction_unsupported`, `no_route_levels`, `no_state_folder`, `leveling_tool_missing`, …) |
| `GET /plan/turnins?ids=1,2` | 200 / 400 | `quest-endpoints`. Missing, non-numeric or over-25 ids are 400s (`ids_required`, `ids_invalid`, `ids_too_many`); an unreadable data pack is a 200 page naming `quest_pack_unavailable` |
| `GET /static/<file>` | 200 / 404 | a whitelisted file only |
| `GET /upload` | 200 | `dump-plan` with the form |
| `POST /upload` | 200 / 400 / 408 / 413 / 422 | `dump-plan` with a plan, or a named refusal page; the body is capped from `Content-Length` |
| `GET /healthz` | 200 | `ok` |
| `POST` anywhere else | 405 | a plain text refusal, connection closed |
| anything else | 404 | `not-found` |
| database missing or unreadable | 503 | `unavailable` — a refusal page, never a traceback |

Phase 3 adds the command-dispatch refusal codes from
`wow-auction/AH-CONTRACT.md` and the rule that offered actions match the code.
Those codes are not invented here.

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
- The tooltip fragment is rendered by the same block as the item page card.
