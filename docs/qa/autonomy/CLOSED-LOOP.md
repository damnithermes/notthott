# The closed loop: which defect classes may fix and merge themselves

A defect class may go finding → fix → merge with no human only when the fix is
provably a function of the finding. Everything else stays on a card, and the
card says why. This document is the partition, the four conditions, and the
limits a permit cannot cross. The permits themselves are in `permits/`; the
executor is `testing/autonomy_permit.py`.

This card does not change `testing/merge_pr.py`, its three-check condition, or
the `main protection` ruleset. A permit rides the same merge path every worker
uses.

## 1. The partition

**Class A** — the fix is a function of the finding: a detector reproduces it,
the fixer rewrites exactly what the detector named, a red-before/green-after
pair was captured, and main can come back without the owner awake.

**Class B** — at least one of those is missing. The class stays on a card. The
missing condition is named in its permit, together with the change that would
make it enrolable; that objection is the enrolment backlog, not a rejection.

| Class | Status | Finding key | Gate, or why none can exist | `auto_merge` | Permit |
|---|---|---|---|---|---|
| `stale-ruleset-paragraph` | A | `stale-ruleset-paragraph:<path>:<start>-<end>` | detector, then `--check-live` re-reads all three required check names from `.github/workflows/ci.yml` and `testing/merge_pr.py`; red at `655c1b2`, green after the fixer, and the human fix `d4f8187` is green under the same detector | **true** | `permits/stale-ruleset-paragraph.json` |
| `stale-ruleset-clause` | B | `stale-ruleset-clause:<path>:<line>` | the broad detector exists and is 0 findings on main (`d4f8187` fixed the live instance), but a phrase-only gate proves the false claim is gone, not that the rewritten sentence is true | false | `permits/stale-ruleset-clause.json` |
| `crlf-in-generated-artifact` | B | `crlf-in-generated-artifact:<path>` | `testing/portability.py` is a required check; red-before and green-after were captured on a planted file | false | `permits/crlf-in-generated-artifact.json` |
| `one-row-source-table` | B | `one-row-source-table:/item/<id>` | `testing/site_gates.py` case `item-sources`; red `FAIL item-sources — expected: no table for exactly one drop row / got: ['Dropped by (1)']`, green `135 PASS` at `bc17dc320` | false | `permits/one-row-source-table.json` |
| `absence-rendered-as-data` | B | `absence-rendered-as-data:<route>:<field>` | `testing/absence_gate.py` is green, which is exactly why a green gate cannot prove the reason is right: the gates were green while six renderers printed `None` (fixed by `405b58f`) | false | `permits/absence-rendered-as-data.json` |
| `torture-unreadable-answer` | B | `ask:unrouted#unreadable` (54 sightings) | no oracle exists: the ledger records outcomes, not truth, and all 63 probes are `unscored` | false | `permits/torture-unreadable-answer.json` |

The two Class A rows in tonight's material were `t_bfd369dc` and
`t_2947d127`. The first became Class A only in its frozen-paragraph form: the
clause form was refused by agy, and the frozen block is the form with a gate
that can pass. The second has a real gate but no functional fixer; the one-row
sentence is a presentation decision, and `/item/868` was fixed by
`bc17dc320` (PR #122).

`t_d297bc22` is the standing counter-example, not a class we can enrol: its six
renderers had green gates and still printed `None`. A green gate certifies that
the thing it checks is true, nothing more. Any class whose gate is "the page
rendered" must say which fact it asserts.

`testing/torture_loop.py` landed, but its class-A/B/C failures are counts, not
defect keys. None of them is enrolable until a failure carries a stable key the
way `testing/torture_probe.py` does; until then they stay on a card.

## 2. The four conditions

A permit may set `auto_merge: true` only when all four are present, and
`python3 testing/autonomy_permit.py --check-permits` refuses the set otherwise:

1. **A reproducing detector.** A command that exits non-zero on the finding and
   prints a stable key. The key names the class, the file and the span — never
   the runner, the clock or a question.
2. **A fixer that is a function.** Same finding, same bytes. It refuses a
   finding outside the class's `allowed_paths`, a finding count over
   `max_findings`, and a match it cannot replace exactly. For the enrolled
   class, the fixer also verifies the canonical block is present after the
   write.
3. **A captured red-before/green-after pair.** The permit holds the command,
   the exit code and the output of both runs, plus the commit they were taken
   at. A green that was never red is not evidence.
4. **An owner-free revert.** The exact commands that put main back, runnable by
   the loop, ending in `testing/merge_pr.py`. If the revert would re-red a
   required check, the condition is missing and the class is Class B — that is
   exactly why `crlf-in-generated-artifact` is not enrolled.

## 3. Enrolment, and agy's one look

Adjudication happens **once, at enrolment** — never per fix at runtime. Each
candidate goes to `agy` in a fresh context (`agy -p … --mode plan`, no session
history) with the finding, the proposed fixer, the gate, the captured
red-before/green-after evidence and the revert path. Its ruling is one of
`deterministic`, `not deterministic`, `deterministic with this change`, and its
objection is copied verbatim into `agy.objection`. `agy.rebuttal` is the
author's response.

A `deterministic with this change` ruling is not enrolled until the change is
implemented and the gate re-captured. That is what happened here: agy required
the live check names and the canonical block to be verified at run time, so the
fixer now verifies the block and `--check-live` re-reads
`.github/workflows/ci.yml` and `testing/merge_pr.py`, refusing on drift.

## 4. The rate limit

Per class, **2 merges per hour**; across all classes, **4 merges per hour**. The
counter is the commit trailer, so there is no second ledger to drift:

```
git log --format=%B --since=<now-1h> | grep -c '^Permit-Class: <class>$'
git log --format=%B --since=<now-1h> | grep -c '^Permit-Class: '
python3 testing/autonomy_permit.py --rate <class>     # exit 1 over the limit
python3 testing/autonomy_permit.py --rate-all         # exit 1 over 4/hour
```

Every permit-produced squash commit carries `Permit-Class: <class>`. At the
limit the loop stops fixing and opens a card; it never queues a third merge or
waits the hour out.

## 5. The blast radius bound

- One class, one run, one PR, one squash commit.
- The fixer writes only paths matching `allowed_paths`, and a `!` entry excludes
  a file the glob would otherwise cover. For the enrolled class that is
  `testing/*.py` minus `merge_pr.py` and the permit runner itself.
- At most `max_findings` findings per run (2 for the enrolled class, 5 for the
  CRLF fixer); over the cap the run refuses and cards it.
- Never touched by any permit: `.github/workflows/`, `testing/merge_pr.py`, the
  ruleset, `AGENTS.md`, `wow-site/absence.py`, and the permits themselves. A
  permit whose `allowed_paths` reaches one of those is refused by
  `--check-permits`.
- The enrolled class changes one contiguous comment block and nothing else; the
  canonical block is fixed text, every line ≤ 78 characters, and the file is
  compiled after the write.

## 6. The owner-free revert

For the enrolled class, `--revert-plan` prints the commands it would run:

```
git fetch origin
git switch -c revert/stale-ruleset-paragraph-<sha7> origin/main
git revert --no-edit <merge-sha>
# edit permits/stale-ruleset-paragraph.json to "auto_merge": false, same commit
git commit --amend --no-edit
git push -u origin revert/stale-ruleset-paragraph-<sha7>
gh pr create --base main --head revert/stale-ruleset-paragraph-<sha7>
python3 testing/merge_pr.py <pr>
```

The revert tree is the tree before the fix, which passed all three required
checks: none of them reads comments, and the detector is not a CI step. The
same commit disables the permit, so the detector cannot re-apply the fix and
loop. A card naming the finding and the reverted commit is opened, and the class
returns to Class B until it is re-enrolled.

A revert is only owner-free when the pre-fix tree was green. That is a
precondition of any permit, and it is the reason `crlf-in-generated-artifact`
is not enrolled: reverting it restores the CRLF and re-reds a required check, so
the revert PR cannot pass the ruleset.

## 7. Running one fix end to end

The enrolled permit runs from the hourly `notthott torture tick`, with no agent
in the loop. The tick keeps a scratch clone at `origin/main`, resets it, and
calls the one command that is the whole cycle:

```
python3 testing/autonomy_permit.py --run --run-dir <the tick's output dir> --base origin/main
```

`--base` is the ref the clone starts from, and it exists so the cycle can be
proved without a fault ever reaching main: a proof run passes a branch carrying a
planted instance, the fix PR is cut from that branch, and main receives exactly
the fixed tree. The cron always passes `origin/main`.

It is quiet when the detector is clean, which is most hours. When it is not:

1. `--check-permits` refuses the whole set first, so a drifted permit stops the
   pass instead of being half obeyed.
2. The detector names the finding, the guard holds it inside `allowed_paths`,
   the cap and the judging-file list, and the rate counter refuses a third merge
   for a class or a fifth in the hour.
3. The fixer rewrites exactly what the detector named; the detector must then be
   green and the file must compile, or nothing is committed.
4. The run writes `run-<stamp>-permit.json` into the tick's output directory,
   cuts `autonomy/<class>-<stamp>`, commits with `Permit-Class:`, `Detector:`,
   `Proof:` and `Cron-Run:` trailers, pushes, and opens the PR.
5. `testing/merge_pr.py` decides the merge. The runner only re-asks a refusal
   that said the checks were still running; it never merges anything itself.
6. The receipt is a second commit, in its own trailer-free PR, because the merge
   sha does not exist until the fix has merged:
   `docs/qa/autonomy/receipts/<class>-<merge7>.json`, holding the tick run id,
   the detector's keys, the `merge_pr:` evidence line and the merge commit.

A refusal at any step is one line and no retry: the PR, if one was opened, stays
for the lander or a person, and the next hourly tick starts from origin/main
again. If the detector is red after the merge, the revert path below is the
response, not a second fix.

The same cycle by hand, for a class being re-enrolled:

```
python3 testing/autonomy_permit.py --check-permits
python3 testing/autonomy_permit.py --detect <class> --json     # exit 1 = findings
python3 testing/autonomy_permit.py --rate <class>              # exit 1 = over limit
python3 testing/autonomy_permit.py --run --dry-run             # detect, fix, print; no git
```

## 8. Class B, and what would enrol it

| Class | Missing | The change that enrols it |
|---|---|---|
| `stale-ruleset-clause` | a gate that proves the rewritten comment is true | a gate that parses each comment's claims against the live `ci.yml` (every check a comment names must exist), and a fixer that replaces the whole comment, not a span |
| `crlf-in-generated-artifact` | owner-free revert | the revert removes the generated artifact (green) and cards the generator, or the detector becomes a loop-owned check instead of a required one — both are owner decisions about what main may lose during a rollback |
| `one-row-source-table` | a functional fixer | one declared table policy (draw a table only at two or more rows), one sentence template owned by one helper, and a gate that parses every rendered table against it |
| `absence-rendered-as-data` | a functional fixer | a committed field → reason-code table, so the reason is a lookup rather than a judgement, and a gate that asserts the rendered phrase equals the phrase that reason owns |
| `torture-unreadable-answer` | an oracle and a product decision | the register decision (`t_002bfa93`) plus a corpus transformed into typed lines with a recorded expected intent per row; a failing row then names the intent and the phrase to add |

Each permit carries agy's ruling and the author's rebuttal verbatim, so the
objection can be re-read when the missing piece is built.
