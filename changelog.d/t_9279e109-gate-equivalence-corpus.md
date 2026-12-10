### Added

- **A differential corpus for gate changes (`testing/gate_equivalence.py`).**
  `collect` records the last 100 merged pull requests' per-lane CI verdicts,
  `reproduce` re-runs them locally, and `diff` compares the gate at a pinned and
  a candidate revision over the same trees. 177 of 177 sampled verdicts
  reproduced; a planted failing gate was caught as `verdict-mismatch` and a
  planted blind gate as `bytes-diff`. The claim, the measured limits and the
  remaining work are in `docs/determinism/differential-gate-equivalence.md`. The
  tool carries frozen determinism debt (no `--replay`, `BINDINGS` or `--header`)
  and signs nothing yet.
