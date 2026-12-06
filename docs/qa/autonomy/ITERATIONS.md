# The autonomy loop: iterations, and the four conditions that end it

Status: **OPEN**. No cron-initiated cycle has closed yet. The chain below is the
record of that, one iteration per card, each naming what it proved, the single
thing that stopped the cycle, and the one thing the next iteration does
differently.

The gate is `testing/autonomy_check.py`. It parses this file, refuses an
iteration that does not prove itself, refuses a repeated `(blocker, change)`
pair, and refuses a fifth iteration. Nothing here is a claim the gate cannot
read.

## The four stopping conditions (frozen — owner only)

These are the conditions from the card that created the loop. A successor card
may append an iteration; it may **not** edit this block. `--iterations` compares
the block between the markers below byte for byte against
`FOUR_CONDITIONS` in `testing/autonomy_check.py` and fails with
`conditions-edited` on any change. Only the owner changes a stopping condition,
and that is a commit to both places at once, not a worker edit to this doc.

<!-- autonomy:conditions -->
1. (1) a defect appears in the ledger with a `defect_key` and a sighting, machine-written
2. (2) a permit `docs/qa/autonomy/permits/<class>.json` with `auto_merge: true`, the fixer ran, `merge_pr.py` merged on green checks, and the commit is on `main`
3. (3) a later scheduled run passes every live probe for that defect and the ledger shows `verified`, not `fixed` by absence
4. (4) zero human touches — no comment, card handoff, or "look at this" message — between (1) and (3)
<!-- /autonomy:conditions -->

Each condition is answered by a command, and the command prints its own evidence:

| # | Question | Command that answers it |
|---|---|---|
| 1 | Is there a machine-written defect row for the class, sighted by a scheduled run? | `python3 testing/autonomy_check.py --conditions` (row 1) |
| 2 | Did an auto-merge permit's fixer run, merge on green checks, and land on `main`? | `python3 testing/autonomy_check.py --conditions` (row 2), then `python3 testing/autonomy_permit.py --check-permits` |
| 3 | Did a later scheduled run pass every live probe, and does the ledger read `verified`? | `python3 testing/autonomy_check.py --conditions` (row 3), then `python3 testing/torture_probe.py --verify` |
| 4 | Was there no human comment, handoff or unblock between (1) and (3)? | `python3 testing/autonomy_check.py --conditions` (row 4) |

All four must hold **inside one cron-initiated cycle**. `--conditions` exits 0
only then; anything else is a named failure, and a condition that cannot be
shown (no board database, no tick run, no live probe) is a failure, never a
pass.

## The iteration contract

Every restaged card opens with three fields, and `--stage` refuses a proposal
that does not carry them:

- `proved:` — a command **output**, not a claim. At least one `$ <command>`
  line, its output, and one `[exit N]` line per command.
- `blocker:` — the single thing that stopped the cycle closing, on one line.
- `change:` — the one thing the next iteration does differently.

Two failure shapes end the loop rather than extend it:

- **A repeated `(blocker, change)` pair.** The same experiment run twice is a
  design failure, not a cadence problem. `--stage` refuses it and prints the
  chain; the actor posts that document and blocks the card for the owner.
- **The cap of four iterations.** On the fifth, the refusal names the furthest
  point the loop reached and the blocker that repeated.

## How an iteration runs

1. Read this file and the card's own three fields. The card was staged by the
   previous iteration's `--stage`; its `blocker` and `change` are that
   iteration's.
2. Do the `change`. Not a re-run of the same experiment.
3. Answer the four conditions: `python3 testing/autonomy_check.py --conditions`.
4. If all four pass: build the bundle with `--agy-prompt`, hand it to
   `agy -p --mode plan` in a fresh context, and put its ruling in a file. If the
   ruling is `verdict: confirm`, run `--confirm --ruling <file>`. That writes
   `docs/qa/autonomy/CONFIRMED.md` and the loop is over — no successor.
5. Otherwise write this iteration's record as a proposal and run
   `python3 testing/autonomy_check.py --stage <proposal>`. It prints either the
   successor card body (create the card with it, at the bottom of the chain) or
   a refusal document (post it as a comment and block for the owner).

A cycle that closes is adjudicated once, by `agy -p --mode plan`, against the
ledger rows, the permit, the merge receipt and the cron run ids — never against
this document's prose.

## What "machine-written" means here

The defect ledger is `docs/qa/torture/ledger.json`, written by
`testing/torture_probe.py` and never hand-edited; its identity rules are in
`docs/qa/torture/IDENTITY.md`. A row is attributable to a scheduled cycle only
when a sighting's `run_id` is a run file the hourly tick wrote under
`$TORTURE_OUT` (default `~/.hermes/cron/output/torture`). A row from an ad-hoc
run is a real defect, but it is not a cron-initiated cycle.

A merge receipt is a new file per merge under
`docs/qa/autonomy/receipts/`, `<class>-<merge7>.json`, holding the tick run id,
the detector and fixer output, the `merge_pr` evidence line, the merge commit
and its message. `--conditions` reads the receipt, requires the evidence line,
the `Permit-Class: <class>` trailer, and `git merge-base --is-ancestor` against
`origin/main`. No receipt, no condition (2).

## The chain

```iteration
card: t_90eff478
at: 2026-12-05T21:39:22+00:00
proved:
  $ python3 testing/autonomy_permit.py --check-permits
  PASS stale-ruleset-paragraph.json
  6 permit(s), all valid
  [exit 0]
  $ python3 testing/autonomy_permit.py --detect stale-ruleset-paragraph
  0 finding(s) for stale-ruleset-paragraph
  [exit 0]
  $ python3 testing/torture_probe.py --self-test
  PASS self-test: 35 check(s)
  [exit 0]
  $ python3 testing/autonomy_check.py --conditions
  class: stale-ruleset-paragraph; cron runs: (none)
  (1) FAIL 0 ledger rows for class 'stale-ruleset-paragraph'; the ledger holds 4 defect(s) (answer, ask)
  (2) FAIL no receipts directory; no fixer has run under the permit
  (3) FAIL 0 ledger rows for class 'stale-ruleset-paragraph'
  (4) FAIL no window: condition (1) or (3) has no run stamp
  [exit 1]
blocker: no scheduled step executes an enrolled permit, so a cron-initiated cycle cannot reach condition (2); the hourly tick only probes the beta, and the one enrolled class is green on main.
change: run the enrolled permit end to end from the hourly tick — detect, fix, branch, PR, merge_pr, and a receipt keyed by the run id — and prove the whole path on a planted instance in a throwaway clone.
```
