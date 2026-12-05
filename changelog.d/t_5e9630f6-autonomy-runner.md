### Added

- The enrolled permit now runs end to end from the hourly
  `notthott torture tick`, with no agent in the loop:
  `testing/autonomy_permit.py --run` detects a finding on a scratch clone at
  `origin/main`, holds it inside the class's `allowed_paths`, rate and cap,
  fixes it, refuses if the detector stays red or the file stops compiling, cuts
  `autonomy/<class>-<stamp>`, commits with `Permit-Class:` and `Cron-Run:`
  trailers, opens the PR, merges through `testing/merge_pr.py` on green checks,
  and lands `docs/qa/autonomy/receipts/<class>-<merge7>.json` on main so the
  merge is evidence a later scheduled run can read. A clean pass prints nothing
  and the cron expression stays the cadence: there is no due-stamp.
- `--run --base REF` is the ref a cycle starts from: the tick passes
  `origin/main`, and a proof run points it at a branch carrying a planted
  instance, so the whole path can be exercised without a fault reaching main.
