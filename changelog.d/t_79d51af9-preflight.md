### Added

- `testing/pr_preflight.py`: the pull-request gate runs before the pull request
  exists. It builds the packet CI builds — changed paths, diff, intended body —
  and calls `process_watchdog.assess` itself, so a body that would fail in CI
  fails locally under the same finding name, in seconds.
- `block-truncated` and `evidence-mismatched-script` in
  `testing/process_watchdog.py`: the two block-shape faults that cost six CI
  cycles on 2026-12-05, named by shape instead of reported as "missing" fields.
- `testing/agy_packet.py`: a self-contained packet and a bounded call, so `agy`
  can draft an adversarial block; the draft is then assessed like any other
  claim, and an author that cannot answer is `adjudicator-unavailable`.
- `docs/qa/PREFLIGHT.md`: the four valid block shapes with an example quoted
  from a body that passed, and the six recorded faults with their codes.
