# wow-learning — module contract

The gap ledger: one record schema, one promoter, one committed mirror.

## Owns

- `wow-learning/ledger.py` — the record schema, the key derivation, the five
  promotion predicates, the label state machine and the daily caps.
- `wow-learning/promote.py` — the only writer of gap issues and of the mirror.
  It fetches evidence itself, files only on all five predicates, and rebuilds
  `snapshot/gaps.json` with `--reconcile`.
- `wow-learning/snapshot/gaps.json` — the committed view of the open gap
  issues plus the captures behind them. It is the database; GitHub is the UI.

## May write

`wow-learning/snapshot/` and nothing else. It never writes `wow-character/`,
never edits `wow-chat/`, never publishes the site, and never edits or closes an
existing issue.

## Never

- auto-close an issue, or change a state without the machine event that allows it
- add a scheduler, daemon or cron entry — the promoter runs from the existing
  sync tick and the gate runs from CI, because one control plane is the rule
- file from prose: only the fenced `json gap-record` block is parsed
- file from a player report: a report is `gap:new` demand, never a spec
- weigh reactions or comment counts: the record schema has no field for them

## Contract test

`testing/learning_gate.py` is this module's gate. Offline it validates the
committed mirror and replays every loop-filed row's predicates; `--live` reads
the open issues with `gh` and fails when they disagree with the mirror, skipping
with a stated reason without a token. `python3 wow-learning/promote.py
--self-test` pins the promoter's decision path and files nothing.

## Adding a producer

A producer emits candidates (`producer`, `verdict`, a subject evidence row in
its own id space, and a closure) and hands them to `promote.py`. The verdict must
come from that producer's set in `ledger.PRODUCERS`; a new verdict or a new id
space is a schema change, and the schema change lands with a canary in the gate.
