# Preflight: the objection before the push

`testing/process_watchdog.py` already refuses a pull request whose body does not
prove the skills were used. That refusal used to run in CI, after the pull
request existed, and the clock started at about 200 s per red cycle: on
2026-12-05 six cycles were spent on the *shape* of a proof block rather than on
code, and one more on a substantive fault the shape checks cannot see. The CI
step was removed by owner order (2026-12-06). The gate is local now:
`testing/pr_preflight.py` runs the same assessment before the push, in
seconds, and `testing/merge_pr.py` refuses a body it fails unless
`--skip-preflight` is passed. Each of those faults is cheap to detect and
expensive to discover.

## What it runs

```
python3 testing/pr_preflight.py --body-file pr.md
python3 testing/pr_preflight.py --body-file pr.md --base origin/main --json
python3 testing/pr_preflight.py --body-file pr.md --attack
```

It builds the packet the pull-request scope builds — the changed paths from
`git`, the diff, the intended body — and calls **`process_watchdog.assess`**, the
same function the scope uses (and the one `process_watchdog.py --scope pr` runs
on an event file). That is a requirement, not a convenience: a second
implementation of the rule is the bug this repository keeps catching.
`--self-test` proves the reuse by replacing `process_watchdog.assess` with a
stub and requiring the stub to be called. Every finding the preflight prints is
a finding the pull request would print, under the same name.

The changed set is `testing/process_watchdog.py`'s own reader: the branch diff
from the merge base plus the dirty tree. A preflight runs before the commit
exists, so uncommitted work counts as evidence.

## The four valid shapes

The gate accepts four shapes. Anything else is a refusal; the codes are in the
next section. Every example below is quoted from a pull-request body that passed
this gate on `origin/main`.

### 1. The deterministic block

One block per capability script the change touches. A capability script is a
`testing/*.py` or `wow-*/router/scripts/*.py` path that is not a gate, test,
fixture or process tool; the exclusion list is `CAPABILITY_EXCLUDE` in the gate.

```
Script: testing/triage.py
Self-test: python3 testing/triage.py --self-test
Replay: python3 testing/triage.py --replay testing/fixtures/triage/cases.json
Fixture source: testing/fixtures/triage/cases.json, t_a323f301 copied from the live card, the rest constructed to plant each refusal, expectations written from the rules by hand
Bindings: python3 testing/triage.py --check-bindings
Header: python3 testing/triage.py --header
```

Quoted from PR #204. The rules the gate enforces, in order:

- `Script:` is a path in the diff, and every command in the block names it.
- `Self-test:` exits 0 and prints an assertion count or a planted-defect line. A
  self-test that prints `ok` has asserted nothing the gate can see.
- `Replay:` names a fixture that parses and carries its own `source`; the
  `Fixture source:` line says where the expectation came from too. A fixture
  dumped from the tool's own output is not an expectation.
- The script declares `BINDINGS` and `Bindings:` calls `--check-bindings`.
- `Header:` prints JSON carrying a `source` and an age.

A blank line inside the block ends it. That is the fault `block-truncated`
names; see below.

### 2. The adversarial block

One per change that touches a capability script or states a `Plan:` line. Four
fields, each with a minimum length, and then the block goes to the adjudicator.

```
Attack: quote a card id inside a fenced block on a card that is otherwise clean
Attack command: python3 testing/triage.py --attack fenced-example-id
Attack output: before the fix the planted card was refused — `premise-missing names t_deadbeef, which is not on this board` — though the body only quoted the id to show the rule's shape; the card that documents this tool could not be promoted by it
Forced change: referenced_ids() strips fenced blocks before scanning, so a quotation is not a dependency; --self-test carries the canary and --attack re-measures it (exit 0, verdict promote)
```

Quoted from PR #204. `Attack` needs 8 characters, `Attack command` 10,
`Attack output` 20, `Forced change` 12; a placeholder such as `n/a` is refused.
The fields are a shape check, not a judgement: `agy` rules on whether the command
and the observed output are real, and a FALSE or UNDECIDED ruling blocks.

### 3. The not-applicable claim

True only when the diff carries no capability path. One line, with a reason of at
least 12 characters.

```
Not-applicable: the diff adds an instrument under lab/persona/ and dated records under docs/qa/, and touches no testing/*.py or wow-*/router/scripts/*.py path, so there is no capability script for the proof gate to see. Its own gates are run and quoted above.
```

Quoted from PR #207. When the diff *does* carry a capability path, the claim and
the diff disagree, and that disagreement is the adjudicator's remit: one item, one
ruling. A ruling of FALSE is `not-applicable-refuted`. The preflight does not
pre-judge it; with no adjudicator it exits 3.

### 4. The plan line

A body that states what it changes without claiming a proof still gets checked:
`Plan:` requires an adversarial block, because a plan is a claim about behaviour.

```
Plan: one gate script plus its fixture, a doc, and a changelog fragment; no existing module changes.
```

Quoted from PR #204, which carries the block from shape 2 below it. A `Plan:`
line with no adversarial block is `missing-adversarial-proof`.

## The six faults, and the code that names each

Each row is one CI cycle from 2026-12-05. The fixture set is
`testing/fixtures/pr-preflight/cases.json`; `--self-test` walks it and refuses to
run if a case is missing.

| What the body did | The finding |
|---|---|
| carried no proof block, no `Plan:` line, and no not-applicable reason | `no-proof-evidence` |
| claimed `not-applicable` on a branch carrying a capability file | `not-applicable-refuted` |
| stated a `Plan:` line and no adversarial block | `missing-adversarial-proof` |
| put prose in a field, so the shell ran it (`PASS: not found`) | `deterministic-self-test-failed`, plus `evidence-mismatched-script` and `deterministic-self-test-asserts-nothing` |
| separated a block's fields with a blank line | `block-truncated`, plus `deterministic-missing-*` for the stranded fields |
| wrote `Capability:` where the gate reads `Script:` | `deterministic-missing-script` |

## The two shape refusals

### `block-truncated`

A blank line inside a proof block ends the block, so every field after the gap
reads as absent. On 2026-12-05 both blocks in one body failed this way, twice
each, and the message said "missing" for fields that were present. The gate now
scans forward from the blank line: if the next non-blank lines are the block's
own field names, the finding names them.

```
Script: testing/demo.py

Self-test: python3 testing/demo.py --self-test
```

The finding says the block's fields continue after a blank line and lists them.
The `deterministic-missing-*` findings still fire, because the gate still cannot
read the fields — the shape refusal is what tells a worker why.

### `evidence-mismatched-script`

Two causes on the deterministic side, one name. The `Script:` a block names is
not the script a command runs, or is not a path the diff touches. This is the
objection `agy` raised by hand on 2026-12-05 — a proof whose command exercised
`lab/voice/echo.py` while the body claimed a change to `testing/design_reference.py`
— moved to the cheapest moment.

A block whose `Script:` is absent from the changed paths is no longer skipped
silently: the block proves something about a file the pull request does not
change, and that is the finding.

Since 2026-12-11 the same code guards the adversarial side: an `Attack
command:` whose tokenizer-visible script is outside the changed set — including
an absolute or `..`-escaping path, such as an ephemeral `/tmp` script nobody
provided — is refused as a named finding before an adjudication item is built.
The check reuses the deterministic side's tokenizer, so a script named in a
shell comment cannot fake a match. Ten of the eleven cached UNDECIDED rulings
over 2026-12-05..11 were adversarial items, four decided by exactly this path
comparison, each costing a model call and a clause supplied by hand. What the
checks cannot decide — a bare module invocation, no visible script — still goes
to `agy`: the semantic ruling stays the adjudicator's job, and the
`not-applicable` path is untouched.

## `agy` as author, not only as judge

`testing/agy_packet.py` builds a self-contained packet — the claim, the changed
paths, the diff, the intended body — writes it to a file **before** the call, and
asks `agy` for a drafted adversarial block. `pr_preflight.py --attack` appends the
draft to the body and assesses the result through the same path, so the draft is
adjudicated like any other claim. Neither side closes its own claim: `agy`
drafts, the preflight checks the draft's four fields, and the merge refuses on
the same findings unless `--skip-preflight` is passed.

```
python3 testing/agy_packet.py --claim "..." --changed testing/foo.py \
    --diff-file change.diff --packet-out packet.json --out draft.md
```

Two measured facts about the call shape:

- **Plan mode denies its own shell.** A prompt that invites investigation makes
  `agy` run `Bash`, the mode denies it, and the reply is empty with
  `denied_actions: [{"action": "command"}]`. The drafting prompt therefore states
  that the packet is the only input; with that sentence the same wrapper answers.
- **The packet is on disk first.** The write happens before the call, so a
  timeout leaves the exact input for the next run.

An author that cannot answer is `adjudicator-unavailable`: the preflight exits 3
rather than passing, and the merge warns through when no deterministic finding
is present. A critic that flakes is tolerable — absence reads as refusal — but
an author that flakes must not look like a check that was never written.

## What the preflight cannot see

It is a local run of the same assessment, not the CI run. The CI run read the
pull request's body and the event's head sha; the preflight reads the file you
are about to paste. The merge is the other end now: `merge_pr.py` runs this
check on the body the pull request actually carries, so a body that passes here
is still refused there if it has changed, and a body edited after this run must
be re-run before the push. A body that needs a ruling exits 3 rather than
guessing, and `merge_pr.py` treats that as a warning when there is no
deterministic finding.
