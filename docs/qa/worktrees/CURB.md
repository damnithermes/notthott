# The worktree curb

The sweep reclaims checkouts after the fact. This page exists so it is never
mistaken for the fix: the pile grows at the source, and the two verbs that would
stop it do not exist yet.

## The two missing verbs

1. **A dispatcher teardown on the terminal transition.** When a card reaches
   `done` or `archived`, the dispatcher removes that card's workspace. If the
   branch is provably merged, the branch goes with it; if the work is unmerged,
   the tip is kept as a ref and only the checkout goes. 98 of the 114 workspace
   dirs on this host belong to a terminal card, and nothing in the board's
   lifecycle touched any of them.
2. **`hermes kanban gc --worktrees`.** A board-level sweep for workspaces whose
   card is already terminal, with the sweep's classification as its safety test.
   The command does not have this option. It has two, and neither of them looks
   at a working tree:

   ```
   $ hermes kanban gc --help
   usage: hermes kanban gc [-h] [--event-retention-days EVENT_RETENTION_DAYS]
                           [--log-retention-days LOG_RETENTION_DAYS]

     --event-retention-days  Delete task_events older than N days for terminal
                             tasks (default: 30; 0 disables)
     --log-retention-days    Delete worker log files older than N days
                             (default: 30; 0 disables)
   ```

Either verb would remove the need for the backstop below. Neither exists. This
page files the gap; it does not close it.

## What the pile measured

Measured 2026-12-05 19:06 ET against `origin/main` at `5b02f98`:

| measure | value |
|---|---|
| linked worktrees (`git worktree list`) | 118 |
| checkout bytes under `~/notthott/.worktrees` | 1.6 GB |
| board workspaces | 635 MB in 114 dirs, 98 of them a terminal card |
| linked worktrees whose path names a terminal card | 62 |
| gitignored `wow-sync/databases` copies across those trees | 2.26 GB (canonical copy: 1.3 GB) |
| removable under the merged rule today | 1 tree, 11.7 MB (`/tmp/ws`) |

That last row is a `merged` tree outside every root the sweep owns, which the
adjudicated rule keeps and reports. It is also the reason the backstop does not
run against the merged rule as it stands: the rule on `origin/main` has no
managed-root guard, so an unattended `--apply` would delete it.

Two cards finished with their checkouts intact, after their work merged:

- `t_5e9630f6`. PR #128 merged at 16:58 ET. Its run started at 16:44 and hit the
  100-iteration cap at 17:34, after the merge. The checkout at
  `~/.hermes/kanban/boards/notthott/workspaces/t_5e9630f6` is still on
  `plant/stale-ruleset-paragraph-t_5e9630f6`.
- `t_d786b382`. PR #127 merged at 16:52 ET. Its run started at 18:48 and hit the
  same cap at 19:03. The checkout at `~/notthott/.worktrees/t_d786b382` is still
  at `65234e3`.

Both cards are `done`. A timeout is not a lifecycle event the board acts on, and
neither is a merge: the checkout outlives both.

## The weekly backstop

`~/.hermes/scripts/notthott-hygiene-tick.sh`, cron job `notthott hygiene tick`,
`0 4 * * 1` America/New_York, no agent. It copies `testing/worktree_sweep.py`
from `origin/main` on every run, asks it for the plan as a per-tree document,
and only then runs `--apply`. Archive-before-delete is the sweep's own order:
the branch tip goes to `refs/archive/<date>/<branch>-<sha7>` before the checkout
is removed, and the branch is deleted only after the checkout is gone.

Silence is the normal report. The tick prints nothing when the run removed
nothing and no `unmerged-work` or `suspect-reverted` tree is older than 14 days.
It prints exactly one line when it removed something, when such a tree passed 14
days, or when the merged sweep cannot answer the age question.

That last state is the current one. `--json` on today's `origin/main` prints the
class table, not a document, and the rule there has no managed-root or idle
guard; the hardened rule that adds both was PR #160 and still open when this was
written. Until it merges, the tick refuses `--apply` and says so in one line per
week rather than delete an unguarded tree or fail with a traceback. The four
states are proved against both tool versions by
`~/.hermes/scripts/notthott-hygiene-tick-proof.py`, which builds a real repository
and board for each: merged rule → one named refusal, clean run → silence, one
removable tree → one line and an archive ref, an old unmerged tree → one line
naming the card.

The backstop is what we have until one of the verbs above exists. It caps growth
after the fact, it can race a worker that creates or starts work between the
scan and the removal (the idle and cwd checks narrow that window, and they are
only in the hardened rule), and it does not stop a single card from leaving a
checkout behind. The leak is not fixed.

## What retires this page

One of the two verbs lands, and a week passes with no terminal card's checkout
left on the host. Then the tick is redundant, and this file can be deleted with
the cron job that runs it.
