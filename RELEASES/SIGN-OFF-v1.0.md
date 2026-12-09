# v1.0.0 owner sign-off packet

Status: **prepared, unsigned. Do not ship v1.0.0 without the owner's signature.**

## The decision being asked for

Approve the v1.0.0 candidate for release, and either resolve or explicitly accept the known red below. Signing this packet is the owner's release decision; it is not the worker's to give.

## The campaign

| Item | Value |
|---|---|
| Base | `origin/main` `f735c2a` |
| RC1 | `83f4196` — roadmap snapshot + changelog fragment |
| RC2 | `5469941` — RC1 + `RELEASES/RC1.md`; code identical to RC1 |
| PR | #306, head `5469941`, three required checks SUCCESS, not merged (BLOCKED on required review) |
| Candidate preview | `/home/ian/notthott-preview-83f4196` at `83f4196`, separate from production |
| Production | untouched; no `.pinned-commit`, still served `7ccf19ebd` (the edge) |
| v1.0.0 | not tagged, not shipped |

## RC1 and RC2 verdicts

- **RC1 `83f4196`:** three required checks SUCCESS at the exact head; 8/9 local gates exit 0; the one red is `site_gates` item-description (83/4875), reproduced at the base with the same count. **No candidate-introduced release-blocking regression. Not a clean v1.0 candidate until the red is resolved or accepted.**
- **RC2 `5469941`:** three required checks SUCCESS at the exact head; 8/9 local gates exit 0; the same `site_gates` red, same count and items; no new failure. **No new release-blocking regression; stable relative to RC1. Not a clean v1.0 candidate for the same reason.**

## The one red, stated plainly

`testing/site_gates.py` `item-description`: 83 of 4875 described live items do not draw their own text (`[3682, 9297, 10301, 10325, 10713]` and more). It fails at the base `f735c2a` with the same count. It is a pre-existing data defect, not a candidate regression. The owner must resolve it (fix the data/render path) or explicitly accept it as a known v1.0 limitation. It is not called green.

## Other open items

- The roadmap snapshot is a point-in-time projection; regenerate at the tag because the live board has moved (`4fb74b4aa8a7` at the last gate).
- The capability oracle's low hit rates are honest failures on the current corpus, recorded in `RELEASES/RC1.md` and `RC2.md`; they are not gate regressions and not a reason to soften the red.
- PR #306 is not merged; no production promotion, no tag, no release.

## What the owner is approving

1. The compatibility document `RELEASES/COMPATIBILITY-v1.0.md` as the v1.0.0 compatibility statement.
2. The candidate at `5469941` (or the `83f4196` code, which is identical) as the v1.0.0 candidate, with the site red resolved or accepted in writing.
3. The release path: promote to production, tag v1.0.0, and update the release record — only after the signature below and the red decision.

## Signature

- Owner: ____________________
- Decision: ☐ Approve v1.0.0 candidate ☐ Approve with conditions (conditions: ____________________) ☐ Hold
- Site red: ☐ Resolve before ship ☐ Accept as a known limitation (note: ____________________)
- Date: ____________________
- Signature: ____________________

**Unsigned.** No tag, no production promotion, and no "v1.0 shipped" statement until the owner signs here.