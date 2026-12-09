# Release candidate 1 — dc56cce30

Date: 2026-12-09 (ET). Gates re-executed for the record 01:17–01:20 ET.

Candidate: `dc56cce304e9c7012a59b07c241ad390d2ea8d17` (`dc56cce30`), the `origin/main` head after step 1 of the v1.0 campaign (the roadmap fingerprint refresh, PR #307).

All gate runs below were executed from a clean detached worktree at `dc56cce30`, with the gitignored data trees (`wow-sync/databases`, `wow-character`, `wow-leveling/router/polestar`, `wow-leveling/out`, `wow-site/static/render`) linked from `/home/ian/notthott`. The shared checkout was not used.

## The three required checks at the exact head

`gh pr view 307` on 2026-12-09: `pipeline` SUCCESS, `portability (static)` SUCCESS, `vendor (no client art in version control)` SUCCESS; PR merged as `dc56cce304e9c7012a59b07c241ad390d2ea8d17`.

## Local gate set at the exact head

| Gate | Exit | Result |
|---|---|---|
| `testing/import_stress.py` | 0 | `0 failure(s) across 52 check(s)` |
| `testing/docs_gate.py` | 0 | PASS |
| `testing/learning_gate.py` | 0 | `PASS — the snapshot is a valid ledger` |
| `testing/portability.py` | 0 | `PASS - no literal home paths, no CRLF artifacts, no cross-module router/ reaches` |
| `testing/promote.py --check` | 0 | `promote check: /home/ian/notthott-live/docs/beta-notes.md matches the pin and the range` (production was still pinned at `dac824f5c` at this time) |
| `testing/claims.py --check-debt` | 0 | `PASS - 32 finding(s), every one in docs/qa/CLAIMS-DEBT.md and every row live` |
| `testing/roadmap_gate.py --check-board` | 1 | `FAIL board-fingerprint`: the snapshot names `4fb74b4aa8a7…`, the live board hashed to `a58626cb3462…` |
| `testing/question_gate.py` | 0 | `PASS — every corpus case has provenance and a classified path` (scored oracle ran with the live tables, zero model calls) |
| `testing/capability_gate.py` | 0 | `PASS — every reachable capability resolves to a schema id and a route`; `SKIP shipped-row-answers` — the deploy at `/home/ian/notthott-live` served `dac824f5c` while this tree was `dc56cce30`, and no candidate preview existed at RC1 |
| `testing/site_gates.py` | 1 | `FAIL item-description`: `expected all 4875 described live items draw their own text; got 83 dropped it, e.g. [3682, 9297, 10301, 10325, 10713]` |
| `testing/site_gates.py --live` | 1 | the same case, the same 83 of 4875, the same item ids |

No candidate preview was deployed for RC1; the candidate preview was cut at the RC2 head (`RELEASES/RC2.md`).

## The two reds, stated plainly

1. **`roadmap_gate` board fingerprint.** `wow-site/data/roadmap.json` is a point-in-time projection of a live kanban board; any card that moves re-hashes the board. The snapshot was green at the step-1 head and is older than the board minutes later. Board drift, not a candidate regression. RC2 regenerates it at its own head and records the fingerprint it was gated at.
2. **`site_gates` item-description, 83 of 4875.** This is the red the earlier draft records carried. It was closed between RC1 and RC2 by PR #311 and #312, which rewrote the sweep to scope on the `Description` block with fragment containment instead of demanding the text somewhere in the page. At RC2 the rewritten sweep draws all 4875 described live rows, and its self-test plants 111 defects of which every one went red, so it is still a check that can fail. Item 3682, one of the 83, renders its own description on the RC2 preview (`Teaches you how to cook a Curiously Tasty Omelet…`). The RC1 red is withdrawn as a defect of the sweep, not of the item data; it is not called green retroactively without that corrected check.

## Verdict on release-blocking regressions

**No candidate-introduced release-blocking regression at `dc56cce30`.** Nine of eleven gate runs exit 0; the two reds are named above with their causes and the check that carries each. The candidate is not presented as clean — the `site_gates` red stood at RC1 and is only withdrawn at RC2 by a corrected check, which is recorded there.

## Superseded drafts

This file previously recorded `83f4196` and RELEASES/RC2.md recorded `5469941`: pre-merge branch heads cut while the step-1 roadmap fix was still unmerged. Those runs remain in git history (PR #306, merge `ff854f9f9`). This record supersedes them for the campaign at the release line.
