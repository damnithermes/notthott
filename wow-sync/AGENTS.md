# wow-sync — WoW data sync & update system

Scope: **updating character state, WoW data, and existing databases** — the
non-auction half of WoW data. Auction data lives in `~/wow-auction/` instead;
the split keeps the leveling engine and the market engine from sharing state.

`wow-sync` is the home of non-auction WoW data and the jobs that keep it fresh,
so that the majority of WoW data lives in one place: characters, quests,
professions, recipes, factions, overlays, enrichment.

## Layout

- `router/` — module tooling (recipes, scripts, cookbooks).
  - `recipes/` — sync recipes: character-state update (game pull -> wow-character),
    WoW-data refresh (AH / Blizzard API / professions / TSM), database updates,
    scheduling and cadence.
  - `scripts/` — sync tools: character-state pull, refresh jobs, common
    helpers. Auction/market scripts live in `wow-auction/router/scripts/`.
- `databases/` — non-auction WoW data: character states, polestar quest/overlay
  data, recipe & profession DBs, wowhead enrichment DB.
- `schedule/` — refresh jobs and their cadence notes.
- `state/` — runtime state of the sync system (manifests, logs).

## Rules
- Character state is imported from a HermesAddon.lua dump by
  `router/scripts/wow_character_sync.py --dump` (parses every character in the file,
  reflectance-checks, validates every completed quest id against polestar's
  canonical quest DB,
  writes `~/wow-character/<char>/`, renders the router recipe, manifests the
  run).
- Character identity can also be created or refreshed from the Forever armory
  by `router/scripts/wow_character_sync.py --armory <name|slug|url>`. The armory
  has no quest log, so such a folder carries `.quests-source = armory` and no
  quest gate until a `--dump` import fills the quest file in; armory imports
  never overwrite a dump-derived state report.
- Every number has a source and an age; never call cached data live.
- Garbage in, garbage out: unresolved quest ids are flagged, never silently
  dropped. Per-character counts and unresolved ids live in
  `router/characters.json` (generated), not in this file.
- AQ data never lives in wow-sync — AH caches and buyout/watch tooling belong
  to the market engine (`~/wow-auction/`).

## Sources: order
Follow the WoW source discovery and gap-verification procedure in the
`notthott-capability-bindings` skill. The index is `docs/data.md`; field ownership
is `docs/data-precedence.md`. Report source-specific absence separately from an
unresolved Forever fact. Server-owned fields (drops, vendor stock and spawns)
come from server data, not the client.
