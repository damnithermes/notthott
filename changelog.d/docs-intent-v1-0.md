### Added

- `docs/intent/notthott-v1.0.md` — the binding statement of intent for notthott.bot v1.0,
  committed by the owner's direction on 2026-12-08. It fixes the answer path (no model),
  the staleness rule (refuse, never serve quietly), the identity rule (browser plus uploaded
  character snapshot, no server-side user data), the scope rule (WoW Forever only), and leaves
  one clause open: what "never stale" is measured against, to be decided in the spec rather
  than guessed. Implementation plan remains `docs/qa/2026-12-07-wowhead-killer-direction.md`.

### Changed

- 2026-12-08, owner decision: `/ask` is in v1.0 as the honest-failure contract, not the
  answer engine; versions are an organizer, not a handcuff.
