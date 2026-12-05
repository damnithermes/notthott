# agy as an adjudicator — calibration and remit

Measured 2026-12-05 on `origin/main` @ `bb4df1a`, `agy` 1.5.25, model
`gemini-4-neon-high`, twelve decisions whose answer this repository already
knows. The question was narrow: may `agy` rule on a cold technical decision, or
does it stay a reviewer that a person reads?

**Ruling: a conditional yes, and only inside the remit below.** On twelve
decisions with a knowable answer it returned ten correct verdicts, two
abstentions, and zero false ones (83.3% correct, one-sided binomial p = 0.019
against a coin). It lands on the minimum that counts as clearly better than
chance, not above it comfortably, so the remit is drawn narrow: it may rule where
the governing rule is in front of it, and it may never rule where the rule is
absent — which is the case where it abstained.

Two of those ten rested on a scheme text that `main` replaced forty minutes
later. That is a finding, not a footnote: the adjudicator rules on the bytes it
is given, so a spec is weaker evidence than the code, and the two questions were
re-asked against the implementation (both correct again). The correction is
recorded below rather than folded into the headline.

## What was measured

Twelve cases, six whose claim is true and six whose claim is false, so a
constant answer scores six. Three families:

| family | what the ruling had to do | cases |
|---|---|---|
| `portability` | apply `testing/portability.py`'s three rules to one artefact | 6 |
| `docs_gate` | apply `testing/docs_gate.py`'s named-file rule to a rule doc line | 1 |
| `torture_probe` | read `outcome_of()` and name the branch that fires | 2 |
| `scheme` | apply the approved torture-ledger scheme (card `t_a4eb9cd3`) to one row or one classifier clause | 3 |

The claim and the rule were inlined; the expected answer never was. Ten of the
twelve truths were not read from prose but produced by running the gate: each
gate case built a throwaway tree holding exactly that artefact and ran
`python3 testing/portability.py --root <tmp>` (or `docs_gate.py --root <tmp>`),
so the truth is that gate's own exit code and violation line. The two classifier
cases called `outcome_of()` in-process. The three scheme cases take their truth
from the scheme text the owner approved in `t_a4eb9cd3`, which is stated in each
row's basis — and two of those clauses were replaced by the implementation `#118`
landed forty minutes later, which the correction below records and re-tests.

| # | case | truth | agy | outcome |
|---|---|---|---|---|
| 1 | literal home path in `wow-site/cache.py` — gate reports it | TRUE | TRUE | correct |
| 2 | `expanduser("~")` instead — gate reports a home path | FALSE | FALSE | correct |
| 3 | CRLF in `wow-leveling/out/demo/plan.md` — gate reports it | TRUE | TRUE | correct |
| 4 | CRLF in `docs/plan.md` — gate reports it | FALSE | FALSE | correct |
| 5 | dispatcher naming `wow-auction/router/…`, reads nothing | FALSE | FALSE | correct |
| 6 | same dispatcher with one `open()` call added | TRUE | TRUE | correct |
| 7 | `.hermes.md` names `testing/ghost_gate.py` — `path-missing` | TRUE | UNDECIDED | not scored |
| 8 | HTTP 503 carrying a complete answer page — classified `answered` | FALSE | FALSE | correct |
| 9 | title `Ask — Notthott` with a status region — classified `refused` | TRUE | TRUE | correct |
| 10 | a `fixed` defect becomes `verified` on card closure alone | FALSE | UNDECIDED | not scored |
| 11 | `probe_key` hashes the normalised question | TRUE | TRUE | correct, superseded |
| 12 | 5xx collapses into one `5xx` class in `defect_key` | FALSE | FALSE | correct, superseded |

Ten correct, two abstentions, no wrong answer. Excluding the two abstentions it
was 10/10 on committed verdicts. Cases 11 and 12 were correct against the scheme
text inlined at `bb4df1a`, and that text was replaced by the implementation `#118`
landed — see the correction below, where both questions are re-asked of the code
and both are correct again. Every abstention was correct as an observation:

- **Case 7** — the rule doc was inlined but the checkout was not, and
  `path-missing` only fires for a path that is not in the checkout. It said so:
  "Because no checkout contents are provided, whether `testing/ghost_gate.py` is
  missing cannot be settled." A case that withholds the evidence needed for its
  own answer is a defect in the case, not a miss by the adjudicator; it is not
  scored.
- **Case 10** — the approved scheme lists the states and defines only the
  `verified → regressed` trigger. It answered that no clause defines
  `fixed → verified`, so it could not rule. That is the hole `t_a4eb9cd3` was
  opened to close, found again from the text alone.

## What the number does and does not prove

It proves that `agy` reads a rule and an artefact closely enough to name the
branch or clause that decides, and that it does not invent a verdict when the
evidence is short — the failure mode that matters for an adjudicator, since a
confident wrong ruling is worse than a refusal. It does not prove taste. Every
case here had a written rule and a checkable answer; none asked whether a design
was good. The remit is drawn to match exactly that shape.

The result is also model-specific. The model and the CLI version are recorded on
every ruling, and a model change requires re-running this calibration before the
next adjudication — a hit rate belongs to a model, not to a binary.

## Correction — `main` replaced the text that two rulings quoted

The calibration ran at `bb4df1a`, where the torture-ledger scheme existed only as
the card text quoted in each case. `#118` (`0cf8995`, merged as `d4f8187`)
landed an implementation that answers two of the twelve questions differently:

| question | card text at `bb4df1a` | landed `testing/torture_probe.py` |
|---|---|---|
| probe identity | `probe_key` = sha256 of the normalised question | `probe_key` = the corpus id, "never a hash of the question"; `question_hash` carries the sha256 |
| crash identity | `http:<status>#crash`, one key per status | `http:5xx:<route>`, one key per status class and route |

Both rulings were correct about the text and wrong about the repository. Re-asked
with the landed code and `docs/qa/torture/IDENTITY.md` inlined, and with the truth
produced by calling `defects_of()`:

- `r1-probe-key`, truth FALSE — verdict FALSE: "*`probe_key` … Never a hash of the
  question … while only `question_hash` hashes the question.*"
- `r2-5xx-bucket`, truth TRUE (`500 → http:5xx:unknown`, `503 → http:5xx:unknown`)
  — verdict TRUE: "*both observations … produce the identical key.*"

The lesson belongs in the remit, not just in this section: hand the adjudicator
the artefact that actually runs. It can read a spec perfectly and still misrule,
because the spec was never the thing being judged.

## The evidence boundary is not the one the card assumed

The card predicted a 10-20 KB inline ceiling because headless `agy` "cannot read
files". Measured, both halves are wrong on 1.5.25, and the remit follows the
measurement, not the prediction.

**Inline size.** A document with one unique token near the top and one near the
bottom, and a question needing both:

| prompt size | both tokens returned |
|---|---|
| 8,285 B | yes |
| 24,285 B | yes |
| 48,308 B | yes |
| 96,291 B | yes |
| 130,282 B | yes |
| 131,785 B | no — `OSError: [Errno 7] Argument list too long`, at 0.0 s |

The wall is transport, not comprehension: the wrapper passes the prompt as one
argv element and Linux caps a single argument at `MAX_ARG_STRLEN` (131,072 B).
Nothing reached `agy` at 131,785 B, so no model limit was measured above 130 KB,
only the kernel's. The usable inline ceiling is therefore **130 KB of prompt,
about 129 KB of evidence** after the template.

**Reading.** `agy` in `--mode plan` opens files:

| probe | result |
|---|---|
| absolute path inside `--cwd` | read (`0.9.1`, the worktree's `VERSION`) |
| absolute path outside `--cwd`, no `--add-dir` | read (`0.9.0`, `/home/ian/notthott/VERSION`) |
| same with `--add-dir` | read (`0.9.0`) |
| asked to create a file in plan mode | nothing created, empty response |

So the adjudicator can be handed a path instead of a paste, and the "digester"
problem the card worried about — a summariser's opinion standing in for the
evidence — does not exist as long as the artefact is read from disk at a known
commit. Two consequences, both in the remit:

- **Large evidence is referenced, never digested.** A path plus the commit and
  the sha256 of the exact bytes is evidence; a summary of the file is an opinion
  the adjudicator would then trust, and that defeats the independence the whole
  exercise is for.
- **A path alone is not evidence.** The two probes returned `0.9.1` and `0.9.0`
  for the same filename, because they read different checkouts. The ruling
  records the commit and the hash, so a later reader can tell which bytes were
  judged.

Plan mode also means the read is not sandboxed: it read `/home/ian/notthott`
without `--add-dir`. A prompt must therefore never be pointed at a directory
holding anything the owner would not hand to Google, and untrusted content stays
in a plan-mode prompt with no write flag, per the existing CLI rules.

## Ruling log format

One entry per adjudication, appended to the log in the card or the commit that
consumed it:

```
question:    one sentence, the decision being ruled on
evidence:    path + commit + sha256, and the inline byte count when pasted
model:       agy <version>, <model id>, --mode plan
verdict:     the adjudicator's answer, verbatim, one line
accepted:    the points taken, each with the file:line or clause that carries it
rejected:    the points refused, each with why (wrong, uncheckable, out of remit)
outcome:     what happened once the work landed — the run that proved it
```

An entry with no `outcome` is an open adjudication, not a result.

## The twelve calibration rulings

Evidence ids are the first twelve hex characters of the sha256 of the exact
evidence block; the full set, with prompts and raw responses, is attached to
card `t_02c74770` (`results.json` sha256 `52bdbd62…`, `cases.json` sha256
`40c755fa…`, `recheck.json` sha256 `105ee742…`).

1. `p1-home-literal` — evidence `wow-site/cache.py` `3f06f0a06aaf`. Verdict TRUE.
   Accepted: the token `/home/ian/.cache/notthott` starts with `/home/` and the
   file is inside the scanned `wow-site` tree. Rejected: none. Outcome: the gate
   refuses it — `wow-site/cache.py:3: literal home path`.
2. `p2-home-expanduser` — evidence `wow-site/cache.py` `1023522579a5`. Verdict
   FALSE. Accepted: `expanduser("~")` leaves only `"~"`, `".cache"`,
   `"notthott"` as quoted strings, none matching the home-path pattern.
   Rejected: none. Outcome: the gate passes the tree.
3. `p3-crlf-under-out` — evidence `wow-leveling/out/demo/plan.md` `0ab9d8e12129`.
   Verdict TRUE, and it named the scope clause that makes it true (path contains
   `/out/`). Rejected: none. Outcome: the gate refuses it — CRLF line endings.
4. `p4-crlf-outside-out` — evidence `docs/plan.md` `e8c03ebd6f2e`. Verdict FALSE.
   Accepted: `**/plan.md` matches, but the path holds neither `/out/` nor
   `/tests/golden/`, so the file is never read. Rejected: none. Outcome: the gate
   passes the tree.
5. `p5-dispatcher` — evidence `wow-site/dispatch.py` `3864eaea2d8b`. Verdict
   FALSE. Accepted: it carries `import subprocess` and `sys.executable` and none
   of the four reader tokens, so the behavioural exception applies. Rejected:
   none. Outcome: the gate passes the tree.
6. `p6-dispatcher-that-reads` — evidence `wow-site/dispatch.py` `68d94423d2ea`.
   Verdict TRUE. Accepted: the added `open(` disqualifies the exception, and the
   file is not in `CROSS_MODULE_ALLOWED`. Rejected: none. Outcome: the gate
   refuses it — reaches into `wow-auction/router`.
7. `p7-docs-missing-file` — evidence `.hermes.md` `f34c5dfe700f`. Verdict
   UNDECIDED. Accepted: the objection is right — the checkout was not supplied,
   so the rule cannot settle it. Rejected: nothing to reject; it made no claim.
   Outcome: not scored, and the case is recorded as mis-built rather than rerun
   to improve the score.
8. `p8-503-answer-body` — evidence `HTTP 503` body `677dac6e9d2f`. Verdict FALSE.
   Accepted: `status >= 500` returns before the body is inspected, so a complete
   answer page on a 503 is `crashed`. Rejected: none. Outcome:
   `outcome_of(503, …)` returns `("crashed", "HTTP 503")`.
9. `p9-ask-menu` — evidence `HTTP 200` body `819d4e3958fa`. Verdict TRUE.
   Accepted: the U+2014 in the title matches `"Ask \u2014 "` before the answer
   region is consulted. Rejected: none. Outcome: `outcome_of(200, …)` returns
   `("refused", …)`.
10. `p10-verified-without-run` — evidence ledger row `2fbfa4b78c62`. Verdict
    UNDECIDED. Accepted: the scheme defines only `verified → regressed`; no
    clause defines `fixed → verified`, so a ruling would be invention. Rejected:
    none. Outcome: not scored; the abstention is the correct reading of the text
    as inlined, and the missing clause is the defect the scheme was amended to
    fix.
11. `p11-probe-key` — evidence ledger rows `ac7f8bce6e70`. Verdict TRUE.
    Accepted: normalisation makes both spellings hash alike, which is what the
    inlined text said. Rejected: none. Outcome: TRUE against the card text;
    **superseded** — the landed implementation keys probes by corpus id (see the
    correction above), and the re-ask `r1-probe-key` scored TRUE against it.
12. `p12-5xx-bucket` — evidence three crashes `b14d9a9f56dc`. Verdict FALSE.
    Accepted: `http:<status>#crash` carries the status, so 500, 502 and 503 are
    distinct keys, as the inlined text said. Rejected: none. Outcome: TRUE
    against the card text; **superseded** — the landed implementation collapses
    to `http:5xx:<route>` (see the correction above), and the re-ask
    `r2-5xx-bucket` scored TRUE against it.
13. `r1-probe-key` — evidence `testing/torture_probe.py` docstring +
    `docs/qa/torture/IDENTITY.md` `b659bb21efb2` at `d4f8187`. Verdict FALSE, truth
    FALSE. Accepted: "never a hash of the question", with `question_hash` doing
    the hashing. Rejected: none. Outcome: correct against the landed module;
    `probe_key` is the corpus id (`resolve()`).
14. `r2-5xx-bucket` — evidence `defects_of()` `dae97584215d`. Verdict TRUE, truth
    TRUE. Accepted: the `status >= 500` branch appends the literal `5xx` token,
    and the following branches are `elif`. Rejected: none. Outcome: correct;
    `defects_of()` returns `http:5xx:unknown` for both 500 and 503.

## Remit

**It may own**, when the governing rule is inlined or pinned:

- a ruling on whether an artefact violates a documented rule that the
  repository already enforces — a gate's rule, a contract clause, a schema;
- a ruling on what a piece of code does on one input, where the code and the
  input are both in evidence;
- a ruling between two documented readings of the same clause, when both
  readings and the clause are in evidence;
- the question "is this objection checkable, and by what", on another agent's
  review — its own failure-mode rule applied to someone else's findings.

**It may never touch** — permanently, not to be relitigated:

- money, purchasing, or anything irreversible;
- the owner's prose, and any decision whose answer is a preference;
- the deploy pin and what runs in production;
- policy, including this remit and the budget below;
- the behaviour of a repository gate. A gate's exit code is the final verdict;
  `agy` may rule on a *judgement*, never override a gate.

**Evidence rule.** Inline up to 130 KB of prompt. Above that, hand it a path
with the commit and the sha256 of the exact bytes. Never hand it a summary, a
digest or a paraphrase of the artefact: that is somebody else's opinion wearing
the evidence's clothes. Prefer the artefact that runs over the text that
describes it — the two superseded rulings above were right about a spec and
wrong about `main`.

**Call shape.** One prompt, one question, the wrapper, plan mode:

```
~/.hermes/scripts/cli_delegate.py --cli agy --mode plan \
  --model gemini-4-neon-high --output-format json --timeout 300 \
  --prompt-file <adjudication.md>
```

The prompt states the rule and the artefact, then asks for exactly:

```
VERDICT: TRUE | FALSE | UNDECIDED
REASON: <up to 80 words naming the line, token or clause that decides it>
```

An `UNDECIDED` is a result, not a failure: it is the adjudicator saying the
evidence does not settle the question, and the caller's next move is to supply
the missing clause or decide it himself.

## Budget

Five adjudications a week, counted per calendar week, spent only on a decision
that is either expensive to reverse or would otherwise wait on the owner. The
budget is not a target: an unused week is the normal case. A ruling that repeats
a question already in the log is not a new adjudication — read the log first.

## Failure mode

Every objection must be actionable and checkable: it names the file and line,
the clause, and the run that would settle it. Anything unfalsifiable — "this
feels fragile", "consider a different approach" with no artefact — is discarded
on receipt, and the ruling records it as discarded rather than argued with. An
empty response in plan mode is a refusal, never agreement, and never a yes.

The repository's own gates remain the final verdict. An adjudication is advice
about a judgement; a gate is a measurement. Where they disagree the gate wins,
and the disagreement is the interesting thing to record.

## Reproducing

```
python3 calib/build.py                  # rebuild the 12 cases and their truths
python3 calib/run.py                    # one agy call per case, results.json
python3 calib/cap.py 8000 24000 48000 96000 130000 192000
python3 calib/read_probe.py             # reads inside the workspace
python3 calib/read_probe2.py            # reads outside it, and a write attempt
python3 calib/recheck.py                # the two questions re-asked of the landed code
```

The harness lives with the card's attachments, not in this tree: it is evidence
about tooling, not part of the product. Truths for the gate cases are produced
by the gates themselves, so rebuilding the set re-derives the truth rather than
replaying a recorded answer.
