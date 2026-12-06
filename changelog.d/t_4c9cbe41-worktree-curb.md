### Added

- **`docs/qa/worktrees/CURB.md` files the leak instead of implying the sweep
  closed it.** It names the two verbs that would stop card worktrees
  accumulating, by their exact shape: a dispatcher teardown on the `done` /
  `archived` transition that keeps an unmerged tip as a ref before removing the
  checkout, and `hermes kanban gc --worktrees`, which the command's own `--help`
  proves absent (it lists `--event-retention-days` and `--log-retention-days`
  only). It records the measurement behind the claim: 118 linked worktrees, 1.6
  GB of checkouts, 98 of 114 board workspaces belonging to terminal cards, and
  two cards (`t_5e9630f6`, `t_d786b382`) whose runs hit the iteration cap after
  their PRs merged and kept their checkouts.

### Changed

- **The weekly backstop now refuses rather than guesses.** The host cron
  (`~/.hermes/scripts/notthott-hygiene-tick.sh`) asks the merged
  `testing/worktree_sweep.py` for the per-tree plan document before it applies
  anything, and prints one named line instead of running `--apply` under a rule
  that has no managed-root or idle guard. Silence is reserved for a run that
  removed nothing and found no unmerged tree older than 14 days. Four states are
  reproduced against both tool versions by
  `~/.hermes/scripts/notthott-hygiene-tick-proof.py`.
