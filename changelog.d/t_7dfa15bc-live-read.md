### Added

- **The hourly census reads the served words.** `testing/live_read.py` adds three
  rules to the census's live half: a placeholder-free route the capability
  manifest publishes must answer, a fact cell must not hold `None`, `N/A` or
  `0 bytes`, and the served commit must be the pin once the deploy tick's grace
  has passed. `--self-test` plants every defect and each goes red naming its own
  rule; a clean run on the beta is zero findings.

### Fixed

- **A dead published route is a filed defect, not a visitor's surprise.** The
  census previously read links and refusals only, so a manifest surface that
  stopped answering was invisible until someone clicked it.
