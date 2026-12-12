### Fixed

- **The unattended lander's own record names the body-gate finding codes.** `merge()` has run the `pr_preflight` body gate since #221, so the lane never merged a body nothing inspected — but a refused body skipped with only `"merge_pr refused; see its REFUSED line"`, the codes living on `merge_pr`'s stderr, and a head that could never merge still collected update-and-wait budget. `testing/land.py` now runs `merge_pr.preflight_refusals` — the gate's own entry point, reused by reference, never re-implemented — before it asks for a merge, and skips a refused body with the finding codes named in the lane's line. `merge()` still runs the same gate at merge time: the lane's run is the record, `merge()`'s is the guarantee.

### Added

- **The lander accepts `hermes-subagent/*` heads.** Hermes mints that shape for every subagent worktree (hermes-agent `agent/subagents/worktree.py`), so it is automation-owned like `lane/repair-*`, not a human's branch. The fence is now one tuple, `ACCEPTED_PREFIXES = ("lane/repair-", "lane/docs-", "hermes-subagent/")`; `lane/docs-*` is carried from the #429 ruling (sibling PR #462, unmerged at this base) so the canary set is self-contained — the two changes converge on one tuple. Every other shape — `feat/*`, `docs/*`, `lane/other-*` — is still skipped by name.
