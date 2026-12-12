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

- A module never calls another module's script by path; `testing/portability.py`
  refuses a path that reaches into another module's `router/`. If it needs behaviour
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
never to prose alone (`testing/question_gate.py` refuses a question that maps to
no capability, refusal, or declared gap):

- **answer** — an existing capability in `wow-site/CAPABILITIES.md` covers it.
  Cite the row and the age of its data.
- **build** — no row covers it. Write the script and the page, add the manifest
  row, the domain entry and the gate, then answer from the tool.
- **not-yet / blocked** — the data does not exist. Add a row with a real kanban
  card id and say what would unblock it.

Answering first and scripting never is the failure this rule exists to stop: a
visitor has no agent, so an answer that lives only in chat does not exist —
`testing/question_gate.py` refuses a question that lands on none of the three. Never
a plausible guess — `testing/numbers_gate.py` goes red on a number no row
of the pinned build carries.

The Wowhead MCP is a verification oracle with an hourly quota, never a runtime
source — `testing/no_model_gate.py` refuses a network client or an unproved
dispatch in the served loop, so no external oracle can be a runtime source there. Needing it at answer time means a capability row or a data row is
missing — card it. Resolve database paths through `db_paths.py`, never by
globbing `databases/*.db` — `testing/docs_gate.py` goes red on a 0-byte `.db`
under `wow-sync/databases` that `db_paths.py` does not resolve.

The test is not "is this question new" — it is **"is this about a class of
objects"**. Spells, items, quests, recipes, characters, prices, zones: all
classes. One instance is a sample of the class, so the capability must answer
the whole set (all nine classes, every profession), not the one asked about
(convention: a design discipline no gate measures — the manifest audit checks
that a row exists and answers, not that it covers every class).

Demand is measured, not assumed: `testing/fixtures/question-corpus/questions.json`
holds 62 real player questions with their sources, and `testing/question_gate.py`
requires every one to map to a capability, a refusal, or a declared gap. Every
WoW question here starts by loading the `notthott-capability-bindings` skill;
`.hermes.md` carries that pointer.

See `docs/data.md` for source discovery and `docs/data-precedence.md` for field
ownership. Follow the `notthott-capability-bindings` skill before treating an
apparent data gap as unresolved.

## Merging

Workers merge only through `testing/merge_pr.py <pr>`. The repository is public
now, so the `main protection` ruleset requires a pull request and the three
checks (`pipeline`, `portability (static)`, `vendor (no client art in version
control)`) before `main` moves — GitHub refuses a red merge on its own. The
script is still the way: it refuses earlier and with a better reason (open,
clean, every check SUCCESS on the exact head sha, nothing already landed), and
it prints the one evidence line a card must quote — `testing/card_contract.py`
refuses a card that claims a merge without it. A direct `gh pr merge` is a
defect in review because it skips the duplicate check and the evidence, not
because nothing would stop it.

The script refuses unless the pull request is open, clean and every check's
latest run on the head sha is SUCCESS, refuses a change that already landed,
and prints one evidence line — `merge_pr: pr=#170 head=… merge=… checks=…`.
Quote that line in the card; `testing/card_contract.py` fails a live card that
claims a merge without it. A pending check is a refusal, not a wait: the next
run merges. The one exception is `testing/merge_pr.py --auto <pr>`, which arms
GitHub auto-merge on the exact head instead of merging — every refusal above
still runs first (a red, draft, dirty or duplicate head is refused, never
armed), and GitHub squash-merges when the three required checks go green on
that head. Exit 0 means armed, not merged; the evidence line says
`armed=auto-merge`, and the merge itself is verified on the pull request.

## Releases

`VERSION` holds the toolchain version; the toolchain version is independent of the addon TOC version. A snapshot is tagged `v<version>` at the root and `toolchain-<version>` in each sub-project, with `RELEASES/<version>.md` pinning the sub-project commits, the verification runs, and what is deliberately left out of version control (game client, vendored clones, recipe caches). `CHANGELOG.md` follows Keep a Changelog. Bump and re-tag only from a clean tree where `python3 testing/import_stress.py` exits 0.

### Version numbers (since 2026-12-06)

Releases use SemVer `X.Y.Z` from 2026-12-06: patch for a compatible fix, minor for a compatible capability, major for a breaking contract or a deliberate stability commitment. `v0.9.1` is the last tag under the older numbering. The `v<version>` tag stays canonical, `RELEASES/<version>.md` stays the release record, and a version number is not a calendar promise.

Version targets are an ordered blueprint, with no dates attached:

- `v0.10.0` — an honest, testable beta. Reconcile the full visitor-feature and generated-model inventory (NPC, item, weapon, map) with the capability matrix, roadmap, issues and cards, recording what exists, what is missing and why. Probe every capability marked shipped. Publish a persistent candidate preview naming its deployed commit, kept separate from production until the owner approves it. Cut the tag from clean `main` after the release checks pass. This release makes the backlog legible and the beta testable; it does not promise to build every item in the inventory.
- `v0.11.0` — maps and discovery: one visually verified map feature at a time, split further where the data or QA differs.
- `v0.12.0` — character planning: one end-to-end slice, shipped only as far as it can be verified from input through page.
- `v1.0.0` — a stability promise, after supported behavior and compatibility are documented, two consecutive release candidates pass without release-blocking regressions, and the owner signs off.

### Release names

Each release also carries a one-word human title: a verified in-universe Warcraft proper noun — a person, place, artifact or organization — chosen for a clear connection to that release. SemVer stays the precise version; the lore name is the memorable handle. Sources and one-line rationales live in `RELEASES/NAMES.md`. Names come from verified sources, and no sequence is forced to make a theme work.

This is a convention, not a rule, and it is non-blocking: the owner is invited into naming major releases and milestones when available; otherwise a lore-accurate name is chosen and work continues. A name can be changed later. The five existing releases were named retroactively on 2026-12-06; `v0.10.0 — Norgannon` is pinned for the inventory work. Norgannon is a Titan associated with knowledge, secrets and history, and the Discs of Norgannon are the records that release exists to surface (https://warcraft.wiki.gg/wiki/Norgannon).

## Skills

Load the skills found within the wow-assistant folder here.

## Dev environment

- No build system or package manager. Tools are external Python 3 / Node CLIs; CI exists and runs the suites named under Build & test.
- Armory scripts live in the tree: `wow-sync/router/scripts/` — `armory_parse.py <name-or-url>` fetches a character's armory page into a state snapshot (the same shape the dump importer writes), and `character_render.py --slug <slug>` fills the cached portrait the about page draws. The HUD skill's own scripts (`armory_card.py`, `tsm_prices.py`, `tsm_ah.py`, `tsm_query.py`, `copy_widget.py`) are **not installed on this host**; `/vendor-watch` refuses `missing_dependency` by name because of it, as `wow-site/CAPABILITIES.md` records.
- Recipe & AH tools: the staged data tree `wow-sync/databases/recipes/recipe-db/` on this host — `recipe_tool.py`, `recipes.db`, `blizzard_forever.py`, `sniper.py`, `fetch_alliance_ah.py`, `build_blizzard_index.py`, `xcheck_blizzard_api.py`, `vendor/wow_forever.db`. It is gitignored, about 700 M and reproducible from the release assets (`RELEASES/0.3.md`), so it exists only where the data has been staged; where it is absent the recipe commands below are unavailable by name, not broken. The old `/home/ian/src/wow-tools/recipe-db/` checkout is gone — do not go looking for it.
- Wowhead MCP: `wow-sync/databases/wowhead-mcp/` — upstream clone plus uncommitted local patch; `LOCAL-CHANGES.md` lists what to reapply after a pull. Gitignored too.
- Scheduled jobs are host-local, not in this tree: `hermes cron list` is the record, and a document that names a job which is absent from that list is describing a host that is not this one — `wow-kb-refresh` is the standing example, recorded in `wow-sync/schedule/README.md`. The scripts live under `~/.hermes/scripts/`.
- Blizzard credentials live in the tool environment. `blizzard_forever.py creds` reports only yes/no; never print values
(convention: agent discipline — no gate can read what a terminal prints; the
tool's own report shape is the control).

## Build & test (exact invocations, each verified on this host)

```bash
cd /home/ian/notthott
python3 testing/import_stress.py                  # importer mutation suite, sandboxed, ~15 s
python3 testing/import_stress.py --with-real      # + every HermesAddon*.lua in dry-run
python3 wow-auction/router/scripts/all_recipe_flips.py --no-cooldown   # flip screen, contract-scoped

cd wow-sync/databases/recipes/recipe-db           # staged data tree, see Dev environment
python3 recipe_tool.py list
python3 recipe_tool.py show "<Recipe Name>"
python3 recipe_tool.py margin "<Recipe Name>"
python3 recipe_tool.py lookup "<exact item or recipe name>" [--no-margin] [--cut 0.05]
python3 recipe_tool.py ingest --source <path> --name "<Recipe Name>" --spell-id <id> --url <page-url> [--output-name "<Item>"]
python3 recipe_tool.py audit
python3 xcheck_blizzard_api.py --strict          # --json writes the difference report
python3 blizzard_forever.py catalog
python3 blizzard_forever.py get recipe --set id=<recipeId> --save

cd /home/ian/notthott
python3 wow-sync/router/scripts/armory_parse.py <name-or-url>
python3 wow-sync/router/scripts/character_render.py --slug <slug>

cd wow-sync/databases/wowhead-mcp
node --test test/index-fallback.test.js           # 6 offline tests
npm test                                          # live tests fail while WAF-blocked
```

## Conventions

- **The site is the product; the CLI is a harness.** A visitor supplies their own character, realm, faction-or-race and professions; the server owns the market (region, house, ruleset, cut). Nothing in `defaults.json` is the product's identity — `douglas-falcon` there is one operator's convenience, and any handler that reads it as the answer is a bug.
- Operator defaults for this workspace, not the tool's: realm/faction US Alliance. Douglas Falcon (`douglas-falcon`) is the default main; get its slug from `wow-sync/router/characters.json`, never from recall — `wow-auction/router/scripts/no_hardcode.py` refuses the operator slug as a literal in pipeline source, so a slug in code resolves from the committed settings. The code handles either faction and any realm the armory reports; these are settings.
- **Operator default, not the product.** Douglas's market is Alliance **Normal, house 111** only. Never merge houses 110/119/123 into his results; Normal and Hardcore are separate economies (convention: an analysis discipline — no gate reads a hand-merged report; house and ruleset stay separate in the operator's reading of the data). Same caveat: this is one operator's economy, not a constraint on the tool.
- Every number needs its source and age: recipe retrieval timestamp, page retrieval date, Armory `lastUpdated`, TSM CSV age, AppData `downloadTime`. Never call cached data live — `testing/site_gates.py` refuses a snapshot past the freshness bound and a freshness chip that denies the stamp the page states.
- **Source order is field-owned, not global.** `docs/data-precedence.md` decides which source owns each field. Check a current client hotfix then installed DB2 for fields the client owns; server-owned fields such as drops, vendor stock and spawns need server data. The Blizzard Forever API, Alexandria/Wowhead, KB and dated snapshots are additional evidence, with applicability determined by field, build, scope and freshness. Older static API namespaces are cross-checks, not authority. Never fill a gap from memory; report a source-specific miss or "unresolved for Forever" — `testing/numbers_gate.py` refuses a value no row of the pinned build carries, and a memory-filled gap is exactly that.
- **A new answer surface declares its tiers in the same change.** Add a row per rendered field to the matrix in `docs/data-precedence.md` and map its renderer key in `testing/precedence_gate.py`; `python3 testing/precedence_gate.py` fails on a document key with no tier.
- **Attribution is a deliverable.** Every third-party artefact — a file, a dataset, a library, a design — gets a row in `ATTRIBUTION.md` with a link and its terms before it lands; code and files also get a `vendor/MANIFEST.json` entry. `testing/vendor_gate.py` checks the manifest's half and `testing/docs_gate.py` checks this one. Inspiration rows are curated by hand and never removed — `testing/docs_gate.py` goes red on a credit ledger that loses a section or gains a row without a link — so a design we took and did not name stays a debt, not a compliment.
- `recipes.db` is provenance-backed. `margin` refuses unverified or stale entries; do not compute margins by hand.
- Spell IDs are not recipe IDs; the recipe API endpoint omits skill level and learn source. API-derived rows are cross-check-only because the namespace build is older than the vendor/DB2 build.
- Recipe ingest is parser-driven: save the page, run `ingest`, verify with `show` then `audit`.

## Pitfalls

- Wowhead HTML and real browsers get a 403 from this host. Do not retry the same URL: try Alexandria (`alexandria_library_read`, provider `wowhead-com`, `data_env: 16`) first, then the `wowhead-fallback` indexed path. Indexed text can lag; `get_news` still works.
- The Wowhead MCP process is a child of the gateway; killing it respawns from cached config. Patch the configured checkout, then restart to reload.
- AH endpoints need a trailing slash. House 112 is empty and omits `auctions` (treat as `[]`); commodity payloads lack `data.id` (derive house from the URL); snapshot names have one-second resolution, so label cache files per house.
- Gold, bag contents, and currencies are not exposed by the Forever profile API or armory (`/currencies`, `/bags` → 404). Check `api_character_absence`; never substitute item sell prices for wallet gold (convention: a data-provenance discipline — the state report records the absence, but no gate watches a substituted answer).
- `DBMarket` is a listing average, not a sale price. TSM CSV prices are roughly a day old; local AH `DBMinBuyout` is fresher but not live.
Never hand-edit `recipes.db` or bypass a parser rejection; never print or paste Blizzard credentials (convention: `recipes.db` is gitignored staged data, and no gate in this tree enforces hand-edit prevention or parser-rejection compliance; a credential printed in chat leaves no trace a gate can see either).
- In Desktop HUD, while the HUD skill is installed, the display frame must be the last block and carry the verdict on its own (convention: the HUD is a plugin surface outside this tree — no gate here draws it; the skill's own contract is the control). A bare `image` block is a transparent strip; use the generated PNG card. Only URLs registered by `armory_card.py` are accepted in genui image blocks.
- The KB `skill_tier` runs about 15 above the real requirement at artisan tier: a 300-skill recipe may sit at tier 315. `all_recipe_flips.py` screens every tier and reports `required_skill`; do not filter on tier alone.
- `wow-kb-refresh` is a script, not an installed job: `wow-sync/router/scripts/wow_kb_refresh.py` rewrites the vendor DB indices, and no cron entry runs it on this host (the job list in Dev environment, and `wow-sync/schedule/README.md`, are the record). Nothing rewrites the indices on a timer here, so do not hold a lookup for a six-hour window and do not quote that cadence from a document older than the absence.
