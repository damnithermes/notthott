### Fixed

- **`live_read` said `0 finding(s)` without saying how many routes it read.** The
  JSON carried `findings: []` and nothing else, so a green was unfalsifiable from
  the tool's own output — the suspicious-health pattern `loop_watchdog` exists to
  name. `--json` now carries `probed`, `answered`, a per-route list with the status
  it got, and a provenance header. Human output reads `0 finding(s) on … (29 route(s)
  probed)`.

### Added

- **`live_read` reaches the determinism contract.** `--replay` re-runs the analysis
  over a recorded page through an injected fetcher, so a replay proves the rules
  rather than re-fetching the server; the fixture's expectation was written from the
  page, and replacing the `None` cell with a real value turns the replay red.
  `--check-bindings` proves both declared reads reach the output (two trees, two
  route sets; the document carries the base it was handed). `--header` carries
  build, source and the date the rules were last checked. `findings()` keeps its
  old three-tuple shape so `census.py` is untouched.
