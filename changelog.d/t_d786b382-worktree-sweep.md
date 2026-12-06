### Added

- **`testing/worktree_sweep.py`** classifies every linked worktree and removes only
  the ones whose work is provably upstream. The rule the owner's adjudicator
  corrected: a worktree's tip is archived under `refs/archive/<date>/<branch>` before
  anything is deleted; worktree removal and branch deletion are separate decisions;
  the merged test is `git cherry` **plus** a content test, so a squash- or
  rebase-merged branch is recognised as merged instead of looking forever unmerged;
  a revert on `main` touching the branch's files marks it `suspect-reverted` and
  keeps it; a worktree owned by an open card is `live` and never touched; and
  `dirty` counts ignored content, because removing a worktree takes build output
  and extracted data with it.
- **`docs/qa/worktrees/INVENTORY.md`** records the measured baseline (115 linked
  worktrees, 96 holding commits not reachable from `origin/main`, 1.6 GB under
  `.worktrees`, 620 MB of kanban workspaces, 16 GB of scratch cache), the 12
  `unmerged-work` trees for triage, and the finding that 2.37 GB of the footprint
  is per-worktree copies of the gitignored `wow-sync/databases` tree.
- **`docs/qa/worktrees/SWEEP.md`** states the rule, reproduces the adjudicator's
  verdict verbatim, confirms or corrects the five accumulation causes with
  evidence, and recommends the two missing verbs: a dispatcher teardown on the
  `done`/`archived` transition, and `hermes kanban gc --worktrees`.
- **`notthott-hygiene-tick.sh`** (weekly, no agent) is the backstop: it runs
  `--apply` from `origin/main`, stays silent when nothing moved, and prints one
  line when it removed a worktree or an `unmerged-work` tree passed 14 days.

### Fixed

- **The squash/rebase test asked the wrong question.** `git diff --quiet
  origin/main...HEAD` is merge-base..HEAD — the branch's own change, never empty —
  so the path never fired and every squash-merged branch looked unmerged forever.
  The test is now two-dot over the paths the branch changed, and "no merge base"
  (131 of 223 local branches, after the single-root snapshot) is a named class
  instead of a diff.
- **A reverted branch could be deleted as merged.** The revert check ran after the
  merged decision, so `git cherry` matching the original commit won. The revert
  check now outranks merged.
- **Archive refs could collide on the same day.** `<date>/<branch>` became
  `<date>/<branch>-<sha7>`, created with an empty old-oid so it cannot overwrite.
- **`--apply` refused to guess.** A missing or unreadable board database now makes
  every card-bearing tree `live` and refuses the run (exit 2) instead of treating
  ownership as "no cards". Removals are limited to managed roots, with an idle gate
  and a live-cwd check, and no `--force` is ever used.
- The first sweep on this host deleted 41 worktrees before the rule existed. Every
  commit it orphaned was parked under `refs/archive/2026-12-05/` (159 refs), and
  `git fsck --lost-found` reports zero dangling commits afterwards.
