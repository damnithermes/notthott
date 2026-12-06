### Added

- **The torture ledger has a written home and a closing rule.**
  `docs/qa/torture/LEDGER.md` records why the ledger is the tracked
  `docs/qa/torture/ledger.json` rather than GitHub issues or the kanban board,
  what a row and a sighting are keyed by, who may make each state transition, and
  what a card must show before it closes: a complete corpus-tier run that the
  ledger records as `verified`, with the `run_id` quoted. A regression reopens the
  same card, and the gate refuses a `regressed` row that names a different one.
- **The schema it binds is `torture-ledger/3`**, implemented by `t_43231efe`:
  per-family outcome counts and verdicts in `yields`, `cadence`, `cadence_since`
  and `next_due` owned by the ledger with cron as the only trigger, a
  `carried_in`/`new_keys` pair that proves no defect row was silently dropped,
  and a stale-`fixed` assertion so a fix that landed without a verifying run goes
  red instead of looking done.
- **Two rates, because one lies.** `answer_rate` is answered over probes and
  `pass_rate` is answered-and-right over probes, so the committed 4/63 baseline
  stays an `answer_rate` and the arrival of scoring cannot read as an improvement.

### Changed

- `docs/qa/torture/IDENTITY.md` and `README.md` point at `LEDGER.md` for the home,
  the owners and the closing rule, instead of deferring the decision.
