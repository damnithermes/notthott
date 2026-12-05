# wow-sync

The non-auction home of WoW data and its update machinery: character state,
quest/overlay data, recipe & profession databases, enrichment data, and the
scripts/recipes/jobs that keep all of it current.

## Layout
- `router/` — module tooling (recipes, scripts, cookbooks):
  - `recipes/` — sync recipes (character-state update, WoW-data refresh,
    database updates, scheduling).
  - `scripts/` — sync tools: `wow_character_sync.py --dump <HermesAddon.lua>`
    (parses every character in the dump, reflectance-checks, gates completed
    quests vs polestar, names login-seed gear ids from the client's ItemSparse
    table, writes `wow-character/<char>/`, renders the router recipe, manifests
    the run), `client_items.py` (item id -> name, quality, item level from the
    build-keyed client table cache, importable by other wow-sync tools), plus the
    WoW-data and database-update scripts from the existing toolchain.
    Auction/market scripts (AH sync, flips, TSM) live in
    `wow-auction/router/scripts/`.
- `databases/` — **the non-auction WoW data** (the majority): per-character
  state, polestar quest/overlay/client-table data, the recipe-vendor DB
  (wow_forever.db + api_cache), Wowhead enrichment DB.
- `schedule/` — cadence notes: each recurring entry point, or the statement that
  it has none. `schedule/README.md` is the list; no scheduler ships in this tree.
- `state/` — sync manifests + logs.
- `logs/` — run logs (wow-ah-sync etc.).

Auction data lives in `~/wow-auction/` (market engine) — excluded from
wow-sync by design. The leveling engine reads character state from
`~/wow-character/<char>/`; wow-sync is the authoritative non-auction WoW-data
store that keeps it (and its mirrors) refreshed.
