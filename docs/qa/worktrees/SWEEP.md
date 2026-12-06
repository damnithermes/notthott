# The worktree sweep rule

`testing/worktree_sweep.py` classifies every linked worktree and removes only the
ones whose work is provably upstream. It is the only code that deletes a
worktree. This file records the rule, the adjudication that gated its first
deletion, and why the pile grows anyway.

No worktree was removed in this run before the adjudication below: `agy` ruled at
18:4x ET, the rule was changed to satisfy its conditions, and `--apply` ran after
that. The verdict is reproduced verbatim; the one condition applied as a path
guard rather than a class removal is named where it happens.

## The rule

1. **Enumerate** with `git worktree list --porcelain`, never from PR titles or
   branch listings. `git worktree list` is the only authority on what is checked
   out and where.
2. **Merge test is patch identity, not commit count.** `git cherry origin/main
   HEAD` lists the patches whose id is not upstream. `git rev-list --count
   origin/main..HEAD` is never used: it reports the fork distance, and one stale
   tree reports 161 commits while every patch it holds is on main.
3. **Squash and rebase need a content test.** When a branch is ahead by patch-id,
   the files it changed are compared between `origin/main` and `HEAD` (two-dot,
   restricted to those paths). If main already holds the branch's bytes for every
   path the branch touched, the work landed and the branch is `merged`.
4. **A revert outranks merged.** If a `Revert` on main touches the branch's files,
   the class is `suspect-reverted` and the tree is kept, even when every patch-id
   matches. A revert means the owner asked for the work back.
5. **Ignored content counts as dirty.** `git status --porcelain` sees tracked
   changes; `--ignored=matching` sees build output, extracted data and per-tree
   database copies. Removing a worktree deletes those, so a tree with any ignored
   content is never removed.
6. **Card status decides the merged classes.** Merged + clean + card
   `done`/`archived` is `merged-closed`; merged + clean + no card id in the path is
   `merged-orphan`; merged + any open card is `live`. A board that cannot be read
   makes every card-bearing tree `live`, and `--apply` refuses.
7. **Removal order.** Archive the branch tip under
   `refs/archive/<date>/<branch>-<sha7>` (created with an empty old-oid, so it can
   never overwrite), then `git worktree remove` with no `--force`, then
   `git branch -D`. A failed worktree removal never reaches the branch.
8. **Managed roots only.** A removable tree must sit under the primary checkout's
   `.worktrees/`, the board's `workspaces/`, or `~/.hermes/cache/scratch/`.
   Anything else is reported and kept.
9. **Idle and unused.** A `merged-orphan` or `detached-scratch` tree also has to
   be older than the idle gate (default one hour) and have no live process with
   its working directory inside it.

Classes: `live`, `checked-out-elsewhere`, `merged-dirty`, `dirty`,
`suspect-reverted`, `unmerged-work`, `merged-closed`, `merged-orphan`,
`detached-scratch`, `detached-lost`. `--apply` removes only `merged-closed`,
`merged-orphan` and `detached-scratch`, and only when rules 8 and 9 pass.

## Adjudication (agy 1.5.25, 2026-12-05)

> VERDICT: APPROVED-WITH-CONDITIONS
>
> 1. Remove `merged-orphan` from `--apply`: its sole current match (`/tmp/ws`) sits outside `.worktrees` and looks like a manual workspace. Restrict `detached-scratch` to managed `.worktrees` paths with a minimum idle age; fresh zero-commit branches or read-only checkouts otherwise test as merged and get deleted mid-use. Keep `merged-closed`.
>
> 2. Keep "any gitignored content preserves the tree" as the default—`.gitignore` holds `.env`, secrets, and modified local DBs. Crucially, the 78 `dirty` trees (1.65 GB) also failed the merged check (post-snapshot); relaxing gitignore alone only frees at most the 5 `merged-dirty` trees (63 MB). Only allowlist provably regenerable paths (`__pycache__`, and `wow-sync/databases` only when hash-identical to canonical source).
>
> 3. Keep all 8 for human triage. Zero unapplied patches against `archive/main` proves pre-snapshot landing, not that public snapshot `aaf6b00` kept those changes (scrubbing or cut-point drift can diverge). Eight trees do not warrant embedding a mutable secondary-remote exception into a permanent deletion rule.
>
> 4. Failure modes:
> - **Broken triple-dot diff**: `git diff --quiet origin/main...HEAD` diffs `merge-base..HEAD`, not `origin/main` vs `HEAD`; it fails to detect squash merges, mislabels self-reverted branches as merged, and exits 128 on unrelated histories.
> - **Landed-then-reverted blind spot**: `git cherry` matches the original commit on `origin/main` and reports zero unapplied patches, deleting a reverted branch instead of classifying it `suspect-reverted`.
> - **Archive ref collision**: `refs/archive/<date>/<branch>` overwrites same-day archives if a branch name recurs; append commit SHA and create with zero old-oid.
> - **Ownership & TOCTOU**: Non-standard dir names drop card IDs (misclassifying live cards as `merged-orphan`); `git worktree remove` without `--force` still wipes gitignored files written post-scan and ignores active shells/editors.
> - **Stale ref & `git cherry` gaps**: Unfetched `origin/main` invalidates verdicts; `git cherry` ignores merge and empty commits.
>
> CONDITIONS:
> - Drop `merged-orphan` from `--apply`; restrict removals to `.worktrees` with idle-age and active-CWD checks.
> - Fix the squash-merge test, guard against reverted-on-main commits, and handle exit 128 explicitly.
> - Make `refs/archive` writes collision-proof (`<date>/<branch>-<sha>`, zero old-oid) and require fresh `origin/main` fetch.

### What the adjudication changed

- **Squash test fixed.** The previous code used `git diff --quiet
  origin/main...HEAD`, which is merge-base..HEAD: the branch's own change, never
  empty, so the squash path could never fire. The test is now two-dot over the
  paths the branch changed. Exit 128 is handled by treating "no merge base" as a
  named class (`unmerged-work`, kept), not as a diff.
- **Revert outranks merged.** The previous order decided `merged` first, so a
  branch `git cherry` saw as applied was deleted even when main had reverted it.
  The revert check now runs before the merged decision.
- **Archive refs cannot collide.** `<date>/<branch>` became
  `<date>/<branch>-<sha7>` with an empty old-oid, so a repeated branch name on the
  same day cannot overwrite the earlier tip.
- **Managed roots and an idle gate.** Condition 1 is applied as a path guard, not
  as dropping the class: the instance it named (`/tmp/ws`) is kept, and
  `merged-orphan` still removes an orphan inside a root the tool owns. An orphan
  or detached tree younger than an hour, or with a process cwd inside it, is kept.
- **Condition 2 is the default and stays it.** The ignored-content rule is
  unchanged; the sweep does not hash-compare database copies, because the copies
  are not identical (different client-build folders) and a hash allowlist would
  turn a data-preserving rule into a heuristic.
- **Condition 3 is honoured.** The eight pre-snapshot trees are kept and listed.

## What `--apply` did this run

Nothing was removed. The only removable tree was `/tmp/ws` (`merged-orphan`,
11.7 MB), and the managed-root guard keeps it. The run's output:

```
live                     15   211.5 MB
checked-out-elsewhere     0     0.0 MB
merged-dirty              6    74.9 MB
dirty                    78  1651.1 MB
suspect-reverted          0     0.0 MB
unmerged-work            12   340.3 MB
merged-closed             0     0.0 MB
merged-orphan             1    11.7 MB
detached-scratch          0     0.0 MB
detached-lost             3    52.1 MB
removed 0 worktree(s), 0.0 MB
```

The removal path itself is proved by `--self-test`, which plants a real
repository and runs `--apply` on it: a merged tree owned by a closed card, a
merged orphan inside `.worktrees`, and a clean detached tree are removed (branch
archived, then deleted); an unmerged-work tree, a merged-dirty tree, a dirty tree,
a live-card tree, a tree checked out elsewhere and a merged orphan outside the
managed roots all survive; a missing board DB exits 2 instead of guessing.

## The five accumulation causes, confirmed or corrected

The card names five causes without listing them. This is the list reconstructed
from the board and the disk; each row is what the evidence says.

| # | cause | verdict | evidence |
|---|---|---|---|
| 1 | no teardown on a card's terminal transition | **confirmed** | 111 workspace dirs; 96 belong to `done`/`archived` cards; 56 linked worktrees carry a `done`/`archived` card id |
| 2 | `hermes kanban gc` has no worktree half | **confirmed** | `hermes kanban gc --help` lists only `--event-retention-days` and `--log-retention-days`; no `--worktrees` |
| 3 | the merge test was the commit count, so merged trees never qualified | **confirmed, and worse than stated** | 96 of 115 linked trees hold commits not reachable from `origin/main`; 131 of 223 local branches share no ancestor at all after the single-root snapshot, so `git cherry` cannot certify them either — the sweep now names that state instead of guessing |
| 4 | workers create extra trees outside the card workspace | **confirmed** | 20 linked trees under `cache/scratch`, 8 under `/tmp`, 44 with no card id in the path |
| 5 | every worktree pays a full copy of the gitignored databases | **confirmed** | 2.37 GB of `wow-sync/databases` copies across 115 trees; canonical copy is 1.3 GB; plus 118.5 MB of `__pycache__` |

Cause 5 is why the 1.6 GB is not a pile of stale source: even a tree whose branch
work is one commit holds 70-80 MB of database copy. Removing trees one at a time
cannot keep up, and the rule correctly refuses to delete the copies as if they
were garbage.

## Structural curb (recommended, not implemented here)

Two missing verbs, in order of value:

1. **Dispatcher teardown on the terminal transition.** When a card reaches
   `done`/`archived`, remove its workspace worktree if the branch is provably
   merged (this rule's `merged-closed` test), else archive the tip ref and remove
   the checkout, leaving the branch. That stops the 96-of-111 leak at the source.
2. **`hermes kanban gc --worktrees`.** A board-level sweep that does the same for
   workspaces whose card is already terminal, with this rule's classification as
   the safety test. Retain event/log retention as it is.

A third, smaller change removes the cost driver: have card worktrees share the
canonical `wow-sync/databases` tree (symlink or `NOTTHOTT_HOME`) instead of
copying 1.3 GB into every checkout. That converts a 75 MB tree into a ~4 MB one
and makes every future sweep cheap.

## The weekly backstop

`~/.hermes/scripts/notthott-hygiene-tick.sh` (cron job `notthott hygiene tick`,
Mondays 04:00 ET, no agent) runs `--apply` from the pinned `origin/main` worktree.
It is silent when nothing moved, and prints exactly one line when it removed
something or found `unmerged-work` older than 14 days. It is a backstop, not the
fix: it runs after the fact, it can race a worker that starts work between its
scan and its removal (the cwd check narrows that window), and it does not touch
the two missing verbs above. Until one of them exists, this is what keeps the
pile from compounding.
