# Changelog

All notable changes to the WoW Forever assistant toolchain are recorded here.

The toolchain version is separate from the addon's own TOC version. Toolchain
`0.1` ships addon `0.21.4`; toolchain `0.2` ships addon `0.23.1`; toolchain
`0.3` ships the same addon `0.23.1`; toolchain `0.4` persists the dump's
reputation table (a state-contract change). Toolchain `0.9.0` is the first
public beta: the site and its receipts, the roadmap, and the repository split
that made this tree public at all.

## [Unreleased]

### Added

- **A comment's container has to accept the item's binding.** The Moonbrook
  Archive's item templates could say an item was "in the guild bank" on a
  soulbound drop, a sentence that contradicts its own first clause. Guild banks
  are real on this server, so the fix is not an era gate. `wow-site/data/world.json`
  now names the era's binding phrases and what each container accepts; an item
  template declares the containers it names (`institutions`) and the bindings
  its sentence is true for (`binds`, with `assumes_transferable` for anything
  handed on), and the generator only selects a template the item's binding
  satisfies. `testing/site_gates.py`'s `comments-world` case refuses a template
  that names a container without declaring it, puts a binding in a container
  that will not hold it, assumes transfer for a soulbound item, or can never be
  satisfied by a real item; its sweep reads every named fixture item plus one
  page per binding the fixture lacks. Found by `t_49648f9f`.
- **The census: one implementation, two entry points.** `testing/census.py`
  imports the checks the gates already own (`site_gates`, `numbers_gate`,
  `issue_links`, `link_gate`, `refusal_census`, `data_census`) instead of
  copying a rule. `--tree` runs the deterministic half; `--live URL` reads the
  running site. It files one issue per fingerprint
  (`sha256(check + "\x00" + subject)[:16]`, never the message text), closes an
  issue only after the fingerprint is absent from two consecutive healthy runs,
  and creates at most three cards a day with `--idempotency-key census:<fp>`.
  An unreachable site is one finding, suppresses every live check and disables
  closing. `link_gate` failures now carry a `.subject` so the fingerprint is
  never parsed back out of prose, and its probes accept the LAN host the
  operator serves. The hourly no-agent job runs
  `~/.hermes/scripts/notthott_census.py`, whose only job is to call the census:
  the URL and the policy live in `testing/census.toml`.

- **A map that does not cover the build says so.** `testing/mapping_gate.py`
  sweeps every fixed table a renderer looks a datum up in — item quality, source
  kind, NPC class, faction side, objective kind, the client's `$X` tokens, the
  timeline's ledger tables and the roadmap's states — against the pinned build's
  recorded values, and fails for each value present in the data and absent from
  its map. The values are recorded into `testing/fixtures/map-coverage/build.json`
  so CI sweeps the same set without the databases; `--verify` refuses a stale
  recording. Two exemptions are declared with their counts, and only two: the
  KB's synthesized `source_id = 0` world-drop rows (582 uncovered
  `"N creatures"` classes over 4,002 rows), proved by rendering — the item page
  must not draw the value and must still name the aggregate, and
  `search.npc_items(kb, 0, "drop")` must stay empty, so removing either
  exclusion is red — and NULL `friendly_to`, an optional column the page omits.
  An uncovered item quality is allowed only on a nameless row; a named one would
  paint as the neighbouring `common` tier.
- **One build id, or a named refusal.** `testing/provenance_gate.py` reads
  `meta.build` from `client_items.sqlite3` as the one authority and refuses a
  tree where the `client-tables/<build>/` directory, the icon cache or a build
  id rendered into the pages disagrees with it. When the export CSVs are present
  it checks the recorded sha256 against their bytes; when they are absent it
  reports `unverified` and exits 3, so a caller can never read "could not check"
  as green.
- **A refusing route must be visible: `testing/refusal_census.py`.** A 409 is
  correct design and an invisible one is the defect, so the census probes the
  five market routes, classifies every refusal as the request's fault
  (`settings_incomplete` and its neighbours — a bare `/plan` or `/flips` must
  keep refusing, or the route has started pricing the operator's defaults for a
  stranger) or this host's data going bad (`stale_snapshot`, `missing_snapshot`,
  `market_mismatch`, …), and recomputes each stale age from the snapshot id on
  the page instead of trusting the minutes it printed: 1500 min against the
  documented 180 is checked field by field, and 179 against 180 is caught as a
  route refusing inside its own bound. `/roadmap` may not advertise a route that
  is refusing for an operational reason as `shipped`, and `/gaps` must carry one
  line per stale dependency with the live age and `wow_ah_sync.py`. `--live`
  reads the running site over HTTP and opens no database; `--monitor` runs the
  same census as a check the owner can schedule, exiting non-zero when an
  operational refusal is past a pinned threshold (6 h by default) and reporting
  only — it never syncs and never writes. The self-test plants 32 defects,
  including the 181/179 minute pair either side of the bound, an age lie, a
  bound drift, an unclassified code, a roadmap contradiction, a silent `/gaps`,
  and the monitor's exit code both ways. Found by `t_945caa7d`.

- **One registry owns every absence phrase, and a gate makes every entry earn
  its place.** The audit of missing values found eleven phrasings for "this
  site does not know" ("no known source", "Icon not read", "level unrecorded",
  "no effect recorded", …), which is why each one had to be found by hand: no
  single place knew the words, so nothing could ask whether each phrase was
  true. `wow-site/absence.py` is that place now — four closed reason codes
  (`not_recorded`, `not_computed`, `no_data`, `not_applicable`) and one phrase
  each — and the renderers and `quest.py` print `absence.phrase(code)` instead
  of their own wording, so the CLI and the page quote the same bytes for a
  missing quest reward effect. `testing/absence_gate.py` renders the fixture's
  pages plus documents with one fact removed, lists every registry phrase and
  its reason code, fails on any other known absence wording or on `N/A`,
  `None` and `null`, fails two entries that share a phrase, and counts
  `phrase()` calls at render time so an entry no page consumes fails by name.
  Its self-test plants each of those defects in a throwaway copy and requires
  the red. `t_d776d2cf`.

- **`docs/data.md` — the data story, written down, and a gate that keeps it
  true.** The beta answered `409 stale_snapshot` on `/professions` and
  `/flip-scan` while the site could not answer "which data is stale right now":
  nothing listed what the site reads, its bound or the command that refreshes
  it. The page now carries every dependency with its source, refresh command,
  bound and what a visitor sees when it is stale, plus a dated measurement taken
  when 0.9.1 was cut. `testing/data_census.py` resolves each row through the
  module the site already reads through — `db_paths`, `ah_settings`,
  `client_items`, `character` — reports the live age, and refuses a doc that
  disagrees: a row the code does not read, a dependency the doc forgets, a bound
  that drifted from the reader, or a refresh command that is no longer the
  manifest's. `--self-test` plants each of those four and requires the catch.
  `t_57fe7cbc`.

### Fixed

<<<<<<< HEAD
- **`/roadmap` stopped calling a dead route shipped.** `/vendor-watch` has
  refused `missing_dependency` since the `wow-forever` skill's `hud/scripts/`
  left the host (`tsm_query` is not installed where `ah_settings.tools_dir()`
  or `~/.hermes/scripts` look, and only skillopt harness copies remain), while
  the capability matrix still called it `shipped` and `/gaps` said nothing. The
  row is now `not-yet t_bf7fd299`, so `/roadmap` draws it `next` with
  "waiting on data or a decision", `/gaps` names the missing import, and `/ask`
  no longer dispatches "vendor watch" to a page that cannot answer — the intent
  is gone from `ask.py` and its two corpus lines expect the menu. The refusal
  itself is untouched: an undated vendor price file still refuses
  `vendor_undated`, and the page still refuses by name rather than 404. A
  `not-yet` row that names a page keeps that page's schema and route so its
  provenance receipt survives; `capability_gate`'s orphan rule now reads "no
  capability row names this schema" (with a not-yet row's schema required to
  exist, planted as an eighth canary), and `receipts.py` receipts a page by its
  schema rather than by its status. The census still prints `ROT /vendor-watch`
  and still exits 0: the route is genuinely dark until the restore card lands,
  and hiding that line would be the defect this gate exists to catch. `t_db53fdd2`.
=======
- **The auction refresh path pointed at a deleted tree.** The out-of-repo
  `wow_ah_sync.py` inserted two hardcoded paths under `wow-tools/`, which no
  longer exists, so it died on `ModuleNotFoundError: db_paths` and the snapshot
  had not been refreshed for a day; the first symptom a visitor saw was a 409 on
  two pages. The canonical refresh now lives in the repo at
  `wow-auction/router/scripts/wow_ah_sync.py`, resolves the root from
  `NOTTHOTT_HOME` or its own location, takes market and player scope from
  `ah_settings.py`, and imports the DB client by explicit path with a named
  refusal when the tree is absent. `docs/data.md` names it as the operator
  command, so the path is discoverable instead of remembered. `t_57fe7cbc`.

- **The auction pages state the snapshot they were read at.** /professions and
  /flip-scan printed "auction snapshot time unrecorded" in the footer while the
  body above it quoted that same stamp, because two readers reached for the
  freshness block in different places and only one knew where each schema puts
  it. `wow-site/view.py` now has one `_auction_freshness` reader over `as_of`,
  `snapshot.freshness` and a top-level `freshness`, used by the footer chip and
  by the age notice on all six auction pages; `site_gates` requires the footer
  to carry the stamp and refuses the "unrecorded" wording on those two pages.
  `t_57fe7cbc`.
>>>>>>> origin/main

- **The importer suite got one sandbox per run, and a red case names its own
  cause.** `testing/import_stress.py` kept every case under one fixed host
  path and deleted a case's tree before running it, so two suites on this host
  — the two self-hosted runners, or two dispatched workers sharing `$HOME` —
  removed each other's character trees mid-import. Both then reported
  `scale_40x2000 rc=1 folders=0` after 2.8 s, which reads as a scale failure
  and is why the required `pipeline` check went red on diffs that never touch
  the importer. Six concurrent suites reproduced it five red out of six, in
  two shapes: the harness died `FileNotFoundError` on a path that had just
  vanished, and the importer exited rc=1 when its own `.tmp` rename lost the
  directory. Each run now gets `tempfile.mkdtemp()` under that scratch
  directory and removes it on exit, so six concurrent suites and twenty
  consecutive runs are green. A red case also quotes the importer's own words
  — the manifest's per-character `error`, else stderr — and a run that wrote
  no character folder says exactly that instead of reporting a bare `rc=1`;
  `--self-test` plants a read-only character root and requires that message,
  and requires two processes to get two sandboxes. `t_fd832a38`.

- **The availability chip names its source, and a gate holds the claim.** The
  chip rendered `no known source` for any item with zero `item_sources` rows —
  11,690 live item pages — beside the page's own `Source is unverified ... index
  holds no row for it` notice: two verdicts, and the chip's was the one the
  index cannot support. It now prints `absence.SOURCE_UNRECORDED`, the absence
  registry's `not_recorded` phrase with its subject (`source not recorded in
  this build`), so it stays inside the one vocabulary instead of introducing a
  twelfth phrasing. The aggregate-only chip and the unverified notice are
  untouched; `CAPABILITIES.md` and `/gaps` no longer quote the old phrase.
  `testing/site_gates.py` gains `availability-honesty`: item 11726 with both
  source tables cleared renders the pinned chip, the old string appears nowhere
  on the page or the hover card, the unverified notice survives and still names
  the index, no page carries both verdicts, and an aggregate-only fixture keeps
  its own chip and notice; a canary restores the old literal and requires the
  case red. Found by the empty-value audit (`t_a555de4e`), built as
  `t_0e9d99b0`.
- **An unknown client token is no longer stripped to its tail.** Quest 1's
  `$Tpunk;` rendered as "punk;", a fragment of the client's own markup drawn as
  content, and `$g his:her;` rendered as "you his:her;" on 83 quest instances.
  The whole `$T…;` construct is now removed, `$g male:female;` draws both of the
  client's words ("his/her") instead of picking one, and a token with no handler
  is left verbatim rather than mapped to a neighbour. `mapping_gate.py`'s
  `$X…;` sweep is what holds the corpus: a token with no handler is
  `token-uncovered`, and a handled token that leaves its argument is
  `token-tail`.
- **An absence is a phrase from the registry, not a local string.** The item
  chip said "no known source" on 11,690 live items while the same page carried
  an "unverified — a coverage gap" notice; a missing quest reward effect
  rendered an empty cell on the page while `quest.py` printed "no effect
  recorded"; the icon placeholder said "Icon not read"/"No icon recorded"; the
  client table leaked `str(None)` and the timeline leaked `sha256 None`. Each
  now prints the registry phrase for its reason: the chip and the reward effect
  are `not_recorded`, the unreadable client table is `no_data`, a quest whose
  client record has no level says its difficulty bands were `not_computed`, and
  the plan report's return over a zero spend is `not_applicable` (over a real
  spend it is `not_computed`). `Sharable`/`Not sharable` stay as they are: that
  is the client's flags bit, and the row is drawn only when the bit was read.
  `t_d776d2cf`.

- **An unrecorded quality is no longer painted as common.** `quality_class(None)`
  answered `"common"`, and the tooltip applied its class unconditionally, so an
  item whose quality the client never recorded was painted tier 1's white with
  `q-common` beside it — the renderer stating a tier the client had not. That is
  the legendary-purple bug with a different trigger (`t_fca78319`,
  `t_a24dd080`): the ninth state is the *absence* of a tier, and it now answers
  with an empty class. A value outside 0-7 (including Python's `True == 1`)
  wears no tier either, on any of the four renderers that can paint one, and
  `data-quality=""` is the honest spelling of "not recorded".
  `testing/site_gates.py` gains `quality-paint`, the value side of
  `quality-colours`: it asks the renderers rather than grepping today's source,
  pins 0-7 against both the sheet's tier order and the client's words, and
  requires the one `q-` class spelling to live in the helper. Found by the
  missing-value audit on `t_a555de4e`.

- **Three fact cells stopped stating a falsehood.** A drop's damage line printed
  `0 - 1 Damage` on 49 items: the client writes 0 for a minimum it never
  recorded, and `min_damage or 0` turned that absence into a claim about the low
  end. The card now prints `1 Damage` when only the max was recorded, names the
  missing end when only the minimum was, and draws no damage line when neither
  was. A drop's Type and a quest reward's Effect were empty `<td>`s; they read
  the registry's `not recorded in this build` now, the second being the phrase
  `quest.py` also prints — one constant, two callers, in
  `wow-site/absence.py`. Optional detail keeps its blank cell: a vendor with no
  title line is still a vendor. `testing/site_gates.py` gains
  `absence-contract`, which renders the damage shape (item 1259), the drop Type
  (item 45) and the reward Effect (quest 5501, and fixture quest 868 for the CLI
  comparison), requires no `0 - ` range and no empty fact cell, and proves a
  deliberately blank detail cell stays blank; three canaries plant each parent
  expression in turn. Found by the empty-value audit (`t_a555de4e`), built as
  `t_c25d54d4`.

- **A WoW Token's tooltip no longer calls its class a type.** Two named rows
  (122270 and 122284) carry a blank `subclass`, and `item.get("subclass") or
  item.get("item_class")` printed the class in the type slot: `Non-equippable ·
  WoW Token` on the card and `Common · WoW Token` in the page subhead, telling
  the reader a value that belongs to a different field. Both slots now say
  `type not recorded` from the absence registry, and the row keeps its
  `item_class`. `testing/site_gates.py`'s `absence-contract` case gains the
  item-card type column: it renders item 122270 (inserted field for field, since
  the fixture carries no token), requires the phrase in the tooltip and the
  subhead with the class text in neither, and requires the golden item's
  recorded subclass to still print. `t_9d0062f4`.

- **Legendary items are legendary again, not epic.** `theme-2006.css` aliased
  `--legendary` to `--epic`'s `#8f2bd6`, and `tooltip.css` painted epic and
  legendary with one merged rule (`#bd7bff`), so Thunderfury and the other 37
  quality-5 items rendered in the tier below's colour while the markup said
  `q-legendary`. Legendary now carries its own warm token (`#a8560f` on cream,
  4.65:1) and its own lightened tooltip hue (`#ff9d3a`, 9.18:1 on the card's
  `#080e28`); epic keeps the violet. `tokens.css` gains `--nt-q-legendary` so
  the skin's mirror is not the alias either, and `docs/design-system.md` names
  the tier. `testing/site_gates.py` gains `quality-colours`: a browser-free CSS
  parse that requires all eight tiers distinct within each sheet, no tooltip
  rule selecting two quality classes, and `--legendary` ≠ `--epic`.
  `t_fca78319`.

- **`/timeline` fits a 390px phone again.** The server patch log's provenance
  line ends in the dump's whole `sha256`, and a 64-character hash is one
  unbreakable word: `/timeline` laid out 443px wide in a 390×844 emulation, so
  a phone got a sideways scrollbar. `.timeline__note` carries
  `overflow-wrap: anywhere` now (and `.timeline__reason`, its sibling in the
  same rule), and the hash stays whole — a truncated hash would be a smaller
  page bought with worse provenance. `testing/site_gates.py` gains
  `timeline-token-wrap`, which reads the served page and requires every 32+
  character run with no soft wrap opportunity of its own to sit under a class
  that declares a mid-token break; it cannot see computed width, so the
  390/390 browser measurement is still the card's evidence. Found by the v0.9
  acceptance run and shipped as a fast-follow (`t_7e03987b`).

## [0.9.0] - 2026-12-05

### Added

- **The roadmap page: `/roadmap`.** Five themes in the owner's order, each with
  the outcome it serves and the capabilities under it. Every item quotes its
  capability-matrix cell word for word and shows its public state — shipped,
  building, next, considering — with the route linked only when it shipped. The
  themes, their order and Not doing are `docs/roadmap.md`; the states are the
  committed snapshot `wow-site/data/roadmap.json`, and the page holds no list of
  its own. A snapshot that is missing, unparseable or empty is a named 503, never
  an empty roadmap. The page is in the shell nav and the `/ask` menu ("what are
  you building next").

- **The roadmap projection: a committed `wow-site/data/roadmap.json`, generated
  from the doc, the matrix and the board, and the gate that refuses it.**
  `testing/roadmap_snapshot.py --write` joins `docs/roadmap.md` (themes and their
  capabilities in doc order), `wow-site/CAPABILITIES.md` (shipped rows and the
  card that builds a `not-yet` row) and the kanban board (read with sqlite3,
  read-only, from `$HERMES_KANBAN_DB`: `id`, `status`, `title` only), and writes
  a `notthott-roadmap/1` document carrying `generated_at`, `source_sha`,
  `doc_sha256` and a content fingerprint of the board. `--check` rebuilds every
  part of it the doc and the matrix decide, without opening the board or the
  network. `testing/roadmap_gate.py` refuses a bullet that is not an exact matrix
  cell, an item out of doc order, a state outside the four emitted states, a
  shipped item without a route, a card no `not-yet` row names, a card missing
  from the board or in a status the public mapping does not reach, and a
  fingerprint older than the board. Board prose (`body`, `result`,
  `block_reason`) never reaches the file. A `not-yet` row whose card is `done`
  is refused with both names, because the fix is a matrix edit rather than a
  guess in the projection.

- **The roadmap, as an editorial document.** `docs/roadmap.md` states the five
  themes the site answers in, in the owner's order, the outcome each one serves,
  and the things this site is not going to do. Every item under a theme is a
  capability quoted word for word from `wow-site/CAPABILITIES.md`: the matrix
  keeps the words and the state, the board keeps the schedule, and the document
  carries only the why and the order, so nothing in it can drift from either.

- **The method pages: `/how` and `/gaps`.** `/how` states how an answer is made —
  the client → server → knowledge-base ladder, the one read and one render at
  request time, what is written versus generated versus projected, and how a
  wrong number gets fixed — with every claim naming the file or the gate beside
  it. Its words are `wow-site/content/how.toml`; `testing/site_gates.py`
  (`how-page`) fails the page when a repository path it names is not in the
  checkout, so the prose cannot outlive the document it points at. `/gaps` is
  the honest limit: it reads the `not-yet` rows of `wow-site/CAPABILITIES.md`
  when the page is drawn and draws each with its reason and the card that will
  build it, then the data gaps no row can carry from
  `wow-site/content/gaps.toml` — client-only tables that do not exist for drops,
  vendors and spawns, per-item durability, curve-derived numbers, cached
  character state, one-house auction prices, talent spell ids, and the refusal
  codes. `gaps-page` fails a page that drops a `not-yet` row, prints a row
  without its card, or softens a gap into a promise. Both routes need no
  database, both are in the capability matrix, the design system's surface
  table, the ask intent table and the receipts projection, and the three new
  self-test canaries (a renamed path, a dropped row, a "coming soon") prove both
  cases bite.

- **The provenance layer: a source line on every block, an availability chip on
  every item card, and a receipt in every footer.** `view.blocks()` attaches one
  source descriptor per block from stamps the document already carried — the
  knowledge base build and read model `built_at`, the game client's build, a
  pinned dataset's label, an auction snapshot's `retrieved_at`, a character
  folder's capture and import times — linking `/credits` and
  `docs/data-precedence.md`; a page with no stamp says so instead of inventing
  an age. The item card answers where an item is got from `item_sources` rows:
  `vendor · N sellers`, `drops · up to X% from N NPCs` (the server table's
  number, never "measured"), `quest only`, `crafted`, `found in …`, `aggregate
  only` for the synthesized world-drop row, or `no known source` — never
  "unobtainable". The footer receipt is the new `wow-site/receipts.py`
  projection of `CAPABILITIES.md`'s entry-point column and
  `docs/design-system.md`'s module → gate table: `wow-site/data/receipts.json`
  names the script, the gates and the data's age as GitHub links.
  `testing/site_gates.py` gains `source-chips`, `availability-badge` and
  `receipt-line` (with a planted-defect canary each) and refroze the goldens.

- **A gate for the claim every page repeats: no model, no outbound network at
  request time.** `testing/no_model_gate.py` reads `wow-site/*.py` and
  `wow-site/render/*.py` and refuses a network or model import (`urllib.request`,
  `socket`, `http.client`, `openai`, …), a socket or DNS call, `os.system`, an
  external program where a script in this repository belongs, and any
  `subprocess` dispatch that does not build its argv from `sys.executable` on a
  path resolving inside the checkout. `urllib.parse`, `http.cookies` and
  `http.server` are the only named exceptions — each with its reason in the
  gate, and an exception nobody imports fails the scan. `site_gates.py`'s
  `imports` case proves nothing installed is imported; it lets every stdlib
  module through, so the stdlib's network half had no reader until now.

- **The timeline now writes patch notes a player can read, and the server's own
  dated update log.** Each non-baseline build on `/timeline` draws its diff
  under `Items`, `Spells` and `Quests` instead of table names, one fixed-verb
  sentence per table with the ledger's counts; a table that did not move says
  so. `wow-timeline/build.py --server <dump.sql>` reads the world dump's
  `updates` table and writes `data/timeline/server.json`: the dump's provenance
  (name, bytes, sha256, `db_version`, core revision, dump date), applied /
  released / archived totals, per-subject counts read from the update file's
  own `YYYY_MM_DD_NN_world_<subject>.sql` name against a fixed keyword list,
  the released days and the newest release files. `assemble()` embeds it in the
  document, so the page needs neither the dump nor a second file. A name with
  no subject keyword is counted as uncategorized, never guessed. Every sentence
  the page prints is a template over a count; no model text is stored or drawn.

- **The addon draws an NPC's recorded spawn points on the client's own world
  map.** `/notthott map <creature id>` selects a creature; the pins are keyed to
  the map each point was recorded on and composed through
  `C_Map.GetMapRectOnMap` to whatever the player has open, so a zone's pins
  follow to the continent and Azeroth and a city's pins draw beside their zone.
  `SpawnData.lua` is generated by `wow-character/router/build_spawn_data.py`
  from the pinned world dump (79,422 rows → 67,302 points over 6,921 NPCs, 879
  KB, four digits a coordinate) joined to the client's `UiMap` and
  `UiMapAssignment` tables: 11,958 rows on instance maps get no pin, and a
  creature with no recorded spawn says so instead of guessing. No map art, no
  texture, no screenshot ships — `testing/addon_release.py` now refuses an image
  or any binary payload, and `testing/addon_spawn_pins.lua` runs the shipped
  data and pin layer against a stubbed client (ten cases, including Marshal
  Dughan landing on Goldshire's 42/66 of Elwynn, which is what catches a
  transposed projection). Addon `0.27.0`.

- **The client's talent trees have a page, and every number on it names the
  evidence behind it.** `/talents` and `/talents/{class}?level=` draw
  `wow-talents/data/talents-<build>.json` — nine classes, 27 trees, 432 talents
  with tier, column, rank list, prerequisites and the client's text for every
  rank — through `wow-site/view.py` and one `talents` block in
  `wow-site/render/html.py`. A talent gets a per-point score only where every
  rank carries its own effect row (28 at build 1.60.1.71139, all at the fifth
  tier, `model, uncalibrated`); everything else prints the client's stored value
  as a fact. A tree counts scored talents per outcome and never adds percents
  across talents. The page prints the client build it read, the point count from
  `NumTalentsAtLevel`, and which rows the chosen level has not opened. `/ask`
  gains the class slot: "talents for a mage at 40" fills class and level, and
  "what talents should a mage take" carries the class and asks for the level
  rather than guessing 60. `testing/site_gates.py` adds the `talents-page` case
  (every row exactly one tier span, locked rows counted, unknown class 404, a
  level outside the client's table falls back to 60 with a notice, the same
  request twice is the same bytes), `wowsims/forever` enters `ATTRIBUTION.md` as
  a cited simulator rather than a vendored one, and the capability row moves from
  `not-yet` to `shipped`.

- **Merging proves a green head: `testing/merge_pr.py` is the only merge path.**
  `gh pr merge` does not read CI, and this repository cannot require checks
  (private on the free plan: branch protection and rulesets answer 403), so two
  PRs squash-merged a red head in one night and left `main` broken until a
  repair PR landed. The script refuses unless the pull request is open, not a
  draft, `mergeStateStatus` is CLEAN and every check's latest run on the head
  sha is SUCCESS — pending, skipped, cancelled and failing are named refusals,
  never a wait and never a bypass. It refuses a change that already landed (an
  ancestor of `origin/main`, a merged PR with that head, or the same file set
  and the same patch) and a head that moved after the check read. The merge is a
  squash pinned with `--match-head-commit`; deleting the branch goes through the
  API and a worktree that blocks it is a warning, so a merge that happened is
  never reported as a failure. It prints one evidence line — `merge_pr: pr=#170
  head=… merge=… checks=…` — and `testing/card_contract.py` fails a live card
  that claims a merge without it. CI runs `--self-test`, which drives the real
  decision through a fake `gh`.

- **Client tables: one local cache per build, so a cold item page is not
  500 ms.** `client_items.py --cache-build` reads the export once and writes
  `client_items.sqlite3` beside the CSVs — `items`, `icon` and `models` tables
  keyed by item id, plus a `meta` table carrying the build, the sha256 of
  `ItemSparse.csv` (and of `Item.csv` when present), and both files' size and
  mtime. `--id`/`--document` answer from that cache when `meta.sha256` still
  describes the export, and parse (then rebuild) when it does not; a foreign
  cache is rejected with the reason on stderr, never used silently.
  `clientdata.py` starts the CLI as `python3 -S -m client_items` to skip `site`
  and the per-page script compile, and keeps its in-process LRU on top. A cold
  `/item/{id}` for an id the LRU has never held measured 30 ms p50 (33 ms worst
  of six) on this host against the 535 ms baseline. `serve_gate.py` gains the
  cold budget as a check (150 ms ceiling) and plants "the cache is ignored" to
  prove it goes red. The cache is build output under the build directory,
  matched by the tree's `*.sqlite3` ignore, and never committed.

- **Richer search: one query across items, quests, NPCs, spells and sets.**
  `wow_read_build.py` now mirrors the two KB-only tables the search needed:
  `r_spells` (name, subtext, category) and `r_sets` (name, profession, pieces),
  each with a contentless trigram FTS table (`spells_fts`, `sets_fts`) built on
  the same `content=''` + `rowid` join the other three use. `/search?q=…&kind=`
  narrows to `items`, `quests`, `npcs`, `spells` or `sets`; each kind keeps the
  existing exact → prefix → length → name → id ranking, a mixed page groups
  them in that fixed order, and the result rows now link to their own pages.
  An unknown `kind` is a 400 refusal that names the five searchable kinds, not
  an empty page. `search_eval.py` gains spell-by-name, set-by-name, narrowing
  and refusal cases; `site_gates` gains the mixed page, the narrowed page, the
  refusal and a frozen `search-thunder.html`; the `search` capability row is
  replaced (not duplicated) with the richer form.

- **Run the site locally: one command, and one page that shows every surface.**
  `testing/serve.py` resolves the read model, the Forever DB and the character
  folder from the checkout, refuses a missing database by name instead of
  starting a site that answers 503, and prints the URL and the read model's
  `built_at`. `--host`, `--port` and `--fixture` are the only flags.
  `testing/page_gallery.py` builds one page from `wow-site/CAPABILITIES.md`
  through `testing/capability_gate.py`'s parser and probe table: every matrix
  row is listed, a row with a route is a link with the gate's probe values, and
  a row without one says what the manifest says it is. `--json` prints the
  document and writes nothing, and a route naming a placeholder the gate has no
  probe for is `probe_missing` rather than a dead link. `RUNNING.md` carries the
  prerequisites, both commands, the clean-skip/pass distinction and the proxy
  paragraph from `docs/serving.md`.

- **Item sets: `/set/{id}`.** The first of the design system's §5 growth
  surfaces, drawing what its data already answers: the set's name and the
  profession it asks for (`required_skill` joined to `db2_skill_lines`), its
  pieces from `item_ids_json` joined to `items` with the item page's own links
  and quality classes, and the `db2_item_set_spells` rows as a dense table in
  threshold order. Only rows in that table are printed — no bonus is derived —
  and a threshold whose spell has no `db2_spells` row says so. A piece the KB
  cannot name is printed as `item <id>` rather than dropped (set 1's sixth
  piece, 277117, is a live row with no name); a set with no pieces or no
  bonuses names the absence; an unreadable piece list is named; an unknown id is
  a 404 with the search field as the next step. Schema `set-page`, one `/ask`
  intent, golden `golden/set-1.html` over the live set 1 row ("The Gladiator"),
  and corpus case `item-set-by-id`. No new component: card, dense table, nav.

- **Spells: `/spell/{id}`.** The second §5 growth surface reads the two tables
  no page touched: the `db2_spells` row (name, subtext, description, duration,
  cooldown, level band, category, dispel, mechanic, each printed only when the
  row records it) and its `db2_spell_effects` rows in effect-index order. An
  effect that names an item joins `items` for the item page's own link and
  prints `item <id>` when the KB has no row; nothing is computed from a
  coefficient. "What grants it" is the `db2_item_set_spells` rows that name the
  spell, linked back to `/set/{id}`. A spell with no effect rows says so instead
  of drawing an empty table, an unknown id is a 404 naming the spell, and a KB
  that cannot be read is the named unavailable page. Schema `spell-page`, one
  `/ask` intent (`spell 1022`), golden `golden/spell-1022.html` over the live
  `db2_spells` row 1022 ("Blessing of Protection"), and corpus cases
  `spell-by-id` / `spell-cue-beats-a-bare-number`. No new component: the hover
  card is the item card's shape, and the effects and grants are dense tables.

- **Quest objectives with their sources (CLI).** `wow-site/quest_sources.py`
  joins a quest's `r_quest_objectives` to the KB's `item_sources`, so one call
  answers what an objective asks for, where it drops or who sells it, and who to
  hand it to. Every objective is `live`, `unverified` (a world-drop band or a
  drop with no measured chance) or `void` with "no source recorded" — never an
  omitted row. `--coverage` prints `N of M objective items resolve to at least
  one source` (896 of 2,829 today); `capability_gate` holds that ratio against
  `testing/fixtures/quest-sources/coverage.json` so a KB import that loses loot
  rows is red. Corpus case `H01` covers the class; the manifest row is CLI-first
  with no route, because the quest page draws the objectives and not their
  sources.

- **The hotfix sweep has a runner.** `wow-sync/schedule/hotfix-sweep.timer` and
  `.service` wake `router/scripts/hotfix_sweep.py --if-due 3600` hourly as a
  systemd user timer. The schedule note claimed a Hermes cron job with the sweep
  as a rider; neither the job nor the rider existed, so the sweep had never run.
  A missing cache is now the named skip `skipped cache-absent: no DBCache.bin at
  <path>` (exit 20, nothing stamped, so the next tick retries), and a declined
  `--if-due` tick prints the stamp's age and the window instead of nothing. On
  this host the client has no `Cache/ADB` and there is no `forge`, so the first
  run answered "no hotfix layer here" and `wow-sync/databases/hotfix/` stays
  absent until there is one.

- **Quest-only drops reach the item page.** The knowledge base's upstream
  builder discards every negative `ChanceOrQuestChance` row (`if chance < 0:
  continue  # quest-only drop`), so 1,940 of the 2,837 quest-objective items had
  no source at all. `wow_read_build.py` now fills a new `item_source_overlay`
  table in `wow_read.db` from the pinned polestar dataset (sha256 verified
  against its own `datapackage.json` before a row is written), scoped to the
  objective items the KB cannot serve: 1,038 items, 3,183 rows. Items with no
  usable source drop from 2,287 to 1,249. Every row carries its dataset,
  version, release, commit, file and hash, and `/item/{id}` draws those rows in
  their own section labelled with that dataset instead of passing them off as
  the KB's. `wow_forever.db` is untouched: it is replaced wholesale on every
  refresh.

- **Bootstrap 5.3.3, pinned (CSS only).** `vendor/bootstrap/bootstrap.min.css`
  and its MIT licence, hashed in `vendor/MANIFEST.json` alongside the npm
  tarball's sha512. Served at `/vendor/bootstrap.min.css` from a closed name map
  in `wow-site/server.py`, `immutable` for a year. No JavaScript is vendored or
  loaded; `/chat`'s confirm-the-clear is a native `<dialog>`.

- **`wow-site/static/tokens.css`.** The `--nt-` token set and the `--bs-` mapping
  from `docs/design-system.md` §3, loaded after Bootstrap and before the two
  hand-written sheets. Themes by variable, no `!important`.

- **The shell has a `nav` landmark.** `<nav aria-label="site">` in
  `render/html.py` with a skip link to `#main` and links to `/ask` and `/search`
  on every page — the design system's measured 2.1 gap.

- **`/chat` asks before clearing.** A native `<dialog>` opened by `showModal()`,
  closed by Escape or a `method="dialog"` form; focus returns to the trigger.

- **`site_gates` `shell-landmarks`**, and `chat-media` now measures the vendored
  stylesheet and proves it is the copy the vendor manifest hashes.

- **The design system is a document with a gate under it.** `docs/design-system.md`
  states the project map (module → surfaces → data source → gate), the five
  ship-bar criteria with the way each is checked, the 2006 token set as
  `--nt-` custom properties with a mapping table to Bootstrap's `--bs-`
  variables, the nine-component contract, and the 1.0 growth set. It is checked
  by `testing/design_gate.py`, whose five rules recompute every documented AA
  pair, resolve every `--bs-` name against the pinned release (SKIP until it is
  vendored), require each component to be shipped with evidence or named as
  pending, prove the surface table and `view.SCHEMAS` agree in both directions,
  and refuse a bare `!important` in the site's CSS. `lab/chat/FRAMEWORK.md`
  records the framework ruling — Bootstrap's behaviour layer under a 2006 skin —
  with the alternatives ruled out on the no-build-step rule and the Pico
  measurement kept as the fallback record.

- **Third-party code says what version it is.** `vendor/MANIFEST.json` now covers
  what this project ships instead of only what sits in `vendor/`: the addon fork
  under `wow-character/router/hermes-addon/` is entered with all 73 files hashed
  and an upstream base of `Piekario/wow-mcp` v0.20.0 at `2e1732a`, so
  `testing/vendor_gate.py` prints its divergence on every run — 23 of 73 files
  differ from that base, 15 changed and 8 added. The two gitignored upstream
  checkouts, `polestar` and `shortest-path-forever`, are pinned to recorded
  commits: a clone present at another commit is red with both shas printed, a
  clone absent is a named skip carrying the recorded sha and exit 0. The
  manifest's scope is data (`scope`), and the gate walks it, which is how
  `lab/chat/mockups/framework/pico-2.1.1.min.css` stays out on purpose: it is a
  recorded fallback that nothing serves. `--self-test` plants twelve defects,
  including a drifted clone, a fork with no upstream base, a version that
  disagrees with its `version_file`, and a file planted under the addon root.

- **The issue tracker is checked against the merges, offline.** `testing/issue_links.py`
  refuses two shapes: a merged pull request whose body names no issue (no
  `Closes #N`, no `Refs #N`, no `No issue: <why>`), and an open issue that a
  merge or commit references with nothing recorded on it since — the shape that
  let a fixed issue read as open work until someone went looking. The pipeline
  runs its self-test and then the check, and `CONTRIBUTING.md`'s gate table
  names it. Merges from before the rule sit in `baseline.json` as recorded
  debt; a new merge gets no such excuse.

- **The comment cast is drawn: a renderer that reads the look and chooses
  nothing.** `wow-sync/router/scripts/avatars/render_bust.js` (taken from the
  closed #88), `avatar_look.py` and `avatar_armour.py` turn one member's `look`
  into a job — the M2 and its `.skin`, the composite body and hair pages, the
  eye atlas, the armour component rects and geoset ranges — and
  `archive_avatars.py` is the driver: it reads `cast.json` and renders every
  member at 44 px and 88 px. The #88 seed wheel (`digest`, `pick`, `look_for`,
  `looks_json`) and the armour picker are gone, because `looks.py` already
  decided; a member with `"look": null` is reported and skipped, never given a
  default. Two independent cold caches of all 100 members at both sizes produce
  byte-identical PNGs. An armour slot whose component pages this client does
  not hold draws nothing and is named in the run's `armour_skipped` — the
  installed client carries no `item/texturecomponents/` data at all (every
  probed fdid reports "encoding key not in local storage"), so cast busts are
  skin, hair and eyes until those pages exist. Nothing Blizzard-derived is
  written inside the tree: pages go to the gitignored avatar cache and renders
  to `wow-sync/databases/comment-avatars/`.

- **The committed comment data proves its own bytes, and a template's
  `requires` names a fact that exists.** `make_cast.py` gains `--check`: it
  rebuilds `cast.json` in memory and exits 1 naming the first member that
  differs from the committed file, with the same shape and exit codes as
  `looks.py --check`. `testing/site_gates.py` gains `cast-bytes`, which runs
  both checks against the files in the module under test — `looks.py --check`
  existed and nothing called it, which is a promise, not a gate. It also gains
  `comment-vocabulary`: the vocabulary is `comments.item_facts` and
  `comments.quest_facts` run over a maximal page of each kind, every committed
  template is read as data and validated against it, and a `requires` key
  outside it fails naming the template, the key and the known keys. The old
  filter read `facts.get(name)`, so a misspelled key removed that template from
  every page and every gate stayed green. Both cases carry planted defects in
  `--self-test`: one member of `cast.json`, one byte of the looks' source block,
  and `requires: ["item-nam"]`. No page renders differently.

- **A gate on the seam between the tracker and the merges: no unlinked merge,
  no unmarked fix.** `testing/issue_links.py` refuses two shapes. A merged pull
  request whose title and body carry no `Closes #N`, no `Refs #N` and no
  `No issue: <why>`: the change exists in the tree and nowhere in the backlog.
  And an open issue that a merged pull request or a commit on the default branch
  references while nothing has been recorded on the issue since that merge —
  #65 was fixed by #63 with no closing keyword and #74 shipped with no comment,
  and both read as open work until a person went looking. Offline is the default
  and needs no network: five recorded `gh` cases under
  `testing/fixtures/issue-links/` each declare the verdict they plant, the run
  fails when a case stops drawing its own verdict, and `--self-test` plants each
  defect in the clean case and requires the catch beside a comment-after-merge
  case that must clear it. `--live` reads the open issues, the merged pull
  requests and the commits through `gh` and skips with a stated reason when
  there is no token. The 41 merges made before the rule are listed by number in
  `baseline.json` and printed on every live run as recorded debt, never exempted
  silently. It reports and never closes. `CONTRIBUTING.md` now says once that
  the issue is the record of the change and the card is the record of the work,
  and the pull-request template's `Closes #` line says what to write when there
  is no issue.

- **The comment cast's looks have one producer, in `wow-sync`.** A second
  randomiser beside `make_cast.py` was the fault on the first avatars attempt;
  `wow-sync/router/scripts/avatars/looks.py` is now the only thing that decides
  an appearance. It resolves each member's customisation choices from
  `ChrCustomizationOption` → `ChrCustomizationChoice` → `ChrCustomizationReq`
  (a choice is gated by its own requirement row, never by its index, so the
  Death Knight-masked eye and skin choices cannot land on a priest; the row's
  `ReqType` is read from the build's own `ChrCustomizationReqType` enum, so an
  NPC-only or transmog-only choice is refused rather than taken last, and this
  build's `eye_style` axis is named in `unresolved` on every member instead of
  invented; every other gate the row carries — `ClassMask`, the two
  `RaceMasks` halves, `RegionGroupMask` and `OverrideArchive` — is read as well,
  so a choice only another race, another client region or the alternate-data
  client has is refused too, which is what keeps the `Fresh` undead skins out of
  a default client's pool), and its armour through `ItemModifiedAppearance` →
  `ItemAppearance` → `ItemDisplayInfoID` over real items legal at the member's
  level and inside the class's proficiency. Below 40 every non-cloth class wears
  leather, never mail, plate or cloth: the game has not granted heavier armour
  yet, and `SkillLineAbility` says leather is a proficiency, not a level award.
  The seed is the one `make_cast.py` already publishes:
  `character_looks.json` rebuilt twice is byte-identical, and `looks.py --check`
  is that gate. A member the tables cannot resolve gets no look and a reason,
  never a stand-in. `make_cast.py` gains exactly one thing — it embeds the
  record as `look` on each member of `cast.json` — and `wow-site/avatars.py`
  reads it, so the day a renderer exists there is nothing left to resolve. No
  look is drawn yet: that is issue #86, and the site keeps drawing the class
  disc until it merges. `testing/site_gates.py` gains `commenter-provenance`,
  which fails the build if a module on the commenter path names the characters
  database, armory output or an addon dump, or if a look stops naming the
  client row it came from.

- **The worker-lane contract, and a check that reads the board.**
  `CONTRIBUTING.md` states how parallel cards share one repository: one card,
  one branch, one worktree cut from the base the card names; a declared `Owns:`
  set; no branch stacked on another lane's branch; no worker merging to `main`;
  and the primary checkout is never a worker's workspace. Every new card body
  carries six header lines — lane, base, paths owned, the capability it extends,
  the gates, the evidence — so a card that duplicates existing work is visible
  before it is dispatched rather than after it is rebuilt. `testing/card_contract.py`
  audits the live board (`--board`) for two live cards owning one path or a card
  pointed at the primary checkout, with nine canaries under `--self-test`. Its
  first run against the real board found two cards given the primary checkout.
  The `Existing capability:` line is now a gate rather than a note: a card created
  after the contract landed fails the audit without all six header lines, while
  the cards that predate it are reported as debt (`--board`). `--card <id>` checks
  one body, so the line can be verified before a triage card is promoted instead
  of after a worker has already built the second implementation. Triage stays
  exempt — a raw idea has no header, and specifying it is what writes one.

- **The client build watcher: one GET decides, the diff decides promotion.**
  `wow-sync/router/scripts/client_build_probe.py` asks
  `https://us.version.battle.net/v2/products/wowf/versions` for the current
  `wowf` build and archives the raw body plus both CDN configs under
  `wow-sync/databases/client-builds/<build>/` — exit 0 unchanged, 10 changed,
  20 unreachable, and no clock in any file (the `seqn` is the observation).
  `client_build_report.py` diffs the two builds' exports first: rows added,
  removed and renamed, `SellPrice`/`BuyPrice` and `QuestXP` movements, the
  TACT-encrypted section and zero-filled row counts from each `source.json`, and
  every DB id that was readable in the old export and is gone from the new one.
  `client_build_promote.py` runs probe → report → staged `wow_read.db` → gates →
  `os.replace`, promoting only when the report is clean, the KB is on the new
  build, and the staged model passes integrity, stamp, sha256, count and
  dead-link checks. A grown encrypted count (15 chunks / 89 rows in 71139) is a
  gap, never data: those rows are silence, not absence. It rides the existing
  `wow-kb-refresh` tick and has a `--dry-run` CI gate; there is no new scheduler.
  The same change moves `wow_read_build.py`'s no-op test from mtime to
  `source_sha256` for all four inputs (the KB, the quest objectives, the entity
  index and the quest facts): a re-copy resets mtimes and used to trigger a
  spurious full rebuild, and the hash is the same question the promotion gate
  asks.

- **A hotfix has its own clock, and it says what it breaks.** A hotfix changes
  the server's numbers with no client build behind it, so nothing watched for
  one: the build id does not move and every page kept quoting the shipped table.
  `wow-sync/router/scripts/hotfix_sweep.py` sweeps ItemSparse, QuestXP, QuestV2,
  Spell and Creature, compares every `forge gamedata hotfix` row with the
  install, and writes a stamped report only when something differs — a silent
  run writes nothing and exits 0. Each row carries one of three verdicts that
  never merge: `server_wins`, `install_only`, `unreadable` (a withheld row is
  never a zero). Every changed field carries its cascade — the read-model tables
  and capability rows that read it — from `wow-sync/router/data/hotfix-cascade.json`,
  with unread fields reported as `unmapped_fields`. Downstream, the
  install-derived copy is marked stale, the read model records the fact, and
  only the affected groups are rebuilt through `wow_read_build.py --tables`.
  Cadence is the existing tick: `--if-due 3600` gates one sweep an hour inside a
  tick that may call every minute. Verified against the real forge and client on
  1.60.1.71139 (2.6 s for five tables) and by
  `wow-sync/router/scripts/test_hotfix_sweep.py`: a clean table writes nothing,
  a doctored cache produces a `server_wins` row plus a stale ledger row, status
  `not public` lands in `unreadable`, and a second run over the same cache is
  byte-identical. `wow_read_build.py --tables` rebuilds one group and leaves the
  rest stamped with the evidence they were built from.

- **Patch timeline module (`wow-timeline`) and its page (`/timeline`, schema
  `timeline-page`).** A build's ledger is computed from two per-build client
  exports — rows added, removed and changed with the columns that moved, capped
  per kind with the cap and the full counts travelling together — and the
  document assembles every committed ledger, the hand-written pre-history and the
  hotfix snapshots. No model call and no clock: every date is the export's own
  stamp, every sentence is a template over the counts, and `--check` rebuilds in
  a temp dir and compares bytes. The page carries all of it with JavaScript off;
  `static/timeline.js` only dims far nodes and moves the readout.

- **The repair table: the decay half of self-healing, with a receipt.**
  `wow-learning/repairs.json` maps four machine signals to scripts the tree
  already owns (a missing read-model id, a sync stamp past its window, a missing
  icon, unverified recipe evidence) and `wow-learning/heal.py` is the only thing
  that runs them. Each attempt verifies the signal is present before the action
  and gone after it, because `wow-learning/verify.py` emits a receipt naming
  every check and what it observed — a verify that always passes is refused as
  `verify_blind`, and one that prints nothing is `verify_never_ran`. Two failed
  attempts park the repair with `label: repair-failed` and hand a
  `repair`/`unrepairable` record to the gap ledger (the fifth producer), and a
  third run is refused. After a green verify the case that produced the repair is
  re-run; a case whose fixture moved to meet the repair is a failure of the
  repair. `testing/learning_gate.py` plants four repairs in a sandbox root and
  requires each to be caught, and `wow_kb_refresh.py --force` now re-stamps its
  provenance when a forced re-check finds the source unchanged, so "checked just
  now" is distinguishable from "not looked at".

- **NPC pages (`/npc/<id>`, schema `npc-page`).** The other half of every drop
  and quest link: identity from `r_npcs` plus the KB's `npcs` row (level, title,
  elite flag, faction, friendly side, zone), loot and vendor stock read from
  `item_sources` in reverse — the same rows and order the item page shows from
  the other end, with the synthesized `source_id = 0` world drop excluded — and
  quests joined on the giver name the read model records. An absent section is
  named in words instead of drawn as an empty table, and an unknown id is a 404
  that says which NPC is missing. `wow-site/search.py` owns the queries,
  `view.py` the page, `CAPABILITIES.md` the row, and `site_gates.py` a case for
  both the populated and the empty page.

- **The quest facts index ranks three sources and names the one it used.**
  `quest_client_facts.py` is format 2: the installed client's own
  `questcache.wdb` (1.60.1.71139, 620 records) first, then twelve Efficient
  Games snapshots, then the Forever world database dump
  (`TDB_full_world_forever_2026_10_14.sql`, a third-party export). Fields are
  chosen per field rather than per record, so a client description sits beside a
  dump flag when that is the best either has. Coverage rises from 2,928 to
  **4,735 of 6,268** quest rows (46.7% → 75.6%). `r_quest_detail.facts_source`
  names the winner, `client_build` is set only for a client or snapshot record
  (the dump never claims to be the client), and a displaced value is kept in
  `stale`, which the page quotes in a notice. Quest prose now resolves the
  client's own markup (`$B` line breaks, `$n`/`$c`/`$r`/`$g` reader tokens)
  instead of printing it.

- **Client quest facts reach the page: description, completion text, flags and
  the "(Provided)" marker.** `wow-sync/router/scripts/quest_client_facts.py`
  mines the polestar 1.60.1.70450 client cache (Efficient Games, CC BY 4.0) into
  `wow-sync/databases/polestar/data/forever/quest-facts.json` — 2,966 quests,
  2,740 descriptions, 9 completion texts, 549 with provided items, and the
  numeric `flags` on all of them — and `wow_read_build.py` puts them on
  `r_quest_detail` with the client build and attribution in the read model's
  meta. `quest.py` exposes them as `facts`; `view.py` draws a prose Description,
  a Completion block only where the column is set, a "Quest items (N)" table
  marking each provided item "(Provided)", and a Quick Facts table whose
  Sharable row is flag bit `0x8` and whose red/orange/yellow/green/gray band is
  computed from the quest level. Where the client's `objectivesText` disagrees
  with the merge's wording the client wins and the loser is kept in `stale`,
  which the page names instead of silently preferring one.

- **"Same model as" on item pages, from the client's appearance tables.** Items
  that share a model are a real discovery path and the client already answers
  it: `ItemModifiedAppearance` → `ItemAppearance` → `ItemDisplayInfo`
  (build 1.60.1.71139, both tables committed under
  `wow-sync/databases/polestar/data/sources/client-tables/`) group 16,898 items
  into 8,583 displays. `client_items.py` carries them as `models`,
  `server.py` narrows the group to items the KB knows and caps it at 12, and
  `view.py` draws "Same model as (N)" with the client total, so a capped list
  says what it is hiding. It works for items whose `ItemSparse` row is
  encrypted, because the join is appearance-side.

- **Quest gains.** `/quest/{id}` now draws what the quest pays: a Gains table
  with experience and reputation read from `r_quest_detail.xp` and `.reputation`,
  thousands separated like the rest of the site. A gain the campaign merge did
  not record is named — "This quest records no experience and no reputation
  change." — instead of drawn as a zero. Reputation left the Requirements table,
  where it read as a standing needed to take the quest rather than the turn-in
  reward the column actually holds, and the turn-in items are labelled "Quest
  item". No quest page is pinned as a golden; the one golden that moved is
  `ask-thunderfury.html`, because the capability line now names the gains and the
  quest items.

- **A character page says whose it is — and only from a file you hold.**
  Ownership used to be a guess about how often you looked; nothing on the page
  proves anything. Addon `0.25.0` now writes one random 128-bit
  `NotthottInstall` into `HermesAddonDB` on first login and never changes it;
  the importer copies it into each character folder as `.install-id`
  (`wow-character/STATE-CONTRACT.md`, additive optional field); and `wow-site`
  compares it with a claim its own `/upload` put in the visitor's cookie — the
  sha256 of the id, never the id. A match renders "Your character"; everything
  else renders "Public profile" with a one-line offer to prove it. The copy says
  **possession**, not "verified owner", because a dump shared with somebody
  else carries the same claim. Dumps without the key stay first-class: no
  cookie, no claim, an ordinary import. Repeat visits infer nothing.
  `testing/site_gates.py` adds `character-possession`, `upload-claim` and
  `possession-no-leak` (which greps rendered pages and the importer's output for
  a known id), `testing/import_stress.py` pins "one install, one id / two
  installs never collide / no key is fine", and `testing/addon_release.py` runs
  the SavedVariables contract in a real Lua interpreter.

- **The gap ledger has a machine half.** A gap is now a record, not a paragraph:
  `wow-learning/ledger.py` owns a closed schema, a key that hashes
  `producer + id space + id/subject-set + verdict` (raw text is rejected before
  it is hashed), five promotion predicates, the
  `gap:new → gap:carded → gap:built | gap:refused` state machine with
  `gap:stale`, and per-actor/per-key daily caps counted from the open ledger.
  `wow-learning/promote.py` fetches every evidence URL itself, stores the digest
  of the body it read and the hash of any quote it found there, refuses
  non-public addresses, and files only when all five predicates hold. Anything
  else is record-only and says which predicate stopped it. A player report is
  `gap:new` forever in this loop and can never claim a predicate. The committed
  mirror `wow-learning/snapshot/gaps.json` is reconciled by
  `testing/learning_gate.py`: offline it validates schema, digests, quotes,
  dedupe, state and caps; `--live` uses `gh` and fails when the mirror and the
  open issues disagree, skipping with a stated reason without a token. The
  gate's self-test plants a row filed on a failed predicate, a digest its
  capture does not have, a lost quote, a duplicate key, a player row that moved
  and raw text posing as an id.

- **`/thanks`: the credit ledger with a face.** The new page renders
  `ATTRIBUTION.md` in three sections — the data, the tools, the design debts —
  in the order the ledger lists them, with a closing paragraph on how something
  gets on the list. `wow-site/credits.py` projects the ledger into the committed
  `wow-site/data/credits.json` at build time (`--write`) and refuses a stale
  projection (`--check`), so `/thanks` reads no file outside the module and
  cannot drift from the ledger it claims to render. The ledger gains a fifth
  column naming each row's page section (`data`, `tools`, `design`, or `ledger`
  for a row recorded and deliberately not shown), `testing/docs_gate.py` refuses
  a row that names a section the page does not have, and `testing/site_gates.py`
  adds `thanks-page` (which rebuilds the projection from the ledger, requires a
  deleted ledger row to change the page, and refuses a digit the ledger did not
  give) and `thanks-golden` (byte-compare), plus two planted defects in the
  self-test. CascLib and cascette-rs join the ledger as the CASC reader's two
  reference implementations.

- **The Moonbrook Archive.** Item and quest pages now close with a comment
  block from players of a realm that does not exist. It is generated content, so
  it is fenced off: `comments.py` seeds on `(page_kind, page_id, index)` with no
  clock and no `random`, the roster (`cast.json`, a hundred people built once by
  `make_cast.py`) and the templates are data files, and a template only selects
  when the page already states the fact it cites. Templates are filtered to the
  commenter's class, level band and faction first, so the line fits the person
  rather than the page being decorated with swapped names. The block is drawn in
  the 2007 house style — plain, dense, beige, 13px Verdana — and appended below
  the answer and above the footer; `view.py`, `ask.py`, tooltips and plans never
  see it, and its `reply`/`report` labels store nothing. `avatars.py` serves the
  cast's cached 3D renders from a gitignored client-derived cache and falls back
  to the class-coloured disc when the cache is cold. `site_gates.py` pins
  determinism, a read-model rebuild, the visible-without-JavaScript label, the
  avatar/disc branches, and the tooltip/plan isolation.

- **The open quest log is state.** The quest document now carries `log`: the
  quests the character is holding (accepted, part-done, or complete and awaiting
  a turn-in), with `complete` and the capture's objectives, plus `log_dropped`
  for rows the parser refused. Until now only `completedQuests` was persisted, so
  every consumer saw a done-set and nothing else — which is how a complete
  breadcrumb (`Little Pamela`, 5142) sat in the log while the follow-on it
  unlocks (`Pamela's Doll`, 5149, 2,800 XP, two minutes away) was invisible to
  the planner. Additive optional key, so no toolchain bump: a folder written by
  an older addon build has no `log` and consumers must read absence as
  "not captured". `wow-character/STATE-CONTRACT.md` documents the invariants,
  `testing/import_stress.py` asserts the capture→document round trip and that a
  malformed log row is counted rather than coerced, and `char_guide.py`'s hand
  sweep consumes it.

- **The plan prints held quests where you stand.** `## On hand, not routed` was
  one flat appendix, so a complete turn-in two hundred seconds away read the same
  as a follow-on in a zone the character will not visit for six levels.
  `char_guide.py` now groups those rows by the zone whose turn-in the route
  already sends the character to, collapses several errands landing in the same
  neighbouring zone into one line of one trip each, and stamps each guide with
  its level gap against the character (`## Level gaps`, plus a warning when a
  band sits two or more levels up over a zone where the character already holds
  quests). The appendix heading becomes `## Cash before you leave`; the
  `outside_route` key in `evidence.json` is unchanged, so the served leveling
  page and its gate keep their wording. Three self-test cases cover the grouping,
  the trip merge, and the lone errand that is not a trip.

- **The client copy is a queryable quest source.** `wow-client/` ships the
  Forever install plus the account's WDB caches, and `forge` already reads both,
  so `wow-sync/router/recipes/client-data-mining.md` records the commands and
  what each source yields on build 1.60.1.71139: 620 cached quest records,
  6,614 QuestV2 ids, the 100-row QuestXP curve. `QuestXP[QuestLevel][Difficulty]
  x Multiplier`, rounded, reproduces the game's own quest-log reward 20 of 20
  times on the quests in hand, which makes it the authority over Questie's
  `xpDB`: 147 of the 611 cached quests disagree with `quests.json`, and the
  errors are dungeon and elite quests priced at open-world difficulty (Hurley
  Blackbreath 5,650 against 14,800, Marshal Windsor 5,450 against 11,450). The
  recipe also records the limits — 9.7% coverage, nine custom quests the WDB
  decoder still fails on, QuestPOI nearly empty, some QuestV2 chunks encrypted —
  and the order of work: fix the decoder, reconcile XP on import, correct proven
  rows one at a time.

- **Quest detail (`/quest/<id>`, schema `quest-page`).** What a quest asks for,
  what it pays, and where it starts and ends. The read model now carries
  `r_quest_objectives`, `r_quest_rewards` and `r_quest_detail`, built by
  `wow-sync/router/scripts/wow_read_build.py` from the client export (the stub
  and its rewards) and the campaign merge (objectives, required items,
  reputation, the chain), so `/quest/4463` states the four items Libram of
  Rumination consumes with no fan wiki in the loop. A turn-in fee in money is
  named as unrecorded rather than guessed. `wow-site/quest.py` answers the page
  and a CLI (`--quest`, `--json`); `testing/site_gates.py` adds the
  `quest-detail` case. The read model also stopped writing its `counts` as a
  Python repr, which is why live pages had been reporting none at all.

- **The leveling site slice.** Two routes reach `wow-leveling` from a visit, by
  `/plan/leveling?level=N[&faction=F][&character=SLUG]` (schema `leveling-plan`)
  prices the forward route with `gps/forge_plan.py` and, when a quest log is
  supplied, lists the open quest work per guide with `gps/next_open_quests.py`;
  `/plan/turnins?ids=1,2` (schema `quest-endpoints`) resolves acceptance and
  hand-in NPCs with `quest_endpoints.py`. A level alone is enough for the route;
  the open-quest half refuses as `quest_state_required` rather than borrowing the
  host's most-progressed character, because the armory has no quest log. Every
  refusal is a named code on a rendered page — `level_*`, `faction_*`,
  `character_invalid`, `route_faction_unsupported`, `no_route_levels`,
  `no_state_folder`, `quest_pack_unavailable`, `leveling_tool_*`, `ids_*` — and
  a request-level refusal is a 400. `char_guide.py` stays out of that slice: it
  needs Node and writes a guide folder, and the site's request path writes
  nothing. `testing/site_gates.py` grows five cases plus a second golden page
  (`leveling-48-alliance.html`, rendered from the committed `gps-canary` slice)
  and two planted-defect canaries; `wow-site/CAPABILITIES.md` moves three
  leveling rows from `not-yet` to `shipped`.

- **A drafted guide, served read-only.** `/plan/guide/<slug>` (schema
  `drafted-guide`) serves what `wow-leveling/router/scripts/char_guide.py`
  wrote for that character: `evidence.json` and the `.guide` bodies from
  `wow-leveling/out/<slug>/`, read-only and bounded, with `plan.md` and the
  evidence's absolute `guide_files` paths deliberately withheld. The shape is
  draft-ahead, because the drafter needs Node plus the vendored polestar
  checkout (`wow-leveling/router/polestar/polestar`, gitignored) and writes a
  folder. No request runs it and no request writes a file. A missing draft is a
  named refusal that says which host dependency blocks it — `node_missing`,
  `polestar_missing` — before `guide_not_drafted` says the batch job has not
  run; a folder that already exists is served with neither Node nor the
  checkout. `testing/site_gates.py` grows the `leveling-drafted` case over a
  committed `drafted-guide` canary and a planted-defect canary for the host
  gate, and `CAPABILITIES.md` moves the drafted-guide row to `shipped`.

- `testing/portability.py` now allows a module to name a neighbour's documented
  CLI when it is a pure dispatcher (`import subprocess`, `sys.executable`, and
  no file opened), and still fails a module that reads a neighbour's data by
  path. The self-test plants both shapes: the dispatcher must pass, the reader
  must fail.

- `testing/capability_gate.py` plants its "not-yet row with no card id" defect by
  stripping card ids from the manifest instead of matching one row's text, so
  the canary stops breaking when that row ships. Its route probes gain `level`
  and `ids` fixture values.

- **A doc that quotes a self-test count has to stay true.** `testing/site_gates.py`
  gains `doc-canary-count`: every line in `wow-site/README.md`, `MODULE.md` and
  `AGENTS.md` — plus the count in `capability_gate.py`'s own docstring — that
  quotes how many defects `--self-test` plants is compared with the number the
  tool actually plants, so adding a canary without correcting the prose turns
  CI red instead of leaving a number to age. The scope is the docs for these two
  gates: `CHANGELOG.md` is deliberately left out because its numbers record what
  shipped at a version. Both self-tests now print their count and refuse one
  that disagrees with their declared canary list; `site_gates` had been printing
  one fewer than it ran because the reputation-file canary went uncounted. The
  case has its own canary, so the suite proves it fails on a stale number
  instead of trusting it.

- **The plan route** (`/plan`, schemas `wow-auction-plan/1` and
  `wow-auction-report/1`): the site now asks the auction engine what to craft.
  `wow-site/server.py` dispatches `wow-auction/router/scripts/auction_plan.py`
  (or `auction_report.py`) as a subprocess — a list argv, `--out` spent on the
  null device, so a request writes nothing — and draws the document it prints.
  The visitor supplies `character`, `professions`, `realm` and `faction` or
  `race`; the server supplies `house`, `ruleset` and `cut` from the auction
  settings, and refuses `settings_incomplete` rather than filling a missing
  character from the operator's defaults. The page shows each line's recipe,
  crafts, output units, spend, revenue, profit and share of the book, plus
  totals and the snapshot's own age; the "one market, one book" caveat is on the
  page. Engine refusals (exit 3) render as 409 pages naming the code from
  `AH-CONTRACT.md`, `stale_snapshot` included; a failed dispatch is a 503 page
  and the planner's stderr stays in the host log. `testing/site_gates.py` gains
  `plan-page`, `plan-golden`, `plan-refusals` (one case per named code),
  `plan-report`, `plan-crash` and `plan-readonly`, with three new self-test
  plants; `testing/capability_gate.py` probes both new schema ids against a
  pinned fixture market built by the new `testing/auction_plan_fixture.py`.
  `testing/portability.py` allowlists the one cross-module reach this needs, by
  file and by target module, and its self-test proves a different reach from the
  same file still fails.

- **The screens beyond the plan** (`/flips`, `/flip-scan`, `/vendor-watch`;
  schemas `wow-auction-flips/1`, `wow-auction-flip-scan/1` and
  `wow-auction-vendor-watch/1`): the three auction capabilities that were only
  reachable from a CLI now have a page. `all_recipe_flips.py`,
  `wow_blizzard_flip_scan.py` and `wow_vendor_watch.py` gain a `--json` mode
  that prints the document and writes no file (the vendor watch's mode writes no
  report, log or alert state), plus `--now` to pin the freshness instant; the
  vendor watch also accepts a dated `--vendor-json` /
  `$WOW_AUCTION_VENDOR_JSON` price file and refuses `vendor_undated` when a file
  dates nothing. `wow-site/server.py` dispatches them with no `--out` and
  `PYTHONDONTWRITEBYTECODE=1`, so a request leaves the data root byte-identical;
  `/flips` takes the visitor's fields, while `/flip-scan` and `/vendor-watch` are
  market-wide and take the house, ruleset and cut from settings. Engine refusals
  are 409 pages with the `AH-CONTRACT.md` code; a failed dispatch is 503.
  `testing/site_gates.py` gains `flips-page`, `flips-refusals`,
  `flip-scan-page`, `vendor-watch-page` and `screens-readonly` (plus a canary
  for the machine mode), `testing/capability_gate.py` flips the three manifest
  rows to shipped, and the fixture grows a KB `item_sources` table and a dated
  vendor-price file. The vendor watch's brief had called a `money()` helper that
  does not exist and now formats copper through `ah_money.py` like every other
  script; `auction_report.build_kb` builds the `skill_source` column and
  `item_sources` table the flips screen and the vendor watch read.

- **The dump's reputation table is persisted.** `wow_character_sync.py --dump`
  now writes `wow-character/<slug>/<given>-reputations.json`, so a consumer
  reads standings from a file instead of the state report, which nothing may
  parse. Content is the dump's own record shape (`name`, `standing`, `value`,
  `ceiling`, plus `floor` when captured), keyed by faction and sorted
  case-insensitively so a re-import is byte-identical. Only the dump import
  writes it: an armory import leaves it alone, and a later dump with no
  `reputation` section removes it rather than leaving an older table looking
  current. `wow-site/character.py` reads the file (the page schema did not
  change — it already reported absence rather than zero), `STATE-CONTRACT.md`
  gains a `Reputation document` section and says why the file is not required,
  and `testing/import_stress.py` pins a table that lands with the right rows and
  a dump without the section that writes no file.

- **Dump upload** (`/upload`, schema `dump-plan`): a visitor's
  `HermesAddon.lua` is read in memory and dropped. `wow-site/lua.py` is an
  iterative Lua table-literal reader with no `eval`, no interpreter and no
  `lupa`, so a dump cannot execute anything; the threat model is a file that is
  expensive to read, not remote code execution. `wow-site/dump.py` caps the body
  at 8 MiB (refused from `Content-Length` before it is read), the character
  count at 200, nesting at 64 levels, stored values at 200,000, table size at
  100,000 entries and reading time at 2 s, and names every refusal:
  `dump_too_large`, `dump_too_many_characters`, `dump_too_deep`,
  `dump_too_slow`, `dump_unparseable`, `dump_not_a_table`, `dump_no_characters`.
  Nothing is written or kept — no state folder, no cache, no temp file.
  `wow-site/DUMP-UPLOAD.md` is the contract.

- The importer refuses the same files with the same codes: `parse_dump` now
  caps file size, nesting depth, stored values and table size, and reports
  `dump_unparseable` / `dump_not_a_table` / `dump_no_characters` /
  `dump_too_deep` / `dump_too_large` / `dump_too_many_characters` on stderr with
  exit 2 instead of a traceback. A hex or decimal escape that used to raise
  `ValueError` out of the parser is a parse error, and truncated input can no
  longer raise `IndexError`.

- `testing/site_gates.py` gains `upload-plan`, `upload-refusals`,
  `upload-bounds`, `upload-no-writes` and `upload-no-exec`, and its `--self-test`
  plants eleven defects: it now also plants an `eval`, a file write, a removed
  nesting bound and a removed character bound, and requires each to turn its
  case red.

- `testing/import_stress.py` gains the adversarial set a public upload makes
  relevant: truncated mid-table, an unbalanced brace inside an unterminated
  string, 50 MB of repeated keys, 10,000-deep nesting, non-UTF8 bytes, zero
  characters, a million characters, a table past the entry cap, and a
  `HermesAddonDB` that is not a table — each a named refusal with no traceback,
  no OOM and no folder (38 checks). Braces inside a string stay data.

- `testing/fixtures/dumps/HermesAddon-fixture.lua`: a real addon `0.23.1`
  capture reduced to two characters and the sections the upload reads, so CI can
  prove the format without a game client.

- Capability inventory: `wow-site/CAPABILITIES.md` enumerates every
  capability a visit can reach — the module that owns it, its entry point, the
  schema id and route that answer it, and an honest `shipped` / `not-yet` status
  with the card id for anything unbuilt. `testing/capability_gate.py` enforces
  it in CI: every `wow-*` directory at the root must be a capability row or a
  declared non-capability, every shipped row's route is probed for a 200 that
  renders the named schema, every non-infrastructure schema needs a row, and a
  `not-yet` row needs a card. The phase-2 roadmap had silently dropped
  `wow-leveling`, which owns three of the ten rows (four entry points); a new
  module now turns CI red until it is accounted for. Six planted defects in
  `--self-test`, wired into
  CI in 0.5 s.

- **Notthott.bot Addon** ships as a public release. The fork of Piekasz's
  `wow-mcp` addon keeps its `HermesAddon` folder and `HermesAddonDB`
  SavedVariables root — renaming the key would invalidate every dump and every
  imported character folder — and takes the brand in the TOC title, the panel,
  panel tooltip, options page, minimap tooltip, keybinding header, chat prefix
  and TomTom waypoint label. Addon version `0.24.0`.

- `wow-character/router/hermes-addon/DUMP-FORMAT.md` documents the dump as a
  data contract: file location, `SavedVariables` key, top-level shape,
  `characters` / `last` / `export`, every character section the addon registers,
  the `character` fields, and what each absent field means. Written so a
  stranger can produce a compatible exporter; `wow-sync/NOTES-hermesaddon-dumps.md`
  is now the importer-side companion that points at it.

- `testing/addon_release.py` is the addon's release gate: it holds the TOC's
  file list, the tree and the release zip to the same set, parses all 67 Lua
  files with `luac5.1`, checks `Core.lua`'s version against the TOC, and refuses
  any release that loses Piekasz's copyright, SPDX headers, NOTICE credit or the
  `GPL-3.0-or-later` identifier. `--build` writes
  `dist/Notthott.bot-Addon-<version>.zip`; `--contract` extracts the example
  from `DUMP-FORMAT.md` and imports it through the real importer, so the
  documented format is proven sufficient; `--self-test` plants eight defects
  and requires each to be caught. Wired into CI with `lua5.1` installed.

- `lab/auction/` — a torture harness for the auction module (#34). `forge.py`
  generates 14 seeded snapshots into fake install roots: empty reagent books,
  one-unit books, penny walls, doubling ladders, zero-quantity rows, zero-price
  rows, duplicate listings across sources, a character who knows nothing, a
  4,000-listing book and an unbeatable market. `invariants.py` checks purse
  arithmetic, craft/unit totals, reagent sums, the sale band and the depth
  ledger against the shipped CLI, with nine planted defects in `--self-test`.
  Wired into CI (1.4 s).

- `lab/auction/mutants.py` — L4 mutation gate (#34): eight source mutations
  (depth ledger that never consumes, purse doubled, purse frozen, units drift,
  reagent ledger understated, cut charged twice, the zero-unit guard dropped, the
  money split off by 100) applied to a throwaway copy of the module, each of
  which must turn the lab red. 8/8 killed in 0.7 s, wired into CI. Three survived
  the first matrix; each one exposed a missing invariant or a scenario where the
  wrong constraint was binding, and all three are now covered.

- `lab/auction/oracle.py` — L3 optimality oracle (#34): enumerates every
  craft-count vector for a tiny instance under the planner's own three
  constraints (reagent depth, fast sale band, purse) and scores the planner
  against it. Measured: exact on a comfortable purse (0.0% at 10g and at 550c on
  the healthy book), and **10.76% short (102c)** on `band_limited_bait`, where a
  band-limited high-ratio craft starves the purse — the integer-knapsack case.
  Wired into CI (0.3 s).

- `lab/auction/soak.py` — L5 soak (#34): 200 seeded random markets, each planned
  twice and required byte-identical, with the invariants checked on every run and
  a 5 s per-plan ceiling so a depth loop going quadratic shows up here. 200 seeds
  run in 31 s (slowest plan 70 ms); CI runs 8 in 1.3 s.

- Identity scope (#40): `player.race` and `player.class` are first-class settings
  fields (`--race`, `--class`, `WOW_AUCTION_RACE`, `WOW_AUCTION_CLASS`). The race
  derives `market.faction` when no faction is given, and precedence decides when
  both are supplied — a `--race Orc` on the command line overrides an `Alliance`
  faction sitting in the file, with a warning naming both origins; two inputs at
  the same precedence and disagreeing refuse `faction_race_conflict`. Unknown
  races and classes refuse `unknown_race` / `unknown_class`, a race/class pair
  outside the vanilla matrix is a warning rather than a refusal, and profession
  names are case-folded to canonical spelling with `unknown_profession` for the
  rest. The committed defaults now carry the operator's real identity (Human
  Mage, taken from the armory file, not guessed).

- `ah_money.py`: the canonical copper conversion for `wow-auction`
  (`1g = 10,000c`), with `format_copper` / `parse_money` / `to_copper` and a
  `--self-test` whose canary is a deliberately wrong `/100` formatter.
  `all_recipe_flips.py` and `auction_plan.py` now import it instead of carrying
  private copies (#32).

- `testing/money_contract.py`: a behavioural gate requiring every copper
  formatter in the tree (`wow-auction`, `wow-sync`, `wow-site`) to round-trip
  the same values, including both unit boundaries. Its `--self-test` plants the
  exact `/100` slip and requires the gate to catch it. Wired into CI.

- `all_recipe_flips.py` emits `depth_crafts` (the reagent ceiling) and
  `book_units` beside `max_crafts`, and its console line prints all three, so a
  purse cap can no longer be read as market depth (#32).

- `char_guide.py --exclude-zone ZONE` (repeatable, comma-tolerant, case and
  apostrophe folded): drop a zone from the level-ordered chain and report the
  open quests and exact quest XP the plan will not cover. `--exclude-hard`
  keeps that accounting in `evidence.exclusions.forfeit` (`quest_xp: null`)
  and drops the warning. An unknown zone refuses `unknown_zone` with the known
  zones listed; excluding every guide refuses `nothing_to_plan`.

- `char_guide.py --self-test`: exclusion checks for name folding, ordering,
  relink, dangling links and forfeit math, wired into CI.

- `quest_endpoints.py --sweep`: classifies every quest in the pack by how its
  turn-in resolves and names the 1,192 of 5,849 resolvable quests (20.4%) that
  are handed in outside the zone they are granted in. `--write-fixture`
  regenerates the CI slice from the current pack.

- `quest_endpoints.py --self-test` now gates the class, not one instance: 30
  sampled trap quests from a self-contained fixture
  (`testing/fixtures/turnin-traps/`), a negative control that reinstates the
  zone-fallback and fails, a no-spawn case that must resolve to null rather
  than the quest zone, a determinism check for multi-zone NPCs, and a recipe
  lint that fails when the planning recipe stops naming the resolver.

- `turnin` in `quest_endpoints.py` reports `spawn_zones` and `ambiguous`, and
  picks a multi-zone NPC's zone by lowest zone id instead of dict order.

- `wow-auction/router/scripts/ah_settings.py` and
  `router/settings/defaults.json` (#13): one settings/param layer for the market
  scope (region, faction, ruleset, house, realm, cut), the player scope
  (character slug, professions) and the spend budget. Resolution is CLI >
  `WOW_AUCTION_*` env > legacy `WOW_API_*` env > committed file, with per-field
  provenance and the settings file's sha256 in the resolved JSON. There is no
  built-in identity: a missing file refuses `missing_settings`.

- `wow-auction/AH-CONTRACT.md` and `router/recipe/auction-market-scope.md`: the
  market-vs-player scope model, the resolution table, the refusal vocabulary,
  the one-price-source rule and a worked second-player/second-market example.

- `wow-auction/router/scripts/no_hardcode.py` (#13): a CI gate that refuses a
  literal assigned to a scope name (`HOUSE = 111`, `CUT = 0.05`,
  `CHARACTER = "..."`), a scope-carrying argparse default, or the operator's
  slug anywhere in pipeline source. `--self-test` re-adds `HOUSE = 111` to a
  copy of `wow_ah_sync.py` and requires the scan to fail; CI runs the self-test
  and the live scan.

- `player_professions` in the `ah_cache` schema (#13): `ah_players.py` keeps
  the table keyed by character slug (`character PRIMARY KEY, payload,
  retrieved_at, url`), written during `wow_ah_sync.py` runs, so a second
  character no longer overwrites the first. `character_professions`'s legacy
  single row stays for readers that have not moved.

- `wow-auction/router/scripts/ah_contract.py` (#16): the one reader over
  `ah_cache.db`. Given the resolved market+player scope it returns the snapshot
  with per-source provenance (`houses`, `commodities`, `professions` each carry
  `retrieved_at`, `url`, `age_seconds` and an `inherited` flag), depth at
  market, source and item level (listings, units, min/median/max unit price and
  the cheapest-15%-of-units market price), and named refusals: `missing_snapshot`,
  `stale_snapshot`, `market_mismatch`, `no_player_snapshot`, `refused_schema`,
  `missing_dependency`, `bad_max_age`, `bad_now`. Output is deterministic JSON —
  the same cache at the same `--now` is byte-identical. `--items`/`--item` add
  depth blocks; `--max-age-minutes` (default `$WOW_AUCTION_MAX_AGE_MIN` or 180)
  sets the freshness bound.

- `testing/fixtures/ah-contract/snapshot-canary.json` (#16): a committed cache
  fixture for a market and player that share nothing with the defaults (Horde,
  house 113, `canary-player`, fixed 2026-12-03T00:00:00Z stamp).
  `ah_contract.py --self-test` materialises it, asserts the freshness, depth,
  provenance and known-recipe math, and requires a stale, foreign, thin,
  player-less or drifted cache to refuse. Its one-source gate plants
  `ah_listings` SQL, a `tsm_prices` import and a dated-archive reader in a temp
  tree and fails the build if the scan misses them.

- `wow-auction/router/scripts/auction_plan.py` (#19): a budget-aware multi-craft
  planner. One purse is spent across every scoped profession. A mutable depth
  ledger per reagent re-costs every chosen craft against what is left of the
  book, so a 10-unit ore stack funds five 2-ore crafts and stops instead of
  being spent twice; the sell side is capped at the book's cheapest-15% fast
  band, and revenue is the market unit price after the cut, never the floor.
  Selection is greedy by profit per copper, re-costed after each pick, with
  cooldown recipes held out unless `--allow-cooldown` (then one craft each).
  It replaces an in-session knapsack rewrite that priced every craft against the
  untouched book (double-spending shared reagents), had no supply or demand
  ceiling, and died on the `recipe_reagents.item_name` drift as an
  `OperationalError` mid-run. Emits deterministic `wow-auction-plan/1` JSON —
  per-craft spend and revenue, the reagent ledger, per-item liquidity curves, and
  a named `status` for every candidate it did not plan — and refuses
  `unknown_realm`, `no_known_recipes`, `missing_recipe_index` and
  `refused_schema` by name on exit 3. `--self-test` asserts the ledger, the sale
  cap and the budget, and keeps the double-spend as a negative control.

- `wow-auction/router/recipe/auction-budget-plan.md` (#19): the planner's recipe
  — the two ledgers, the plan document, the refusal table and the pass bar.

- `wow-auction/router/scripts/auction_report.py` (#21): the per-player report a
  no-AI frontend reads. It wraps the `wow-auction-plan/1` document with
  `headline` (verdict and money), `as_of` (snapshot instant, age, bound),
  `player` (slug, profession summary, known-recipe count) and `liquidity` — the
  floor, median, market unit, max, spread, fast band and price ladder for every
  priced output, so a view shows the book's floor next to the price a seller can
  actually clear. `verify_report()` re-checks the plan's budget, shared-depth and
  fast-band invariants plus the report's own integer-copper, monotone-curve and
  cross-reference invariants before anything is written; a document that
  contradicts itself refuses `report_invariant_failed`. Deterministic
  `wow-auction-report/1` JSON, sorted keys, integer copper: the same cache at the
  same `--now` is byte-identical. Refuses `missing_snapshot`, `unknown_realm`,
  `stale_snapshot`, `market_mismatch`, `no_player_snapshot`, `no_known_recipes`,
  `missing_recipe_index` and `refused_schema` on exit 3. This is what the
  dashboard consumers that ended in `print()` should have been: the plan and the
  prices as data, not terminal text, and no price re-derived outside
  `ah_contract.py`. The identity literals removed in P0
  (`wow_ah_sync.py:28-30`, `all_recipe_flips.py:34-35`,
  `wow_api_refresh.py:45-47`) stay out of module code and a scan fails the build
  if one comes back.

- `testing/auction_stress.py` (#21): the auction module's suite. A pinned
  snapshot and known-recipes fixture replayed through the real CLI at a pinned
  `--now` (two runs byte-identical), the refusal matrix asserted on exit 3 and
  the named code with no traceback, schema invariants written outside the module,
  and a no-hardcode scan over `wow-auction/router/**/*.py` for `douglas-falcon`,
  `house 111` and `ruleset 2`. Negative controls: the old
  `recipe_reagents.name` index must refuse `refused_schema` (the crash that used
  to surface as an `OperationalError`), the report's invariant gate removed from
  a copy must let a double-spent plan through while the suite's own invariants
  still reject it, and the removed literals planted in a copy of a real module
  must be found. Wired into CI on ubuntu, windows and macos.

- `wow-auction/router/recipe/auction-player-report.md` (#21): the report's
  recipe — the document, the floor-vs-market rule, the refusal table and the
  stress suite's controls.

- `wow-site/` (#24): Notthott phases 0-2. A stdlib `http.server` over the
  existing read model (`/search?q=`, `/item/<id>`, `/item/<id>/tooltip`,
  `/healthz`), a search page over items/quests/NPCs, and an item page with the
  item card and every recorded source (drop, vendor, quest, object, container,
  craft). Routes build documents, `view.py` maps schema ids to blocks and
  `render/html.py` draws them; an unmapped id raises. `search.py` owns the
  contentless-FTS rule — `items_fts`/`quests_fts`/`npcs_fts` are `content=''`
  and every hit joins back on `rowid`. Source rows are ordered where they are
  read (drops by chance descending, then name; other kinds by name then source
  id), and a source kind the page has no section for is named in a notice
  instead of producing a false "no source recorded" page. Ordering is
  deterministic and pages carry no clock.

- `testing/site_gates.py` (#24): search-join (with a canary that proves the
  contentless trap is real), search wire behaviour, item golden page
  (`testing/fixtures/chat-read-model/golden/item-868.html`), source ordering
  and unlisted-kind coverage, view and block completeness, tooltip fragment,
  real-socket smoke, stdlib-only imports, and a 503 refusal for a missing read
  model. `--self-test` plants six defects (missing rowid join, tampered golden
  item, dropped schema id, dropped block renderer, storage-order sources,
  dropped unlisted-kind notice) and requires each to fail its case. The fixture
  database is committed and built by `testing/fixtures/chat-read-model/build.py`;
  item 4242 stores its sources out of order so the sort is observable.

- `testing/portability.py` now scans `wow-site/` and plants a census defect in
  it, so the new module's "passes portability" is a measurement, not a
  directory the scanner never visited.

- **A database you can see, and a gate that kills the empty impostor.**
  `wow-sync/router/scripts/read_model_status.py` reports both databases
  `db_paths.py` resolves — absolute path, bytes, table count, the row counts of
  `r_items`, `r_quests`, `r_quest_objectives` and `item_sources`, and the newest
  `built_at`/`generated_at` stamp with its age. It never globs, exits 1 when a
  resolved path is missing or empty, and `--self-test` plants a 0-byte file, an
  empty answer table, an absent file and a non-SQLite file. `testing/docs_gate.py`
  gains `zero-byte-stub`: a 0-byte `.db` under `wow-sync/databases` that is not
  a path `db_paths.py` resolves is red and names the file plus the resolved path
  it should have been. The five empty stubs that caused a wrong-filename
  misdiagnosis (`databases/wow_read.db` and four under `databases/recipes/`) are
  deleted; no script wrote them, so no caller needed repointing.

### Changed

- **Addon: the panel, the options page and the minimap button wear the client's
  own dialog chrome.** A new `Theme.lua` holds the client fonts by role, the gold
  accent, the sizes, the 4/8/12 spacing steps and the dialog texture paths, so no
  surface hardcodes a gold or a size of its own. The panel is now the 2006 dialog
  box — parchment tile, the eight-slice gold border cut from
  `UI-DialogBox-Border` and the header plate — at 300×190, with one label/value
  status block (characters captured, age of the last dump, dump size, sections
  collected in that dump) and Save/Close as one-size `UIPanelButtonTemplate`
  buttons on one baseline. The border is drawn from the frame itself, so a client
  without `BackdropTemplate` is not a different path. The options page draws the
  same parchment and header, puts the general switches and the per-section
  toggles under headings with one line of description each, scrolls in a
  `UIPanelScrollFrameTemplate` child (plain frame when the template is missing)
  instead of growing past the frame, counts "n of N sections" in its footer and
  offers Reset to defaults. The minimap button keeps the tracking ring, the drag
  maths and the saved angle, uses `INV_Misc_Note_06` (a client texture path; no
  file ships), tints on hover and shows the panel's status line in its tooltip.
  No capture file changed; `/notthott` behaves as before. TOC 0.28.0.

- **The site's folder is `wow-site`, not `wow-chat`.** That directory serves the
  whole site — `/`, `/search`, `/ask`, `/chat`, `/plan`, `/flips`,
  `/vendor-watch`, `/professions`, `/upload`, `/addon`, `/about`, `/thanks`,
  `/timeline`, and the item, quest, NPC, set and spell pages — so the old name
  described one phase of the work instead of the module. Chat is one route and
  one file inside it. `testing/chat_gates.py` is `testing/site_gates.py` for the
  same reason. Nothing else moved: `/chat`, `static/chat.js`,
  `CHAT-CONTRACT.md` and `testing/fixtures/chat-read-model/` keep their names
  because they are about chat, which is a real surface.

- **The client tables and the Forever dumps leave git, and the gates run on a
  fixture build.** `wow-sync/databases/polestar/data/sources/client-tables/`
  (25 Blizzard CSVs, 14.7 MB) and `wow-sync/databases/polestar/data/forever/`
  (4.6 MB of the private server's quest data) are untracked and ignored; the
  read model keeps carrying their facts, which is what `ATTRIBUTION.md`
  already said. `testing/site_gates.py` runs every item and looks case against
  `testing/fixtures/client-build/read/` (two build windows) and
  `testing/fixtures/client-build/looks/` (a fixture roster and the looks the
  producer emits for it), composed into a throwaway `NOTTHOTT_HOME`;
  `serve_gate.py` proves the item cache over the two fixture windows, padded to
  the real export's row count so the planted "cache ignored" defect still
  blows the cold-page budget; `vendor_gate.py` gains the standing rule that a
  tracked `client-tables/*.csv` or `data/forever/*.json` is a build failure.

- **The pipeline runs on the self-hosted runner, because GitHub-hosted minutes
  are spent.** Every workflow run on this repository, `main` included, failed in
  two seconds with a billing notice — exhausted included minutes on a private
  repository with no spending limit. All three jobs now ask for
  `[self-hosted, linux, x64, notthott]`, which only `notthott-host` on this
  machine satisfies, and self-hosted minutes are free on every plan. The addon
  step's `sudo apt-get install -y lua5.1` became a `command -v` check: an `apt-get`
  on an unattended runner can wait on a lock or a password prompt rather than
  fail, and `lua5.1` is already installed. `actions/setup-python@v5` is gone for
  the same reason it cannot work: it has no 3.12 build for Ubuntu 26.10 and
  fails before any step runs, so the jobs use the host's own `python3` and prove
  it exists instead of downloading one. Each job carries
  `timeout-minutes: 30`, since GitHub's six-hour ceiling does not apply here and
  a hung job would hold the only worker. `CONTRIBUTING.md` says what this buys
  and what it does not: CI is a gate, not isolation, because the runner is the
  development machine and a pushed branch executes on it as the runner's user.

- The comment avatar is a `srcset`. `wow-site/avatars.py` reads
  `<slug>@2x.png` beside `<slug>.png`, `comments.py` carries `avatar2x`,
  `render/html.py` emits the 2x candidate and `server.py` serves
  `/avatar/<slug>@2x.png`. `testing/site_gates.py` runs every case against an
  empty avatar directory and restores `NOTTHOTT_AVATARS` afterwards, so a host
  that has rendered the cast no longer goes red on `item-golden` — the frozen
  page carries the class disc, not an `<img>`; the comments-isolation case still
  swaps in its own cache for the warm branch and restores the empty one.

- **The timeline ledger's contract test runs in CI.** `wow-timeline/tests/test_ledger.py`
  merged with #113 and no step ran it, so the module's own claim — the same
  exports built twice are the same bytes — was pinned by nothing. The `pipeline`
  job now runs its self-test (a planted clock, an unordered ledger and a lying
  cap must each go red) and then the test itself, and `CONTRIBUTING.md`'s gate
  table names it beside the other module gates.

- **The card contract knows an append-only ledger when it sees one.**
  `CHANGELOG.md` is required of every user-visible change, so every
  implementation card touches it, so any two live implementation cards collided:
  fifteen `shared-lane` failures on 2026-12-04, all legitimate, and cards were
  re-scoped by hand to stop declaring the file — a worker editing a path its lane
  said it did not own. `testing/card_contract.py` now carries
  `SHARED_APPEND_ONLY`, filters those paths out of each card's owned set before
  the overlap comparison, and nothing else about the comparison changed: a
  lookalike (`wow-site/CHANGELOG.md`) still collides, and so does any identical
  path or directory prefix off the list. `Owns:` spelling is normalised first
  (`./CHANGELOG.md`, `CHANGELOG.md/`, padding spaces), so the carve-out cannot
  miss on a hand-written variant. `ATTRIBUTION.md` was considered and left out:
  `AGENTS.md` says its rows are never removed, but `CONTRIBUTING.md` records no
  such rule and a row whose terms change is edited. Four new canaries under
  `--self-test`, and `CONTRIBUTING.md` states that the changelog is shared by
  design and claimed by no card. `--board` is green with the declarations left
  alone, proven against a copy of the live board carrying two cards that declare
  it.

- **Vendor facts come from wow-sync's CLI, not an import of its directory.**
  `ah_contract.py` put `wow-sync/router/scripts` on `sys.path` and imported
  `client_items`, which is why `testing/portability.py` needed a
  `CROSS_MODULE_ALLOWED` entry for the auction read model. That entry is gone:
  `router/scripts/client_table_cli.py` runs `client_items.py --document` as a
  subprocess, one call per page and cached for the run, and the contract is the
  JSON and the exit code. A moved or renamed `wow-sync/router/scripts` now fails
  as a named `client_items_missing`, and an item read on a host without the
  export gains a `client_table` block carrying `client_table_unavailable` instead
  of silently losing the vendor keys. `client_items.py` grows the `--document`
  mode this needs: a batch of ids in, one JSON object out, exit 3 with a named
  refusal when the table cannot be read. Cost is one table load per run (about
  0.65 s), the same order as the import it replaces.

- Slash command: `/notthott` is the taught name; `/mcp`, `/wmcp` and `/hermes`
  remain aliases, so an existing macro still works. `/mcp` was kept because it
  is the upstream command and may already be in someone's setup.

- The repository is `notthott` (#29): the directory, the GitHub remote and
  `WOW_FOREVER_HOME` → `NOTTHOTT_HOME` move in one pass. `wow-forever` stays
  only where it names the domain — the `wow-*` modules, `wow_forever.db` and the
  `wow-forever-db` namespace, the `wow-forever-*` skills, the external KB — and
  in the frozen records (CHANGELOG, RELEASES, dated run manifests, the golden
  draft). `render-recipe.py` and `smoke_models.sh` resolved the tree from a
  literal `/home/ian/...` and now resolve from their own location;
  `testing/portability.py` scans `wow-character/router`, which is why that
  literal survived the sweep.

- CI runs on Linux only (#27). Both jobs drop the three-OS matrix: nothing here
  builds an OS artifact, and no consumer runs the toolchain off Linux. Over 58
  runs, macOS never failed a run that Linux passed, and 13 macOS jobs were
  cancelled (one queued 22 minutes); Windows caught something Linux passed
  twice, both times inside the portability checker's own self-test.
  `testing/portability.py` keeps the checks that break this tree on its own host
  (literal home paths, CRLF artifacts, cross-module `router/` reaches) and drops
  the Windows newline-translation rule. `AGENTS.md` and `CONTRIBUTING.md` say
  Windows and macOS are unsupported instead of implying support.

- `all_recipe_flips.py`, `wow_blizzard_flip_scan.py` and `wow_vendor_watch.py`
  read prices through `ah_contract.read()` (#16). The screen no longer globs
  `api_cache/*_houses.json`: on 2026-12-03 it was pricing from the 2026-11-29/30
  archive while the DB cache was minutes old and printing those prices as
  current. Its report replaces the raw snapshot documents with `snapshot`
  (provenance, freshness, depth); the scan prints the snapshot age and labels an
  item that spans houses and commodities `h+c`. The vendor watcher keeps its
  stricter 25-minute bound by passing it to the reader.

- `wow_ah_sync.py` writes per-source stamps (`houses_`, `commodities_`,
  `professions_retrieved_at`) and depth counts (`houses_units`,
  `commodities_units`, `items_total`) into `meta` through a `build_meta()`
  helper, so freshness and depth travel with the data. Older caches are read on
  the shared stamp and marked `inherited: true`.

- `wow_api_refresh.py` no longer refreshes the TSM CSV: the file is not a price
  source any more, so the job plans and reports only the Blizzard snapshots,
  professions and KB build.

- `wow-auction/AGENTS.md` names `auction_plan.py --budget-g N` as the answer to
  "what is the best N-gold play", and `ah_money.py` as the only money formatter,
  so the question is not answered again by an ad-hoc query (#32).

### Removed

- `wow-auction/router/scripts/flips.py` (#16, #14): the TSM-CSV ranking path.
  `ah_cache.db` is the only price source. TSM SavedVariables stay as the vendor
  price input for `wow_vendor_watch.py` (`wow_tsm_refresh.sh` is unchanged).

### Fixed

- **The design system and the precedence policy stop saying the spawn table is
  not in this tree.** `docs/design-system.md` §5 described NPC maps as `no
  source`, "blocked on capture", on the claim that a spawn point lived in a
  `creature` table "which this tree does not hold"; `docs/data-precedence.md`'s
  `npc.spawn` row answered `void`, and its reason closed with the cmangos 1.12
  extracts — true of the cmangos pin, irrelevant to the Forever dump. The dump is
  the build-time cache tier 2 already names for spawn positions
  (`TDB_full_world_forever_2026_10_14.sql`, sha256 `3357f624…76d341`): its
  `creature` table measures 79,422 spawn rows over 7,950 creature ids and 39
  maps, placing 7,322 of 10,118 NPCs. Both files now say that, and both say the
  surface is not built (`t_0396ed2d`, `t_1a2c6248`); neither claims a page or a
  route exists.

- **`ask_eval`'s dependency canary is green again, and the gate runs in CI.**
  The import check called any non-stdlib root a dependency, so `ask.py`'s
  sibling `slots` module kept `--self-test` red since #75 — a canary that always
  fails has stopped testing anything. A root now resolves against `wow-site/`
  before it counts: a `slots.py` (or a package directory) beside `ask.py` is
  local code, while a module that exists nowhere is a dependency.
  `FORBIDDEN_IMPORTS` stays its own check, because a clock, a network module and
  a random source are stdlib and the location rule would wave them through.
  `--self-test` now plants `slots`, `requests` and `random` in a throwaway tree
  and requires `requests` and `random` to be the only names reported, so a check
  that stops biting fails the test that guards it. The pipeline runs the
  self-test and the live corpus with `--strict`, and `README.md`'s gate list has
  the row.

- **The precedence matrix now covers the spell and set pages, and the gate scans
  them.** `docs/data-precedence.md` gains `spell.name` (the one spell field the
  client export names), `spell.description`, its level band, duration, cooldown,
  dispel, mechanic, effects and grants, plus `set.name` and `set.bonuses`, each
  with the availability measured on `1.60.1.71139`, the hotfix overlay and the
  KB. `testing/precedence_gate.py` adds `spell_page`, `_spell_facts`,
  `_spell_effect_table`, `_spell_grant_rows`, `set_page`, `_set_skill_line`,
  `_set_piece_rows` and `_set_bonus_rows` to the scanned renderers, reads a
  renderer-local `(label, key)` table as a field surface so `duration_ms`,
  `cooldown_ms`, `dispel` and `mechanic` are visible, and moves `spell-page` and
  `set-page` into the scanned surfaces and the tier-label table. The self-test
  grows from 3 planted defects to 12. No page renders a different value.

- **Serving, measured: 41 ms of delayed ACK on every response, an interpreter
  per item page, and a listen backlog of five.** `Handler` now sets
  `disable_nagle_algorithm` (`/ask` 24 → 3,051 rps on one keep-alive
  connection, 41 ms → 0.3 ms p50), `clientdata` keeps the client-table answer
  per `(item id, 900 s build window)` and hands out a copy (`/item/868`
  535 ms → 3.5 ms warm), `NotthottServer.request_queue_size` is 128, and
  `visitor_address()` logs the left-most `X-Forwarded-For` hop only from a
  trusted proxy (`NOTTHOTT_TRUSTED_PROXIES`, default loopback) — behind Nginx
  Proxy Manager the socket peer is the proxy, not the visitor. The cold-id cost
  (500 ms, one export load per unseen item) is unchanged and has its own card.
  `testing/serve_gate.py` holds all five, with a planted defect each; the
  measured table and the proxy directives are in `docs/serving.md`.

- **`vendor_gate` counts the files git carries, not every file on disk.** The
  gate walked the scope roots on the filesystem, so a developer machine with the
  addon's gitignored `dist/*.zip` release archive failed a check CI passed on the
  same commit. `testing/vendor_gate.py` now reads `git ls-files` over each `scope`
  root: a tracked file with no manifest entry is still red, an artefact
  `.gitignore` excludes is a named skip (`ignored build artefact, not carried:
  <path>`), and an untracked file git does not ignore is red because it is either
  an unmanifested vendor file or litter. Two planted self-test cases pin both
  directions, and `vendor/README.md` states which files count.

- **The item page says "unverified" instead of claiming an item has no source.** A
  zero-row `item_sources` table made `wow-site/view.py` print "No drop, vendor or
  other source is recorded for this item", a claim the sampled index cannot
  support: the KB's loot builder discards every quest-only loot row, so 2,287 of
  2,837 quest-objective items have no usable source row and 1,035 of those carry
  sources in a dataset this repository pins (t_bcbc8fbd). The notice now names the
  `item_sources` index with the read model's `built_at` and the KB's build stamp
  from `meta`, calls the source unverified, and leaves the `source_id = 0`
  aggregate notice untouched. `site_gates` gains `item-unverified` plus a canary
  that puts the old sentence back; `--write-golden` reproduced every frozen page
  byte-for-byte.

- **The six AA failures the design system found are fixed, and the tooltip gets
  its own palette.** `wow-site/static/theme-2006.css` carried `--uncommon`
  `#1e8f1e`, `--rare` `#0070dd`, `--epic`/`--legendary` `#a335ee`, `.q-poor`
  `#9d9d9d` and `.q-artifact` `#b06a00`, all computing 2.40-4.32:1 on cream, and
  the input and button edge was `#8f8f8f` at 2.86:1. They now carry `#177717`,
  `#0064c4`, `#8f2bd6`, `#6b6b6b`, `#966000` and `#767676`; `--faint` is gone
  and the five rules that used it read `var(--muted)`. The item card's `#080e28`
  cannot share a value with cream at all — no hex clears 4.5 against both — so
  `tooltip.css` repeats each quality hue lightened, which is also the first time
  `.q-common` has been readable there (1.15:1 before, i.e. invisible, and
  `.q-epic` at 3.90). `docs/design-system.md` 3.6 audits 30 pairs instead of 23,
  the tooltip's seven among them, and `testing/design_gate.py` recomputes every
  one.

- **`/about` states the portrait's age, not a cadence nothing keeps.** The page
  said the render was "refreshed hourly"; no job on this host refreshed it, and
  the `wow-sync/schedule/` directory that would have documented one did not
  exist. The line under the portrait is now a template in
  `wow-site/content/about.toml` (`{fetched}`) filled from the cache sidecar's
  own `fetched_at` by `view.render_fetched()`, so the page repeats the stamp
  `character_render.refresh()` wrote and says `fetch time not recorded` when a
  hand-copied cache carries none. No clock is read: the same cache draws the
  same page. The cold-cache note names what fills the cache instead of an
  interval, `site_gates` (`about-page`) re-stamps the sidecar and fails if the
  sentence does not move with it, and its self-test gains a canary that
  hard-codes the stamp and must go red. `wow-sync/schedule/README.md` now lists
  the one recurring entry point (`wow_kb_refresh.py`, installed as a cron job by
  the operator; the client-build watcher and the hourly-gated hotfix sweep ride
  that tick) and states plainly that the portrait and the character state have
  no cadence. `wow-site/README.md`, `wow-site/MODULE.md`, `wow-sync/README.md`
  and the render cache comment in `.gitignore` stop saying "hourly".

- **The frozen timeline page was stale by one header line.** `site_gates`
  case `timeline-page` was red on `main`, and the page was not at fault: the
  golden was frozen before the rename to *WoW: Forever*, so it still carried
  `<span class="tagline">World of Warcraft Database</span>` while the renderer
  at `wow-site/render/html.py` has emitted `World of Warcraft: Forever Database`
  since. Regenerating the fixture changed that one line and nothing else — every
  other golden came back byte-identical — so this is a stale golden, not a page
  fix.

- **A loot aggregate is not a creature.** `item_sources` carries a synthesized
  `source_id = 0` row for items whose per-creature drops are unknown, and the
  item page drew it as "Dropped by (1)" — a table with one creature in it that
  was really one category. Such a row is now counted and named as a
  synthesized aggregate instead of listed, and `comments.py` no longer lets it
  fill the Archive's `drop_npc` fact, which had turned "World drop" into a
  creature the simulated commenters could kill, time or resent.
  `site_gates` pins both (`item-models`, `item-aggregate-comments`).

- A level range fills no level, whichever part of the grammar read it (#73). The
  cue reader already refused to promote the low end of `level 40 to 45`, but a
  template like `what next at 40 to 45` captured `40` itself and answered for a
  level the player never gave. `slots.range_follows` now drops a captured level
  that opens a range, the way a gold amount is already dropped, and the cue and
  the range template read one `RANGE_WORDS` so `to`, `through`, `thru` and en or
  em dashes mean the same thing. The slot cases hold the template path and a
  dash; with the drop removed, the two template cases go red.

- `testing/portability.py` is green and blocking (#1). The sweep removed all 27
  findings: 16 literal home paths (build_blizzard_index, gps/deviation,
  gps/score_pending, gps/snapshot, wow_armory_snapshot, wow_db_freshness_guard,
  wow_kb_refresh x3, wow_read_build, char_guide_fuzz x2, torture_loop, plus the
  gate's own docstring) now resolve from `WOW_FOREVER_HOME` or the file's tree,
  and Hermes-side state from `Path.home()` with an env override; the text writes
  in char_guide_fuzz, smoke_check, torture_loop and import_stress pass
  `newline=''`; the gps character-state defaults point at
  `wow-character/<slug>/` instead of an invented `data/` path. The gate now
  parses the AST, so a `write_text`/`open()` split across lines is caught too
  (43 calls carried the defect, not 9), and its own docstring no longer contains
  a literal it would flag.

- Portability crossings: `gps/deviation.py` and `gps/refresh_completed_quests.py`
  moved from wow-sync to `wow-leveling/router/scripts/gps/` — both read the
  polestar route model or quest pack, which is the leveling module's job, and
  deviation's polestar root had been dead since the gps move (#11). The torture
  sweep moved to `testing/torture_loop.py`: it is a harness that invokes the
  drafter's and the importer's CLIs, so it belongs beside `import_stress.py`, not
  inside wow-leveling reaching into wow-sync (#1).

- `wow_vendor_watch.py` died on `ModuleNotFoundError: No module named 'db_paths'`
  before any refusal path could run: the module lives in the gitignored
  wow-forever-db namespace and was imported at file scope after inserting a
  different directory on `sys.path`. It now resolves the KB inside the run and
  reads prices through the contract; with the HUD skill modules absent it
  refuses `missing_dependency` on exit 3 instead of raising (#14).

- `wow_ah_sync.py` no longer hardcodes `CHARACTER`, `HOUSE` or `RULESET` (#13).
  It resolves the scope from settings, validates the house against the ruleset
  index, writes `market_key`/`character`/`cut`/settings provenance into `meta`,
  caches the player row by slug, and turns a bad scope or missing credential
  into a named refusal on exit 3 instead of a traceback.

- `all_recipe_flips.py` no longer hardcodes `HOUSE`/`CUT` or the profession and
  budget defaults (#13). It picks the snapshot and profession cache for the
  resolved market and player (the old "newest file wins" silently mixed
  characters), refuses `no_player_snapshot`/`missing_snapshot` by name, checks
  the KB schema before querying (`refused_schema` for the
  `recipe_reagents.item_name` drift), and resolves `api_cache`/`learn_sources`
  through the DB namespace — the literal script-relative paths stopped
  resolving after the database move.

- `wow_api_refresh.py` resolves ruleset/house/character/professions through the
  settings layer (legacy `WOW_API_*` variables still work), validates the house
  against the index, and treats TSM as the deprecated, optional source it is
  instead of a hard requirement.

- `wow_vendor_watch.py` and `wow_blizzard_flip_scan.py` take the market label
  and cut from settings instead of printing a baked-in "Alliance Normal house
  111 / 5%"; the scan refuses `market_mismatch` when the cache was written for
  another scope. `flips.py` is marked deprecated and warns on every run.

- The auction tools load `db_paths` from the wow-forever-db namespace by
  explicit path and refuse `missing_dependency` when that tree is absent.
  `all_recipe_flips.py`, `flips.py` and `wow_blizzard_flip_scan.py` now resolve
  the KB/cache paths when they run instead of at import. A fresh checkout with
  no gitignored DB tree (CI) used to die on `ModuleNotFoundError: No module
  named 'db_paths'` from the module-level constants, even for `--self-test`;
  the settings self-test plants an empty namespace and a broken `db_paths.py`
  and requires both to refuse by name.

- The planning recipe places a turn-in from `quest_endpoints.py`, not from the
  quest's `zone` field, and says so in a required step (#10). The field is where
  a quest is granted; prose built from it named the wrong zone for one quest in
  five.

- `forge_plan.py` and `next_open_quests.py` moved from `wow-sync` to
  `wow-leveling/router/scripts/gps/` and resolve their inputs the way the rest
  of the toolchain does: the workspace root from `WOW_FOREVER_HOME` or the
  script's own tree, polestar at `wow-leveling/router/polestar/polestar`, and
  the completed set from `wow-character/<slug>/` per `STATE-CONTRACT.md`. Both
  used to crash on every invocation, on a `wow-sync/.../polestar` root and an
  invented `data/` quest file; a missing route model or state folder now
  refuses with a named code and exit 3 instead of a traceback.
  `next_open_quests.py` derives the forward chain from `route-levels.json`
  instead of a hand-kept list, so it includes Mount Hyjal and reads the guides
  the drafter reads. Both are gated in CI against the committed canary pack in
  `testing/fixtures/gps-canary/`, with `--self-test` canaries that fail when the
  gate is blinded.

- `auction_plan.py`: a snapshot whose listings all hold zero units produced a
  `None` market price that `liquidity()` pushed through `int()`, dying with
  `TypeError` instead of planning nothing. It now returns no sale block for
  that item, the same answer as an empty book. Found by the lab's `zero_qty`
  scenario on its first sweep (#34).

- **One rule for a zero vendor price, on every surface.** `ItemSparse` stores 0
  for "a vendor will not take this" and for "no vendor sells it", so the item
  page was quoting "Vendor pays 0c" and "Sell Price: 0c" for the Ancient
  Heirloom (264908) while `ah_contract.vendor_block` already omitted the key.
  The page now drops the vendor line and the card's sell line instead of
  printing a price of nothing, and `wow-site/MODULE.md` states the rule once;
  `site_gates.py` pins both directions with a canary.

## [0.3] - 2026-12-02

Third snapshot. The leveling pipeline enters version control and learns to read
the capture clock: an age now comes from when the game was read, not from when
the importer ran.

### Added

- `wow-leveling/` under version control: guide runner, recipes, fuzz and torture
  harness. The vendored polestar and shortest-path-forever clones and the
  generated `out/` tree stay out of history.
- `wow-character/STATE-CONTRACT.md`: what every file in a state folder
  guarantees, which keys are required and optional, which producer wrote the
  armory document, and which clock is the age.
- `plan.md` names the clock: `state: 0.04 d old at generation (captured …,
  imported …, aged from capture)`.
- Fuzz cases for both clocks, run on every character that can draft: no capture,
  capture three days old, capture in the future, unreadable stamps, id-only gear
  names, and a folder with no `.quests-source`. The matrix is 41 cases.

### Changed

- Age is measured from `identity.lastUpdated`, the capture time. `.lastsynced`
  is the fallback and warns when it is used, per the state contract.
- `evidence.json` records `captured`, `lastsynced`, `age_days` and `age_source`,
  so a reader can tell which clock produced the number.
- `evidence.json` reports `quests_source: "unknown"` for a folder with no
  `.quests-source` instead of claiming `hermesaddon`.

### Fixed

- A dump captured days ago but imported today reported an age of 0.00 and never
  tripped the one-day staleness warning.

### Known issues

- Torture class B (drafter content: objectives turned in early, item-started
  quests never acquired) varies by seed — 17 cases at seed 7 over 40 cases, 156
  at seed 31 over 200. Class A (state pipeline) and class C (missed data faults)
  are clean.
- Quest ids `93463`, `98289` and `99582` are still missing from the polestar
  quest database. They are flagged as unresolved, never dropped.
- The schema-3 export is written but unread; the importer still consumes the
  full block.
- Sub-projects are local git repositories with no remote; nothing is published.

## [0.2] - 2026-12-02

Second snapshot. The addon gains a lean export and a login seed; the importer
learns to keep gear its capture could not name, and stops reporting the
previous capture's numbers.

### Added

- Addon `0.23.1`: `Export.lua` writes a schema-3 fact-only view of the
  character (ids, ranks, counts, coordinates) beside the full block. Additive;
  nothing reads it yet, so a fault there cannot break a dump.
- Login seed (`AutoSave.seedBlock`): a login capture writes a block when the
  stored one is missing or hollow, with a single 3-second retry, so a character
  that dies before logout still has a save.
- Importer manifest field `snapshot_changed`, telling whether the report and
  armory file moved on this run.

### Changed

- Report rows and the armory `lastUpdated` cite the dump block's `dumpedAt`,
  not the import clock, so a report always names the capture it describes.
- Snapshot files rewrite only when their bytes differ; `.lastsynced` records
  every run. Re-importing the same dump is byte-identical.
- Gear rows with an id and no name are kept as `id N (name unresolved)`;
  `zone` and `played` read `unknown at capture` instead of `None`.
- `LogoutGuard` keeps a real previous block over a hollow login capture.

### Fixed

- A re-import whose quest set matched the previous one returned `unchanged` and
  left the old report in place, so a character captured in Tanaris still read
  Ironforge with the last capture's gold.
- A login capture (cold item cache) imported as `0 slots` with no zone and no
  played time.

### Known issues

- Quest ids `93463`, `98289` and `99582` are still missing from the polestar
  quest database. They are flagged as unresolved, never dropped.
- The schema-3 export is written but unread; the importer still consumes the
  full block.
- Sub-projects are local git repositories with no remote; nothing is published.

## [0.1] - 2026-12-02

First snapshot of the HermesAddon dump pipeline: the addon fork, the importer,
the skills that drive them, and the character state they produce.

### Added

- Addon `0.21.4`: `character.nameFull` and `character.nameSource`, resolved from
  the second return value of `UnitName`, `UnitFullName`, `UnitNameUnmodified`
  and `UnitNameFromGUID`, with `GetPlayerInfoByGUID` as fallback (`Who.lua`).
- `wow-sync/router/scripts/wow_character_sync.py`: parses every character in a
  dump, validates completed quest ids against the polestar quest database,
  writes `wow-character/<slug>/` and rebuilds `router/characters.json`.
- `testing/import_stress.py`: sandboxed mutation suite for the parser and gate
  (28 checks) plus `--with-real` for every dump on disk.
- `wow-assistant/skills/wow-forever-import`: routes any dump to the importer and
  requires the stress suite before an importer edit ships.
- `NOTICE` in the addon fork, keeping the upstream GPL-3.0 attribution.

### Changed

- Slug migration: a character imported under a one-token name moves to the
  full-name slug with `migrated_from` recorded, instead of being renamed by hand.
- Surname resolution now prefers `character.nameFull`; the who section and guild
  roster remain fallbacks.
- Addon archive layout documented: one top-level `HermesAddon/` folder, no loose
  files at the zip root.

### Fixed

- Dumps from addon builds before 0.21.4 carried the given name only and were
  flagged `name_complete: false`; 0.21.4 supplies the surname in the dump itself.

### Known issues

- Quest ids `98289` and `99582` are still missing from the polestar quest
  database, so Douglas Falcon shows 2 unresolved ids (619 of 621 resolved) and
  Money Bananastand 3. They are flagged, not dropped.
- Sub-projects are local git repositories with no remote; nothing is published.

[Unreleased]: https://github.com/damnithermes/notthott/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/damnithermes/notthott/compare/aaf6b00...v0.9.0
