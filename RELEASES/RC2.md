# Release candidate 2 — 977400d

Date: 2026-12-09 (ET). Gates run 01:33–01:45 ET.

Candidate: `977400da33df8c09f3c7708440bfacd0669e01ac` (`977400d`), the `origin/main` head at gate time.

This record lands on top of `977400d` and changes no code. The delta against RC1 `dc56cce30` is the sixteen merges in between (`git log --oneline dc56cce..977400d`) plus this record's own files: `wow-site/data/roadmap.json` (regenerated projection), the four `RELEASES/` documents and one `changelog.d/` fragment.

## The candidate preview

A separate deployment, not production:

- `/home/ian/notthott-preview-977400d`, served at `http://127.0.0.1:8766/`, extracted from `git archive 977400d` with the gitignored data trees symlinked from `/home/ian/notthott`.
- `.pinned-commit` was written by `testing/promote.py` (pin `d1c9ef1` → `977400d`, 1 PR added, 0 dropped), not by hand; `.served-commit` is `977400da33df8c09f3c7708440bfacd0669e01ac`; `docs/beta-notes.md` on the preview names that pin. `PREVIEW.txt` states the deployed commit and that it is not production.
- Production `/home/ian/notthott-live` was not touched by this preview and carries no `.pinned-commit` (see the `promote --check` row below).

## The three required checks at the record head

Recorded on the pull request that lands this file; the merge evidence line quoting all three checks is in the card and in `testing/merge_pr.py`'s output.

## Local gate set at the exact head

Run from a clean worktree at `977400d`, with the gitignored data trees linked from `/home/ian/notthott`.

| Gate | Exit | Result |
|---|---|---|
| `testing/import_stress.py` | 0 | `0 failure(s) across 52 check(s)` |
| `testing/docs_gate.py` | 0 | PASS |
| `testing/learning_gate.py` | 0 | `PASS — the snapshot is a valid ledger` |
| `testing/portability.py` | 0 | `PASS - no literal home paths, no CRLF artifacts, no cross-module router/ reaches` |
| `testing/claims.py --check-debt` | 0 | `PASS - 32 finding(s), every one in docs/qa/CLAIMS-DEBT.md and every row live` |
| `testing/question_gate.py` | 0 | `PASS — every corpus case has provenance and a classified path`; scored oracle ran with the live tables, zero model calls |
| `testing/capability_gate.py --deploy /home/ian/notthott-preview-977400d` | 0 | `PASS shipped-row-answers — 2 example row(s) answered on the deploy at /home/ian/notthott-preview-977400d, served 977400da3`; `PASS objective-coverage — 896 of 2829 … baseline 896 of 2829`; every consuming gate passes |
| `testing/roadmap_gate.py --check-board` | 0 | `PASS - the snapshot agrees with the doc, the matrix and the board (35 items)`; snapshot board fingerprint `464986acbaba…`, source `977400da3` |
| `testing/site_gates.py --self-test` | 0 | `PASS self-test: every planted defect failed its case (111)` |
| `testing/site_gates.py` | 0 | `item-description: 4875 described live rows drawn, 232454 served over the route`; `PASS — all chat gates green` |
| `testing/site_gates.py --live` | 0 | `item-description: 4875 described live rows drawn`; `PASS — all chat gates green` |
| `testing/promote.py --check` | 1 | `notes-drift: the host is on the bleeding edge (no pin) but the notes page still describes pin dac824f5c` |

## The one red, and what it is

`testing/promote.py --check` fails because production changed shape at 01:22 ET: `.pinned-commit` was removed and the deploy tick now serves the edge (`b33c5ef`), while the generated notes page on the production host still names the old pin `dac824f5c`. The check is right — a page that describes a pin the host does not have is drift. The candidate did not cause it: the preview pin was written with `NOTTHOTT_LIVE` pointed at the preview directory, and production's `.served-commit` moved before this card wrote anything.

The repair is one of two owner-side acts on the production host: re-pin deliberately (`python3 testing/promote.py <sha>`), or remove the stale page. This card does not write to production, so it reports the red and leaves the choice.

## Comparison with RC1

- `site_gates` item-description: red at RC1 (83/4875, both modes), green at RC2 (4875/4875, both modes) after PR #311/#312 scoped the sweep to the `Description` block. The self-test still kills 111 planted defects, so the green is not a silent pass.
- `roadmap_gate` board fingerprint: red at RC1 (snapshot `4fb74b4aa8a7` vs board `a58626cb3462`), green at RC2 with the snapshot regenerated at this head.
- `capability_gate`: RC1 skipped `shipped-row-answers` (production served `dac824f5c`, no preview existed); RC2 probes the candidate preview and answers both example rows at `977400da3`.
- Everything else: unchanged, green in both.

## Verdict on release-blocking regressions

**No new release-blocking regression in RC2.** Eleven of twelve gate runs exit 0 at `977400d`; the one red is host record drift on production, named above with its repair, not a candidate property. RC1's `site_gates` red is withdrawn with the corrected check recorded here, not softened.

RC2 is a stable candidate for the owner's decision. It is not shipped: `VERSION` stays `0.9.1`, no `v1.0` tag exists, and `RELEASES/SIGN-OFF-v1.0.md` is unsigned. The roadmap snapshot must be regenerated once more at the tag, because a live board keeps moving.
