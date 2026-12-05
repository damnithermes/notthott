# WoW Forever assistant workspace

## HermesAddon dump -> run the importer, never parse it

A file named `HermesAddon*.lua` (attachment, path, or a bare "here's the dump") IS an import request. Do not read it into context, do not summarize it, do not write a parser for it.

```bash
cd /home/ian/notthott
python3 wow-sync/router/scripts/wow_character_sync.py --dump <file> --force --dry-run
python3 wow-sync/router/scripts/wow_character_sync.py --dump <file> --force
```

One dump holds several characters. Verify `wow-character/<slug>/`, `.lastsynced`, `.unresolved-quests`, `char-state-into-polestar-spf.md`, `wow-sync/router/characters.json`. Details: `wow-sync/NOTES-hermesaddon-dumps.md`, skill `wow-forever-import`.

Workspace at `/home/ian/notthott` for WoW Forever assistant work. One git repository holds every module as a directory; CI runs on Linux only (`.github/workflows/ci.yml`). The product is served from one Linux host and nothing here builds an OS artifact, so Windows and macOS are unsupported, not merely untested. Tools are external Python 3 / Node CLIs, so the commands below come from the recipe files rather than from a manifest. `NOTTHOTT_HOME` overrides the root when a script runs outside this tree.

## Modules

The repository is one tree, not one blob. Each module owns its code, its recipes
and its tests, and the boundaries below are the contract — not a preference.

| Module | Owns | May write |
|---|---|---|
| `wow-sync` | importing character state, data refresh jobs | `wow-character/`, `wow-sync/state/`, `data/` |
| `wow-leveling` | guide drafting and its suites | `wow-leveling/out/` only |
| `wow-character` | character state folders, `STATE-CONTRACT.md`, the addon fork | itself, via `wow-sync` |
| `wow-auction` | prices, flips, vendor watch | its own databases and caches |
| `wow-site` | the Notthott site: search, item pages, view layer | nothing (read-only over the databases) |
| `wow-learning` | the gap ledger: record schema, promoter, committed mirror | `wow-learning/snapshot/` only |
| `wow-timeline` | the per-build change ledger and the timeline document | `wow-timeline/data/` only |
| `wow-talents` | the client's talent trees, the per-talent score and its evidence tier | `wow-talents/data/` only |
| `wow-assistant` | skills that route the modules | nothing (read-only) |

Rules:

- A module never calls another module's script by path. If it needs behaviour
  from a neighbour, that behaviour belongs to a documented contract: the state
  folder (`STATE-CONTRACT.md`), the runner's JSON and exit codes, or a dataset
  manifest. Import through the contract or don't import.
- Shared surfaces are read-only unless the table above says otherwise: `data/`
  (pinned datasets), `vendor/` (upstream code), `wow-character/` (state, written
  only by the importer).
- A new module means a new directory with its own `AGENTS.md`, an entry in the
  table above, and a test that pins its contract. Adding code that violates the
  table is a review failure, and `testing/portability.py` fails on a path that
  reaches into another module's `router/`.

## Questions are capabilities

A question asked in this workspace resolves to exactly one of three things, and
never to prose alone:

- **answer** — an existing capability in `wow-site/CAPABILITIES.md` covers it.
  Cite the row and the age of its data.
- **build** — no row covers it. Write the script and the page, add the manifest
  row, the domain entry and the gate, then answer from the tool.
- **not-yet / blocked** — the data does not exist. Add a row with a real kanban
  card id and say what would unblock it.

Answering first and scripting never is the failure this rule exists to stop: a
visitor has no agent, so an answer that lives only in chat does not exist. Never
a plausible guess.

The general form of this section is the `deterministic-answers` skill — the same
law with no repository paths in it, for questions asked anywhere. This section
is its WoW: Forever instance, and the capability manifest is where its rows live.

The Wowhead MCP is a verification oracle with an hourly quota, never a runtime
source. Needing it at answer time means a capability row or a data row is
missing — card it. Resolve database paths through `db_paths.py`, never by
globbing `databases/*.db`.

The test is not "is this question new" — it is **"is this about a class of
objects"**. Spells, items, quests, recipes, characters, prices, zones: all
classes. One instance is a sample of the class, so the capability must answer
the whole set (all nine classes, every profession), not the one asked about.

Demand is measured, not assumed: `testing/fixtures/question-corpus/questions.json`
holds 62 real player questions with their sources, and `testing/question_gate.py`
requires every one to map to a capability, a refusal, or a declared gap. Every
WoW question here starts by loading the `notthott-capability-bindings` skill;
`.hermes.md` carries that pointer.

## Merging

Workers merge only through `testing/merge_pr.py <pr>`. The repository is public
now, so the `main protection` ruleset requires a pull request and the three
checks (`pipeline`, `portability (static)`, `vendor (no client art in version
control)`) before `main` moves — GitHub refuses a red merge on its own. The
script is still the way: it refuses earlier and with a better reason (open,
clean, every check SUCCESS on the exact head sha, nothing already landed), and
it prints the one evidence line a card must quote. A direct `gh pr merge` is a
defect in review because it skips the duplicate check and the evidence, not
because nothing would stop it.

The script refuses unless the pull request is open, clean and every check's
latest run on the head sha is SUCCESS, refuses a change that already landed,
and prints one evidence line — `merge_pr: pr=#170 head=… merge=… checks=…`.
Quote that line in the card; `testing/card_contract.py` fails a live card that
claims a merge without it. A pending check is a refusal, not a wait: the next
run merges.

## Releases

`VERSION` holds the toolchain version; the toolchain version is independent of the addon TOC version. A snapshot is tagged `v<version>` at the root and `toolchain-<version>` in each sub-project, with `RELEASES/<version>.md` pinning the sub-project commits, the verification runs, and what is deliberately left out of version control (game client, vendored clones, recipe caches). `CHANGELOG.md` follows Keep a Changelog. Bump and re-tag only from a clean tree where `python3 testing/import_stress.py` exits 0.

## Skills

Load the skills found within the wow-assistant folder here.

## Dev environment

- No build system or package manager. Tools are external Python 3 / Node CLIs; CI exists and runs the suites named under Build & test.
- Skill scripts: `/home/ian/.hermes/skills/wow-forever/hud/scripts/` — `armory_parse.py`, `armory_card.py`, `tsm_prices.py`, `tsm_ah.py`, `tsm_query.py`, `copy_widget.py`.
- Recipe & AH tools: `/home/ian/src/wow-tools/recipe-db/` — `recipe_tool.py`, `recipes.db`, `blizzard_forever.py`, `sniper.py`, `fetch_alliance_ah.py`, `build_blizzard_index.py`, `xcheck_blizzard_api.py`, `vendor/wow_forever.db`.
- Wowhead MCP: `/home/ian/src/wow-tools/wowhead-mcp/` — upstream clone plus uncommitted local patch; `LOCAL-CHANGES.md` lists what to reapply after a pull.
- Blizzard credentials live in the tool environment. `blizzard_forever.py creds` reports only yes/no; never print values.

## Build & test (exact invocations from the skill docs)

```bash
cd /home/ian/notthott
python3 testing/import_stress.py                  # importer mutation suite, sandboxed, ~15 s
python3 testing/import_stress.py --with-real      # + every HermesAddon*.lua in dry-run

cd /home/ian/src/wow-tools/recipe-db
python3 recipe_tool.py list
python3 recipe_tool.py show "<Recipe Name>"
python3 recipe_tool.py margin "<Recipe Name>"
python3 recipe_tool.py lookup "<exact item or recipe name>" [--no-margin] [--cut 0.05]
python3 recipe_tool.py ingest --source <path> --name "<Recipe Name>" --spell-id <id> --url <page-url> [--output-name "<Item>"]
python3 recipe_tool.py audit
python3 all_recipe_flips.py --no-cooldown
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

- **The site is the product; the CLI is a harness.** A visitor supplies their own character, realm, faction-or-race and professions; the server owns the market (region, house, ruleset, cut). Nothing in `defaults.json` is the product's identity — `douglas-falcon` there is one operator's convenience, and any handler that reads it as the answer is a bug.
- Operator defaults for this workspace, not the tool's: realm/faction US Alliance. Douglas Falcon (`douglas-falcon`) is the default main; get its slug from `hud/references/characters.md`, never from recall. The code handles either faction and any realm the armory reports; these are settings.
- **Operator default, not the product.** Douglas's market is Alliance **Normal, house 111** only. Never merge houses 110/119/123 into his results; Normal and Hardcore are separate economies. Same caveat: this is one operator's economy, not a constraint on the tool.
- Every number needs its source and age: recipe retrieval timestamp, page retrieval date, Armory `lastUpdated`, TSM CSV age, AppData `downloadTime`. Never call cached data live.
- **Source order for a field: a hotfix first, then the installed game file.** A hotfix is the server overriding its own shipped table, so it outranks the install the moment it lands — `forge gamedata hotfix` is the read — and a hotfix can make a shipped table suddenly wrong, with effects that land on every page that quoted it. Below the hotfix, the client's own DB2 tables — or a value an addon dump proves from the running game — outrank every other source, because the game is the authority on what the game does. Then Blizzard Forever API → Wowhead via Firecrawl Alexandria (`data_env: 16`) → saved Wowhead text → gBlaku Forever KB → dated local snapshot. Quest XP, item stats, vendor prices and icons have each been corrected from client tables or dumps after the KB disagreed; when they conflict, **the client wins and the other source is recorded as stale**, not quietly kept. Never fill a gap from memory; report conflicts or "unresolved for Forever."
- **Which tier owns a field is `docs/data-precedence.md`, and it is the authority.** The ladder there says what the client build, server data, the KB, a computation and a void each own; the client is the primary source for the fields it carries and for nothing else (drops, vendor stock and spawns are server data). Where a page and that document disagree, the document wins until a measured migration card changes it.
- **A new answer surface declares its tiers in the same change.** Add a row per rendered field to the matrix in `docs/data-precedence.md` and map its renderer key in `testing/precedence_gate.py`; `python3 testing/precedence_gate.py` fails on a document key with no tier.
- **Attribution is a deliverable.** Every third-party artefact — a file, a dataset, a library, a design — gets a row in `ATTRIBUTION.md` with a link and its terms before it lands; code and files also get a `vendor/MANIFEST.json` entry. `testing/vendor_gate.py` checks the manifest's half and `testing/docs_gate.py` checks this one. Inspiration rows are curated by hand and never removed: a design we took and did not name is a debt, not a compliment.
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
- The KB `skill_tier` runs about 15 above the real requirement at artisan tier: a 300-skill recipe may sit at tier 315. `all_recipe_flips.py` screens every tier and reports `required_skill`; do not filter on tier alone.
- The `wow-kb-refresh` job rewrites vendor DB indices every six hours ET; do not change it during lookups.
