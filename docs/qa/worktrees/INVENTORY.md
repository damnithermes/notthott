# Worktree inventory

Measured 2026-12-05 18:55 ET against `origin/main` at `a787797`, by
`python3 testing/worktree_sweep.py --dry-run --json`. Nothing is removed by this
document; the removal decision and the rule it follows are in
[SWEEP.md](SWEEP.md).

## Baseline and now

| measure | card baseline | measured 2026-12-05 18:55 ET |
|---|---|---|
| linked worktrees | 135 | 115 (+ the primary checkout) |
| HEAD holds commits not reachable from `origin/main` | 98 | 96 |
| HEAD at/behind `origin/main` | 36 | 19 |
| `.worktrees` on disk | 1.6 GB | 1.6 GB in 57 trees |
| kanban workspaces | 689 MB | 620 MB in 111 dirs |
| `~/.hermes/cache/scratch` | 16 GB | 16 GB |

The gap between 135 and 115 is the first sweep: 41 worktrees were removed before
this rule existed (`changelog.d/t_d786b382-worktree-sweep.md`), every tip parked
under `refs/archive/2026-12-05/`, and `git fsck --lost-found` reported zero
dangling commits afterwards. New cards have been creating worktrees since, which
is why the count did not fall to 94.

## Classes, with byte cost

`mb` is the checkout's own bytes (`.git` excluded — a linked worktree's gitdir
points into the shared store, so counting it charges one tree for the whole
repository). `removal` is what `--apply` will do.

| class | count | MB | removal |
|---|---:|---:|---|
| `live` | 15 | 211.5 | keep — primary, or card open/unknown |
| `merged-dirty` | 6 | 74.9 | keep — patches upstream, tree holds data |
| `dirty` | 78 | 1651.1 | keep — unlanded work and/or uncommitted content |
| `unmerged-work` | 12 | 340.3 | keep — listed below for triage |
| `merged-orphan` | 1 | 11.7 | keep — unmanaged path (`/tmp/ws`) |
| `detached-lost` | 3 | 52.1 | keep — HEAD off `origin/main` |
| **total** | **115** | **2341.6** | **0 removable this run** |

No `merged-closed` or `detached-scratch` tree exists any more: the pre-rule sweep
took the clean merged pile, and what remains either holds data (`dirty`,
`merged-dirty`), is unproven (`unmerged-work`, `detached-lost`), is still in use
(`live`), or sits outside the managed roots (`/tmp/ws`).

## Unmerged-work, for triage

`ahead` is `git cherry origin/main HEAD` (patches whose id is not upstream);
`archive` is the unapplied count against `archive/main`, the pre-swap history.
The two disagree because the public history is a single-root snapshot: 131 of 223
local branches share no ancestor with `origin/main`, so patch-id cannot certify
them at all.

| worktree | branch | card | ahead | archive | tip (ET) | MB |
|---|---|---|---:|---:|---|---:|
| `~/notthott/.worktrees/agents-merge-rule` | `docs/agents-merge-rule` | — (no card) | 151 | 0 | 2026-12-05 00:50 | 30.5 |
| `~/notthott/.worktrees/history-doc` | `docs/history` | — (no card) | 148 | 0 | 2026-12-04 23:55 | 30.5 |
| `~/notthott/.worktrees/ci-concurrency` | `ci/concurrency` | — (no card) | 137 | 0 | 2026-12-04 21:45 | 30.2 |
| `~/notthott/.worktrees/t_d512ddfe` | `wt/t_d512ddfe2` | t_d512ddfe (done) | 136 | 2 | 2026-12-04 21:25 | 30.2 |
| `~/notthott/.worktrees/t_71883692` | `wt/t_71883692` | t_71883692 (done) | 120 | 0 | 2026-12-04 16:37 | 29.6 |
| `~/notthott/.worktrees/t_79814d39` | `wt/t_79814d39` | t_79814d39 (done) | 120 | 0 | 2026-12-04 16:37 | 29.6 |
| `~/notthott/.worktrees/t_cd3b0093` | `wt/t_cd3b0093` | t_cd3b0093 (done) | 120 | 0 | 2026-12-04 16:37 | 29.6 |
| `~/notthott/.worktrees/t_d68e88d9` | `wt/t_d68e88d9` | t_d68e88d9 (done) | 120 | 0 | 2026-12-04 16:37 | 29.6 |
| `~/notthott/.worktrees/t_f964acc7` | `wt/t_f964acc7` | t_f964acc7 (done) | 120 | 0 | 2026-12-04 16:37 | 29.6 |
| `~/notthott/.worktrees/t_7b7f61c2` | `wt/t_7b7f61c2` | t_7b7f61c2 (done) | 110 | 0 | 2026-12-04 14:18 | 29.4 |
| `~/notthott/.worktrees/t_f13db3e4` | `wt/t_f13db3e4` | t_f13db3e4 (archived) | 110 | 0 | 2026-12-04 14:18 | 29.4 |
| `/tmp/audit` | `determinism/audit` | — (no card) | 2 | 79 | 2026-12-05 18:32 | 12.1 |

Eight of the twelve show zero unapplied patches against `archive/main`: their work
landed before the public swap, and the snapshot is the only reason `origin/main`
cannot prove it. The sweep keeps all twelve anyway — the adjudicator's condition 3
was explicit that pre-snapshot landing does not prove the snapshot kept the
changes, and eight trees do not justify embedding a secondary-remote exception in
a permanent deletion rule. A human can retire the eight after checking the
snapshot; `t_d512ddfe` (2 patches) and `/tmp/audit` need a content read first.

## Kept behind a guard

- `/tmp/ws` — `merged-orphan` (11.7 MB): every patch upstream, clean, no card.
  It sits outside `.worktrees`, the board's `workspaces/` and the scratch cache,
  so the adjudicated rule reports it and refuses to touch it.
- Six `merged-dirty` (74.9 MB): patches upstream, but the tree holds ignored or
  uncommitted content. Four carry a `done` card; one is the shared scratch tree
  for `t_7dfa15bc`; one is `/tmp`-adjacent work.
- Three `detached-lost` (52.1 MB): HEAD is not reachable from `origin/main`, and
  one holds a tracked edit. Not provably dead.

## What the 1.6 GB actually is

Deleting a 12 MB worktree does not delete 12 MB of source. Across the 115 linked
trees:

- **2.37 GB of gitignored database copies** under `wow-sync/databases` (the
  canonical checkout's copy is 1.3 GB). Every worktree carries its own; the
  copies are not byte-identical because they hold different client-build folders
  and snapshots.
- **118.5 MB of `__pycache__`**, one per worktree.

Those two account for the whole measured footprint (`du` says 1.6 GB under
`.worktrees`; the class table's 2.34 GB adds the 29 kanban workspaces and the 20
scratch trees). The rule treats ignored content as data nobody else has, so it
keeps the trees, and the right curb is not deletion: it is sharing the database
tree, or tearing the worktree down when its card closes (see `SWEEP.md`).

## Before/after byte totals

| moment | linked worktrees | `.worktrees` | removed by a sweep |
|---|---:|---:|---:|
| card baseline (pre-rule) | 135 | 1.6 GB | — |
| after the pre-rule sweep (PR #127) | not recorded | not recorded | 41 (159 tips archived) |
| after this run (18:55 ET) | 115 | 1.6 GB | 0 (1 guarded, 11.7 MB) |

The two measured endpoints are the point: 41 worktrees were removed in between,
and `.worktrees` is the same size now as at the baseline. Removing trees one at a
time is not keeping up with the ones cards create — the accumulation is
structural, not a backlog of leftovers.
