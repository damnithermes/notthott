# The torture plan: which questions, which oracle, and how often

This file decides what the loop asks, what counts as right, how the probe set
changes, and when the loop runs. The record it writes belongs to
[`LEDGER.md`](LEDGER.md); the keys belong to [`IDENTITY.md`](IDENTITY.md). What
neither of those decides is here: an oracle per family, a two-tier fixture, and
a cadence.

It is design only. No harness, no probe file, no edit to `testing/ask_eval.py`,
`testing/torture_probe.py`, `testing/refusal_census.py` or
`lab/chat/question-corpus/`. The commands and flags named below are what the
builder must make true.

## What is running today, measured

The loop is already running. Everything in this table was read today, so the
plan starts from what the loop measures rather than from what it might.

| Fact | Value | Read from |
|---|---|---|
| the trigger | *notthott torture tick*, `0 * * * *`, no-agent, `America/New_York` | `hermes cron list` |
| the probes | 63 verbatim questions in 7 domain families | `testing/fixtures/question-corpus/questions.json` |
| today's result | answered 4, refused 58, searched 1, crashed 0 | a run at 18:55 ET |
| wall time | 1.32 s for all 63 (21 ms per probe) | `/usr/bin/time` on that run |
| verdicts | 63 `unscored` | the same ledger |
| the parser tier beside it | 91 cases, 91 pass | `testing/ask_eval.py --strict`, exit 0 |
| the record | 4 defects, 62 sightings, schema 2 | `torture_probe.py --verify` |
| per-run evidence | `~/.hermes/cron/output/torture/receipt-<utc>.json`, `loop-receipt/1` | `last-receipt.json` |
| the alarm | `notthott-loop-watchdog.timer`, systemd user, every 10 min | the unit in `docs/qa/autonomy/systemd/` |

Two facts in that table are the problem this plan exists to fix.

`verdicts` is 63 `unscored`: nothing judges an answer, so `pass_rate` is 0 and
means "not measured", not "all wrong". And the four probes that did answer name
no entity of the expected kind inside the answer region, so the skeleton's one
mechanical correctness signal — the `EXPECTED_KIND` check — fires on none of
them. `A03`, `C04` and `G05` are leveling plans and `E07` is a professions page;
none of the four links an item, quest, NPC, spell or set from the answer region.

The loop therefore measures reach today. The families below are how rightness
becomes a number.

## Three families, one oracle each

A family is a claim about *why* a probe exists, and each claim gets exactly one
oracle. One score over all three hides the difference between a door that
answers and a door that is right: three probes can answer and one of them be
correct.

| Family | It asks | Its oracle | It catches |
|---|---|---|---|
| **realism** | the words a player actually typed, paragraph, typo and pleasantry intact | a person read the source and said *a player asked this*; the provenance is the URL, the date and the verbatim quote | reach: does the door get from a real register to a capability |
| **adversarial** | the same question, mangled: typo, dialect, abbreviation, two-intent line, wrong item name, two items sharing a short name | the base probe's `intent` and `expected`, inherited and declared in `derived_from` | brittleness: a parser or slot rule that survives only clean input |
| **truth** | a question whose answer is a fact in a table | a SQL query over the same client/server tables the page draws from | join, render, unit and staleness bugs on a page that answers |

### realism

The oracle is human attestation, and the fixture already carries it: every row
has a source URL, a capture date, a verbatim quote and a `quote_scope` saying
whether the text is a thread body or a title. `testing/question_gate.py` refuses
a case without them, so the oracle cannot decay into "somebody made this up".

The measurement it licenses is *reach*, and only reach. A realism probe passes
when the door produces an answer and the capability it resolved to is the one
the probe declares. That declaration has to be in the door's own vocabulary —
`leveling`, `item`, `quest`, `npc`, `search`, the `CAPABILITY_SLUGS` values in
`testing/torture_probe.py` — and not in the corpus's domain labels (`route`,
`item-source`, `economy`), which are a different axis; `family` keeps the domain
label and `expected.capability` carries the slug. A probe that compares a
corpus label to a door slug is comparing two vocabularies and will read `wrong`
for a reason nobody can fix.

When the door answers a different capability, the probe is `wrong` — mechanical,
no adjudication. A reviewer who thinks the door's reading was the better one
appeals by editing the probe's `expected` and `why` in the same pull request,
which puts the appeal in the diff. A tool that could be argued out of its
verdict in prose is a tool with no oracle.

The register question from `README.md` is settled here: the 63 verbatim quotes
are the realism tier, and they measure the prose-to-line gap (4 of 63 today).
A rewritten line — "what next at 43" from "I am unsure of where I can really go
to quest now…" — is a *different* family, and belongs in `probe/` as an
adversarial or truth probe with the base row named. Both registers get measured;
neither is folded into the other's rate.

### adversarial

The oracle is inherited. Every adversarial probe declares `derived_from` with
the `probe_key` of the base probe it perturbs, and copies that probe's `intent`
and `expected` unless the perturbation is *meant* to change the outcome — a
two-intent line may legitimately become `ambiguous`, a name that belongs to
another version may legitimately be refused. When `expected` differs from the
base, the probe's `why` must say why in one sentence. That check is mechanical:
a derived probe whose `expected` differs and whose `why` is empty is a corpus
error, not a finding.

Six perturbations, each with a live target from today's run:

| Perturbation | A line that shows it | What should happen |
|---|---|---|
| register and politeness | "sorry for stupid question, but where do i go at 33" | same intent as the base |
| typo and spacing | "wheres the lvl 40 mount guy" | same intent as the base |
| abbreviation | "LHH craft price", "T0.5 boss" | same intent as the base |
| multi-intent | "where does cruel barb drop and what is it worth" | `ambiguous`, sorted candidates |
| wrong item name | "quelserrar" (a raid quest and a dungeon quest share the name) | `ambiguous` or the version-correct page, declared |
| bare name, one kind | "cruel barb", "thunderfury" | resolves to item (or search), never a dead end |

The last row is a defect the loop already has evidence for. Probed today:
`cruel barb`, `thunderfury` and `quelserrar` all refuse with *"fits more than
one answer (item, quest)"*, and `the manor` refuses with *"Nothing here reads
…"*. A bare item name is the most ordinary thing a player types into a box, and
the door cannot answer it. That is an adversarial probe written before any
harness exists, which is the argument for the family.

What it cannot catch: a base probe with a wrong expectation passes its
perturbation. The inheritance is only as good as the base.

### truth

The oracle is a query over the tables the page draws from, resolved through
`db_paths.py`: `wow_forever.db` for items, drops, vendors and quests, the read
model for the FTS and chain projections, `db2_*` for client-side facts. It
catches a join that silently returns nothing, a vendor price rendered in the
wrong unit, a quality class written from the wrong column, an overlay that
disagrees with its base, a page drawn from a snapshot older than the row it
quotes.

What it cannot catch, stated once so nobody leans on it: **a wrong table**. If
both the page and the query read the same wrong table, the oracle agrees with
the bug. Which tier owns a field is `docs/data-precedence.md`'s decision, and
the truth oracle is not a substitute for it. Nor can it catch taste — "is dual
spec worth it at 55" has no row to compare against, and stays a refusal probe.

The identity problem, and its fallback. A truth verdict needs to know which row
the page drew. Item pages already say so: `/ask?q=item+19019` answers with
`data-item-id="289294"` and `data-quality="Legendary"` on the tooltip. Pages
that do not name their row are scored on the `<title>` plus the probe's
expected id, and that fallback is allowed only where the expected id is unique
in the title space — a probe that cannot state which row it drew is `unscored`,
never `right`.

The plan's one markup dependency: `data-entity="<kind>:<id>"` on the answer
region, beside the `data-reason` and `data-slot` that `t_48eb19ae` adds. The
closed reason set (`ASK_REASONS` in `wow-site/absence.py`) is on `main`; the
attribute on the answer region is not rendered yet, and the beta emits none
today, so a refusal's reason is still read from its sentence. Until
`data-entity` exists, the truth family runs on the two affordances that do
(`data-item-id` on an item page, the title on the rest), and every probe it
cannot identify is `unscored` with a `why`. That is a smaller truth family, not
a blind one.

## Oracle authority, and the rule that refuses to score

Forever has custom content. A Classic-era Wowhead comment or a Reddit thread is
evidence of *question shape* and nothing else: it says what players ask and in
what words. It is not evidence of what is true on this server, because the
server's tables differ from Classic's by design.

| Source | May supply | May never supply |
|---|---|---|
| a forum/Reddit/Wowhead quote | the question, its wording, a URL and a date | an expected answer |
| `docs/data-precedence.md` | which tier owns a field | a value |
| the client tables and the read model | an expected value, with its build | a question |
| a person | an intent, a `why`, an accepted refusal | a value it did not query |

The rule, and it is a rule rather than guidance: **a probe whose truth can only
be established outside Forever is not scored.** It is `unscored`, with a `why`
naming the external source, and it does not enter the corpus tier. It may live
in `probe/` and be counted in reach, because "the door refuses this question"
is a Forever fact even when the answer is not. `null` and `unscored` are never
a pass — the ledger already says so, and this plan does not weaken it.

Two corollaries:

- A question about layers, hotfixes, RMT policy or "why is this design bad" has
  no truth oracle and never will. Its correct outcome is a refusal that names
  what it cannot see. That is a *refusal* probe with an expected reason code,
  and it is scored by whether the reason survives, not by whether an answer
  appears.
- A page whose own claim is the only evidence for itself is unscored. The
  reading pass under `docs/qa/` judges a page against the record it claims to
  draw; the truth oracle judges it against the record, and a page that quotes
  itself is quoting the bug.

## Four outcomes, three verdicts, one table per run

Each probe produces one outcome (what the door did) and, when it answered, one
verdict (what the answer was worth). They are separate columns because
`answered` and `correct` are different facts.

| Outcome | What it means | Verdict it can carry |
|---|---|---|
| `answered` | an answer region rendered | `right`, `wrong`, `unscored` |
| `refused` | a notice, with the sentence or `data-reason` the site used | `right` when the probe expects a refusal, `wrong` when it expected an answer |
| `searched` | fell through to the search page, no answer and no refusal | `right` when the probe expects a search, `wrong` otherwise |
| `crashed` | a 5xx, a 404 page, or a body that is not the site | `wrong`, always |
| `skipped` | `status == 0`, the site did not answer at all | none: no sighting, no row, cadence untouched |

`searched` stays its own row. Folding it into `refused` would erase the
difference between a door that told a player why and a door that silently
handed them a search box, and the watchdog's baseline is computed on the four.
`skipped` is not an outcome; it is infrastructure, and an outage must never file
a defect against a page it never served.

A refusal counts as *with a reason* only when it names one: today the notice's
own words, and the `data-reason` code once the page renders it. A refusal that
says nothing is a defect of its own and, for a probe whose expected outcome is a
refusal, it means the refusal is no longer verifiable.

Two rates per run, both read from one pass over `results[]`, both printed per
family:

- `answer_rate = answered / probes`
- `pass_rate = right / probes`
- plus the raw counts, and `wrong` by family, which is the fix list

Printed once per complete run, one line per family, plus the delta against the
previous complete run of the same tier:

```
torture 2026-12-05T23:55:00Z  run 5f0c1a4e  tier corpus  served 2a5f85d  63 probes  1.3s
family        probes  answered  right  wrong  unscored  refused  searched  crashed   pass  answer
realism           63         4      0      0         4       58         1        0  0.000   0.063
adversarial        0         0      0      0         0        0         0        0      —       —
truth              0         0      0      0         0        0         0        0      —       —
all               63         4      0      0         4       58         1        0  0.000   0.063
vs 2026-12-05T21:01Z  pass +0.000  answer +0.000  new 0  regressed 0  verified 0
```

The table is the run's report. It is derived, not stored: see *Artifacts*.

## Two tiers, and a canary in each family

`testing/ask_eval.py` already covers the questions the site passes, so a probe
set that repeats them measures nothing new. The tiers split what a failure
means.

| Tier | Home | Growth | On failure |
|---|---|---|---|
| **corpus** | `testing/fixtures/question-corpus/questions.json` (the 63, unchanged) and `testing/fixtures/torture/corpus/probes.json` (new) | frozen; changes only by promotion or by an argued fixture edit | red: the run reports it, the watchdog names it, a card is opened from the row |
| **probe** | `testing/fixtures/torture/probe/candidates.json` (new) | rotating, capped at 40, oldest retired | scored and printed, never gated, never a card on its own |

Both tiers are asked by the same code and scored by the same oracles; the tier
is a field on the probe and on the run. A `probe`-tier run can sight a defect
and move a row to `regressed`; it cannot write `verified`, because a probe that
is not in the frozen set can hold no fix closed. That asymmetry is the whole
point of the split, and it is `LEDGER.md`'s closing rule. A run that would
verify is never `--limit`ed and never partial: either every corpus probe is
asked and every probe responds, or the run verifies nothing and moves nothing.

### Canaries: four rules across three families

A canary proves the detector still sees the branch its family depends on. It is
not a unit test and not a claim that the site is wrong; `docs/qa/autonomy/WATCHDOG.md`
§3 established the discipline after a first draft used the catch-all
`ask:unrouted#unreadable` key and `agy` refused it: a broken parser falls
through to the catch-all, so a canary keyed on it passes while the classifier is
blind.

| Family | Canary | Kind | What it pins | Fails as |
|---|---|---|---|---|
| realism | strip every realism probe for one domain family from a copy | fixture | the tier still covers its families; no silent zero becomes a rate | corpus refused, no run |
| adversarial | `what next` | branch | `ask:leveling#slot-missing:level` — only the slot parser produces it | `blind-detector` |
| adversarial | `zzqx canary 0000` | branch | `ask:multi#ambiguous` — only the ambiguity parser produces it | `blind-detector` |
| truth | `item 19019` | extraction | an id-bearing line answers with `data-item-id`; if extraction goes quiet every truth probe is `unscored` | `blind-detector` |

The two branch canaries (`what next`, `zzqx canary 0000`) are live in
`testing/loop_watchdog.py` today. The truth canary is new, and its line was
verified today: `/ask?q=item+19019` answers with `data-item-id="289294"` and
`data-quality="Legendary"`. The realism canary is a fixture rule rather than a
site probe, and `ask_eval.py --self-test`'s coverage canary is the shape to
copy: remove one family's only case and the corpus must refuse to load.

A canary that comes back *answered* where it expected a defect is
`canary-retired`, not blindness: the classifier moved and the canary must be
re-baselined. A watchdog that calls a legitimate fix blindness is muted within
a week, and it deserves to be.

### Promotion: probe to card to corpus

1. A probe fails in three consecutive complete runs, which at the nightly rung
   is three days. One run is a flake; three is a behaviour.
2. A person runs `--explain <defect_key>`, which prints the row and the probes
   that evidence it, and opens **one** card for the defect class.
3. The fix lands. The same pull request promotes each live probe that
   evidenced the row from `probe/candidates.json` into `corpus/probes.json`,
   with its `expected` and `oracle` filled in. Promotion is part of the fix,
   because a fix nobody re-asks is a fix nobody can close.
4. The next complete `corpus`-tier run asks the promoted probe, finds no
   sighting, and writes `verified`. The card closes on that `run_id`, per
   `LEDGER.md`.

An `accepted` refusal takes the same path with a different `expected`: it is
promoted so a copy edit that turns a considered refusal into a silent search
goes red. That is a regression the corpus can hold and the probe tier cannot.

## Probe identity

The probe key is the triple **query + intent + expected outcome**, stored as
data and never hashed. `probe_key` is the row's stable name inside its tier;
`question_hash` is `sha256(question)[:16]` and changes only when the quote is
reworded.

Three keys are easy to confuse, and confusing them is what filed sixteen issues
for one class in the census. They are distinct on purpose:

| Key | Names | Used for |
|---|---|---|
| the triple, stored on the probe | one question and what should come back | dedupe when a probe is re-added; the promotion check; `--explain` |
| `probe_key` | that probe's id inside its tier (`A04`, `probe-typo-07`) | the sighting, and the corpus row |
| `defect_key` | what the site did (`ask:leveling#slot-missing:level`) | the finding; the card |

A repeat failure is a new sighting on the same `defect_key`, deduped on
`(run_id, probe_key)`. It bumps `last_seen` and appends; it never opens a second
card. The 2026-12-05 run is the measurement: 63 probes, 4 defects, and one
behaviour behind 54 of them. A ledger keyed by the question would have filed 63
tickets for four behaviours.

A reworded probe keeps its `probe_key` and gets a new `question_hash`, so the
diff shows the rewording without becoming a new probe. A probe whose `expected`
changes is a different probe under the same key, which the promotion check
refuses: change the key or argue the expectation in the pull request body.

## Sources, and what each may supply

| Source | Supplies | Enters | Cap |
|---|---|---|---|
| `testing/fixtures/question-corpus/questions.json` | 63 verbatim realism probes with provenance | corpus, already there | frozen at 63 |
| `testing/fixtures/chat-intent-corpus/cases.json` | 91 parser-tier lines; a door probe may reuse a line but must assert something the parser tier cannot (outcome, route, entity) | adversarial, by derivation | 150 total |
| the named 404 stream from `t_57b8af23` — `wow-site/miss.py` writing a line the promoter reads, landing as `wow-learning/snapshot/misses.json`; not on `main` yet, so the source is the card, not the path | ids the tables hold that a page cannot serve; a seed for a truth probe | truth | 40 |
| forum, Reddit and Wowhead archives | question *shape* only, with URL and date; a new realism probe when it is a new family | realism, new rows | 10/week |
| a person watching a real ask fail | a line, an expected outcome, a `why` | any tier | 10/week |

Domain coverage for anything added from here stays stratified: no domain family
below 8 probes and none above 25, which is `lab/chat/question-corpus/README.md`
P1's budget, adopted. The 63 already frozen are what they are — `character` has
5 and `profession` 7 — and the corpus is not edited to make a budget look neat.

The 404s need one boundary. The learning ledger owns the *cause* of a miss —
`stale_read_model`, `recorded_source_gap`, a `dead` slug — and files the gap
issue. The torture ledger owns the *question* that hit it, on the `ask` surface,
where its `defect_key` can never collide with a `gap:<space>:<verdict>` key.
Neither store may claim the other's finding; a miss that is already recorded as
a gap seeds a probe, and the probe's defect is the door's behaviour, not the
page's absence.

## Cadence and host

Recurring work in this repo is cron, the board is for work, and the dispatcher
is native — so this loop is a cron job with no agent and no board read. A script
that polls the board to decide when to run would be a second dispatcher, which
is the thing `LEDGER.md` refuses.

**The trigger wakes every fifteen minutes and the ledger decides whether the
wake is a run.** One `next_due` read costs about 2 ms; a declined tick prints
one line and exits 0, which is the shape `hotfix_sweep.py --if-due` already
uses. Ninety-six declined ticks a day cost less than one run and make `burst`
free rather than a second schedule.

| Rung | Interval | Entered by | Left by |
|---|---|---|---|
| `burst` | 15 min | an operator, when a row is `fixed` and its verifying run is the next thing that should happen | the verifying run, which returns to whatever the standing rung was |
| `nightly` | 24 h | the standing rung, set once schema 3 lands | four consecutive clean runs, which promote it to `weekly` |
| `weekly` | 7 d | four consecutive complete nightly runs, no new defect class, no regression | any regression or new class, which returns it to `nightly` |

The loop starts at `nightly`. Nothing is `fixed` today — all four rows are
`new` — so `burst` has nothing to verify. `weekly` is a target, not a starting
state: it is earned after the probe set stops moving, which is what "the door is
stable and the corpus is frozen" means in practice.

Changing the rung is an operator act with a `cadence_since`, and the tool never
promotes itself because it found more defects. A complete run sets `next_due`
from its own `run_at`, so a host that was off self-heals on the next tick
instead of accumulating missed slots.

The alarm is the one piece that leaves cron. `notthott-loop-watchdog.timer` is a
systemd user timer with `Persistent=true`, out of band, because a dead gateway
must not also silence the alarm that a gateway job died. The torture job itself
stays in cron because it needs the gateway's delivery channel; only the watchdog
sits outside it.

Today's tick is hourly and has no due-stamp — its own header says so. Moving to
this design is `t_43231efe`'s `next_due` plus a change to the tick, and until
both land the hourly wake is the cadence. That is a measured statement, not a
proposal being smuggled in.

## Artifacts: three things, two homes, one source of numbers

| Artifact | Path | Lifecycle | Read by |
|---|---|---|---|
| the receipt | `~/.hermes/cron/output/torture/receipt-<utc>.json` and `last-receipt.json`, schema `loop-receipt/1` | written per run, never committed | the watchdog, `/pulse` |
| the ledger | `docs/qa/torture/ledger.json`, schema `torture-ledger/3` | rolling, committed, `yields` capped at 50 | `--verify`, cards, the README view block |
| the report | the table on stdout, and the numbers inside the README's `<!-- ledger:view -->` markers | derived per run, not a file | the owner |

There is no fourth file. A per-run report *file* would be a second copy of
numbers that already live in `yields`, and the first thing to drift. The table
is computed in one pass over `results[]` and the previous complete `yields` row,
so it cannot disagree with the ledger it prints from.

**Agreement needed before either side builds.** Three additions to the contract
in this card's thread, all of which belong to `t_43231efe`'s schema 3, not to a
new document:

1. `probe_family` on every result row, one of `realism`, `adversarial`, `truth`.
   The existing `family` field keeps its meaning — the seven domain families —
   so the two axes do not collide.
2. `yields[].probe_families` with the same per-family block the table prints,
   so a trend outlives the `yields` cap and an old run keeps its shape.
3. `served` on the run header and the receipt: the commit the beta was actually
   serving, read from `notthott-live/.served-commit`, with its timestamp.

The third is not cosmetic. A verifying run that does not name the build it
tested can record `verified` against a beta that never contained the fix — the
`c-stale-site` class proves the pin can move while the deploy is paused.
Without `served`, `LEDGER.md`'s closing rule has a hole the loop would fall
through quietly.

Until those land, the print derives its per-family tally from `results[]` and
the plan does not block on the schema. The receipt is written by the tick and
stays `loop-receipt/1`; `served` is added beside `base`, and the watchdog reads
`base` as it does today when `served` is absent.

## What is gated, and what is not

| Check | Where | Gates | Today |
|---|---|---|---|
| the ledger's own invariants, `--self-test` and `--verify` | `pipeline` | schema, identity, arithmetic, states | shipped |
| the realism corpus's provenance, `question_gate.py` | `pipeline` | a case with no source URL, date, quote or classified path | shipped |
| the corpus fixture: an oracle on every probe, a canary per family, no duplicate triple, no externally-truth-only probe in the corpus tier | `pipeline`, no network | the fixture, not the site | named here, built by the harness card |
| the parser tier, `ask_eval.py --strict` | `pipeline` | 91 cases, exact intent and slots | shipped, 91/91 |
| the served-build run of the corpus | the watchdog | a missing, stale or incomplete receipt | shipped |
| the rotating probe tier | nowhere | nothing; it is scored and printed | by design |

CI has no beta and no databases tree, so a served run cannot be a CI gate
without becoming a lie that skips. The fixture is gated statically; the run is
gated by the watchdog, which is the only thing that can tell a quiet loop from
a dead one. A `wrong` in the corpus tier is a finding, not a broken tree: the
run exits 10 with findings written — `SuccessExitStatus=10`, the convention
`hotfix_sweep.py` already uses — and the watchdog names it, but no build goes
red over an answer.

## Cost and runtime

Measured today, from the run above:

| Step | Per run | Basis |
|---|---|---|
| 63 realism probes, one GET each | 1.32 s | `/usr/bin/time` at 18:55 ET, LAN beta |
| each adversarial probe | ~21 ms | same door, same shape |
| each truth probe, one SQL query | ~1 ms | 196 KB committed read model |
| judging | 0 | deterministic string, route and row comparison |
| model calls | **0** | no model in the run, the judge or the promotion |

Extrapolating from 21 ms a probe, a 150-probe corpus is about 3.2 s of requests
plus under a second of judging, and a 30-truth-probe run stays under 5 s. A
nightly rung costs roughly 35 s of host time a week and no tokens. A declined
tick costs about 2 ms.

The expensive part of this loop is authoring probes, not running them: about 15
minutes each, because a probe needs a source, an expected outcome and an argued
`why`, and the promotion pull request is the only commit it produces. Ten a week
is the budget, and that is the real cost of the loop.

## What this binds, and what it does not

This plan binds the harness builder to: three families with the oracles above,
four outcomes plus `skipped`, the printed table, two tiers with the named paths,
four canaries, the triple as the probe key, the promotion path, a fifteen-minute
wake with a ledger-owned cadence, and `served` on every verifying run.

It does not build the harness, write a probe, touch `ask_eval.py`,
`refusal_census.py`, `torture_probe.py` or `lab/chat/question-corpus/`, or
change CI. Promoting findings into cards stays with the fix pipeline, which is
the companion card's job.

Two things here can be wrong, and both are checkable later rather than argued
now. A corpus whose declared `intent` is a bad reading produces `wrong` verdicts
that are the fixture's fault; the appeal is a fixture edit in the diff, and the
count of fixture appeals per month is the measure of whether the oracle is any
good. And the truth oracle cannot outvote a wrong table, so a page that is
consistently wrong in the same direction as its source query will read `right` —
`docs/data-precedence.md` remains the authority for which tier owns a field, and
this loop does not replace it.
