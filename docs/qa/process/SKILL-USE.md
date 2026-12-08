# Skill use, checked instead of asserted

A session can load `deterministic-answers` and `adversarial-skill-validation`,
quote both in a plan, and never apply either. Before this gate, that session and
a session that did the work produced the same artifact: a card with prose. The
repository could not tell them apart, so a green board was a statement about
prose.

`testing/process_watchdog.py` reads the artifact and asks for the proof. It runs
the proof rather than trusting it, and it sends the questions a script cannot
settle to `agy` — batched, cached, and fail-closed.

## Three scopes, three questions

| Scope | When | What it reads | What it refuses that the others do not |
|---|---|---|---|
| `card` | review time, before a merge | the card body **and its comment thread**, the diff from `--base` to `HEAD` plus the dirty tree | a card whose proof exists only in a comment thread the PR does not carry; a dirty tree is evidence here, because review happens before the commit |
| `pr` | local, before a push or a merge (`pr_preflight.py`, then `merge_pr.py`) | the PR body only, the diff from the base to the head | a PR body that is empty, a checkout whose `HEAD` is neither the PR head nor the merge ref whose second parent is it, an uncommitted tree — a PR is bytes, not a workspace |
| `session` | the compaction window | one session transcript (`messages` for a session id, or a transcript JSON): `skill_view` calls, `skills.auto_load`, tool calls and their arguments | a session that loaded a skill, changed a capability script and ran no proof command; a session that changed nothing records `not-applicable` instead of being sent to the adjudicator |

The three do not repeat one another. The card scope judges the author's own
workspace and thread; the PR scope judges the body as it will be merged — the
merge refuses it, since no CI step runs the gate any more; the session
scope judges what a session did, without running anything at all (it is
read-only over a transcript).

## The proof block

Keep-a-changelog style: one block per capability script, at the foot of the body
(or in a comment the review reads). Every value is a command the watchdog
executes from the repository root.

```text
Skill-use: deterministic-answers
Script: testing/foo.py
Self-test: python3 testing/foo.py --self-test
Replay: python3 testing/foo.py --replay testing/fixtures/foo.json
Fixture source: testing/fixtures/foo.json, rows hand-checked from farm.csv on 2026-12-05
Bindings: python3 testing/foo.py --check-bindings
Header: python3 testing/foo.py --header

Skill-use: adversarial
Attack: replay one verdict under an item id the caller did not ask for
Attack command: python3 testing/foo.py --attack replay-id
Attack output: exit 1, "self-test: 7/8 checks passed" — the seventh is the id
Forced change: the cache key now hashes the item id, so a replayed id misses

Skill-use: not-applicable — docs-only: two paragraphs in docs/qa, no script
```

`Skill-use: not-applicable` is the whole alternative, and it carries a reason on
one line. A card that touches no capability script and states no `Plan:` uses it
and passes without a proof. A card that does touch one, or that states a plan,
cannot: the reason is sent to the adjudicator with the file heads, and a FALSE
ruling blocks.

## The anti-ritual table

The point of the gate is that a cheap imitation dies with its own name, not with
a reviewer's suspicion.

| The claim | What is actually run or read | The ritual it kills |
|---|---|---|
| "the self-test passes" | the command exits 0 **and** its output carries an assertion count or a planted-defect line | `--self-test` that prints `ok` and tests nothing → `deterministic-self-test-asserts-nothing` |
| "the replay passes" | `--replay` exits 0, the fixture exists, and its own `source` names where the rows came from | a fixture dumped from the tool's output → `deterministic-replay-fixture-names-no-source` |
| "bindings are checked" | the script declares `BINDINGS` and `--check-bindings` exits 0; `agy_verdict --check-bindings` proves each declared read moves the key and the prompt | a request value hard-coded into the tool → the binding canary goes red |
| "the header has provenance" | the header JSON carries a non-empty `source` and an age (`generated_at` or `content_checked_at`) | `{"header": {}}` → `deterministic-header-no-source` / `-no-age` |
| "we attacked it" | all four fields are present and non-placeholder, then `agy` rules on whether the command, the observed output and the forced change are real | "Attack: tested it, worked" → `adversarial-attack-output-empty` or an `agy` FALSE |
| "not applicable" | a reason of at least 12 characters, and no capability path in the diff — or an `agy` TRUE when the diff disagrees | `not-applicable — n/a` → `not-applicable-without-reason`; a claim over `testing/foo.py` → `not-applicable-refuted` |
| "the block is complete" | a blank line ends a block, so a field after a gap is stranded and the gate scans forward for the block's own field names | a blank line inside a proof block → `block-truncated`, naming the stranded fields, beside the `deterministic-missing-*` it causes |
| "the proof exercises the script it names" | the `Script:` path is a path the diff touches, and every command in the block names it | a command running `testing/other.py` → `evidence-mismatched-script`, naming both scripts; a proof for a file the diff does not touch → the same code |
| "the cache works" | the same unchanged bundle re-checked returns the same verdicts with `calls: 0` | a cache keyed by the run clock → the zero-call canary goes red |
| "agy checked it" | one batched call per card; unreachable, throttled, empty, malformed or missing-item answers are `adjudicator-unavailable` | swallowing the error or mapping it to a pass → the unreachable canaries go red |

## The checks, exactly

For each changed path under `testing/*.py` or `wow-*/router/scripts/**.py`, or
registered in `WOW_SITE_CAPABILITIES` beside `CAPABILITY_PATH` in
`testing/process_watchdog.py` (`wow-site/drop_heatmap.py`), that is not a
gate, test, fixture or process tool (the exclusion is a written list,
`CAPABILITY_EXCLUDE`, not a mood, and it wins over the registry too):

1. A `Skill-use: deterministic-answers` block whose `Script:` is that path. No
   block → `missing-deterministic-proof`.
2. Every command in the block names that script and exits 0, within
   `--timeout` (default 120 s). A timeout or non-zero exit is named by field. A
   command that runs another script, or a `Script:` the diff does not touch, is
   `evidence-mismatched-script` — and a block with no `Script:` line at all is
   `deterministic-missing-script`, never a claim about a file nobody named.
3. `--self-test` output matches an assertion count (`38/38 checks passed`,
   `9 planted defects, all named`) — a silent pass is no assertion.
4. `--replay` names a fixture that parses and carries a `source`; the block's
   `Fixture source:` line names the derivation too. A fixture the tool wrote
   from its own output is the failure this rule exists to stop.
5. The script's source declares `BINDINGS` and the Bindings command calls
   `--check-bindings`.
6. The Header command prints a JSON header with an origin and an age.

A `wow-site/*.py` qualifies only through the frozen `WOW_SITE_CAPABILITIES`
registry, never merely for existing or declaring `BINDINGS`: the census in
`testing/site_gates.py` (`wow-site-capability-census`, which runs on wow-site
PRs) AST-scans `wow-site/*.py` for a top-level `BINDINGS` and requires that
set to equal the registry, naming both drifts — an unregistered-BINDINGS
file, and a registered-but-gone/BINDINGS-less path. A registered script
stripped of its `BINDINGS` is therefore still demanded its proof, and then
refused `deterministic-no-bindings`; an unregistered `wow-site/view.py`,
`search.py`, `server.py` or `comments.py` records `not-applicable` with no
capability path.

For the adversarial skill, at least one block per card that touches a capability
script or states a `Plan:` line. Its four fields are required and non-placeholder;
then the item goes to `agy` with its command and observed output, and a FALSE or
UNDECIDED ruling blocks.

`not-applicable` is mechanically valid only when the diff holds no capability
path. When it holds one, the claim and the diff disagree, and that disagreement
is exactly the adjudicator's remit: one item, one ruling.

`testing/pr_preflight.py` runs this same assessment on an intended pull-request
body before the branch is pushed, by calling `process_watchdog.assess` rather
than restating its rules, and exits with the same codes. `--self-test` substitutes
that function and requires the substitution to be called, so a re-implementation
turns red instead of drifting. `testing/agy_packet.py` can draft an adversarial
block for the packet under review; the draft is appended and assessed like any
other claim, and an author that cannot answer is `adjudicator-unavailable`.

## The local gate

The pull-request proof step was removed from CI (owner order, 2026-12-06), so
the gate is local. `testing/merge_pr.py` runs `pr_preflight.py` before every
merge and refuses a body it fails, under the gate's own finding codes, unless
`--skip-preflight` is passed. A body that can only be answered by the
adjudicator exits 3 with no deterministic finding, which warns and lets a green
merge through; a deterministic finding still blocks.

Enable the pre-push hook once per clone with `git config core.hooksPath
.githooks` (the repository does not set it); it runs the same check before the
push and exits non-zero on a deterministic finding.

## `agy`: one batch, no second call, and a named single point of failure

`testing/agy_verdict.py` is the call shape the decision record fixes
(`docs/decisions/agy-as-adjudicator.md`): one prompt, plan mode,
`gemini-4-neon-high`, `VERDICT: TRUE | FALSE | UNDECIDED`. The watchdog sends
**every** ambiguous item on one card in that one prompt. A loop of one call per
item would spend the weekly budget on the first card and is refused by the
module's shape.

- **Content-addressed.** The cache key is `sha256(canonical request)`: model,
  rule version, and every item's id, question and evidence. No timestamp, no run
  id. An unchanged artifact re-checked is a cache hit and costs zero calls; one
  changed byte is a new key and one new call. The default cache is
  `~/.hermes/cache/notthott/process-verdicts` (`AGY_VERDICT_CACHE` overrides it).
- **130 KB is a wall.** A prompt over 130,000 bytes is refused
  (`prompt-too-large`) before any call. Evidence is never summarised to fit: a
  digest is an opinion wearing the evidence's clothes.
- **Fail closed.** A missing CLI, a timeout, a non-zero exit, a bad envelope, an
  empty response, a missing item or an invented item is
  `adjudicator-unavailable` (exit 3). It is never a pass. `UNDECIDED` and `FALSE`
  block too, with their own names.

**The consequence is named on purpose.** Promotion depends on `agy` being
reachable when a card needs a ruling — locally and in `--scope pr`. CI no
longer runs the pull-request proof step, so nothing turns the pipeline red for
a body any more: `merge_pr.py` refuses the merge instead, with the finding
codes, unless `--skip-preflight` is passed. A stopped board is honest; a merge
on a body nobody checked is not. A PR opened before this gate landed carries no
proof block and is refused until its body does; that is the gate working, not a
flake. A dry run (`pr_preflight.py --dry-run` or
`process_watchdog.py --dry-run`) exits 3 when items would need adjudication,
so nobody can use it as a back door to a pass.

## Canaries and the recorded proof

`python3 testing/process_watchdog.py --self-test` plants each failure and
requires its name: both-skills pass, neither-skills block, a silent self-test, a
script without `BINDINGS`, a header without an age, a replay fixture without a
source, an attack without observed output, an attack with no forced change, an
`agy` FALSE, an `agy` UNDECIDED, four unreachable-adjudicator classes, a
refuted and a missing `not-applicable`, a plan without an attack, a session that
loaded and never applied, a session that changed nothing, a dirty PR checkout, a
PR head mismatch, an empty PR body and a merge-ref checkout, the header age
bound to the artifact's mtime, a registered wow-site script demanded its
proof, unregistered wow-site modules recording `not-applicable`, the wow-site
census naming both registry drifts, a BINDINGS-stripped registered script
still classified and refused `deterministic-no-bindings`, and a session
naming the registered script without a proof command adjudicated. 57 checks, each one a planted defect.

`--replay testing/fixtures/process-watchdog/replay.json` replays hand-written
cases (the fixture names its source); `agy_verdict.py --replay
testing/fixtures/process-watchdog/verdict-replay.json` does the same for the
ruling parser, including the missing-item and invented-item refusals.

The zero-call canary is the one that matters for cost: run the same card twice
with an unchanged bundle and the second document reports `cache: hit`, `calls: 0`.

## Commands

```bash
python3 testing/process_watchdog.py --self-test
python3 testing/process_watchdog.py --replay testing/fixtures/process-watchdog/replay.json
python3 testing/process_watchdog.py --scope card --card <t_id>
python3 testing/process_watchdog.py --scope pr --event "$GITHUB_EVENT_PATH"
python3 testing/process_watchdog.py --scope session --session <session-id>
python3 testing/agy_verdict.py --self-test
python3 testing/agy_verdict.py --check-bindings
```

Exit codes: `0` pass or not-applicable, `1` blocked by a finding, `2` usage or a
failed self-test/replay, `3` blocked because the adjudicator could not answer.

## Ruling log

One entry per adjudication, in the card or commit that consumed it, in the format
`docs/decisions/agy-as-adjudicator.md` fixes. An entry with no `outcome` is an
open adjudication, not a result.

The first entry is this gate's own card, `t_787d422d`:

```text
question:  Is the header-age attack real adversarial validation — a runnable
           command whose observed output forced a named change?
evidence:  testing/process_watchdog.py + the adversarial block in the card
           thread; prompt 2,852 B
model:     agy 1.5.25, gemini-4-neon-high, --mode plan
verdict:   TRUE — "The `sed ... && python3 testing/process_watchdog_attack.py
           --self-test` command is concrete and runnable ... observed_output
           records the exact pre-fix pass (35/35, exit 0) and post-fix failure
           (exit 2, FAIL main reports the artifact's mtime, not the clock)."
accepted:  the command mutates header_document(now, checked) to
           header_document(now); the output records both sides of the fix
rejected:  none
outcome:   process_watchdog.py --scope card --card t_787d422d -> pass,
           1 call; re-run of the unchanged bundle -> cache hit, 0 calls
```
