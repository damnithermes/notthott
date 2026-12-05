### Added

- **`testing/worktree_sweep.py`** classifies every linked worktree and removes only
  the ones whose work is provably upstream. The rule the owner's adjudicator
  corrected: a worktree's tip is archived under `refs/archive/<date>/<branch>`
  before anything is deleted; worktree removal and branch deletion are separate
  decisions; the merged test is `git cherry` **plus** a net-change check
  (`git diff --quiet origin/main...HEAD`) so a squash- or rebase-merged branch is
  recognised as merged instead of looking forever unmerged; a revert on `main`
  touching the branch's files marks it `suspect-reverted` and keeps it; a worktree
  owned by an open card is `live` and never touched; and `dirty` counts ignored
  content, because removing a worktree takes build output and extracted data with
  it. `--self-test` plants four cases (merged removable, unmerged kept, dirty kept,
  live card kept).

### Fixed

- The first sweep on this host deleted 41 worktrees before that rule existed. Every
  commit it orphaned was parked under `refs/archive/2026-12-05/` (159 refs), and
  `git fsck --lost-found` reports zero dangling commits afterwards.
