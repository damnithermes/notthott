# Release candidate 1 — 83f4196

Date: 2026-12-08 (ET)
Candidate: `83f4196e36ffdb1bf4a6f24119fc07d63916c324` (`83f4196`)
Branch: `release/v1-0-stability-t_4e5fa6df`
Base: `origin/main` `f735c2a`; two commits ahead (`d848b08`, `83f4196`)
PR: #306 — open; all three required checks SUCCESS at `83f4196`; `mergeStateStatus` BLOCKED on a required review, so not merged.

## The candidate preview

A separate deployment, not production:

- `/home/ian/notthott-preview-83f4196`, pinned to `83f4196`, served at `http://127.0.0.1:8766/`.
- `docs/beta-notes.md` names the served pin; `.pinned-commit` and `.served-commit` are both `83f4196e36ffdb1bf4a6f24119fc07d63916c324`.
- Production `/home/ian/notthott-live` is untouched: no `.pinned-commit`; `.served-commit` is still `7ccf19ebd` (the edge). Nothing was promoted to production.

## The three required checks at the exact head

Run `48194726900` on head `83f4196`:

| Check | Result | Time |
|---|---|---|
| `pipeline` | SUCCESS | 2m55s |
| `portability (static)` | SUCCESS | 4s |
| `vendor (no client art in version control)` | SUCCESS | 5s |

`gh pr checks 306` at `2026-12-08T19:22Z`: all three `pass`.

## Local gate set at the exact head

| Gate | Exit | Result |
|---|---|---|
| `testing/import_stress.py` | 0 | `0 failure(s) across 52 check(s)` |
| `testing/docs_gate.py` | 0 | `0 failure(s) across 52 check(s)` |
| `testing/capability_gate.py --deploy /home/ian/notthott-preview-83f4196` | 0 | shipped-row-answers 2/2 on the preview at `83f4196e3`; objective-coverage 896/2829, baseline 896/2829; all consuming gates pass |
| `testing/question_gate.py` | 0 | every corpus case has provenance and a classified path; scored oracle: realism 23/72, adversarial 2/7, truth 5/21 answered / 46 unscored |
| `testing/site_gates.py` | 1 | `item-description` — expected all 4875 described live items to draw their own text; 83 dropped it, e.g. `[3682, 9297, 10301, 10325, 10713]` |
| `testing/learning_gate.py` | 0 | `PASS — the snapshot is a valid ledger` |
| `testing/portability.py` | 0 | `PASS - no literal home paths, no CRLF artifacts, no cross-module router/ reaches` |
| `testing/promote.py --check` | 0 | `promote check: branch mode — no pin, no page, nothing drifting` |
| `testing/roadmap_gate.py --check-board` | 0 at the step-1 head | `PASS - the snapshot agrees with the doc, the matrix and the board (35 items, board .../kanban.db)` |
| `testing/claims.py --check-debt` | 0 | `PASS - 32 finding(s), every one in docs/qa/CLAIMS-DEBT.md and every row live` |

The capability gate was pointed at the preview deploy, not production, so the shipped-row-answers check actually probed the candidate (`served 83f4196e3`) rather than skipping on a deploy mismatch. The objective-coverage baseline is unchanged at 896/2829.

The roadmap gate was green at the step-1 head when the board was `17eb3d267f6e`. The board has moved since (current fingerprint `4fb74b4aa8a7`); a refreshed snapshot in the RC worktree passes against the current board. The snapshot is a point-in-time projection of a live board; it must be regenerated again at the tag. This is board drift, not a candidate regression.

## The one red, and why it is not a candidate regression

`testing/site_gates.py` fails one case, `item-description`: 83 of 4875 described live items do not draw their own text. The same command at the base `f735c2a`, against the same live data, fails the same case with the same count (`83 dropped it, e.g. [3682, 9297, 10301, 10325, 10713]`). The candidate is a roadmap snapshot refresh and a changelog fragment; it does not touch item rendering or the item data. The failure is pre-existing data drift, present before the candidate and unchanged by it.

This is a real red and it is not softened here. It is a release-blocking defect in the current data, not a regression introduced by this candidate.

## Verdict on release-blocking regressions

**No release-blocking regression introduced by `83f4196`.** The gate set is 8/9 green at the exact head; the single red is the pre-existing `site_gates` item-description data drift, reproduced at the base with the same count. The candidate is a valid RC1 for comparison and its preview is live separately from production.

**RC1 is not a clean v1.0 candidate.** The owner must resolve or explicitly accept the `site_gates` item-description red before the sign-off. The roadmap fingerprint also needs a final regeneration at the tag because the live board has moved.

No release-blocking regression is called green without the check that would catch it: `site_gates` caught the red, the base run shows it predates the candidate, and the capability gate probed the candidate deploy.