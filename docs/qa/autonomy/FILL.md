# The fill budget: measured drain, not intended fill

Two tools and one file:

| Piece | What it does |
|---|---|
| `testing/board_load.py` | fills trivial probes on a throwaway board, measures how fast the board actually finishes them, and writes the budget |
| `docs/qa/autonomy/BUDGET.json` | the measured budget every filer reads |
| `testing/fill_budget.py` | the one reader of that file: filers ask it for a slot, and a refusal names the bound that stopped them |
| `testing/autonomy_enrol.py` | drafts a permit candidate from a recurring finding, and files nothing the budget cannot drain |

## 1. The measurement

A fill rate is only meaningful against a drain rate. The first real run filed
eight trivial probes on `loadtest`, the shared throwaway board whose own
description says it never holds real work. The probes finished between
`2026-12-05T23:26:54Z` and `2026-12-05T23:28:28Z` (the board's own
`created_at`/`completed_at` columns, not a stopwatch):

```
board loadtest — kanban board task rows: id, title, status, created_at, completed_at (loadtest)
  finished 8, blocked 0, unfinished 0 over 94s
  throughput 306.4/h -> budget 229/h
  tail fastest 22s, median 47.0s, slowest 85s (x3.86)
  peak in flight 8 -> cap 6
```

Reproduce it from the board rows alone:

```
python3 testing/board_load.py --board loadtest --marker "[load-probe]" --json
python3 testing/board_load.py --board loadtest --marker "[load-probe]" --write-budget
```

The three numbers are reported separately because they answer different
questions. Throughput is the arrival rate the board proved. The tail (3.86x
between the fastest and slowest card) says the cap is card size as much as
arrival rate. Stalls are zero here because every probe was trivial; a stall on
a real run is a card the board stopped working on, and it is named by id.

`--write-budget` writes 75% of the measured throughput (229/h) and 75% of the
measured peak concurrency (6 in flight) to `BUDGET.json`, with `measured_at`.
The file is git-tracked with `max_age_hours: 168`: a budget older than a week
is a named gap, not a licence to fill.

### The window, and the rounding bug it fixes

A rate has to be enforced over a window. A fixed one-minute window cannot state
a budget below 60/h: 75% of a 40/h measurement is 30/h, which per minute rounds
up to one card — 60/h, twice the measured allotment. So the window is the time
the board needs to drain one card at the budgeted rate, floored at 60 s, and the
per-window count is the floor of what fits in it. A 30/h budget is one card per
120 s; the measured 229/h budget is 3 per 60 s, which is 180/h and under the
cap. The hourly figure and the per-window count are separate fields; reporting
the per-window count under the per-hour name was the second half of the bug.

## 2. The filer contract

Every filer asks `testing/fill_budget.py` before adding a card:

- **census** — files the issue regardless, and refuses the card when the budget
  is missing, stale, or full. The refusal is recorded in the run's actions and
  commented on the issue; the issue remains the durable record.
- **autonomy generator** — asks for one slot per candidate and refuses the
  whole batch rather than filing half a set. Exit 3 carries the refusal.
- anything else that files — call `fill_budget.gate(board, marker, need=...)`.

The answer is `min(rate_remaining, depth_remaining)`. A refusal names the field
and the values it read, plus the moment the next slot opens when the rate bound
is the one that stopped it. `allowed: 0` is a refusal, never a silent pass.

```
python3 testing/fill_budget.py --board notthott --marker "census:"
python3 testing/fill_budget.py --board notthott --marker "enrol:" --json
```

## 3. The generator

`testing/autonomy_enrol.py` drafts `permits/candidates/<class>.json` only when
all of these hold, and each is proven rather than asserted:

1. the class is **not already enrolled** — a permit is evidence that a class was
   captured; enrolment is the `auto_merge: true` ruling. Class B permits are the
   enrolment backlog the generator exists to draft; re-proposing an auto-merge
   class would be a no-op card;
2. the finding **recurred** — at least two observations in the ledger;
3. the fix is **deterministic** — on a throwaway `git archive` clone, the
   detector exits 1 and prints the finding, the fixer exits 0, and the detector
   then exits 0 with an empty finding list. All three commands are recorded
   verbatim with their exit codes;
4. the **blast radius fits** — the files the fixer changed are inside the
   permit's `allowed_paths` and no more than its `max_findings`;
5. nothing **owner-gated** is in the added lines — money, credentials and
   force-push are refused, not argued.

A class that cannot show red-then-green is a wish, and it is reported as one.
The last act is a card titled `enrol: <class>`; the generator never enrols,
because enrolment grants write access to main.

```
python3 testing/autonomy_enrol.py --self-test
python3 testing/autonomy_enrol.py --replay testing/fixtures/autonomy_enrol/replay.json
python3 testing/autonomy_enrol.py --check-bindings
python3 testing/autonomy_enrol.py --draft --no-file
```

## 4. Fill, drain, fill — the Phase 3 receipt

Planted findings for three distinct classes, two observations each, are in
`docs/qa/autonomy/findings.jsonl`. Running the generator against them:

```
$ python3 testing/autonomy_enrol.py --draft --json
drafted crlf-in-generated-artifact  -> permits/candidates/crlf-in-generated-artifact.json
drafted stale-ruleset-clause        -> permits/candidates/stale-ruleset-clause.json
refused stale-ruleset-paragraph     (already-enrolled) a permit exists at
                                    permits/stale-ruleset-paragraph.json
card t_755abf33 enrol: crlf-in-generated-artifact
card t_f6f3c9d2 enrol: stale-ruleset-clause
budget: 3 slot(s) — 3 per 60s, depth 6
```

Two draftable classes produced two cards; the Class A class was skipped rather
than re-proposed. The immediate re-run, 16 s later with both cards still in
flight, refused the whole batch:

```
$ python3 testing/autonomy_enrol.py --draft --now 2026-12-06T00:16:04Z
FAIL gap at step 'budget': 2 candidate(s) need slots, 1 open — budget 3 card(s)
per 60s (budget_cards_per_window, 75% of the measured 306.4/h), depth 6
(max_in_flight, 75% of measured concurrency)
[exit 3]
```

Queue depth at the refusal was 2 of 6; the rate bound, already holding the two
cards filed inside the window, is what refused. The two cards were archived
after the receipt was captured: they are synthetic phase-3 fill, not work for
the owner.

## 5. Re-measuring

When `BUDGET.json` passes `max_age_hours`, every filer stops filing cards and
says why. Re-measure on a throwaway board only:

```
hermes kanban --board loadtest-x create ...        # or let --fill do it
python3 testing/board_load.py --board loadtest-x --fill 8 --dispatch
# wait for the probes to finish, then:
python3 testing/board_load.py --board loadtest-x --marker "load-probe" --write-budget
```

`board_load.py` refuses `--fill` on `notthott` and `default`; probe cards never
land on a board that carries real work.
