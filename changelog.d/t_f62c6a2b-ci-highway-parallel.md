### Changed

- **CI's pipeline job runs the whole registry as one parallel step.** GitHub
  runs steps in a job sequentially, so the 57 `--lane` steps spent 170-192 s on
  work `highway.py --full` finishes in ~95 s on the runner host. The job is now
  `python3 testing/highway.py --full --json --receipt "$RUNNER_TEMP/highway-receipt.json"`
  plus one receipt step. Every lane still executes: the cache is off under CI,
  and a cached lane in a CI receipt is a red.
- **`testing/gates_parity.py` keeps the bijection in a grouped mode.** The
  registry is still held to the frozen pre-refactor step fixture (57 lanes,
  commands/env/cwd unchanged), the workflow command is pinned to `--full`, and
  the run's JSON receipt must carry exactly the registry's lane ids. Missing,
  extra, duplicated, `--fast`, a replayed cache and a skip on a non-optional
  lane are each planted and refused in the gate's own self-test. A pipeline that
  is neither shape — per-lane or grouped — refuses.

### Added

- `highway.py --receipt PATH` writes the run's JSON document, on the red path
  too; `--json` still prints it. `gates_parity.py --receipt PATH` checks one
  run, and `--self-test` runs the planted receipt defects alone.
- The grouped receipt self-test runs inside every grouped parity check, so
  `highway.py --prove` proves the receipt check as part of the toll.

### Fixed

- `testing/ci_steps.py` strips one matching outer quote pair from a step's
  `run:` value instead of stripping every quote at both edges, which truncated a
  command that contains a quoted path and made the parsed command disagree with
  the workflow.
