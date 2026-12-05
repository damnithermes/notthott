### Added

- The autonomy loop's gate: `testing/autonomy_check.py` parses the iteration
  chain in `docs/qa/autonomy/ITERATIONS.md`, refuses an iteration whose
  `proved` is a claim rather than a command output, refuses a repeated
  `(blocker, change)` pair and a fifth iteration, and answers each of the four
  stopping conditions against the defect ledger, the permits, the merge
  receipts, the tick's own run files and the board's comment history.
  `CONFIRMED.md` is written only for a cycle that passes all four and an agy
  ruling of `verdict: confirm`.
