# Release candidate 2 — 5469941

Date: 2026-12-08 (ET)
RC2 head: `54699419330d8391e687f86fc28399fd67a941da` (`5469941`) — RC1 `83f4196` plus `RELEASES/RC1.md`.
Diff vs RC1: one file, `RELEASES/RC1.md`; code identical to `83f4196`.
PR: #306, head `5469941`; all three required checks SUCCESS at the exact head.
Preview: `/home/ian/notthott-preview-83f4196` (`83f4196`) — same code; production untouched.

## The three required checks at the exact head

Run `48196310831` on `5469941`:

| Check | Result | Time |
|---|---|---|
| `pipeline` | SUCCESS | 2m52s |
| `portability (static)` | SUCCESS | 4s |
| `vendor (no client art in version control)` | SUCCESS | 5s |

## Local gate set at the exact head

| Gate | Exit | Result |
|---|---|---|
| `testing/import_stress.py` | 0 | `0 failure(s) across 52 check(s)` |
| `testing/docs_gate.py` | 0 | `0 failure(s) across 52 check(s)` |
| `testing/capability_gate.py --deploy /home/ian/notthott-preview-83f4196` | 0 | shipped-row-answers 2/2 on the preview at `83f4196e3`; objective-coverage 896/2829, baseline 896/2829; all consuming gates pass |
| `testing/question_gate.py` | 0 | every corpus case has provenance and a classified path; scored oracle realism 23/72, adversarial 2/7, truth 5/21 answered / 46 unscored |
| `testing/site_gates.py` | 1 | `item-description` — 83 of 4875 described items do not draw their own text, e.g. `[3682, 9297, 10301, 10325, 10713]` |
| `testing/learning_gate.py` | 0 | `PASS — the snapshot is a valid ledger` |
| `testing/portability.py` | 0 | `PASS - no literal home paths, no CRLF artifacts, no cross-module router/ reaches` |
| `testing/promote.py --check` | 0 | `promote check: branch mode — no pin, no page, nothing drifting` |
| `testing/roadmap_gate.py --check-board` | 0 | `PASS - the snapshot agrees with the doc, the matrix and the board (35 items, board .../kanban.db)` at board fingerprint `4fb74b4aa8a7` |
| `testing/claims.py --check-debt` | 0 | `PASS - 32 finding(s), every one in docs/qa/CLAIMS-DEBT.md and every row live` |

The capability gate points at the preview deploy, so the shipped-row-answers check probed the candidate code (`served 83f4196e3`), not production. The roadmap gate passes against the refreshed snapshot at the current board; the snapshot is a point-in-time projection and must be regenerated at the tag.

## Comparison with RC1

- Code: identical. The only delta is `RELEASES/RC1.md`.
- The three required checks: both SUCCESS; this run at `5469941` is the record.
- Local gates: the same 8/9 result. The `site_gates` red is the same case, the same 83 of 4875, and the same item IDs.
- Capability: the preview is still `83f4196`; the RC2 head is docs-only, so the deploy matches the code.
- Roadmap: the board has not drifted between the two runs at `4fb74b4aa8a7`; the refreshed snapshot passes.

## Verdict on release-blocking regressions

**No new release-blocking regression in RC2.** The only red remains the pre-existing `site_gates` item-description data drift (83/4875), reproduced at RC1, RC2, and the base `f735c2a`. No candidate-introduced regression. RC2 is stable relative to RC1.

RC2 is not a clean v1.0 candidate for the same reason as RC1: the `site_gates` red must be resolved or explicitly accepted by the owner, and the roadmap snapshot must be regenerated at the tag. The owner's sign-off is still required before v1.0 ships; this record is prepared, not shipped.