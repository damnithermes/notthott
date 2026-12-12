# notthott 1.0 bar — the release commit, owner-approved

**Status:** owner-approved. Recorded 2026-12-12, from the owner's interview
(this session); the rulings below are his words, consolidated.
**Supersedes:** the "answer engine is not a v1.0 promise" clause and the
two-release-candidate definition in `docs/intent/notthott-v1.0.md`; the
charter's *default* Wowhead-parity milestone line. The binding constraints in
`notthott-v1.0.md` stand unchanged — the no-model rule now explicitly covers
the engine.

## Outcome

1.0 is the commit at which notthott.bot is live to strangers — hosting via the
owner's existing Nginx Proxy Manager + Cloudflare, already staged, off the
board — and at that commit the ask engine answers free-text questions
deterministically: all 63 torture probes get receipted answers built from the
pinned tables, no model anywhere in the path. Whatever the templates don't
reach gets the refusal rule: the missing input **and** the route, named. Every
proof re-runs green from the signed gate set at that commit. And everything
provable ships: the provable set, measured at RC, is empty.

## User

The stranger — a WoW: Forever player with zero context, asking questions in
their own words.

## Why now

The capability matrix and roadmap are 35/35 shipped; the engine is the delta
between "a site you navigate" and "a site that answers."

## Success — the falsifiable checklist

1. `not-yet` rows = 0, capability gate green — 45/45 answer.
2. Roadmap gate green — board, matrix and snapshot agree.
3. No-model gate green, explicitly covering the engine: hassil templates and
   slot readers only, proven not asserted.
4. Every source stamp inside its bound; out-of-bound input refused.
5. All 63 probes answer with receipted facts; a deliberately beyond-template
   phrasing refuses with the full rule (missing input + route), never a guess.
6. Trust root intact + 7/7 checks at the release commit.
7. **Wowhead-feature coverage:** every Wowhead feature a WoW:Forever player
   would expect — the 3D model viewer a named example (owner, 2026-12-12) —
   is shipped in 1.0, carded, or ruled out on this file with a reason. A gap
   may not be silent.
8. Every page class passes the design audit — persona run against
   `lab/chat/DESIGN.md` and the mockups, its checks planted in
   `testing/style_gate.py`, polish landed with golden-page diffs.
9. The provable set, measured at RC, is empty; post-measurement findings go to
   1.0.x unless they break the visitor promise.
10. Release mechanics: **one RC against live notthott.bot, the owner's eyeball —
   correctness and design — then the tag.**

## Constraints

- No model in the answer path, ever — the engine is vendored hassil templates
  plus slot readers. (`t_760b8c2d` is the spike that proves the engine choice
  before the engine card is written from its numbers.)
- Nothing stale served.
- Hosting is the owner's; public exposure is in scope, the plumbing is not.
- Vendor policy: **hassil only in the answer path**, pending the spike.
  Presentation-layer dependencies (a 3D model renderer among them) may be
  proposed through the vendor manifest's licence/maintenance gate and ruled
  per case by the owner; nothing lands unsignoffed.

## In 1.0

The ask engine (hassil vendoring, template corpus for all 63, slot/route
wiring); the refusal-shape work as the engine's boundary; the full triage
column at approval time — the eleven intake-sweep issues including #231's
Forever-dump flip for `source.drop` and `source.vendor`, the verify-anchor
defects (VA02 leads), the quality-colour preview, the provenance ci step;
plus the design-audit work stream and the pointer-fix amendments this file
carries.

## Out of scope

Phrasings beyond template reach at RC — the community teaches new templates
post-launch; templates are contributed, the manifest gates the engine bytes.
The roadmap's Not-doing lines stand. Runner-account separation stays closed by
design: the site speaks for itself — open source, reproducible, "who runs
this and why" printed — and the community is the adversarial layer after
launch.

## Amendments carried by this ruling

- `docs/intent/notthott-v1.0.md`: the engine-is-v1.1 clause and the two-RC
  definition are superseded by this file (dated notes land there with this
  change). Everything else in that document stands.
- `docs/intent/charter.md`: the *default* Wowhead-parity milestone is overruled
  by this bar, which exceeds parity.
- `docs/qa/v1_0_baseline.md`: its `t_a230b7de` decision-card pointers are stale
  (the card is gone from every board and archive; this file now holds the
  1.0 definition) and its 41-row/5-not-yet counts are superseded by the
  45/0 matrix. A dated correction note lands there; history is not rewritten.
