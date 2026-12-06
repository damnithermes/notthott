# The torture ledger: where a finding lives, and when it closes

`docs/qa/torture/ledger.json` is the record of what the ask door does to real
player questions. One row per defect, every row carrying its own dated history,
and one card per row that a worker can finish. A row is not a bug report and the
ledger is not a dashboard: it is the file a fix has to satisfy before its card is
allowed to close.

The mechanics of the two keys, the classifier and the fold are in
[`IDENTITY.md`](IDENTITY.md). What the probes are, which families they belong to
and what oracle decides "right" is `PLAN.md`, owned by `t_002bfa93`. This file
decides where the ledger lives, who may move a row, how a finding becomes a card,
and what turns red when the record and the site disagree.

## The failure this exists to stop

A fixed failure comes back and nobody notices, because the only evidence of the
fix was a card that closed. The card said done, the site said nothing, and the
next reader trusts the card. `docs/qa/autonomy/CEILING.md` already records the
same shape of defect from the other direction: a false green in a verifying run,
a gate that passed because it compared the wrong thing.

The second failure is volume. A repeating failure filed as a new item every time
it reappears buries the one fix that would end it. The loop card (`t_002bfa93`)
records sixteen issues the census filed for one class of failure, which is what a
per-instance backlog costs.

## The home: a tracked file, against two live alternatives

| Candidate | What it is good at | Why it loses |
|---|---|---|
| `docs/qa/torture/ledger.json`, tracked, plus a human view | diffable, gateable with no network, survives a board wipe, readable by cron with no credentials | a JSON file is not pleasant to read, so it needs the view beside it |
| GitHub issues | threads, notifications, a public record | two states only, not in the diff, needs `gh` auth, and one issue per instance is the cost above |
| The kanban board | the work item, the dispatcher, the attempt history | a database outside the repository, so a PR cannot show a row change and a review cannot diff it; a wipe loses the facts; the board already has a state machine over the same defects |

An issue has two states, open and closed, so it cannot express `fixed` and not
yet `verified`, which is the distinction this whole document exists to make. Its
state is not in the diff a reviewer reads. Filing one needs `gh` auth in the
runner, and the census has already shown what one issue per instance costs.

The board is a SQLite database outside the repository (`~/.hermes/kanban.db`), so
a pull request cannot show a row change and a review cannot diff it. A card
carries a status rather than dated sightings, a wipe or a prune loses the facts
along with the work, and the board's own `ready`/`running`/`review`/`done`/
`blocked` would be a second state machine describing the same defect.

There is a fourth option, already used once in this repo: state in
`~/.hermes/state/` (that is where `testing/census.py` keeps its fingerprints).
It is right for a dedupe cache whose only reader is the next run of the same
script. It is wrong here, because the owner has to be able to answer "what is
still broken" from a fresh clone, and a reviewer has to see the change.

The file won, and it is not a proposal: `testing/torture_probe.py` writes it
today (PRs #117, #118, #120), `--verify` reads it, and the `pipeline` check runs
that gate on every pull request. This card does not move it.

What that choice costs, stated plainly: the ledger can only be as current as the
last committed run, so an uncommitted run is not evidence; and the file grows, so
`yields` is capped at the last 50 runs and the rows it drops are history, not
facts (see the gate below for what may never be dropped).

### The three stores that already exist

One finding store per subject, or the same defect gets fixed twice:

| Store | Its subject | Who acts on it |
|---|---|---|
| `testing/census.py` (`~/.hermes/state/notthott-census.json`) | the live host: routes answering, fresh snapshots, link resolution | it files an issue and at most three cards a day; it never dispatches, promotes or completes |
| `testing/refusal_census.py` | a route that refuses and the pages that should say so | a gate; a finding exits 1 |
| `docs/qa/torture/ledger.json` | what the ask door does to a player's question | a card, opened by a person from a row (below) |

`wow-learning`'s gap ledger is a fourth thing and not a competitor: it records
what the data does not cover, not what the site does wrong with the data it has.

The ledger is also the machine record rather than a rendered one, so a page that
shows the loop reads this file instead of keeping its own copy. `t_d719d13e` is
the card for that grid.

## Identity: one row per defect, one sighting per probe

A probe and a defect are different objects, and the ledger keeps a key for each.
The full grammar is `IDENTITY.md`; this is the part the row depends on.

| Key | Names | Joins on it | Changes when |
|---|---|---|---|
| `probe_key` | the question, by corpus `id` (`A04`) | nothing, it is the row's own name | never, for that row |
| `question_hash` | the wording actually asked, `sha256(question)[:16]` | nothing | the quote is reworded |
| `intent` and the expected outcome | what the asker meant and what should have come back | nothing | the corpus row is re-read, which the hash already shows |
| `defect_key` | what the site did: `ask:leveling#slot-missing:level` | the finding: every run that evidences it | the site's behaviour changes |
| `(run_id, probe_key)` | one sighting | dedupe inside a row | a new run asks the same probe |

`refusal_census.py` is being taught the same discipline in `t_0b3cda9b`: group by
class, file one issue per class under the key `census:<case>:<class>`, list every
instance in the body, and update on the second run instead of filing again. The
torture ledger does that with different nouns. `defect_key` is the class, a
sighting is the instance, and the second run bumps `last_seen` and appends a
sighting instead of writing a second row.

That is why the row is keyed by the defect and not by the question, and the
2026-12-05 run is the measurement: 63 probes produced 4 defects, because 58
refusals are two behaviours (`ask:unrouted#unreadable`, 54 sightings, and
`ask:leveling#slot-missing:level`, 4). Keyed by query, intent and expected
outcome, the same run is 63 rows, and the one fix that ends 54 of them looks like
54 tickets.

The triple still has a job. "Query + intent + expected outcome" is the probe's
identity, and it is stored on every result row so a finding can be reproduced
without the site: the question that was asked, the intent it should have hit, and
what should have come back with the oracle that says so. It names the instance.
It does not become the row.

So there are two stable keys and this document names both: the probe key (query +
intent + expected outcome, carried by `probe_key` and `question_hash`) and the
finding key (`defect_key`). A repeat sighting is deduped on the probe and counted
on the finding, which is the census's `census:<case>:<class>` pair under different
names.

## The record

Schema `torture-ledger/3`. The committed ledger walks from schema 2 to 3 in
`t_43231efe`, which also implements every assertion in the gate table near the
end; `--migrate` is the only path that changes a schema-2 file, and it does so
without asking the site anything.

```json
{
  "schema": "torture-ledger/3",
  "corpus": {"path": "testing/fixtures/question-corpus/questions.json", "sha256": "…"},
  "run_at": "2026-12-05T21:01:48+00:00",
  "run_id": "ad7302b84cf0bea5",
  "tier": "corpus",
  "complete": true,
  "base": "http://10.0.1.104:8080",
  "probes": 63,
  "outcomes": {"answered": 4, "refused": 58, "searched": 1, "crashed": 0},
  "verdicts": {"right": 0, "wrong": 0, "unscored": 4},
  "answer_rate": 0.063,
  "pass_rate": 0.0,
  "cadence": "burst",
  "cadence_since": "2026-12-05T20:40:00+00:00",
  "next_due": "2026-12-05T21:16:48+00:00",
  "carried_in": ["answer:leveling#reason:quest-state-required",
                 "ask:leveling#slot-missing:level",
                 "ask:unrouted#no-route",
                 "ask:unrouted#unreadable"],
  "results": [ … ],
  "defects": [ … ],
  "retired": [ … ],
  "yields": [ … ]
}
```

`corpus` is an object rather than a path because a reworded or reordered corpus
changes every measurement after it, and the sha256 is what makes that visible in
the same diff.

### A defect row

```json
{
  "defect_key": "ask:leveling#slot-missing:level",
  "surface": "ask", "subject": "leveling", "symptom": "slot-missing", "facet": "level",
  "tier": "corpus",
  "state": "carded",
  "first_seen": "2026-12-05T21:01:48+00:00",
  "last_seen": "2026-12-05T21:01:48+00:00",
  "since": "2026-12-05T21:14:03+00:00",
  "card": "t_9f2c1a",
  "fix": null,
  "sightings": [
    {"run_id": "ad7302b84cf0bea5", "run_at": "2026-12-05T21:01:48+00:00", "probe_key": "A04"}
  ],
  "transitions": [
    {"from": "new", "to": "carded", "at": "2026-12-05T21:14:03+00:00",
     "by": "operator", "run_id": null, "reopen": false,
     "why": "the door names the capability and drops the slot it needs"}
  ]
}
```

`since` is when the current state began, which is what lets the gate tell a fix
that landed last night from one that has survived three complete runs. `fix`
holds `{commit, at}` from the run that reported it landed. `by` on a transition
is the owner, machine-readable, because the gate has to refuse a `verified` that
no run earned.

A key that a key-grammar change replaces is retired, never deleted:

```json
{"defect_key": "ask:unreadable", "at": "2026-12-06T02:00:00+00:00", "by": "operator",
 "why": "the surface/subject grammar replaced a bare symptom key",
 "superseded_by": "ask:unrouted#unreadable"}
```

That is the whole point of `retired`: `defects` plus `retired` is a set that only
grows, so a missing row is a gate failure rather than a quiet improvement.

### A result row

```json
{
  "probe_key": "A04",
  "question_hash": "9a1c0f2be7d35541",
  "family": "leveling",
  "intent": "leveling",
  "question": "what next at 43",
  "status": 200,
  "outcome": "refused",
  "verdict": null,
  "expected": null,
  "oracle": null,
  "got": {"route": "Ask — Notthott",
          "detail": "That reads as leveling chain, \"what next at 43\", but it needs Level."},
  "defect_keys": ["ask:leveling#slot-missing:level"]
}
```

`outcome` is what the door did, and it is always one of `answered`, `refused`,
`searched` or `crashed`. `verdict` is what the answer was worth: `right`,
`wrong`, `unscored` when the probe answered and no oracle has judged it, or
`null` when the probe did not answer at all and there is nothing to judge. That
last distinction is what keeps `unscored` from meaning "refused".

Neither null nor `unscored` is a pass. The committed run answered 4 of 63 and
scored none of those four, so `answer_rate` is 0.063 and `pass_rate` is 0.
`expected` and `oracle` are null until the scoring work lands; null there is
`unscored` on an answered probe, never agreement.

The verdict vocabulary is `right`, `wrong` and `unscored`, and the three counts
sum to `outcomes.answered`, not to `probes`. The classifier already names a finer
wrongness (`wrong-kind` today); the count stays `wrong` and the finer label moves
to the result row as `verdict_detail`, so a better classifier adds detail instead
of a new column.

### Two rates, because one lies

`answer_rate` is answered over probes. `pass_rate` is answered-and-right over
probes. The committed baseline (4 of 63 answered) is an `answer_rate`, and saying
so is what stops a scoring change from looking like an improvement: the day the
verdicts arrive, `pass_rate` will start at or below 0.063 without the door having
changed at all. The schema-2 field already called `pass_rate` holds this number
(the tool prints it as `answered rate`), so schema 3 renames the field and keeps
the value.

### The per-run record: `yields`

One row per run, which is the whole trend:

```json
{
  "run_at": "2026-12-05T21:01:48+00:00",
  "run_id": "ad7302b84cf0bea5",
  "complete": true,
  "tier": "corpus",
  "probes": 63,
  "outcomes": {"answered": 4, "refused": 58, "searched": 1, "crashed": 0},
  "verdicts": {"right": 0, "wrong": 0, "unscored": 4},
  "families": {
    "route": {"probes": 12, "answered": 1, "refused": 10, "searched": 1, "crashed": 0,
              "right": 0, "wrong": 0, "unscored": 1},
    "item-source": {"probes": 10, "answered": 0, "refused": 10, "searched": 0, "crashed": 0,
                    "right": 0, "wrong": 0, "unscored": 0}
  },
  "answer_rate": 0.063,
  "pass_rate": 0.0,
  "new_classes": 4,
  "new_keys": ["answer:leveling#reason:quest-state-required",
               "ask:leveling#slot-missing:level",
               "ask:unrouted#no-route",
               "ask:unrouted#unreadable"],
  "regressed": 0,
  "verified": 0,
  "orphaned": 0
}
```

Two of the seven families are shown, as the shape of the block. The committed run
records the family totals (`route` 1 of 12 answered, `item-source` 0 of 10) and
the per-family split is what the field adds.

Answered, refused, searched and crashed are per family, per run, in one row, with
the three verdict counts under the answered ones. So "are we better than last
week, and where" is a read of `yields` with no other input. `outcomes` keeps the
honest four-way answer count (the door did something, or it did not); `verdicts`
says whether what came back was true, and sums to `answered`. A run whose
verdicts are all `unscored` reports that, rather than folding `unscored` into
`refused` and calling the arithmetic a trend.

`yields` is capped at 50 rows. The cap drops old trend rows, never a defect row.

## States and owners

```
            fix lands                a complete corpus run passes
 new ──► carded ──► fixed ────────────────────────────────► verified
   ▲        │                                                  │
   │        └── card withdrawn ──► new                         │ any run sights it
   │                                                           ▼
   └───────────────────────────────────────────────────── regressed
                                                  (reopen the same card, then
                                                   verify on the next complete run)

 accepted   a person, from any state. Sightings are recorded and never move it.
 orphaned   a complete run where no probe for this defect is left in the corpus.
            A probe returning to the corpus makes it `regressed` if a card owns
            it, else `new`. Its old rows stay as history.
```

| Transition | Owner | Rule | What the tool writes |
|---|---|---|---|
| `new → carded` | a person, with a card id | the card owns the fix and its body is built from the row (`--card`) | `card`, a transition with `by: "operator"` |
| `carded → fixed` | the card's owner, after the fix merged | the commit is named; the state means "believed fixed, not yet shown" | `fix {commit, at}`, `by: "fix"` |
| `fixed → verified` | a complete `corpus`-tier run | every live probe the defect has ran, and none evidenced it | a transition with `by: "run"`, naming the `run_id` |
| `fixed`/`verified → regressed` | any run with a sighting | `reopen: true`, `card` unchanged | the sighting, then the transition |
| `regressed → verified` | the next complete corpus run | same rule as `fixed → verified` | `by: "run"` |
| `carded → new` | a person | the card was withdrawn without a fix | `card: null`, `by: "operator"` |
| `* → accepted` | a person | the refusal is deliberate and stays; sightings are recorded and do not move the state | `by: "operator"`, `why` |
| `* → orphaned` | a complete run | no probe for the defect is left in the corpus | `by: "run"` |
| `orphaned → regressed` / `new` | a run whose corpus contains a probe for it again | `regressed` when a card owns it, else `new` | `by: "run"` |

`verified` is earned, never inferred from absence. A run is complete only when it
asked every corpus probe, every probe got a response, and no `--limit` was used.
An incomplete run, an unreachable host and a timeout can verify nothing, orphan
nothing, and move nothing in cadence.

`accepted` is the only state where a sighting is recorded and the state stays
put. It exists so a deliberate refusal (`/plan` with no character is supposed to
refuse) can be in the ledger without becoming a permanent red that teaches
everyone to ignore the gate.

## A finding becomes a card; a card closes on a run, not on a merge

1. A run writes the row in `state: new`.
2. A person reads it with `--explain <defect_key>`, which prints the card body:
   the defect key, the state and first sighting, every live probe with its
   question, intent, expected outcome and oracle source, what came back for each,
   and the command that closes it.
3. The person opens a card with that body, in the module that owns the fix, and
   records the id with `--state <defect_key>=carded --card <id>`. From here the
   row and the card point at each other.
4. The fix lands. The card's owner records it with `--state <defect_key>=fixed
   --commit <sha>` once the merge is on `main`.
5. The owner runs the corpus against the beta that serves the fix. That run is
   complete, so it is allowed to verify: the row moves to `verified` and the card
   may close, quoting the run's `run_id` and `run_at`. A fix nobody re-probed
   stays `fixed` and its card stays open, which is the whole point of the state
   existing.
6. If any later run sights the defect again, the row moves to `regressed` with
   `reopen: true` and **the same card is reopened** with a comment quoting the
   sighting. A second card is a second fix for one defect, and the gate refuses a
   `regressed` row whose `card` differs from the one it was carded with.

Who files, today: a person. That is deliberate while 54 of 63 probes evidence one
defect, because an automatic filer would open a card per row on the first run and
none of them would be actionable. Automated filing already has an owner in this
repo (`testing/census.py`, capped at three cards a day); if the torture ledger
ever files its own, that script imports the ledger, and this file does not grow a
second filer.

## Cadence: the ledger holds the policy, cron holds the trigger

| Field | Meaning |
|---|---|
| `cadence` | `burst`, `nightly` or `weekly` |
| `cadence_since` | when the current cadence was set, so a change is visible |
| `next_due` | the `run_at` of the last complete run plus the interval, or `null` before the first |

| Cadence | Interval | When it is right |
|---|---|---|
| `burst` | 15 minutes | a fix card is open and its verifying run is the next thing that happens |
| `nightly` | 24 hours | the standing cadence: a regression shows up within a day |
| `weekly` | 7 days | the probe set has stopped changing and the door is stable |

Rules the tool enforces:

- A complete run sets `next_due` from its own `run_at`. That is what makes the
  cadence self-healing after a host that was off: the next tick computes from the
  last real run, not from a schedule it missed.
- A skipped, unreachable or `--limit`ed run changes neither `cadence` nor
  `next_due`. The committed ledger already behaves this way for an unreachable
  host; schema 3 states the rule for every skip.
- `--due` is a question, not a scheduler: it prints the answer and exits 0. The
  decision lives in the run itself. A run reads `next_due` before it asks
  anything; when it is not due it prints one line
  (`skipped not due: next_due 2026-12-05T21:16:48Z, 4m away`), writes nothing and
  exits 0. That is the shape `wow-sync/router/scripts/hotfix_sweep.py` already
  uses for `--if-due`, and it is there to stop a declined tick reading like a run
  that found nothing. `--force` overrides it, which is how a fix card gets its
  verifying run as soon as the fix is deployed.
- Exit 10 means the run wrote a new or a regressed row, matching
  `hotfix_sweep.py` and `SuccessExitStatus=10` in its unit: a finding tick is a
  delivered report, and a quiet one is green. Exit 1 stays "the site did not
  answer" and writes no row.
- Changing `cadence` is an operator act with a `cadence_since`. A tool does not
  promote itself from nightly to burst because it found more defects.

No scheduler lives inside the tool. Recurring work in this repo is cron (a
systemd user timer where it needs the host's own data), the board is for work,
and a script that polls the board to decide when to run would be a second
dispatcher.

## The gate

`python3 testing/torture_probe.py --verify`, run in the `pipeline` check as the
step `Torture: stable defect keys, sightings, and a verified ledger`, after
`--self-test`. It reads the committed ledger, opens no socket and needs no
credentials.

What it asserts:

| # | Assertion | State |
|---|---|---|
| 1 | the ledger parses, `schema` is the string this document names, `corpus` is `{path, sha256}` and the hash matches the corpus in the checkout | asserted today |
| 2 | every `verified` transition names a `run_id` present in `yields` with `complete: true` and `tier: corpus`, and no row sits in `fixed` past a complete run's `run_at` that did not verify or regress it (the stale-fix rule) | asserted today |
| 3 | no row is silently dropped: every key in `defects` or `retired` appears in `carried_in` or in exactly one `yields[].new_keys`, no key is born twice, every `carried_in` and `new_keys` key has a row, and a retired key is absent from `defects` with a `why`, `by: "operator"` and a `superseded_by` or `card` | asserted today |
| 4 | identity: each key parses its grammar, no key names a corpus id or question text, keys are unique, sightings are unique on `(run_id, probe_key)`, and every `defect_keys` entry names a row | asserted today |
| 5 | arithmetic: `probes == len(results)`, the outcome counts sum to it, the verdict counts sum to `answered`, `answer_rate` and `pass_rate` follow from them, each family row sums to its run's probes, and the run header equals `yields[-1]` on `run_at`, `run_id`, `complete`, `tier`, `probes`, `outcomes`, `verdicts`, `answer_rate` and `pass_rate` | asserted today |
| 6 | states: every state and tier is known, `carded` or later names a card, `fixed` carries a `fix.commit`, `regressed` has a reopening transition on the same card it was carded with, `accepted` carries a `why`, and the row carries `since` | asserted today |
| 7 | owners: `verified`, `regressed` and `orphaned` carry `by: "run"`; `fixed` carries `by: "fix"` and a `fix.commit`; `carded` and `accepted` carry `by: "operator"` | asserted today |
| 8 | cadence: `next_due` parses and equals the last complete corpus run's `run_at` plus the interval for `cadence`, or is `null` before the first complete run | asserted today |
| 9 | the human view: `README.md` between the two `<!-- ledger:view -->` markers is exactly what `--report` generates from `yields[-1]` and the open rows | asserted today |

The modes a person reaches for, all on the same file:

| Mode | What it answers | Exit |
|---|---|---|
| `--explain <defect_key>` | the key, state, `since`, card, each live probe with question, intent, expected, oracle source and what came back, plus the close and reopen commands | 0, 2 on an unknown key |
| `--card <defect_key>` | a ready-to-paste card body built from `--explain`; it files nothing | 0, 2 on an unknown key |
| `--state <defect_key>=<state>` | writes a transition with its owner: `carded` (`--card-id`), `fixed` (`--commit`), `accepted` (`--why`), `new` (withdraw). `verified` also needs `--run <run_id>` naming a complete corpus run, because the run earns it | 0, 2 on a refusal |
| `--report` | rewrites the generated half of `README.md`; byte-stable, so a second run writes nothing | 0 |
| `--due` | prints whether a run is due and how far away the boundary is; the run itself decides | 0, 2 when the ledger cannot be read |
| `--migrate` | schema 2 to 3 from recorded data: legacy `yields` rows, `carried_in`, verdict normalisation; no network | 0, 2 on a refused migration |

Exit 0 passes, 1 names every failed assertion, 2 is a ledger it cannot read (a
missing file, invalid JSON, an unreadable corpus): a gate that cannot see must
not pass.

What it deliberately does not assert: that an answer is true (that needs the
oracle, `t_002bfa93`), that a fix is good (only that a later run stopped
evidencing it), or that the corpus covers the domain (that is the probe work).

## What this binds

- **`t_43231efe`** implements schema 3, migrates the committed ledger and asserts
  every row in the gate table. The `--migrate` rule is the only thing that may
  change an old row's verdict: `null` on a probe that did not answer, from that
  row's own `outcome`.
- **`t_002bfa93`** writes `PLAN.md` against this record: it owns the families,
  the oracles, the `expected` values, the two-tier corpus/probe split and the cost
  estimate. It adds a probe-tier run with `tier: "probe"`, which may sight and
  regress but may not verify; a probe becomes corpus before it can hold a fix
  closed.
- **The code already on `main`** (`testing/torture_probe.py`, `IDENTITY.md`,
  `ledger.json`) is the implementation this document adopts, not a proposal to be
  rewritten. Where the two differ, this document says what changes and
  `t_43231efe` is the change.
- **Unchanged:** `testing/refusal_census.py` (its discipline is borrowed, its code
  is not touched), `CHANGELOG.md`, the issue tracker, and the ledger's home.
