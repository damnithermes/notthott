# WoW Forever assistant workspace

## HermesAddon dump -> run the importer, never parse it

A file named `HermesAddon*.lua` (attachment, path, or a bare "here's the dump") IS an import request. Do not read it into context, do not summarize it, do not write a parser for it.

```bash
cd /home/ian/wow-forever
python3 wow-sync/router/scripts/wow_character_sync.py --dump <file> --force --dry-run
python3 wow-sync/router/scripts/wow_character_sync.py --dump <file> --force
```

One dump holds several characters. Verify `wow-character/<slug>/`, `.lastsynced`, `.unresolved-quests`, `char-state-into-polestar-spf.md`, `wow-sync/router/characters.json`. Details: `wow-sync/NOTES-hermesaddon-dumps.md`, skill `wow-forever-import`.

Workspace at `/home/ian/wow-forever` for WoW Forever (US, Alliance) assistant work. The workspace root is a git repo of docs and the release manifest; each `wow-*` subdirectory is its own repo. There is no build system, package manager, or CI — tools are external Python 3 / Node CLIs called by absolute path, so the commands below come from the skill files rather than a manifest.

## Releases

`VERSION` holds the toolchain version; the toolchain version is independent of the addon TOC version. A snapshot is tagged `v<version>` at the root and `toolchain-<version>` in each sub-project, with `RELEASES/<version>.md` pinning the sub-project commits, the verification runs, and what is deliberately left out of version control (game client, vendored clones, recipe caches). `CHANGELOG.md` follows Keep a Changelog. Bump and re-tag only from a clean tree where `python3 testing/import_stress.py` exits 0.

## Skills

Load the skills found within the wow-assistant folder here.

## Dev environment

- No build system, package manager, test runner, or CI in this repo. Tools are external Python 3 / Node CLIs called by absolute path.
- Skill scripts: `/home/ian/.hermes/skills/wow-forever/hud/scripts/` — `armory_parse.py`, `armory_card.py`, `tsm_prices.py`, `tsm_ah.py`, `tsm_query.py`, `copy_widget.py`.
- Recipe & AH tools: `/home/ian/src/wow-tools/recipe-db/` — `recipe_tool.py`, `recipes.db`, `blizzard_forever.py`, `flips.py`, `sniper.py`, `fetch_alliance_ah.py`, `build_blizzard_index.py`, `xcheck_blizzard_api.py`, `vendor/wow_forever.db`.
- Wowhead MCP: `/home/ian/src/wow-tools/wowhead-mcp/` — upstream clone plus uncommitted local patch; `LOCAL-CHANGES.md` lists what to reapply after a pull.
- Blizzard credentials live in the tool environment. `blizzard_forever.py creds` reports only yes/no; never print values.

## Build & test (exact invocations from the skill docs)

```bash
cd /home/ian/wow-forever
python3 testing/import_stress.py                  # importer mutation suite, sandboxed, ~15 s
python3 testing/import_stress.py --with-real      # + every HermesAddon*.lua in dry-run

cd /home/ian/src/wow-tools/recipe-db
python3 recipe_tool.py list
python3 recipe_tool.py show "<Recipe Name>"
python3 recipe_tool.py margin "<Recipe Name>"
python3 recipe_tool.py lookup "<exact item or recipe name>" [--no-margin] [--cut 0.05]
python3 recipe_tool.py ingest --source <path> --name "<Recipe Name>" --spell-id <id> --url <page-url> [--output-name "<Item>"]
python3 recipe_tool.py audit
python3 flips.py --profession Alchemy --max-skill 315 --no-cooldown
python3 xcheck_blizzard_api.py --strict          # --json writes the difference report
python3 blizzard_forever.py catalog
python3 blizzard_forever.py get recipe --set id=<recipeId> --save

python3 /home/ian/.hermes/skills/wow-forever/hud/scripts/armory_parse.py HTML_FILE --section character|reps
python3 /home/ian/.hermes/skills/wow-forever/hud/scripts/armory_card.py CHARACTER_HTML --reps-html REPS_HTML --out /home/ian/.hermes/cache/scratch/SLUG-armory

cd /home/ian/src/wow-tools/wowhead-mcp
node --test test/index-fallback.test.js           # 6 offline tests
npm test                                          # live tests fail while WAF-blocked
```

## Conventions

- Default realm/faction: US Alliance. Douglas Falcon (`douglas-falcon`) is the default main; get its slug from `hud/references/characters.md`, never from recall.
- Douglas's market is Alliance **Normal, house 111** only. Never merge houses 110/119/123 into his results; Normal and Hardcore are separate economies.
- Every number needs its source and age: recipe retrieval timestamp, page retrieval date, Armory `lastUpdated`, TSM CSV age, AppData `downloadTime`. Never call cached data live.
- Source order for a field: Blizzard Forever API → Wowhead via Firecrawl Alexandria (`data_env: 16`) → saved Wowhead text → gBlaku Forever KB → dated local snapshot. Never fill a gap from memory; report conflicts or "unresolved for Forever."
- `recipes.db` is provenance-backed. `margin` refuses unverified or stale entries; do not compute margins by hand.
- Spell IDs are not recipe IDs; the recipe API endpoint omits skill level and learn source. API-derived rows are cross-check-only because the namespace build is older than the vendor/DB2 build.
- Recipe ingest is parser-driven: save the page, run `ingest`, verify with `show` then `audit`.

## Pitfalls

- Wowhead HTML and real browsers get a 403 from this host. Do not retry the same URL: try Alexandria (`alexandria_library_read`, provider `wowhead-com`, `data_env: 16`) first, then the `wowhead-fallback` indexed path. Indexed text can lag; `get_news` still works.
- The Wowhead MCP process is a child of the gateway; killing it respawns from cached config. Patch the configured checkout, then restart to reload.
- AH endpoints need a trailing slash. House 112 is empty and omits `auctions` (treat as `[]`); commodity payloads lack `data.id` (derive house from the URL); snapshot names have one-second resolution, so label cache files per house.
- Gold, bag contents, and currencies are not exposed by the Forever profile API or armory (`/currencies`, `/bags` → 404). Check `api_character_absence`; never substitute item sell prices for wallet gold.
- `DBMarket` is a listing average, not a sale price. TSM CSV prices are roughly a day old; local AH `DBMinBuyout` is fresher but not live.
- Never hand-edit `recipes.db` or bypass a parser rejection; never print or paste Blizzard credentials.
- In Desktop HUD, the display frame must be the last block and carry the verdict on its own. A bare `image` block is a transparent strip; use the generated PNG card. Only URLs registered by `armory_card.py` are accepted in genui image blocks.
- For 300-skill alchemy use `flips.py --max-skill 315`: the KB tier runs about 15 above the real requirement.
- The `wow-kb-refresh` job rewrites vendor DB indices every six hours ET; do not change it during lookups.
