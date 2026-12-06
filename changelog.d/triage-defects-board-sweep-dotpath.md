### Fixed

- `testing/pr_triage.py` reads the live notthott board (`~/.hermes/kanban/boards/<board>/kanban.db`, `$HERMES_KANBAN_BOARD` first) instead of the stale pre-boards file, and prints the database path and live-card count on every run, so "this PR's card is not live" can no longer come from a frozen board.
- `testing/pr_triage.py` reads `worktree_sweep`'s real interface (`merge_base` + `content_landed`, `reverted_upstream` with its base) and reports a missing or reshaped primitive as `sweep-unavailable` by name instead of dying with `AttributeError: net_change`.
- `testing/triage.py` keeps a leading dot on a declared path, so `.github/workflows/ci.yml` and dotfiles resolve instead of being reported `premise-missing`.
