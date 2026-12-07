# Ruling receipt — the owner's four clarify answers (2026-12-07)

One cold ruling through `agy` (Scruffy), plan mode, read-only. Dated record,
excluded from `claims.py`'s scan by its `ARCHIVE` rule; adds no finding and no
debt row.

## Question

Do the four owner answers A1-A4 supply the clauses the prior UNDECIDED ruling
named as missing, so that the completed reset brief conforms to the written
rules R1-R13? Rule only on conformance; not on whether the decisions are wise,
on the owner's product intent, on authorising an irreversible operation, on the
deploy pin as an authorisation, or on a repo gate's own behaviour.

## Call

```
~/.hermes/scripts/cli_delegate.py --cli agy --mode plan \
  --model gemini-4-neon-high --output-format json --timeout 300 \
  --prompt-file /home/ian/.hermes/cache/scratch/scruffy-answers-adjudication.md
```

`cli_version` 1.5.25, mode plan, `allow_writes` false, duration 58.70 s,
input 18,694 tokens / output 7,618.

Pinned artefact `/home/ian/.hermes/cache/scratch/owner-answers.md`:
commit `a0d051d5320e2bf58fc620cc6ad41c591bcc2266`,
sha256 `dcd1c3995545a5b3f71356b2dbbe33ea9aefffbd8f9ef08e1e2013943e0551bc`.
It reproduces the four answers verbatim, the prior UNDECIDED verdict and reason,
the plan P verbatim, the measured state, and rules R1-R13 verbatim. This is a
fresh adjudication on a new artefact, not a re-ask of the prior claim.

## Verdict

**VERDICT: FALSE**

REASON (verbatim): "A1 supplies the testing/promote.py freeze mechanism (R13,
not an R12 re-tag) and C reproduces Plan P, but A2 and A3 do not supply the
remaining missing clauses B named: A2 omits whether CAPABILITIES.md not-yet
card IDs are kept or stripped (R7), and A3 omits immediate commits (R3), derived
context updates, and doc-linting (R9). A4 also leaves R1, R2, R4-R6, R8, and
R10 dispatch rules unaddressed."

## Handling

FALSE is final. No re-ask for TRUE, no hint, no reworded claim. This ruling is
about conformance of the brief to the reproduced clauses; the adjudicator's
remit does not extend to grading the owner's judgment.

The three unsupplied clauses are the work:
- A2 must say whether `wow-site/CAPABILITIES.md` not-yet card ids are kept or
  stripped (R7).
- A3 must state immediate commits (R3), derived-context updates in the same
  change, and doc-linting (R9).
- A4 must address the triage and card-contract dispatch rules R1, R2, R4-R6,
  R8, R10.

Nothing merged, dispatched, tagged, deployed, pinned, archived, or rewritten.
