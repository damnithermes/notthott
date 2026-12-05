# wow-learning — module contract

The gap ledger, and the repair table that answers its decay half: one record
schema, one promoter, one committed mirror, one table of repairs.

## Owns

- `wow-learning/ledger.py` — the record schema, the key derivation, the five
  promotion predicates, the label state machine and the daily caps.
- `wow-learning/promote.py` — the only writer of gap issues and of the mirror.
  It fetches evidence itself, files only on all five predicates, and rebuilds
  `snapshot/gaps.json` with `--reconcile`.
- `wow-learning/snapshot/gaps.json` — the committed view of the open gap
  issues plus the captures behind them. It is the database; GitHub is the UI.
- `wow-learning/repairs.json` — the repair table: `signal -> script + argv +
  verify`. Four signals, each an existing script in the tree. The table is the
  contract; no module hard-codes a neighbour's path.
- `wow-learning/heal.py` — the only runner of that table. One attempt: verify
  the signal is present, run the action, verify it is gone, re-run the case.
  Two failed attempts park the repair.
- `wow-learning/verify.py` — the verify half, in receipt form. It names every
  check and what it observed, so "the command exited 0" is never mistaken for
  "the repair worked".

## May write

`wow-learning/snapshot/` (`gaps.json`, `repair-state.json`,
`repair-escalations.json`) and nothing else. The repair *actions* are neighbour
CLIs the table names; each writes inside its own module's scope, under the
sync tick's control. This module never writes `wow-character/`, never edits
`wow-chat/`, never publishes the site, and never edits or closes an existing
issue.

## Never

- auto-close an issue, or change a state without the machine event that allows it
- add a scheduler, daemon or cron entry — the promoter and the repair table run
  from the existing sync tick and the gate runs from CI, because one control
  plane is the rule
- file from prose: only the fenced `json gap-record` block is parsed
- file from a player report: a report is `gap:new` demand, never a spec, and
  repairs trigger on machine signals only
- weigh reactions or comment counts: the record schema has no field for them
- retry a parked repair, or widen an action's argv: only the declared
  placeholders (`{id}`, `{space}`, `{url}`, `{case}`, `{since}`) substitute

## Contract test

`testing/learning_gate.py` is this module's gate. Offline it validates the
committed mirror and replays every loop-filed row's predicates, and it validates
`repairs.json` against the runner's own rules. Its `--self-test` plants four
repairs in a sandbox root and requires each to be caught: a stale read model that
the rebuild fixes, a repair that cannot fix its signal (park, label, escalation),
a verify that always passes, and a verify that never runs. `--live` reads the
open issues with `gh` and fails when they disagree with the mirror, skipping with
a stated reason without a token. `python3 wow-learning/promote.py --self-test`
pins the promoter's decision path, and `python3 wow-learning/heal.py --self-test`
pins the table validator and the receipt parser. Neither files anything.

## Repair cadence and escalation

The table runs at the end of the existing sync tick: `heal.py --tick` walks the
open mirror and runs one repair for each row whose closure names a signal. A
repair never retries a third
time; the second failed verify parks it with `label: repair-failed` and hands a
`repair`/`unrepairable` record to the promoter, which decides it like any other
gap (five predicates, caps, dedupe). The parked state is the loop's own refusal
to keep trying, not an issue state: a row still moves only on a legal event, and
closing needs the case green, measured against the fixture as it stood before the
repair.

## Adding a producer

A producer emits candidates (`producer`, `verdict`, a subject evidence row in
its own id space, and a closure) and hands them to `promote.py`. The verdict must
come from that producer's set in `ledger.PRODUCERS`; a new verdict or a new id
space is a schema change, and the schema change lands with a canary in the gate.

The `repair` producer is that rule worked once: `repair-failed` is its label,
`unrepairable` its only verdict, and the healing gate plants the park that files
it.

