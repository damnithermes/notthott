# CAPABILITIES — what a visit can reach

This file is the enumeration the repository was missing. A phase-2 roadmap named
the site, the auction and identity, and forgot `wow-leveling` — which owns four
of the rows below. Nothing enumerated what a visit could reach, so every
roadmap and every handler set was free to forget a module on its own.

`testing/capability_gate.py` reads this file and fails CI when a row's schema id
is not in `view.py` `SCHEMAS`, when a row's route does not answer with that
schema, when a `not-yet` row carries no card id, and when a module at the
repository root is accounted for nowhere in this file. The manifest is the
source of truth; the gate is the reason it stays true.

Columns:

- `capability` — what a visitor asks for, in their words.
- `module` — the module that owns the logic. Not the surface.
- `entry point` — the script or seam the capability is reached through, as a
  repo-relative path. `wow-site` is the surface for every shipped row: the
  `route` and `schema id` columns are its contract.
- `schema id` — the `view.py` `SCHEMAS` key that draws the answer.
- `route` — the `server.py` URL that reaches it. `{id}` and `{q}` are probes,
  not literals; the gate substitutes a fixture value. A `—` means the capability
  has no visitor surface yet: it ships CLI-first, and the gate proves the entry
  point's own `--self-test` instead of probing a route.
- `status` — `shipped`, or `not-yet` plus the card that will build it. A
  `not-yet` row has no schema id and no route, and says nothing else.

## Capability matrix

| capability | module | entry point | schema id | route | status |
|---|---|---|---|---|---|
| ask a question in plain words | wow-site | `wow-site/ask.py` parse() names one intent and its slots; `wow-site/server.py` re-routes the request through that intent's own route, so a matched answer is the dedicated page rather than a second rendering | `ask-menu` | `/ask?q={q}` | shipped |
| hold a conversation with history | wow-site | `wow-site/server.py` renders the column, answers each turn with the same document its own route would serve, and `wow-site/static/chat.js` appends it; history is `localStorage` plus the compact `?t=` form, so a shared link renders server-side with no script | `chat-page` | `/chat` | shipped |
| search everything the database knows — items, quests, NPCs, spells, sets — and filter by kind | wow-site | `wow-sync/router/scripts/wow_read_build.py` builds the read model's `r_spells` / `r_sets` rows and their trigram FTS indexes; `wow-site/search.py` ranks each kind on the existing exact → prefix → length → name → id rule and narrows by `kind` | `search-results` | `/search?q={q}` | shipped |
| item detail — stats, drops, vendors, quests, crafted | wow-site | `wow-site/search.py` item() and item_sources() over wow_forever.db plus the read model's `item_source_overlay` (the quest-only drops the KB's upstream builder discards, from the pinned polestar dataset, labelled on the page with its version and file hash), plus `wow-site/clientdata.py` running `wow-sync/router/scripts/client_items.py` for the client's own quality, item level, vendor price and icon. A row the read model holds but cannot name still draws — the id as its heading, the absence registry's line, and the `item_class` / `quality` / `sell_price_copper` the row carries — never a 404 that reads as a missing item | `item-page` | `/item/{id}` | shipped |
| item hover card | wow-site | `wow-site/view.py` item_tooltip() over the same item document | `item-tooltip` | `/item/{id}/tooltip` | shipped |
| an item set — its pieces and what wearing 2/4/6 unlocks | wow-site | `wow-site/search.py` item_set(), item_set_pieces() and item_set_spells(): the set row and its thresholds are `db2_item_sets` / `db2_item_set_spells`, the pieces join the set's `item_ids_json` to `items`, and `db2_spells` answers only whether a bonus has a spell row | `set-page` | `/set/{id}` | shipped |
| a spell — what it does, its ranks, what grants it | wow-site | `wow-site/search.py` spell(), spell_effects() and spell_grants(): the row and its effects are `db2_spells` / `db2_spell_effects`, an effect that names an item joins `items`, and `db2_item_set_spells` names the sets whose bonuses grant the spell | `spell-page` | `/spell/{id}` | shipped |
| repair cost on an item (what a vendor charges to repair it) | wow-site | `wow-site/repair.py` answer() computes floor(cost x max_durability x quality_multiplier) on the item page beside the sell price: the cost cell is the client build's `DurabilityCosts` row for the item level and subclass (`WeaponSubClassCost_*` / `ArmorSubClassCost_*`), the multiplier is `DurabilityQuality[2q+2]`, `max_durability` is the read model's column joined from the CMaNGOS extract (#271), and class/subclass/level/quality are the client row's with the KB's level and quality behind them. Every missing input — a stale read model with no column (named with its `built_at`, rebuild pending), no extract row for the item, no client row, a zero cost cell — is a named refusal on the page, never a zero bill | `item-page` | `/item/{id}` | shipped |
| price and supply on an item — how much is listed and at what asking price, over the window actually captured and no further | wow-auction | `wow-auction/router/scripts/wow_price_supply.py --json` prints `wow-auction-price-supply/1`: the cheapest listed unit price in the one snapshot the cache holds, beside its listing count, units, retrieval stamp and age, and the market scope it was written for; zero listings refuse `zero_listings` and print no price. The cache is a single window replaced wholesale, so the document states that window and no other — no direction-of-movement, central-tendency or completed-sale claim. Dated history is explicitly out: the sync keeps no dated rows (each run replaces the cache), blocked on sync cadence/retention; the revisit trigger is the sync keeping dated snapshot rows. CLI-first with no route, so the manifest gate holds the row to the reader's `--self-test` and replay and `testing/price_supply_gate.py` asserts every printed field | `wow-auction-price-supply/1` | — | shipped |
| what a price actually did over time, and what my auctions sold for | wow-auction | `wow-auction/router/scripts/ah_history.py --json` prints `wow-auction-price-history/1` from the `<given>-auctions.json` window a dump captures: each `prices[].seen[]` series (minBuyout per observation, aged from the section's own `capturedAt`), the per-item `listings` count, and `owned[]` own-sale outcomes (`sold`, `buyout`, `timeLeftSeconds`). A Blizzard snapshot, TSM price or the KB's static `items.buy_price_copper` answers none of these; CLI-first with no route, so the manifest gate holds the row to the reader's `--self-test` and a dedicated consuming gate invoked by the manifest gate asserts every printed field | `wow-auction-price-history/1` | — | shipped |
| what a repair costs, and where I can repair | wow-auction | `wow-auction/router/scripts/repair_cost.py --json` prints `wow-repair-cost/1` from the `<given>-vendors.json` windows a dump captures: each merchant's `canRepair` flag and its `repairCostCopper` bill at that window, and every vendor seen including ones a static catalog does not list. A full-durability character records 0, rendered as no damage at capture and never as free, and a vendor that cannot repair is shown with no invented bill. Each window's age is read from its own `capturedAt` and labelled apart from the enclosing block's `dumpedAt`. A Blizzard snapshot, TSM price or the KB answers none of this; CLI-first with no route, so the manifest gate holds the row to the reader's `--self-test` and a named consuming gate asserts every printed field | `wow-repair-cost/1` | — | shipped |
| what repairing one item costs at full durability | wow-auction | `wow-auction/router/scripts/item_repair_cost.py --json` prints `item-repair-cost/1`: floor(cost x max_durability x quality_multiplier) for each item, the copper figure printed beside the client build's `DurabilityCosts` factor, its `DurabilityQuality` multiplier and the CMaNGOS `MaxDurability` extract value it was computed from. A row whose extract entry is absent, whose class/subclass disagrees or whose cost cell is zero is a named refusal with no bill, never a zero charge. It reads only the committed pricing table and no clock; CLI-first with no route, so the manifest gate holds the row to the reader's `--self-test` and replay, and `testing/item_repair_cost_gate.py` asserts every printed field | `item-repair-cost/1` | — | shipped |
| quest detail — objectives, rewards, gains (XP and reputation), quest items, description, completion text, sharable and difficulty, chain | wow-site | `wow-site/quest.py` answer() over wow_read.db; `wow-sync/router/scripts/wow_read_build.py` adds objectives, required items, the experience and reputation the quest pays, and the chain from the campaign merge; `wow-sync/router/scripts/quest_client_facts.py` mines the client quest cache for the description, completion text, flags and provided items | `quest-page` | `/quest/{id}` | shipped |
| quest objectives with their sources — where each item an objective asks for drops, who sells it, or what makes it | wow-site | `wow-site/quest_sources.py` answer() joins `r_quest_objectives` to `item_sources`: the read model names the objective and the NPC it is handed to, the KB names the drop, vendor, quest, object, container or craft; CLI-first with no route, because the quest page draws the objectives and not their sources | `quest-objectives-sources/1` | — | shipped |
| NPC detail — level, faction, drops, vendor stock, quests | wow-site | `wow-site/search.py` npc(), npc_detail(), npc_items() and npc_quests(): the row is `r_npcs`, the level band and elite flag are the KB's `npcs` table, drops and vendor stock are `item_sources` read in reverse, and quests join on the giver name the read model records | `npc-page` | `/npc/{id}` | shipped |
| where this NPC stands, on the map | wow-site | `wow-site/map_render.py` draws the survey chart offline — a pixel per spawn row of the pinned world dump's `creature` table, projected onto the zone rectangle the client's own `UiMapAssignment` names — into the gitignored map cache (hashes in its `manifest.json`); `wow-site/server.py` serves `/npc/{id}/map` reading `wow-site/map_cache.py`, with the read model's `npcs.zone` as the label; a chart of this site's own data, never extracted, cropped or traced client map art | `npc-map-page` | `/npc/{id}/map` | shipped |
| the item's own client model, drawn on its page | wow-site | `lab/models/backfill.py` renders one WebP per item display id from the client install, keyed by model so a shared display renders once, into the gitignored `wow-site/static/render/` cache whose `manifest.json` carries the build, the renderer's digest and the model's file data id; `wow-site/model_renders.py` reads that cache and never writes at request time; `wow-site/server.py` serves `/item/{id}/model`; the page draws the figure with its attribution line (client files, build, file data id) or the named absence for a row the cache cannot serve | `item-page` | `/item/{id}` | shipped |
| the NPC's own client model, drawn on its page | wow-site | the same backfilled cache, one hop further: `wow-site/model_renders.py` takes the NPC id to its `creature_template_model` display id from the pinned world dump (`--index-displays`, `creature-displays.json` in the same cache), then answers with the creature render; `wow-site/server.py` serves `/npc/{id}/model`, and the page draws the figure with its attribution line or the sentence naming which hop is missing | `npc-page` | `/npc/{id}` | shipped |
| a drop heatmap — where things drop, by zone, drawn on our own map | wow-site | `wow-site/drop_heatmap.py 11815` prints, per zone, the best loot-table drop chance with its distinct-NPC-template count beside it — the denominator Wowhead omits — and the pinned dump's spawn count for those templates when the dump is held, else that count recorded as not recorded; chances are labelled loot-table probabilities, not observed kill rates, since no kill denominator exists; CLI-first with no route, so the manifest gate holds the row to the reader's `--self-test` | `drop-heatmap/1` | — | shipped |
| leveling chain, "what next at 43" | wow-leveling | `wow-leveling/router/scripts/gps/forge_plan.py` — the level-ordered chain and its exact XP cost | `leveling-plan` | `/plan/leveling?level={level}` | shipped |
| turn-in locations | wow-leveling | `wow-leveling/router/scripts/quest_endpoints.py` | `quest-endpoints` | `/plan/turnins?ids={ids}` | shipped |
| turn-in locations by quest name | wow-leveling | `wow-leveling/router/scripts/quest_endpoints.py --names` resolves one title against the pinned pack: an exact normalised title that matches one quest becomes its id and takes the id path; several matches are every candidate with none picked; no match is a named refusal. The parser never turns a title into an id, and the page prints no location for a title it did not resolve | `quest-endpoints` | `/plan/turnins?names={names}` | shipped |
| route and open quests by level | wow-leveling | `wow-leveling/router/scripts/gps/forge_plan.py`, `wow-leveling/router/scripts/gps/next_open_quests.py` | `leveling-plan` | `/plan/leveling?level={level}&character={slug}` | shipped |
| route and open quests by level in a zone | wow-leveling | `wow-leveling/router/scripts/gps/next_open_quests.py --zone NAME` filters the same forward chain to quests granted in the named zone, from the build's own zone list; a name the build does not carry is `unknown_zone`, and a zone with no open work is not listed as if it were empty | `leveling-plan` | `/plan/leveling?level={level}&character={slug}&zone={zone}` | shipped |
| what can i pick up in a zone | wow-leveling | `wow-leveling/router/scripts/gps/next_open_quests.py --zone NAME` with the level and character the line did not give: the page refuses `level_required` by name rather than choosing a level or a character for the visitor | `leveling-plan` | `/plan/leveling?zone={zone}` | shipped |
| who teaches what, at what rank and cost | wow-leveling | `wow-leveling/router/scripts/trainer_services.py --json` prints `trainer-services/1` from the `<given>-trainers.json` windows a dump captures: each service's name, rank, category, level required and cost in copper, aged from the window's own `capturedAt`; every observed NPC name is resolved against polestar's `npcs.json`, and a name that does not resolve is a named refusal, never a fuzzy match. CLI-first with no route; `testing/trainer_services_gate.py` consumes the document | `trainer-services/1` | — | shipped |
| the quests I'm holding right now, and the ids no page can name | wow-leveling | `wow-leveling/router/scripts/quest_log_coverage.py --json` prints `quest-log-coverage/1` from every committed `<given>-completed-quests.json` a dump captures: the open `log` (each on-hand quest's id, name, level, zone, complete flag and objective progress from `have`/`need`) plus the `unresolved_ids` the read model could not name, printed as rows by id and never a skip count. The file carries no per-window epoch, so the capture age is reported as unrecorded by name, never invented from a clock; a static catalog cannot show a character's own quest log. CLI-first with no route; `testing/quest_log_coverage_gate.py` consumes every printed field | `quest-log-coverage/1` | — | shipped |
| where I stand with every faction, and how far to the next tier | wow-leveling | `wow-leveling/router/scripts/reputation_standing.py --json` prints `reputation-standing/1` from every committed `<given>-reputations.json` a dump captures: the union of faction names across all captures crossed with every character, each observed standing tier with its value, ceiling and floor, plus `to_next` (ceiling - value), `into_tier` (value - floor) and `tier_span` (ceiling - floor), each printed beside the fields it came from. A faction absent from one character's capture is a row labelled `not observed on this dump` with null numeric fields — never "no standing". The files carry no per-window epoch, so capture age is unrecorded by name, never invented from a clock; a static catalog cannot show a character's own faction standing. CLI-first with no route; `testing/reputation_standing_gate.py` consumes every printed field | `reputation-standing/1` | — | shipped |
| a drafted guide from a character's state | wow-leveling | `wow-leveling/router/scripts/char_guide.py` writes `wow-leveling/out/<slug>/` as a batch job (drafted steps plus the hand sweep: the quests the character is holding whose follow-on sits outside the routed zones); `wow-site/drafted.py` projects the sweep and `wow-site/view.py` renders it, served read-only from that folder | `drafted-guide` | `/plan/guide/{slug}` | shipped |
| purse plan, "what should I craft with 500g" | wow-auction | `wow-auction/router/scripts/auction_plan.py` prints `wow-auction-plan/1`; `wow-site/server.py` dispatches it | `wow-auction-plan/1` | `/plan?character={player}&race={race}&professions={professions}&realm={realm}` | shipped |
| plan verdict, and the snapshot it stands on | wow-auction | `wow-auction/router/scripts/auction_report.py` prints `wow-auction-report/1`; the same route with `report=1` | `wow-auction-report/1` | `/plan?report=1&character={player}&race={race}&professions={professions}&realm={realm}` | shipped |
| per-craft margins | wow-auction | `wow-auction/router/scripts/all_recipe_flips.py --json` prints `wow-auction-flips/1`; `wow-site/server.py` dispatches it | `wow-auction-flips/1` | `/flips?character={player}&race={race}&professions={professions}&realm={realm}` | shipped |
| which professions pay on this book, and why it is not a tier list | wow-auction | `wow-auction/router/scripts/profession_economics.py --json` projects `wow-auction/router/scripts/all_recipe_flips.py`'s per-craft rows by profession into `wow-auction-professions/1`; `wow-site/server.py` dispatches it market-wide, so no character is read | `wow-auction-professions/1` | `/professions` | shipped |
| flip scan | wow-auction | `wow-auction/router/scripts/wow_blizzard_flip_scan.py --json` prints `wow-auction-flip-scan/1`; the same dispatch | `wow-auction-flip-scan/1` | `/flip-scan` | shipped |
| vendor watch | wow-auction | `wow-auction/router/scripts/wow_vendor_watch.py --json` prints `wow-auction-vendor-watch/1`, pricing each flip from the client's ItemSparse `BuyPrice` through the KB's `items.buy_price_copper` (no TSM, no addon); a dated `--vendor-json`/`$WOW_AUCTION_VENDOR_JSON` file overrides it, and `wow-auction/router/scripts/tsm_vendor.py` stays the last resort for a KB built before that column existed; the executive brief's HUD helpers are lazy-imported in brief mode only and refuse `missing_dependency` by name on a host without them; rows rank by depth price (`net_at_market = int(market_unit * 0.95) - vendor`), thin rows (< 3 units) demote to "Leads - verify before buying" as `thin_depth`, foreign_source rows (vendor not reachable by this house's faction, or source outside ranking book) demote with `foreign_source`; the page shows `demote_counts` in a summary notice and carries `vendor_stock` (`maxcount`, `incrtime`) from the KB's `npc_vendor` table where available | `wow-auction-vendor-watch/1` | `/vendor-watch` | shipped |
| install the Notthott.bot Addon | wow-site | `wow-site/view.py` addon_install() states the addon's README install steps verbatim (close the game, copy the `Notthott` folder, enable it at character select, `/notthott`, upload the SavedVariables file); `wow-site/server.py` serves it with no database behind it | `addon-install` | `/addon` | shipped |
| what changed between two client builds, and when | wow-timeline | `wow-timeline/build.py` diffs two cached exports table by table into a per-build ledger (`wow-timeline/data/timeline/<build>.json`), projects the world dump's own dated `updates` table into `wow-timeline/data/timeline/server.json`, and assembles the document (`wow-timeline/data/timeline.json`) from the ledgers, the pre-history, the hotfix snapshots and that server log; `wow-site/server.py` reads the document read-only and `wow-site/view.py` timeline_page() draws each build's patch notes (the same counts under Items / Spells / Quests) and the server patch log | `timeline-page` | `/timeline` | shipped |
| the talent trees, and what a talent point buys — all nine classes, at any level | wow-talents | `wow-talents/build.py` reads the client's `Talent`, `TalentTab`, `NumTalentsAtLevel`, `Spell` and `SpellEffect` tables at one build into `wow-talents/data/talents-<build>.json`; `wow-site/server.py` reads the newest document read-only and `wow-site/view.py` talents_page() draws it, selecting a class and a level | `talents-page` | `/talents/{class}?level={level}` | shipped |
| who runs this, and why | wow-site | `wow-site/view.py` about_page() shows `wow-site/content/about.toml` verbatim beside the cached armory render; `wow-site/renders.py` reads that cache and `wow-sync/router/scripts/character_render.py` fills it from the URL `wow-sync/router/scripts/armory_parse.py` records | `about-page` | `/about` | shipped |
| who made this possible, and how does something get on that list | wow-site | `wow-site/credits.py` projects the root `ATTRIBUTION.md` into `wow-site/data/credits.json` at build time and `--check` refuses a stale projection; `wow-site/view.py` thanks_page() draws those rows in three sections with the prose from `wow-site/content/thanks.toml` | `thanks-page` | `/thanks` | shipped |
| how an answer is made | wow-site | `wow-site/view.py` how_page() shows `wow-site/content/how.toml` as written, each section naming the file or the gate beside it; `testing/no_model_gate.py` is the gate the page points at for the no-model claim, and `testing/site_gates.py` (`how-page`) fails the page when a path it names is not in the checkout | `how-page` | `/how` | shipped |
| what this site cannot answer, and why | wow-site | `wow-site/view.py` gaps_page() reads the `not-yet` rows of this file when the page is drawn — capability, reason and the card that builds it — beside the data gaps in `wow-site/content/gaps.toml`, and `testing/site_gates.py` (`gaps-page`) fails a page that drops a row or turns one into a promise | `gaps-page` | `/gaps` | shipped |
| a stats dashboard over the read model — quality mix, item distribution, class and profession coverage, each number linked to the page that proves it | wow-site | `wow-site/server.py` stats_response() counts the read model's `r_items` / `r_quests` / `r_npcs` / `r_spells` / `r_sets` rows live, read-only, at the snapshot `read_model_meta.built_at` names — totals, the item quality mix, the `item_class` distribution, sell-price presence and sets by profession, every figure linked to the search page for its kind; the read model records no `required_skill`, so no per-skill count is drawn | `stats-dashboard/1` | `/stats` | shipped |
| what is being built next, and where each item stands | wow-site | `wow-site/server.py` roadmap_response() reads the committed projection `wow-site/data/roadmap.json` beside `docs/roadmap.md`; `wow-site/view.py` roadmap_page() draws each theme's outcome and the items under it, and `testing/roadmap_snapshot.py` builds the snapshot from the doc, this matrix and the board, with `testing/roadmap_gate.py` refusing one that has drifted | `roadmap-page` | `/roadmap` | shipped |
| the loop's own record — what it answered, what it refused, and the work behind each defect | wow-site | `testing/loop_export.py` reads `docs/qa/torture/ledger.json`, one file per scheduled run and the board (`mode=ro`) and writes `wow-site/data/loop.json`, which `wow-site/server.py` pulse_response() serves and `wow-site/view.py` pulse_page() draws as one row per question and one line per defect class; `testing/site_gates.py` (pulse-page) refuses an artefact older than 24 h | `pulse-page` | `/pulse` | shipped |
| upload a Notthott.bot Addon dump, see your characters | wow-site | `wow-site/dump.py` reads a dump as data; `wow-site/lua.py` is the bounded reader; `wow-site/DUMP-UPLOAD.md` is the contract | `dump-plan` | `/upload` | shipped |
| professions, reputations, quest log | wow-sync | `wow-sync/router/scripts/wow_character_sync.py` writes the folder; `wow-character/STATE-CONTRACT.md` defines it; `wow-site/character.py` reads it | `character-page` | `/character/{slug}` | shipped |

## Modules that are not capabilities

The gate requires every `wow-*` directory at the repository root to appear in
the matrix above or in this table. This table is not padding — it is the answer
to "why is this module missing", recorded once instead of re-litigated per
roadmap.

| module | why it is not a capability |
|---|---|
| wow-character | The state contract, not a surface. `STATE-CONTRACT.md` defines the files and the importer in wow-sync writes them. No CLI of its own, no page of its own; its rows are read through the professions row above. |
| wow-assistant | Agent tooling. It routes the modules for an agent; a visitor never reaches it. |
| wow-client | A copy of the game client's data folder. Input to other modules, not a service. It is **gitignored**, so a checkout has no such directory — the gate allows a declared module to be absent only when `.gitignore` excludes it, and still fails on a name that is merely a typo. |
| wow-learning | The gap ledger, not a surface. It owns the gap-record schema, the promoter that files gap issues and the committed snapshot the gate reconciles; a visitor never reaches it, and it writes only its own `snapshot/`. |

## Adding a capability

1. Add the row with `not-yet` and the card id, or with the real schema id and
   route if it ships in the same change.
2. If the row is `shipped`, add the schema id to `view.py SCHEMAS` and the route
   to `server.py` in the same commit. The gate probes the route rather than
   trusting the table.
3. A new `wow-*` module at the root turns CI red until it is either a capability
   row or a line in the table above. That is deliberate.
4. The footer receipt is projected from this file's `entry point` column and the
   gate table in `docs/design-system.md`. A shipped row's edit is not complete
   until `python3 wow-site/receipts.py --write` rebuilds
   `wow-site/data/receipts.json`; `receipts.py --check` (run by
   `testing/site_gates.py`) is what turns a forgotten rebuild red.

## The provenance layer

Three lines carry the Data rule from `CONTRIBUTING.md` onto the page itself:

- **A source chip under every block that shows a number.** `view.blocks()` adds
  it in one pass, from stamps the document already carried: the knowledge base
  build and the read model's `built_at`, the game client's build, a pinned
  dataset's label and version, an auction snapshot's `retrieved_at`, a character
  folder's capture and import times. The chip links `/thanks` for the source
  and `docs/data-precedence.md` for the order. There is no clock in the view: a
  page that carries no stamp says the stamp is unrecorded, and a block that
  mixes sources is split by the builder (`tier=`), never covered by one blanket
  line at the top.
- **The availability chip on the item card.** `_availability()` counts distinct
  `source_id`s per kind from `item_sources` (plus the read model's quest-only
  overlay) and draws one of: `vendor · N sellers`, `drops · up to X% from N
  NPCs`, `quest only`, `crafted`, `found in N objects/containers`, `world drop ·
  aggregate only` for a synthesized `source_id = 0` row, or `source not recorded
  in this build` when the index holds no row for the item — the registry's
  phrase with its subject, never a claim that the world knows of no source.
  A duplicate NPC listed twice is counted once, and the rate is worded "up to"
  because it is the server loot table's number, not a measured sample. No row
  is never "unobtainable".
- **The receipt in the footer.** `wow-site/receipts.py` joins this file's
  `entry point` column to the module → gate table in `docs/design-system.md`
  and writes `wow-site/data/receipts.json`. The footer draws the scripts and
  gates as links to the file on GitHub, plus the age from the block's own
  source descriptor. Nothing in the mapping is hand-written: editing one of the
  two tables and forgetting `receipts.py --write` is a red `receipt-line` case,
  not a page that quietly disagrees with the file it claims to render.

## Notes the rows cannot carry

- The armory has no quest log. A folder imported with `--armory` carries
  `.quests-source = armory` and no quest gate until a `--dump` import fills it.
  Any leveling or quest-log page must say so rather than render an empty list
  as if the character had no quests. The character page does: `armory` gets the
  caveat, an absent `.quests-source` reads as unknown, and neither is a zero.
- Reputations come from the addon dump, which persists them to
  `<given>-reputations.json`; only `--dump` writes that file, so an armory-only
  folder carries none. The character page reads it (falling back to a
  `reputation` key on the armory document when a producer puts one there) and,
  when neither exists, says the data is missing instead of rendering "no
  reputations".
- Character state is cached, never live. `identity.lastUpdated` is the capture
  time and `.lastsynced` is the import time; a page that dates the capture with
  `.lastsynced` calls a week-old dump fresh, which is why the gate asserts both
  labels separately.
- The leveling rows dispatch the `wow-leveling` CLIs by subprocess and read their
  JSON; no module imports a neighbour. What shipped needs Python plus the
  polestar checkout (`wow-leveling/router/polestar/polestar`, gitignored) for
  `data/route-levels.json`, the guides and `forever-db/data/quest.jsonl`. It
  does **not** need Node. The deploy checkout symlinks that tree in rather than
  copying it, and `testing/capability_gate.py`'s `shipped-row-answers` fails
  when the served tree cannot answer the example the front page prints.
- `char_guide.py` is not on a request path. It shells out to `node
  tools/polestar.js` and writes `wow-leveling/out/<slug>/`, and a request path
  that writes is outside this module's contract. The shape is draft-ahead: an
  operator runs `char_guide.py --char <slug>` as a batch job and `/plan/guide/{slug}`
  serves the folder it leaves behind — `evidence.json` and the `.guide` bodies,
  read-only and bounded. `plan.md` is deliberately not served: it repeats the
  evidence and carries the operator's absolute paths. A missing folder refuses
  by the host dependency that blocks a draft (`node_missing`,
  `polestar_missing`) before it says the job has not run (`guide_not_drafted`),
  and a folder that exists needs neither Node nor the checkout to be served.
- A leveling page answers a level-only request with the route and a named
  `quest_state_required` refusal for the open-quest half. `next_open_quests.py`
  with no `--char` picks the host's most-progressed state folder; the site never
  does that, because an operator's quest log is not a visitor's.
- Alliance Normal house 111 is one operator's economy, not a constraint on the
  tool. Route handlers must keep market identity in settings, never literals.
- The upload is the only route that takes input from a stranger. It parses the
  dump as data — the reader has no `eval`, no interpreter, no `lupa` — and it
  persists nothing: `wow-character/` is written only by the importer, and the
  request path writes no file at all. `wow-site/DUMP-UPLOAD.md` lists the caps
  and the seven refusal codes; `site_gates.py` holds both.
- The install page answers the one ask that is support for our own tool rather
  than a fact about the game. Its text is a copy of
  `wow-character/router/notthott/README.md`, not a second procedure: the
  module boundary forbids reading a neighbour's `router/` on a request, so the
  words live in `view.py` and `site_gates.py` (`ask-addon`) holds the copy to
  the README's facts — the folder name `Notthott`, the
  `_forever_/Interface/AddOns` path, the `/notthott` command. No archive is
  published yet, so the page says so and names the README's own release command
  instead of inventing a download URL; when a zip is published, that paragraph
  is the one thing to change.
- A capability is not shipped because a module's CLI can answer it. It is
  shipped when a visitor's route returns the schema above. The one exception is
  a row whose route is `—`: that is the recorded fact that no visitor surface
  exists yet, so the gate holds the row to its entry point's own `--self-test`
  instead of a route. `quest objectives with their sources` is that row today —
  the quest page draws the objectives, the sources are CLI-only until a page
  renders the join — and the `schema id` it names (`quest-objectives-sources/1`)
  is the CLI document, not a `view.py` schema. A row cannot claim both: a schema
  in `SCHEMAS` requires a route, and a route requires the intent table to serve
  it (`ask.audit_manifest`), so the manifest's `—` is what keeps the menu honest
  about what a visit can reach.
- `/ask` is the door, not another answer. Its row carries `ask-menu` because
  that is the only document it draws itself: a line that resolves to one intent
  is re-routed through that intent's own route inside the same request, so
  `/ask?q=what next at 43` and `/plan/leveling?level=43` are the same bytes from
  the same renderer. A line that matches nothing, fits two intents, or names an
  intent without a slot its route takes is the menu — the missing field and an
  example that carries it, never a guessed value. So a menu row is one of two
  things, and the route decides which: a link when the route takes no value
  (`/about`, `/timeline`, `/flip-scan`), and the example phrasing when it does
  (`item 19019`, `what next at 43`). Typing that phrasing fills the slots it
  names; a route still short of a value — the plan, report and flips rows need
  the visitor's `character`, `race`, `professions` and `realm` — answers with
  the missing field named, never a value invented. A row with an unfilled slot
  renders no link at all: the href would have to carry a value the visitor never
  gave.
- `/chat` is a second door, not a second answer, so it has no row of its own:
  it draws `chat-page`, and every turn in that page is one of the documents
  above, produced by the same route function `/ask` re-routes to. The history
  is the question lines (`?t=`), so the page can be shared and still render
  server-side; `testing/site_gates.py` (`chat-turns`) compares a turn's blocks
  to the blocks the line's own route draws, and `chat-boundary` proves a value
  said in one turn is not inherited by a later one.
- `/plan` names what one character owns and what it intends to buy. The route is
  not authenticated, and publishing a player's positions is a product decision
  rather than a technical one: decide who may ask before the URL is linked
  widely. The route takes the visitor's own fields (`character`, `professions`,
  `realm`, `faction` or `race`); the server supplies `house`, `ruleset` and
  `cut` from the auction settings, so no visitor can point the page at another
  house. A missing `character` refuses `settings_incomplete` rather than pricing
  the operator's default.
- The planner refuses a snapshot past 180 minutes (`stale_snapshot`) by default.
  `/plan` renders that refusal and never presents a stale plan as current; if
  the page ever needs a longer bound, that is a server-side decision
  (`--max-age-minutes` on the dispatch), not a visitor's.
- The three screens beyond the plan dispatch the engines' own `--json` mode:
  `all_recipe_flips.py`, `wow_blizzard_flip_scan.py` and `wow_vendor_watch.py`
  print a document and write no file. The site passes no `--out` for them,
  because there is nothing to spend; the plan engines still get `--out` on the
  null device. No screen recomputes a price, a cut or a net — every number is
  the engine's.
- `/flips` prices the visitor's own recipes and takes the same fields as
  `/plan`. `/flip-scan` and `/vendor-watch` are market-wide: they take no
  character, because the flip scan reads one house's listings and the vendor
  watch compares that book to vendor prices. Those two still name the market
  from settings; a visitor never picks a house.
- The flip scan's floor (five listings, cheapest at most 60% of the median, 1g
  net after the cut) is printed on the page beside the matches. An empty screen
  says the filter found nothing, not that the book holds no mispricing.
- A spell page prints the effect rows as `db2_spell_effects` records them —
  effect index, type, base points and the item an effect names — and never turns
  a coefficient into damage. The table carries no radius column in this build,
  so the page's Radius column appears only when one does, and a spell with no
  effect rows says so instead of drawing an empty table. "What grants it" is the
  `db2_item_set_spells` rows that name the spell: this build's `db2_talents`
  export carries no spell ids, so a talent is not a grant the page can claim.
- Vendor prices are dated, never aged by the page. The production source is the
  client's own ItemSparse `BuyPrice`, projected into the KB as
  `items.buy_price_copper` at build time; `--vendor-json` (or
  `$WOW_AUCTION_VENDOR_JSON`) names a dated price file instead, TSM SavedVariables
  are the last resort for a KB built before that column existed, and a file with
  no `observed_at` refuses `vendor_undated`. The vendor watch refuses a book
  older than its own bound (`limits.max_age_minutes` in the document — 70
  minutes, one hourly refresh cycle plus slack) and its page renders that bound.
  Vendor stock is finite, so a flip is a lead to confirm, not a holding.
- The screens' canary market lives in `testing/auction_plan_fixture.py`: the
  pinned snapshot, a KB with `item_sources`, and a dated vendor-price file in
  the data root. The dispatches run with `PYTHONDONTWRITEBYTECODE=1`, so an
  engine that imports `db_paths` from the data root leaves no `__pycache__`
  behind either.
