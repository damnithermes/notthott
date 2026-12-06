# wow-learning — the gap ledger

The gap ledger is how demand becomes work without a human transcribing it. It
has five pieces:

| piece | file | owns |
|---|---|---|
| the record | `wow-learning/ledger.py` | the schema, the key, five predicates, the state machine, the caps |
| the promoter | `wow-learning/promote.py` | fetching evidence, deciding, filing, writing the mirror |
| the reconciler | `testing/learning_gate.py` | failing when the mirror and the open issues disagree |
| the mirror | `wow-learning/snapshot/gaps.json` | the committed view of the open gap issues, with the captures behind them |
| the repair table | `wow-learning/repairs.json` + `heal.py` + `verify.py` | the signal-to-script table, its runner, and the receipt that proves a repair worked |
| the 404 producer | `wow-site/miss.py` + `wow-learning/notice.py` | classifying an absent id at the page that answered it, and reading the site's miss lines into candidates |

GitHub is the UI, not the database. `wow-learning/snapshot/gaps.json` is the
database a tokenless CI run can read, and it is written only by the promoter.
The module contract is `wow-learning/MODULE.md`: it may write its own
`snapshot/` and nothing else. It never writes `wow-character/`, never closes,
edits or labels an existing issue, and never publishes the site.

What the loop is for, what exists, and what is missing: [`PLAN.md`](PLAN.md).

## The record

A gap issue carries exactly one fenced block; everything else in the body is
prose and is never read.

````
```json gap-record
{
  "key": "sha256:…",
  "producer": "404",
  "verdict": "renderer_bug",
  "evidence": [
    {"kind": "item", "id": "868", "url": "https://…", "digest": "sha256:…",
     "checked_at": "2026-12-01T12:00:00Z", "quote": "…", "quote_digest": "sha256:…"}
  ],
  "count": 3,
  "distinct_contexts": 2,
  "first_seen": "2026-12-02T09:30:00Z",
  "last_seen": "2026-12-03T09:30:00Z",
  "predicates": {"reproducible": true, "classified": true, "evidenced": true,
                 "deduped": true, "closable": true},
  "proposed_closure": {"action": "build", "case": "A02", "citation": "https://…"},
  "state": "gap:new",
  "filed_by": "loop",
  "actor": "gap-loop"
}
```
````

`key = sha256(producer + id space + id-or-candidate-set + verdict)`. The id space
is the evidence kind of the subject row (`item`, `quest`, `npc`, `character`,
`route`, `case`); `source` rows support the subject and are not hashed. Ids are
shape-checked before hashing, so a sentence cannot become a key and raw text is
never stored as one. `filed_by` and `actor` are the two fields the caps need;
the schema is otherwise closed, which is why a reaction count has nowhere to
live.

A player report carries the same shape with `filed_by: "player"` and every
predicate false. It can never leave `gap:new` or promote itself: a report is
demand, and a case is written from that demand by a human in the parser's own
words. The player's sentences stay in the issue prose, which is inert.

## Promotion

All five predicates must be true; `null` (unknown) is a refusal.

| predicate | holds when |
|---|---|
| reproducible | `count >= 2` and evidence stands on 2+ hosts, or `proposed_closure.case` is a corpus case |
| classified | one verdict from the producer's set, and `proposed_closure.citation` is one of the fetched URLs |
| evidenced | every URL has a stored capture whose digest and stamp match, and every claimed quote hashes to one the capture found |
| deduped | no open issue carries the key |
| closable | `build` names a corpus case, `repair` names a signal in `repairs.json`, `refuse` names a reason code |

Anything else is **record-only**: the promoter prints the predicate that stopped
it and creates no issue. It never edits the record to make a predicate pass.

## Labels

The state machine and the producer are separate axes, and an issue wears exactly
one label from each:

- state: `gap:new → gap:carded → gap:built | gap:refused`, with `gap:stale` from
  either live state and `gap:stale → gap:new` after a re-fetch. Nothing moves
  backwards, and no event closes an issue.
- producer: `gap:404 | gap:menu | gap:refusal | gap:corpus | repair-failed`.
- origin: `gap:inferred` for anything the loop filed, `player` for a visitor.

`gap.yml`'s default label is `gap:new`; the machine-record field in that form is
where a human pastes a block. GitHub forms cannot make one field conditionally
required, so the form keeps it optional and the ledger enforces the rule: a
loop-filed issue (`gap:inferred`) with no readable block fails the gate, while a
player issue with none is counted as awaiting a record and left outside the
ledger.

## Running it

```bash
# the offline reconciler: what CI runs, no token, no network
python3 testing/learning_gate.py --self-test
python3 testing/learning_gate.py

# the promoter's decision canaries; files nothing
python3 wow-learning/promote.py --self-test

# a real pass: fetch each URL, decide, file (or don't)
python3 wow-learning/promote.py --detections detections.json --dry-run
python3 wow-learning/promote.py --detections detections.json --file

# the 404 producer: the site's miss lines -> the queue the promoter reads
python3 wow-learning/notice.py --log /var/log/notthott.log --base-url https://…
python3 wow-learning/promote.py --detections wow-learning/snapshot/misses.json --dry-run

# rebuild the mirror from the open issues
python3 wow-learning/promote.py --reconcile

# the reconciler against GitHub; SKIPS (exit 3) with a reason without gh auth
python3 testing/learning_gate.py --live
python3 testing/learning_gate.py --live --verify-evidence
```

`--detections` takes `[{producer, verdict, evidence, proposed_closure, …}]` or
`{"detections": [...]}`. The promoter derives the key, the host count, the
stamps and every predicate itself; a candidate that brings its own `key` or
`predicates` is recomputed, not trusted. Fetching refuses non-public addresses,
caps bodies at 5 MB, and stores the digest of the bytes it read plus the hash of
any quote it found in them.

## Cadence and anti-poisoning

The promoter runs from the existing sync tick and the gate runs from CI. There
is no scheduler, daemon or cron entry of its own — one control plane.

- per-actor cap: 5 promotions a day; per-key cap: 1 a day. Both are counted from
  the open ledger itself, so there is no second usage file to drift.
- a single new external source cannot promote: one host is one context.
- reactions and comment counts are not in the schema and carry no weight.
- only the fenced block is parsed; prose cannot inject a state or a key.
- player text never becomes a row, a key or a `cases.json` expectation.

## The repair table (the decay half)

`wow-learning/repairs.json` is the half of self-healing that needs no inference,
because every action already exists:

| signal | action | verify |
|---|---|---|
| `read_model_missing_id` | rebuild the read model | the id resolves and the page renders |
| `snapshot_past_window` | run the sync job (`--force`) | the stamp is fresher and the source agrees |
| `icon_missing_for_known_item` | re-render the missing icons | the route returns image bytes |
| `recipe_unverified` | re-ingest (index rebuild + audit) | `recipe_tool.py show` reports VERIFIED |

`heal.py` runs one entry per invocation:

```bash
python3 wow-learning/heal.py --check-table
python3 wow-learning/heal.py --run --signal read_model_missing_id --record row.json
python3 wow-learning/heal.py --tick          # what the sync tick calls: one pass over the mirror
python3 wow-learning/heal.py --self-test
```

The record it takes is the gap row that reported the signal: it must be
`filed_by: loop`, name the signal in `proposed_closure.table_entry`, and carry a
shaped subject id. A player report is demand, never a trigger. The argv is the
table's with only `{id}`, `{space}`, `{url}`, `{case}` and `{since}` substituted —
a repair never widens its own scope.

`verify.py` prints a receipt: `signal_present`, every check it ran and what it
observed, and the digest of any page it read. The runner requires the **before**
receipt to find the signal present. A verify that already passes cannot see what
it claims to check, so it is refused as `verify_blind`; one that prints no receipt
is `verify_never_ran`. Neither can be counted green.

Two failed attempts park the repair in `snapshot/repair-state.json` with
`label: repair-failed`, and a `producer: repair` / `verdict: unrepairable` record
goes to the promoter, which decides it like any other gap. A third run is refused
without touching anything. After a green verify the case that produced the repair
is re-run (`question_gate.py --only <id> --strict --require-tier1`); a case whose
fixture changed during the repair is a failure of the repair, not a success. The
gap may then take its legal `build` event; the loop still never closes an issue.

## What the gate refuses

`schema` (closed fields, a key that hashes what it says, one id space, http(s)
evidence) · `evidence` (a missing capture, a digest the capture does not have, a
quote the capture never found, a live row whose evidence is past its window) ·
`dedupe` (one key, one open issue) · `state` (an unreachable state, a player row
past `gap:new`, a refusal state without a refusal closure) · `promoter` (a
loop-filed row whose predicates do not replay) · `caps` · `repairs` (a table that
schedules itself, allows a third attempt, names a script that does not exist, or
uses a placeholder the runner does not substitute). Its `--self-test` plants one
defect per check, including the two that matter most: a row filed on a failed
predicate, and a record whose digest is not the digest of its capture. It also
plants four repairs in a sandbox root: a stale read model the rebuild fixes, one
the action cannot fix (park, label, escalation), a verify that always passes and
a verify that never runs.

