# v1.0 baseline: inventory reconciled, shipped rows probed, torture ledger scored

**Base:** `origin/main` at `d40bb6b34` (PR #264 merged), tree of branch
`docs/v1-0-baseline-t_5ca5180a` in a detached worktree, 2026-12-07.
**Card:** t_5ca5180a. Built from `wow-site/CAPABILITIES.md`, `docs/roadmap.md`,
`wow-site/data/roadmap.json`, `docs/qa/torture/ledger.json`,
`testing/fixtures/question-corpus/questions.json`, `wow-timeline/data/`, and
the two Wowhead comparison files attached to the card.

**Correction, 2026-12-12:** the decision card `t_a230b7de` named in eight
places below is gone from every board and archive; the 1.0 definition now
lives in `docs/intent/1-0-bar.md`, owner-approved the same day. The counts in
section 1 were true at the base commit (41 rows, 36 shipped, 5 not-yet); the
matrix today holds 45 shipped rows and zero not-yet. Section 6's five
board-card findings against the not-yet rows are history, not open defects.
This record is not rewritten; read it against the correction.

A capability row counts as probed in this file only when its real answer
surface was run: the site router behind `wow-site/server.py` for rows with a
URL template, and the entry script's own document mode for CLI-first rows.
A script existing on disk is not evidence and is never counted here.

## 1. Inventory reconciled

| Artefact | Counted here | What the source itself says | Reconciliation |
|---|---|---|---|
| Capability matrix | 41 rows: 36 shipped, 5 not-yet | Card premise: 41 rows, 36 shipped, 5 not-yet | Agrees. The 36 shipped split into 30 with a URL template and 6 CLI-first rows whose schema id names a printed document |
| Not-yet rows | 5, cards t_91222e2b, t_17e3c92d, t_9672a1db, t_bf7fd299, t_a323f301 | Status cells in `wow-site/CAPABILITIES.md` | Matrix agrees. Board state disagrees: all five cards read archived, which is the `roadmap_gate` board-half failure in section 6. Decision per row belongs to t_a230b7de |
| Roadmap document | 5 themes, 35 capability bullets | `docs/roadmap.md` and `wow-site/data/roadmap.json` (35 items, generated 2026-12-06) | 35 is 41 minus the 6 CLI-first shipped rows. The snapshot carries no CLI-first row: shipped 30, considering 4, next 1 (vendor watch) |
| Question corpus | 63 questions, ids A01 to H01 | Card and the `testing/question_gate.py` docstring say 62; `testing/fixtures/question-corpus/questions.json`, the ledger `probes` count and `docs/qa/torture/PLAN.md` say 63 | The file wins: 63 rows on disk. The 62 in prose is a stale count in two places, recorded here instead of propagated |
| Torture ledger | 63 results, schema `torture-ledger/3`, run `ad7302b84cf0bea5` at 2026-12-05T21:01:48Z | Outcomes: refused 58, answered 4, searched 1. Four defect keys with 62 sightings in total | 62 sightings plus the one clean answered row (E07) accounts for all 63. The committed `verdicts` block (right 0, wrong 0, unscored 4) covers only the 4 answered rows; the other 59 results carry a null verdict, so the file `pass_rate` of 0 is a statement about that subset, not about 63 probes |
| Timeline data | `wow-timeline/data/timeline.json`, per-build ledgers for 1.60.1.69913, 1.60.1.71091 and 1.60.1.71139, a server log and a pre-history file | Matrix timeline row names the same document set | Agrees |
| Wowhead input evidence | Comparison rows 1 to 9 (row 5 split 5a/5b) and defect findings D1 to D5, D7 to D9, W1 | Attached to this card; canonical dated names on PR #265 | Numbering skips D6. Comparison row 6 (repair cost) is already the not-yet matrix row t_91222e2b, so it carries no separate defect entry |
| Deploy tree | A separate checkout on this host serves commit `454573210` | Base here is `d40bb6b34` | Different commits. `testing/capability_gate.py` skips its deploy example probe for exactly this reason (quoted in section 6). Live probes below use this tree's code at the base commit over the main checkout's data, and say so |

Corpus shape, for the record: families route 12, quest-chain 12, item-source
10, economy 9, state 8, profession 7, character 5. Declared paths: refuse 14,
route 12, market 10, item-page 6, recipe 6, quest-chain 5, quest-start 3,
quest-item 2, and single rows for quest-detail, npc-location,
character-state, economy and quest-sources. Source of every count in this
section: `testing/fixtures/question-corpus/questions.json`,
`docs/qa/torture/ledger.json`, `wow-site/data/roadmap.json`.

## 2. How the probes ran

Fixture probes call the real router in-process through the loader in
`testing/capability_gate.py`, against the committed read-model fixture and
the pinned auction fixture market, with that gate's own probe values: item
and quest 868, the search word thunder, fixture character ada-lovelace,
level 48, turn-in quest 3371, canary auction values, and per-family overlays
for NPC 5827, set 1 and spell 1022. A 200 with the matrix schema id among the
schemas drawn is the fixture verdict.

Live probes start `testing/serve.py` from this worktree on a free port (the
port was bound first and then used, so the listener is the process just
started), with the data tree selected by `NOTTHOTT_HOME=/home/ian/notthott`.
Same probe values, except the character slug is douglas-falcon, a character
the live data tree holds. Answers over live data diverge from fixture
answers in named places, and the table in section 3 keeps both columns
because the difference is the finding.

CLI-first rows ran in document mode: `ah_history.py --json`,
`repair_cost.py --json`, `trainer_services.py --json`,
`quest_log_coverage.py --json`, `reputation_standing.py --json`, and
`wow-site/quest_sources.py --quest 868 --json` with its read and knowledge
database flags pointed at the live data tree. For the five rows with a named
consumer gate, `testing/capability_gate.py` also ran that gate and its
self-test (section 6).

The ledger scoring ran `testing/question_gate.py --json` with the same data
tree selection, so its pinned tables resolve. The plain run in a fresh
worktree skips the scored families and tier 1 by name, quoted in section 6.

Zero model calls, stated as a checkable fact: the door under test is
`wow-site/ask.py` `parse()` run in-process, the truth family is SQL over the
pinned tables, and `testing/no_model_gate.py` passes (section 6). The oracle
header names its tool as `question_gate/scored-oracle/1` and reported no gaps.

## 3. Capability evidence, one row per matrix row

The capability wording is shortened at the first em dash; the matrix in
`wow-site/CAPABILITIES.md` is the full text. Fixture means the committed
fixtures in a fresh tree. Live means this worktree's code answering over the
main checkout's data on 2026-12-07.

| Capability | URL template or document | Matrix status | What the probe returned | Gap |
|---|---|---|---|---|
| ask a question in plain words | `/ask?q={q}` | shipped, `ask-menu` | fixture 200, schemas `ask-menu`, 4528 bytes, title "Ask — Notthott"; live 200, 4528 bytes, title "Ask — Notthott" | none observed |
| hold a conversation with history | `/chat` | shipped, `chat-page` | fixture 200, schemas `chat-page`, 4096 bytes, title "Chat — Notthott"; live 200, 4096 bytes, title "Chat — Notthott" | none observed |
| search everything the database knows | `/search?q={q}` | shipped, `search-results` | fixture 200, schemas `search-results`, 4528 bytes, title "Search: thunder — Notthott"; live 200, 27821 bytes, title "Search: thunder — Notthott" | none observed |
| item detail | `/item/{id}` | shipped, `item-page` | fixture 200, schemas `item-page`, 10234 bytes, title "Ardent Custodian — Notthott"; live 200, 9762 bytes, title "Ardent Custodian — Notthott" | Wowhead ledger D1/D2/D8 attach here; see the folded comparison below |
| item hover card | `/item/{id}/tooltip` | shipped, `item-tooltip` | fixture 200, schemas `item-tooltip`, 1068 bytes, title ""; live 200, 875 bytes, title "" | none observed |
| an item set | `/set/{id}` | shipped, `set-page` | fixture 200, schemas `set-page`, 8739 bytes, title "The Gladiator — Notthott"; live 200, 8954 bytes, title "The Gladiator — Notthott" | Wowhead ledger row 3 + D3 attach here |
| a spell | `/spell/{id}` | shipped, `spell-page` | fixture 200, schemas `spell-page`, 10688 bytes, title "Blessing of Protection — Notthott"; live 200, 11001 bytes, title "Blessing of Protection — Notthott" | Wowhead ledger D4 attaches here |
| repair cost on an item (what a vendor charges to repair it) | `—` | not-yet t_91222e2b | not shipped. no surface to probe | named on the parity card t_a230b7de |
| price and supply on an item | `—` | not-yet t_17e3c92d | not shipped. no surface to probe | named on the parity card t_a230b7de |
| what a price actually did over time, and what my auctions sold for | — (CLI-first) | shipped, `wow-auction-price-history/1` | document mode exits 0, build `wow-auction-price-history/1`: 400 price rows over 16 multi-seen items; 11 own-sale outcomes, 6 sold | consumer gate runs from capability_gate; see gate output |
| what a repair costs, and where I can repair | — (CLI-first) | shipped, `wow-repair-cost/1` | document mode exits 0, build `wow-repair-cost/1`: 10 vendor windows: 5 repair-capable, 3 bills totalling 11933c, 2 no-damage | consumer gate runs from capability_gate; see gate output |
| quest detail | `/quest/{id}` | shipped, `quest-page` | fixture 200, schemas `quest-page`, 15183 bytes, title "The Ardent Errand — Notthott"; live 200, 12024 bytes, title "Egg Hunt — Notthott" | Wowhead ledger row 4: description/completion/sharable absent where the client cache has no record, admitted in the answer text |
| quest objectives with their sources | — (CLI-first) | shipped, `quest-objectives-sources/1` | document mode exits 0, build `1.60.1.71139`: quest 868 document: 1 objective row; live coverage 896 resolved of 2829 objective items (0.3167) | consumer gate runs from capability_gate; see gate output |
| NPC detail | `/npc/{id}` | shipped, `npc-page` | fixture 200, schemas `npc-page`, 8689 bytes, title "Brontus — Notthott"; live 200, 20510 bytes, title "Brontus — Notthott" | Wowhead ledger rows 5a/5b + D5/D9 attach here |
| where this NPC stands, on the map | `/npc/{id}/map` | shipped, `npc-map-page` | fixture 200, schemas `npc-map-page`, 3454 bytes, title "Brontus on the map — Notthott"; live 200, 3467 bytes, title "Brontus on the map — Notthott" | none observed |
| a drop heatmap | `—` | not-yet t_9672a1db | not shipped. no surface to probe | named on the parity card t_a230b7de |
| leveling chain, "what next at 43" | `/plan/leveling?level={level}` | shipped, `leveling-plan` | fixture 200, schemas `leveling-plan`, 3379 bytes, title "Leveling plan — Notthott"; live 200, 5821 bytes, title "Leveling plan — Notthott"; fixture refusal blocks: `no_route_levels`, `quest_state_required` | fixture tree has no routed levels (`no_route_levels` refusal blocks); live answers the route with the named `quest_state_required` refusal |
| turn-in locations | `/plan/turnins?ids={ids}` | shipped, `quest-endpoints` | fixture 200, schemas `quest-endpoints`, 3330 bytes, title "Turn-in locations — Notthott"; live 200, 3330 bytes, title "Turn-in locations — Notthott" | none observed |
| route and open quests by level | `/plan/leveling?level={level}&character={slug}` | shipped, `leveling-plan` | fixture 200, schemas `leveling-plan`, 3180 bytes, title "Leveling plan — Notthott"; live 200, 37558 bytes, title "Leveling plan — Notthott"; fixture refusal blocks: `no_route_levels`, `no_route_levels` | none observed |
| who teaches what, at what rank and cost | — (CLI-first) | shipped, `trainer-services/1` | document mode exits 0, build `trainer-services/1`: 222 service rows over 5 NPCs; 4 unresolved names refused by name; 2 curated rows | consumer gate runs from capability_gate; see gate output |
| the quests I'm holding right now, and the ids no page can name | — (CLI-first) | shipped, `quest-log-coverage/1` | document mode exits 0, build `quest-log-coverage/1`: 43 on-hand quests over 5 captures; 5 unresolved ids named as rows | consumer gate runs from capability_gate; see gate output |
| where I stand with every faction, and how far to the next tier | — (CLI-first) | shipped, `reputation-standing/1` | document mode exits 0, build `reputation-standing/1`: 120 standing rows over 5 captures: 37 observed, 83 not observed | consumer gate runs from capability_gate; see gate output |
| a drafted guide from a character's state | `/plan/guide/{slug}` | shipped, `drafted-guide` | fixture 200, schemas `drafted-guide`, 3167 bytes, title "Drafted leveling guide — ada-lovelace — Notthott"; live 200, 39986 bytes, title "Drafted leveling guide — douglas-falcon — Notthott"; fixture refusal blocks: `polestar_missing` | fixture character has no drafted folder: refusal block `polestar_missing` on the fixture tree; live character douglas-falcon answers 200 (39986 bytes) |
| purse plan, "what should I craft with 500g" | `/plan?character={player}&race={race}&professions={professions}&realm={realm}` | shipped, `wow-auction-plan/1` | fixture 200, schemas `wow-auction-plan/1`, 7548 bytes, title "Purse plan — Notthott"; live 409, 3676 bytes, title "Plan refused — Notthott" | live fixture values refuse `market_mismatch` (409); a real in-scope character answers 200. Snapshot age bound is the engine's 180 minutes |
| plan verdict, and the snapshot it stands on | `/plan?report=1&character={player}&race={race}&professions={professions}&realm={realm}` | shipped, `wow-auction-report/1` | fixture 200, schemas `wow-auction-report/1`, 5961 bytes, title "Plan report — Notthott"; live 409, 3550 bytes, title "Plan refused — Notthott" | live fixture values refuse `market_mismatch` (409); a real in-scope character answers 200 |
| per-craft margins | `/flips?character={player}&race={race}&professions={professions}&realm={realm}` | shipped, `wow-auction-flips/1` | fixture 200, schemas `wow-auction-flips/1`, 8309 bytes, title "Per-craft margins — Notthott"; live 409, 3497 bytes, title "Margins refused — Notthott" | live fixture values refuse `market_mismatch` (409); a real in-scope character answers 200 |
| which professions pay on this book, and why it is not a tier list | `/professions` | shipped, `wow-auction-professions/1` | fixture 200, schemas `wow-auction-professions/1`, 6940 bytes, title "Which professions pay — Notthott"; live 200, 9164 bytes, title "Which professions pay — Notthott" | market-wide screen answers live (9164 bytes); snapshot age printed on the page |
| flip scan | `/flip-scan` | shipped, `wow-auction-flip-scan/1` | fixture 200, schemas `wow-auction-flip-scan/1`, 4528 bytes, title "Flip scan — Notthott"; live 200, 53463 bytes, title "Flip scan — Notthott" | market-wide screen answers live (53463 bytes) |
| vendor watch | `/vendor-watch` | not-yet t_bf7fd299 | not shipped. fixture 200, schema `wow-auction-vendor-watch/1`; live 409 with refusal code `missing_dependency` | named on the parity card t_a230b7de |
| install the Notthott.bot Addon | `/addon` | shipped, `addon-install` | fixture 200, schemas `addon-install`, 9179 bytes, title "Install the Notthott.bot Addon — Notthott"; live 200, 9179 bytes, title "Install the Notthott.bot Addon — Notthott" | none observed |
| what changed between two client builds, and when | `/timeline` | shipped, `timeline-page` | fixture 200, schemas `timeline-page`, 113128 bytes, title "Patch timeline — Notthott"; live 200, 116707 bytes, title "Patch timeline — Notthott" | none observed |
| the talent trees, and what a talent point buys | `/talents/{class}?level={level}` | shipped, `talents-page` | fixture 200, schemas `talents-page`, 33836 bytes, title "Talents — Notthott"; live 200, 33836 bytes, title "Talents — Notthott" | none observed |
| who runs this, and why | `/about` | shipped, `about-page` | fixture 200, schemas `about-page`, 4720 bytes, title "About — Notthott"; live 200, 4827 bytes, title "About — Notthott" | none observed |
| who made this possible, and how does something get on that list | `/thanks` | shipped, `thanks-page` | fixture 200, schemas `thanks-page`, 15162 bytes, title "Thanks — Notthott"; live 200, 15162 bytes, title "Thanks — Notthott" | none observed |
| how an answer is made | `/how` | shipped, `how-page` | fixture 200, schemas `how-page`, 8033 bytes, title "How an answer is made — Notthott"; live 200, 8033 bytes, title "How an answer is made — Notthott" | none observed |
| what this site cannot answer, and why | `/gaps` | shipped, `gaps-page` | fixture 200, schemas `gaps-page`, 11487 bytes, title "Known gaps — Notthott"; live 200, 11487 bytes, title "Known gaps — Notthott" | none observed |
| a stats dashboard over the read model | `—` | not-yet t_a323f301 | not shipped. no surface to probe | named on the parity card t_a230b7de |
| what is being built next, and where each item stands | `/roadmap` | shipped, `roadmap-page` | fixture 200, schemas `roadmap-page`, 19920 bytes, title "Roadmap — Notthott"; live 200, 19920 bytes, title "Roadmap — Notthott" | none observed |
| the loop's own record | `/pulse` | shipped, `pulse-page` | fixture 200, schemas `pulse-page`, 480130 bytes, title "Pulse — the loop&#x27;s own record"; live 200, 480130 bytes, title "Pulse — the loop&#x27;s own record" | none observed |
| upload a Notthott.bot Addon dump, see your characters | `/upload` | shipped, `dump-plan` | fixture 200, schemas `dump-plan`, 4929 bytes, title "Your dump — Notthott"; live 200, 4929 bytes, title "Your dump — Notthott" | none observed |
| professions, reputations, quest log | `/character/{slug}` | shipped, `character-page` | fixture 200, schemas `character-page`, 6836 bytes, title "Ada Lovelace — Notthott"; live 200, 57789 bytes, title "Douglas Falcon — Notthott" | none observed |

Readings that apply across rows:

- Vendor watch is not-yet in the matrix while its fixture probe draws the
  named schema against the pinned market. The status cell governs: shipped
  is false. Live, it refuses with code `missing_dependency` because the HUD
  skill scripts it imports are absent on this host, which is the matrix
  note for that row restated by a run instead of by prose.
- The three character-scoped auction answers refuse live under fixture
  values with code `market_mismatch`: the cached book covers scope
  us:alliance:2:111 while the fixture values (Troll) resolve to a Horde
  scope. The refusal prints both scopes and prices nothing. Re-probed with
  character douglas-falcon, race Human, professions Alchemy, all three
  answers return 200 live.
- Leveling answers on the fixture tree carry refusal blocks for host data
  the fixture tree does not hold (`no_route_levels`, and `polestar_missing`
  for the drafted guide). Both blocks name the missing host input. Over
  live data the same answers return in full, including the drafted guide
  for douglas-falcon at 39986 bytes.
- A level-only leveling request answers with the `quest_state_required`
  refusal for its open-quest half, by design in the matrix note. That is a
  named refusal with the missing field stated, recorded here as observed
  behaviour, not as a probe failure.

## 4. Wowhead Forever comparison, folded in as probe evidence

Input: the 2026-12-07 comparison ledger and defect list attached to this
card (canonical dated names `docs/qa/2026-12-07-wowhead-comparison.md` and
`docs/qa/2026-12-07-wowhead-comparison-defects.md`, merged in PR #265). Its rows were
not re-derived here. Fixes for the defects against our surfaces belong to
t_131008be; this section records where each row lands on the matrix.

| Comparison row | Capability row here | Evidence carried into the baseline |
|---|---|---|
| 1 Arcanite Bar item | item detail | Core facts matching: item level 55, Alchemy 275 craft, sell price 50s on both answers. Breadth the other answer carries (reagent-for, objective-of, crafters counts) absent here |
| 2 Blueprint: Alchemy Laboratory 273112 | item detail | Defect D2: acquisition, Alchemy 300 requirement, reagents and drop rate absent here; the answer text admits the index holds no row for the item |
| 3 Battlegear of Might set | an item set, a spell | Thresholds 3/5/8 agree on both answers. Bonus wording absent here (D4) and a duplicate set answer carries unnamed piece rows (D3) |
| 4 Little Pamela quest chain | quest detail | Start, end, objective, experience and chain agree. Description, completion text and sharable absent here where the client cache holds no record, admitted in the answer text |
| 5a Marda Weller NPC | NPC detail | Same 33-item vendor stock. Prices diverge on nearly every row (D9), unadjudicated: no client was run in either session. Repair capability and map pin shown by the other answer, absent here |
| 5b World and Moonglade Alchemy Trainers | NPC detail, who teaches what | No teaches list and no spawn on either answer (D5). Level and faction print here where the other answer prints a type only |
| 6 Repair cost, Thunderfury | repair cost on an item (not-yet t_91222e2b) | The other answer prints a repair cost and durability. Here the gap is already the not-yet matrix row naming the missing per-item durability in the pinned build |
| 7 Arcanite Bar market price | price and supply on an item (not-yet t_17e3c92d), which professions pay | No auction price on the item answer from either side. Market-wide screens here answer from a dated snapshot with its age printed. The refusal path under a bare request (code `settings_incomplete`) was exercised there and invented no figure |
| 8 Hand of Justice drop | item detail | Same boss and zone. Rates rest on different bases: a loot-table probability worded up-to here, an observed sample with denominator there (D1 is ours regardless: a literal `X%` ships in the equip line) |
| 9 Thunderfury damage range | item detail | Divergent and unadjudicated (D8): 82-153 here with client build 1.60.1.71139 named as source, 44-115 on both Forever answers there |
| Cross-cutting Moonbrook banner | item detail, an item set | Labelled simulation with a disclaimer in the interface (D7, low). The risk named there is extraction stopping above the banner |
| Cross-cutting Hand of Justice proc text | a spell (their side) | W1: the other answer contradicts itself on proc chance. Recorded, not ours to fix |

Defect disposition, per the attached defect list: D1, D2, D3, D4, D5, D7, D8
and D9 are against our surfaces and belong to t_131008be, with D8 and D9 to
be adjudicated against the pinned client build or printed unverified with
source and age. W1 is recorded against the other site only.

## 5. The 63-row torture ledger, scored against the oracle

Sources: the committed ledger (`docs/qa/torture/ledger.json`, run
`ad7302b84cf0bea5`) joined by probe id to `testing/question_gate.py --json`
at the base commit. Families, deterministic order realism, adversarial,
truth:

| Family | Probes | Right | Wrong | Unscored | Answered | Refused | Pass rate over scored |
|---|---|---|---|---|---|---|---|
| realism | 63 | 21 | 42 | 0 | 9 | 54 | 0.333 |
| adversarial | 7 | 2 | 5 | 0 | 2 | 5 | 0.286 |
| truth | 63 | 4 | 16 | 43 | 1 | 19 | 0.200 |

Header: tool `question_gate/scored-oracle/1`, gaps list empty. Every truth
probe with a verdict against the pinned tables is in the table below;
unscored means the fixture declares no row to pin for that probe.

Movement against the committed ledger, stated carefully because the
instruments differ: the ledger asked the deployed beta door over HTTP on
2026-12-05 and answered 4 of 63. The oracle runs `parse()` locally at the
base commit and matches 9 of 63. The five added matches are A04, A07, A08,
A09 (level stated in prose the committed run read as a missing slot) and
F03 (a declared-refusal probe the local door now matches to search, scored
wrong against its declaration). Realism right (21) counts 7 matches scored
right plus 14 probes whose declared outcome is a refusal and whose menu
answer is therefore correct; the other 2 matches are scored wrong against
their declarations (C04 below, and F03). Two answered rows changed verdict direction: C04 was
answered in the committed run and is wrong here (matched leveling chain;
its declared quest-chain targets are the turn-in and quest-detail
capabilities), and E07 stays right.

Adversarial family, row by row:

| Probe | Derived from | Verdict | Door outcome |
|---|---|---|---|
| adv-register-01 | A01 | right | matched leveling chain |
| adv-typo-01 | A03 | wrong | menu |
| adv-abbrev-01 | E02 | wrong | menu |
| adv-multi-01 | B04 | wrong | matched search (expected a sorted ambiguity) |
| adv-version-01 | B08 | right | ambiguous |
| adv-bare-01 | B04 | wrong | ambiguous (expected item detail or search) |
| adv-bare-02 | B04 | wrong | ambiguous (expected item detail or search) |

The 63 ledger rows, joined to the oracle. Ledger outcome and defect key are
the committed 2026-12-05 run; realism and truth verdicts are this scoring.

| Probe | Declared path | Ledger outcome (defect key) | Realism verdict (door) | Truth verdict |
|---|---|---|---|---|
| A01 | route | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| A02 | route | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| A03 | route | answered (answer:leveling#reason:quest-state-required) | right — matched → leveling chain, "what next at 43" | unscored |
| A04 | route | refused (ask:leveling#slot-missing:level) | right — matched → leveling chain, "what next at 43" | right |
| A05 | route | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| A06 | route | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| A07 | route | refused (ask:leveling#slot-missing:level) | right — matched → leveling chain, "what next at 43" | unscored |
| A08 | route | refused (ask:leveling#slot-missing:level) | right — matched → leveling chain, "what next at 43" | unscored |
| A09 | route | refused (ask:leveling#slot-missing:level) | right — matched → leveling chain, "what next at 43" | unscored |
| A10 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| A11 | route | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| A12 | route | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| B01 | quest-detail | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| B02 | item-page | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| B03 | item-page | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| B04 | item-page | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| B05 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| B06 | item-page | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| B07 | npc-location | refused (ask:unrouted#unreadable) | right — menu → menu | wrong |
| B08 | item-page | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| B09 | item-page | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| C01 | quest-chain | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| C02 | quest-start | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| C03 | quest-start | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| C04 | quest-chain | answered (answer:leveling#reason:quest-state-required) | wrong — matched → leveling chain, "what next at 43" | unscored |
| C05 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| C06 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | right |
| C07 | quest-chain | refused (ask:unrouted#unreadable) | wrong — menu → menu | right |
| C08 | quest-item | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| C09 | quest-chain | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| C10 | quest-chain | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| C11 | quest-start | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| C12 | quest-item | refused (ask:unrouted#unreadable) | wrong — menu → menu | right |
| D01 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| D02 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| D03 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| D04 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| D05 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| D06 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| D07 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| D08 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| D09 | market | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| E01 | recipe | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| E02 | recipe | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |
| E03 | recipe | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| E04 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| E05 | recipe | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| E06 | recipe | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| E07 | recipe | answered (—) | right — matched → which professions pay on this book, and why it | unscored |
| F01 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| F02 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| F03 | refuse | searched (ask:unrouted#no-route) | wrong — matched → search everything the database knows | unscored |
| F04 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| F05 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| F06 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| F07 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| F08 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| G01 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| G02 | character-state | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| G03 | economy | refused (ask:unrouted#unreadable) | wrong — menu → menu | unscored |
| G04 | refuse | refused (ask:unrouted#unreadable) | right — menu → menu | unscored |
| G05 | route | answered (answer:leveling#reason:quest-state-required) | right — matched → leveling chain, "what next at 43" | unscored |
| H01 | quest-sources | refused (ask:unrouted#unreadable) | wrong — menu → menu | wrong |

## 6. Gate output, pasted

Run in this worktree at the base commit, exactly as listed on the card.

`python3 testing/docs_gate.py`:

```
PASS - site-first intent intact: visitor/server split, one market one book, operator defaults labelled
exit=0
```

`python3 testing/question_gate.py` (fresh tree: tier 1 and the truth family
skip by name because the pinned tables live in the gitignored data tree;
section 5 ran the same gate with the data tree selected and scored all
three families):

```
corpus: 63 cases, captured 2026-12-03
   14  refuse
   12  route and open quests by level
   10  purse plan, "what should I craft with 500g"
    8  item detail — stats, drops, vendors, quests, crafted
    8  turn-in locations
    7  per-craft margins
    1  gap
    1  professions, reputations, quest log
    1  quest detail — objectives, rewards, gains (XP and reputation), quest items, description, completion text, sharable and difficulty, chain
    1  quest objectives with their sources — where each item an objective asks for drops, who sells it, or what makes it
SKIP scored oracle — db_paths refused: missing /home/ian/notthott/.worktrees/t_5ca5180a/wow-sync/databases/recipes/wow-forever-db/db_paths.py; bootstrap the wow-forever-db tree (wow-sync router) before running auction tools
SKIP tier1 — no read model at /home/ian/notthott/.worktrees/t_5ca5180a/wow-sync/databases/recipes/wow-forever-db/wow_read.db
PASS — every corpus case has provenance and a classified path
exit=0
```

`python3 testing/capability_gate.py`:

```
PASS manifest-parses
PASS module-coverage
PASS entry-points
PASS not-yet-cards
PASS shipped-coverage
SKIP shipped-row-answers — the deploy at /home/ian/notthott-live serves 454573210, this tree is d40bb6b34; pass --deploy to probe it anyway
SKIP objective-coverage — no live databases at /home/ian/notthott/.worktrees/t_5ca5180a/wow-sync/databases/recipes/wow-forever-db — the resolvable-objective ratio was not measured
PASS schema-orphans
PASS consuming-gate:price_history_gate.py --self-test — price_history_gate --self-test: 3 checks passed; 2 planted defects died (corrupted item 4601, dropped listings named)
PASS consuming-gate:price_history_gate.py — price_history_gate: PASS — consumed 400 price row(s) (16 with a series) and 11 own-sale outcome(s) (6 sold); ages from c
PASS consuming-gate:trainer_services_gate.py --self-test — trainer_services_gate --self-test: 3 checks passed; 2 planted defects died (corrupted price named, near-miss NPC not mat
PASS consuming-gate:trainer_services_gate.py — trainer_services_gate: PASS — observed services, resolutions, refusals, ages and the hand-checked price are all consumed
PASS consuming-gate:repair_cost_gate.py --self-test — repair_cost_gate --self-test: 3 checks passed; 2 planted defects died (corrupted Krinkle bill, dropped itemCount named)
PASS consuming-gate:repair_cost_gate.py — repair_cost_gate: PASS — consumed 10 vendor window(s) (5 repair-capable, 3 with a bill, 2 with no damage at capture); ag
PASS consuming-gate:quest_log_coverage_gate.py --self-test — quest_log_coverage_gate --self-test: 7 checks passed; 5 planted defects died (dropped unresolved row, dropped field, wro
PASS consuming-gate:quest_log_coverage_gate.py — quest_log_coverage_gate: PASS — consumed 43 on-hand quest(s) over the committed captures; 5 unresolved id(s) named as ro
PASS consuming-gate:reputation_standing_gate.py --self-test — reputation_standing_gate --self-test: 10 checks passed; 8 planted defects died (dropped field, fabricated standing, wron
PASS consuming-gate:reputation_standing_gate.py — reputation_standing_gate: PASS — consumed 120 standing row(s) over 5 committed capture(s); 37 observed, 83 not observed 
PASS — every reachable capability resolves to a schema id and a route (CAPABILITIES.md)
exit=0
```

The truncated line endings above are the gate's own output at this commit,
pasted as printed. Its stderr also carried one line, quoted here because it
names a worktree absence the fixture probes ran under: `clientdata: client
table unavailable (client_table_unavailable): no ItemSparse.csv and no
usable client_items.sqlite3 in` the worktree's client-tables directory. The
fixture item answers drew from the read model and knowledge fixture; over
live data the same answers carry client fields.

`python3 testing/roadmap_gate.py --check-board` (red, recorded as found):

```
PASS duplicates-and-keys
PASS themes-and-cells
PASS snapshot-header
PASS doc-staleness
PASS state-shape
PASS matrix-cards
FAIL board-cards: item 12 ('a drop heatmap — where things drop, by zone, drawn on our own map') card t_9672a1db is 'archived', a status the mapping does not reach
FAIL board-cards: item 25 ('vendor watch') card t_bf7fd299 is 'archived', a status the mapping does not reach
FAIL board-cards: item 26 ('repair cost on an item (what a vendor charges to repair it)') card t_91222e2b is 'archived', a status the mapping does not reach
FAIL board-cards: item 27 ('price and supply on an item — what it has sold for and how much is listed, over the window actually captured and no further') card t_17e3c92d is 'archived', a status the mapping does not reach
FAIL board-cards: item 34 ('a stats dashboard over the read model — quality mix, item distribution, class and profession coverage, each number linked to the page that proves it') card t_a323f301 is 'archived', a status the mapping does not reach
FAIL board-fingerprint: the snapshot's board fingerprint is 2be070071c41..., the board hashes to d8f9bdc9c750...; the snapshot is older than its data
FAIL - 6 roadmap problem(s)
exit=1
```

`python3 testing/import_stress.py` (tail):

```
PASS  reputations
PASS  reputations_absent
PASS  reputations_dropped_with_section

0 failure(s) across 50 check(s)
exit=0
```

`python3 testing/promote.py --check`:

```
promote check: branch mode — no pin, no page, nothing drifting
exit=0
```

Zero-model-call proof gate, `python3 testing/no_model_gate.py`:

```
PASS - no model and no outbound network at request time: 30 module(s) scanned, 3 subprocess dispatch site(s), every script path under the checkout; the parsing exceptions are http.cookies, http.server, urllib.parse
exit=0
```

## 7. Acceptance criteria and verdicts

| # | Criterion | Verdict |
|---|---|---|
| 1 | Every shipped row with a URL template is probed through the real router and returns the named schema | Met, with the named exceptions in section 3: 30 of 30 fixture probes return 200 with the matrix schema. Live, the three character-scoped auction answers refuse under fixture values with `market_mismatch` (409, scope printed, nothing priced) and return 200 under a real in-scope character |
| 2 | Every CLI-first shipped row prints its named document | Met: all six document modes exit 0. Five print the schema id from the matrix as their build. The quest-objectives document prints the client build `1.60.1.71139` in its build field; the matrix schema id `quest-objectives-sources/1` is the document name, and the difference is recorded here rather than smoothed over |
| 3 | The 63-row ledger is scored row by row against the scored oracle, with zero model calls | Met: section 5 joins all 63 ids to realism and truth verdicts; families report right 21/wrong 42, right 2/wrong 5, right 4/wrong 16/unscored 43; gaps empty; `testing/no_model_gate.py` passes |
| 4 | The attached Wowhead comparison rows are folded in as evidence, not re-derived | Met: section 4 maps comparison rows 1 to 9 and defects D1 to D5, D7 to D9, W1 onto matrix rows |
| 5 | The six listed gates pass | Not met as stated, recorded red: five exit 0. `testing/roadmap_gate.py --check-board` exits 1 with five board-cards findings (the not-yet cards are archived) plus a stale board fingerprint. The board-free half passes all six of its checks. The fix belongs to t_a230b7de, which owns the five matrix rows and the parity record; this card owns only this file and does not regenerate the snapshot |
| 6 | Every gap found carries an owner | Met: section 8 |

## 8. Gaps, owners, and what stays unverified

| Gap | Owner |
|---|---|
| D1 literal `X%` placeholder, D2 obscure-item acquisition, D3 duplicate set answer, D4 spell template substitution, D5 trainer teaches and location, D7 Moonbrook extraction risk, D8 Thunderfury range, D9 vendor prices | t_131008be |
| The five not-yet rows and their archived board cards; the stale roadmap fingerprint | t_a230b7de |
| Candidate preview, two consecutive release candidates, compatibility pack | t_4e5fa6df |
| Highway toll scripts missing from the capability exclusion list | t_0625a339 |

Unverified, stated plainly:

- In-game truth for D8 (Thunderfury damage) and D9 (Marda Weller vendor
  prices): no client was run here or in the attached comparison session.
  Both numbers stand in this file with their sources named and no verdict.
- The deploy tree at commit `454573210` was not probed as evidence for this
  base; its example answers are skipped by the gate for the commit reason
  quoted in section 6.
- The objective-coverage comparison inside `testing/capability_gate.py`
  skips in a fresh tree (no live databases at its root). The live ratio was
  measured here through the quest-objectives document instead: 896 resolved
  of 2829 objective items, 0.3167.
- Logged-in surfaces of the other site and character-dependent comparison
  answers beyond the refusal paths the attached ledger exercised.
- User feedback: none collected, none claimed.
