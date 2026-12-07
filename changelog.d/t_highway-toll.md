### Added

- **The highway: one verdict for every gate.** `testing/highway.py` runs the
  registry (`testing/gates.py`, the 56 pipeline steps frozen at `48a59ca`) in
  parallel and prints one fail-closed verdict; a lane that cannot run is a red,
  a seal lane is never cached, skipped or excluded, and `--fast` is the edit
  loop with the slow lanes named out. Each CI step calls `--lane <id>`, so CI
  and the toll run the same registry.
- **The toll proves itself.** `--prove` runs the executor's planted defects
  (nonzero, rc 2/3, hang, missing binary, named skip, seal cannot skip), the
  cache/source-change proof (a repaired gate re-runs and moves the verdict), the
  seal-never-cached check, per-lane invariant coverage (52/56 lanes carry their
  own planted-defect self-test; 3 recorded gaps, named), and the
  pipeline/registry bijection.
- **The parity gate.** `testing/gates_parity.py` refuses the merge if a step is
  dropped, renamed, re-parameterised, or if a required job name moves; it
  compares the old step set, the registry and the live workflow byte for byte
  outside the pipeline job.

### Changed

- CI's pipeline steps route through the registry by lane id; the commands are
  unchanged, and the non-pipeline workflow content is byte-identical.
- `testing/determinism.py --ratchet` now freezes `testing/highway.py` (its proof
  is `--prove`; no `--replay`/BINDINGS yet).
- The toll supplies `RUNNER_TEMP` when a checkout does not, so the client-build
  lane runs as it does in CI.

### Fixed

- The toll caught two things the old loop did not: the new toll script arrived
  without a frozen determinism identity, and the client-build lane assumed CI's
  `RUNNER_TEMP`. Both are now named and green.
