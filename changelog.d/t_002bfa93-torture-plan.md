### Added

- **The torture loop has a plan: three probe families, an oracle each, and a
  cadence.** `docs/qa/torture/PLAN.md` splits the work into *realism* (oracle: a
  person read the source and said a player asked this), *adversarial* (oracle:
  the base probe's declared intent, inherited through `derived_from`) and *truth*
  (oracle: a query over the same client/server tables), so three probes that all
  answer are no longer one score. It scores four outcomes (`answered` with a
  `right`/`wrong`/`unscored` verdict, `refused`, `searched`, `crashed`, with
  `skipped` excluded as infrastructure) and prints a per-family pass and answer
  rate per run, next to the delta from the previous complete run.
- **A frozen `corpus/` tier and a rotating `probe/` tier**, with four canaries
  across three families: a fixture canary for realism, the two live branch
  canaries for adversarial, and a new extraction canary for truth (`item 19019`,
  which answers with `data-item-id`). Promotion runs probe → three consecutive
  failures → one card → the fix's own pull request → corpus → a complete
  `corpus`-tier run that writes `verified`.
- **The probe key is the triple** query + intent + expected outcome, stored and
  never hashed, and it never becomes the finding key: `defect_key` stays the row
  so a repeat failure is a sighting, per the 63-probes-to-4-defects measurement.
- **Cadence is `nightly` to start**, with `burst` entered by an operator when a
  row is `fixed` and `weekly` earned after four clean nightly runs. The cron wake
  moves to fifteen minutes and the ledger's `next_due` decides whether a wake is
  a run, so `burst` needs no second schedule; the watchdog stays out of band on
  its own systemd timer.

### Changed

- The plan adopts `LEDGER.md`'s artifact names and asks for three schema-3
  additions rather than a second artifact: `probe_family` on each result,
  `yields[].probe_families` for the per-run tally, and `served` — the commit the
  beta was actually serving — on every verifying run, without which a fix can be
  marked `verified` against a beta that never contained it.
