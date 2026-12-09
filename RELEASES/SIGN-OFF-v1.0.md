# v1.0.0 owner sign-off packet

Status: **prepared, unsigned. Do not ship v1.0.0 without the owner's signature.**

## The decision being asked for

Approve the v1.0.0 candidate for release, and decide the two open host items named below in writing. Signing this packet is the owner's release decision; it is not the worker's to give.

## The campaign

| Item | Value |
|---|---|
| Campaign start | `origin/main` `f735c2a` (2026-12-08 17:55 ET), roadmap fingerprint stale |
| Step 1 | roadmap fingerprint refreshed via PR #307, merge `dc56cce30` |
| RC1 | `dc56cce30` — eleven gate runs recorded in `RELEASES/RC1.md`; two reds named (board fingerprint, item-description sweep) |
| RC2 | `977400d` — twelve gate runs recorded in `RELEASES/RC2.md`; one red (production notes drift) |
| Record PR | the pull request that lands this packet; the three required checks at its head are quoted in the card's merge evidence line |
| Candidate preview | `/home/ian/notthott-preview-977400d`, served at `http://127.0.0.1:8766/` (loopback only), extracted from `977400d`; pin written by `testing/promote.py` |
| Production | not touched by this campaign; no `.pinned-commit` since 01:22 ET, serving the edge `b33c5ef` |
| `VERSION` | `0.9.1` (unchanged) |
| Tags | no `v1.0` tag exists; `v1.0.0` is not shipped |

## RC1 and RC2 verdicts

- **RC1 `dc56cce30`:** nine of eleven gate runs exit 0. Reds: `roadmap_gate` board fingerprint (snapshot older than a live board) and `site_gates` item-description 83/4875. No candidate-introduced release-blocking regression.
- **RC2 `977400d`:** eleven of twelve gate runs exit 0. The item-description red is withdrawn with the corrected check (sweep scoped to the `Description` block by PR #311/#312; 4875/4875 drawn; 111-canary self-test green). Remaining red: `promote --check`, production notes drift. No new release-blocking regression; stable relative to RC1.

## The open items, stated plainly

1. **Production deploy record.** The production host lost its pin at 2026-12-09 01:22 ET (`.pinned-commit` absent, `.served-commit` = `b33c5ef`, the edge) while its generated notes page still names `dac824f5c`. `testing/promote.py --check` fails on exactly that. Owner decision: re-pin a chosen sha (`python3 testing/promote.py <sha>`), or remove the stale page.
2. **Roadmap snapshot.** A point-in-time projection of a live board; green at RC2's gate time (`464986acbaba…`) and to be regenerated once more at the tag.
3. **Capability oracle.** Low hit rates on the current corpus (realism 0.319, adversarial 0.286, truth 0.192) are honest failures, recorded in `RELEASES/RC2.md`; the gate's pass criterion is provenance and a classified path, and it passes that.

## What the owner is approving

1. `RELEASES/COMPATIBILITY-v1.0.md` as the v1.0.0 compatibility statement.
2. `977400d` as the v1.0.0 candidate, with the production deploy-record decision recorded above.
3. The release path: promote to production, tag `v1.0.0`, update `VERSION` and the release record — only after the signature below.

## Signature

- Owner: ____________________
- Decision: ☐ Approve v1.0.0 candidate ☐ Approve with conditions (conditions: ____________________) ☐ Hold
- Production record: ☐ Re-pin (sha: ______________) ☐ Remove the stale notes page ☐ Hold as is
- Date: ____________________
- Signature: ____________________

**Unsigned.** No tag, no production promotion, and no "v1.0 shipped" statement until the owner signs here.
