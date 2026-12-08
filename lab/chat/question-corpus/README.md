# The question corpus — what players actually ask, and what that means for testing Notthott

Captured 2026-12-03. Raw data for the numbers below lives in `questions.json`
beside this file: 62 questions, each with its source URL, the verbatim quote,
the family it belongs to, the intent and slots it implies, and the path an
answer would have to travel.

Since 2026-12-07 the corpus also grows from the operator's own sessions:
`testing/corpus_intake.py` mines question-shaped user lines weekly into
`candidates.jsonl` beside this file, and a reviewed batch promotes the keepers
into the fixture (first batch: I01–I09, 9 of 39 candidates, 2026-W50). Those
rows carry the session id as provenance instead of a URL. The analysis below
still describes the original 62; the family counts there are a point-in-time
sample, not a live census.

## Why this exists

Notthott answers questions. The only way to know whether it does that well is
to know which questions people ask, in the words they use. This corpus is those
words, mined rather than imagined, so the test suite is not a test of what we
felt like building.

## Where it came from

| Source | How | Yield |
|---|---|---|
| Blizzard forums, US + EU | 26 search queries through the Discourse JSON API, filtered to the Forever discussion category (347) | 224 candidate threads, 180 fetched, 75 in-category, 24 kept |
| Reddit | public search over `r/wowforever`, `r/wow`, `r/classicwow` | 24 kept |
| Wowhead Forever | quest and item pages, comments section (35-146 comments per page) | 8 kept |
| Guides | conquestcapped, mobalytics | 2 kept |
| YouTube | leveling, professions, dungeon explainers | 4 kept |

Caveats, stated so nobody over-reads it:

- Reddit's own search was rate-limited partway through; the Reddit sample is
  smaller than the forums sample and skews to the last eight weeks.
- Wowhead comments were read through page extracts, not a full crawl. Eight
  pages is a sample of a sample.
- Discord is where a lot of this conversation actually happens. It is not in
  here, and it is the obvious next seam.
- One quote (`B08`) is a page observation rather than a spoken sentence: the
  fact is a table on the page. Ten quotes are thread or video titles rather
  than body text; `quote_scope` marks which is which.

## The seven families

Counts are from the 62. The examples are verbatim, with links in the JSON.

### 1. "Where do I go next?" — 12

The single loudest family, and the one where the answer is only correct with
constraints attached: level, faction, and what the character has already done.

> "I am unsure of where I can really go to quest now that I am in that ball
> park. Alliance since that might matter. I tried STV but it was slam full so
> couldnt really tag anything, so taking advice on where else to go."
> — forum, "Where do I go at 33/34 to quest?"

> "I am a Dwarven Hunter, i just cleared all quests in Dun Morogh and Loch
> Modan, but where do i go now? Wetlands? Sorry for stupid question"
> — r/wowforever, "Where do i go after Loch Modan?"

> "Where am I supposed to quest as Alliance at 49?"
> — r/wowforever, "Stuck at 49 no clue where to go"

Two things to notice. Players volunteer their class and race even when only
faction matters, because they do not know what matters. And the constraint is
sometimes social, not mechanical: STV being full is a real reason to want a
different answer, and no database row says that.

### 2. Quest start, turn-in, prerequisite, chain — 12

Includes the sharpest data bug in the game's own presentation: the quest's
zone is where it is *granted*, not where it ends.

> "I couldn't speak to him without first speaking to 'Angelas Moonbreeze' and
> picking up the quest 'The Sunken Temple' first."
> — Wowhead, Into the Depths comment

> "Rogue Trainers in the Undercity are not giving me the letter after selecting
> 'May I have it' but Shenthul in Orgrimmar did for some odd reason."
> — Wowhead, The Manor, Ravenholdt comment (reply: "For alliance it's Mathias Shaw")

> "Bit stuck. Unable to complete the Work Well Done quest chain."
> — forum, "Work Well Done quest chain bugged?"

### 3. Item sources — 9

Drops, vendors, crafted, quest rewards, drop chance. This is the family the
shipped database already covers best, and the family where question phrasing
hurts most (see the measurement below).

> "In order to craft a Sewing Machine, you need the Blueprint: Sewing Machine
> dropping at 3% on f**king Vectus (yes, the 0.5 gated boss...)"
> — r/wowforever, "The state of end game crafting"

> "Does this quest give steamwheedle cartel rep?"
> — Wowhead, Into the Depths comment

### 4. Gold and "is it worth it" — 9

> "Im a lvl 55 disc/holy priest with about 215 gold to my name. Is it worth it
> at this level to get dual spec...?"
> — forum, "Is dual spec it worth it at this point?"

> "So before unlocking Transmute: Arcanite. Someone told me the CD sold for
> 25g. ... Has the price dropped that much? or are people trying to scam me?"
> — forum, "Has the price dropped that much?"

Note what makes this hard: the thing being priced is a cooldown service, not an
item on the auction house. And "worth it" is a decision, not a fact.

### 5. Professions and recipes — 7

> "I found my first customer who wanted a LHH (Lionheart Helm) craft."
> — r/wowforever, "Lionheart Helm and Master Forge, campfire woes"

> "I leveled my mage's enchanting to 130 and sent all my crates there so I could
> learn the formula, and then the item is BoP?"
> — forum, "BoP for Tenets of the Silver Hand?!"

Abbreviations are load-bearing: LHH, T0.5, BoP, BS, "the 0.5 gated boss".

### 6. Server state, mechanics and policy — 8 (all refusals)

> "If you switch layers during the escort, the quest fails."
> — Wowhead, Tooga's Quest comment

> "Do respec costs Drop weekly?" — forum

> "How do I safely give my friend gold for the mount?" — r/wowforever

Layering, hotfixes, respec pricing, pet leveling, RMT policy, "why is dungeon
spam bad". None of this is in a database, and the correct answer is a refusal
that names what it cannot see — not a guess dressed as data.

### 7. Character-specific — 5

> "I have several Alts so that one can help another, back and forth."
> — forum, on BoP crafted gear

Anything phrased "my professions", "my quest log", "what's next for me" needs
state. The state contract covers it only when a dump was imported; the armory
has no quest log, and the site must say so rather than show an empty list.

## What this says about today's site

Measured against the running server, not assumed:

| Query as typed | Result |
|---|---|
| `thunderfury` | 4 results |
| `cruel barb` | 1 result |
| `where does cruel barb drop` | **0 results** |
| `where do i go at 33` | **0 results** |
| `turn in` | **0 results** |

Search is exact-name FTS. Real questions are not names. Every route in the
matrix below therefore starts with the same step: reduce the sentence to an
entity or an intent.

Where those 62 answers would have to come from today:

| Path | Cases | Status |
|---|---|---|
| Must refuse (state, policy, design) | 14 | needs a refusal path, not a data path |
| Leveling / route / chain (`t_33a40b9a`) | 22 | `not-yet` |
| Market / purse / recipe (`t_3ab11394`, `t_dded53ac`) | 17 | `not-yet` |
| Item page (search + drops/vendors) | 6 | shipped, but only reachable by name |
| NPC spawn / quest detail | 2 | search rows only; no quest or NPC page exists |
| Character state | 1 | shipped for imported folders |

So roughly a tenth of observed demand is reachable today, a third is a
capability already carded, and a fifth is a refusal test waiting to be written.
That ratio is the argument for building the eval before building more surface.

## Trap classes worth encoding once

These recur across sources and are the difference between a suite that tests
the DB and one that tests the product.

1. **Constraint swamping.** The question carries level, faction, class, race, or
   "what I've already done". Drop the constraint and the answer is wrong for
   that player while looking perfectly plausible.
2. **Boundary levels.** 33/34, 49, 50, 59/60. Off-by-one at a zone or quest
   bracket changes the answer.
3. **Version duplication.** Quel'Serrar has a raid quest and a dungeon quest
   with the same name; Thunderfury has a `DEPRECATED` twin in the item table.
4. **Cross-version contamination.** "I'm seeing this is a SoD thing" — players
   import expectations from Classic, SoD, retail, and private servers. The
   corpus must include questions whose right answer is "not in Forever".
5. **Abbreviation and register.** LHH, T0.5, BoP, "wheres the lvl 40 mount guy",
   "Sorry for stupid question". Neither politeness nor typos carry meaning.
6. **State the data cannot see.** Layers, hotfixes, bans, RMT, drop-rate
   philosophy. Must refuse, and must refuse specifically.
7. **Staleness.** Armory capture vs import time; a plan built on a week-old
   snapshot must say so. The corpus has mount-gold forecasts that make this
   visible.
8. **Recommendation vs lookup.** "Must do quest chains" and "is dual spec worth
   it" want judgement. The bot can present candidates and margins; it cannot
   have taste.

## Recommended pathways

### P1 — Make the corpus a fixture, not a document

`testing/fixtures/question-corpus/questions.json`, same pattern as
`turnin-traps` and `quest-pack-canary`. Each case keeps its URL and quote so a
reviewer can check the ground truth without trusting the test author. Growth
budget: 100-150 cases, stratified by family, no family below 8 and none above
25. Beyond that it stops being a suite and becomes a crawl.

Gate: a case with no source URL, no quote, or no expected path fails.

### P2 — Two tiers, because they fail differently

- **Tier 1, retrieval (works today).** Question text → does the right entity
  come back in the top 3? This is where the three zero-result queries above
  become a measurable before/after.
- **Tier 2, intent (phase 3).** Question text → exact `(intent, slots)`, then a
  document with the expected schema id. Follow-ups are slot overrides
  ("and with 50g?"), so each case can carry one follow-up.

Both tiers assert documents and exit codes, never prose. That matches how the
rest of the repo already proves things.

### P3 — Fix the sentence-to-entity step first

Cheapest real win, and it is measurable on day one. A normaliser that strips
question scaffolding ("where does X drop", "how do I get to X", "what level for
X") before FTS takes `where does cruel barb drop` from 0 to 1. Score it on the
corpus: percent of Tier-1 cases whose entity lands in the top 3. That number is
the site's efficacy headline until the intent layer exists.

Do not reach for embeddings to do this. The closed domain and the abbreviation
list do the work; `lab/chat/DESIGN.md` already argued the same and cut T3.

### P4 — Build the refusal set with the same care as the answer set

Fourteen of 62 cases want a refusal. Today "no results" is the only refusal
shape. The suite should assert that a layer question, an RMT question and a
"why is this design bad" question each get a refusal that names the reason and
offers the nearest real capability (item search, character page, freshness
notice). A silent empty page is a failure even when the database is right.

### P5 — Re-mine on a schedule, triage hard

Quarterly, rerun the forum search and pull the top 30 new question-shaped
threads; add a case only if it is (a) a real player, (b) answerable or
must-refuse, and (c) not already represented by a family. Everything else gets
a one-line note in the changelog and no case. Otherwise the corpus inflates and
stops discriminating.

### Scoring, measured: the oracle lives in `testing/question_gate.py`

The scored oracle runs with the corpus gate, zero model calls:

```bash
python3 testing/question_gate.py --self-test   # 12 checks: one planted-defect canary per family
python3 testing/question_gate.py               # per-family pass/fail over the 63
python3 testing/question_gate.py --json        # header carries source + data ages
```

Three probe families, one oracle each (the contract is `docs/qa/torture/PLAN.md`):

- **realism** — the 63 verbatim quotes. The oracle is the attestation the
  fixture carries (URL, date, verbatim quote); the verdict is reach with the
  declared capability, graded through `wow-site/ask.py` parse() run locally.
- **adversarial** — seven mangled lines declared in the gate (register, typo,
  abbreviation, multi-intent, version-duplicate name, bare name), each
  inheriting its base probe's expectation; a differing expectation must carry
  its `why`.
- **truth** — graded by SQL over the pinned tables through `db_paths.py`. A
  fact the tables hold expects an answer; a fact Forever does not have expects
  a refusal, and that refusal scores right (the WORKFLOW §2 scope ruling). A
  slot that pins no row is `unscored` with the reason named — never a pass.

First measured run (2026-12-07, KB at `wow_forever.db` 2026-12-04, read model
2026-12-06): realism 21/63 right (0.333), adversarial 2/7 (0.286), truth 4/20
scored (0.200), 43 truth probes unscored with a named why. The wrongs are the
fix list, not a broken tree: the door refuses 16 questions whose facts sit in
the tables (B02's Vectus source, B04, B08, E02, H01 among them), the bare-name
and typo adversarial lines die, and C01's declared prerequisite (The Sunken
Temple) disagrees with the chain projection (`r_quest_detail.pre` holds The
Stone Circle) — a fixture appeal to argue in a diff, per the plan. A probe that
cannot be scored is a finding with a card, never a deletion; a blinded oracle
(empty tables, missing `db_paths`) refuses by name and scores nothing.

## First three moves

1. Land `questions.json` as a fixture and a `testing/question_gate.py` that
   only checks the fixture's own integrity (provenance, family counts, schema).
2. Add the Tier-1 harness over the running search and record today's baseline.
   It will be low, and that is the point of a baseline.
3. Build the normaliser and re-run. Publish the delta, not the absolute score.
