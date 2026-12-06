# What a pull request nobody is working on needs

`testing/pr_triage.py` asks one question about every open pull request — *is
this still wanted?* — and prints one line per item: the verdict, the evidence
for it, and the action a human should take. An open PR with a number looks the
same whether it is wanted or forgotten, so the answer has to be a sentence with
evidence, not a colour.

```bash
python3 testing/pr_triage.py                  # the live board and the open PRs
python3 testing/pr_triage.py --json           # the same document, machine-readable
python3 testing/pr_triage.py --close-superseded   # the one write it may perform
python3 testing/pr_triage.py --self-test      # planted PR states, each named
python3 testing/pr_triage.py --replay testing/fixtures/pr-triage/cases.json
python3 testing/pr_triage.py --check-bindings
```

Exit codes follow the other gates: **0** nothing to do, **1** the list holds at
least one actionable line, **2** usage, a missing board, or a read that failed.
The age threshold is `AGE_HOURS` in the script (2.0 today); every run prints it
on its first line, so moving it is visible in the diff.

This is a question you ask, not a second control plane. There is no daemon and
no cron job: the weekly hygiene job may call the script once, and a caller that
sees exit 1 is looking at a list for the owner, not at a broken gate.

## The verdicts

| verdict | the condition the tool tests | the evidence the line carries | what happens |
|---|---|---|---|
| `unpushed-work` | a worktree whose path names a board card holds commits the branch's own remote does not have, or uncommitted changes | the card, its column, the branch, the tree, and how many commits are missing from `origin/<branch>` | nothing is pushed; a worker's half-finished commit is not a rescue |
| `parked` | a live card writes a blocked sentence about the PR ("blocked on #165", "#193 is blocked") | the card id, its column, and the sentence | leave it |
| `in-flight` | a live card names the PR AND owns it: the PR's head branch appears in the card's text, or the card id appears in the branch | the card id, its column, and the sentence | leave it |
| `superseded` | either the head is an ancestor of `origin/main`, or every file the PR touches moved on main since it branched and the head's content for those files is main's content byte for byte | the landing commit, or the ancestor sha and the file count | the only verdict the tool may close, with the evidence as the comment |
| `conflicted` | `mergeStateStatus` is `DIRTY` | the conflicted paths from a local `git merge-tree`, the count, and the newest main commit touching them | name it and stop; nothing is resolved |
| `red-and-abandoned` | a check is red or absent, the head has not moved for the threshold, and no live card claims the PR | the failing check with its conclusion, the head age, the threshold | a human reads the run, then closes only if its card is gone |
| `green-and-ignored` | every check's latest run is green, GitHub says `CLEAN` or `BEHIND`, and the head is older than the threshold | the check count, the merge state, the head age, and the `merge_pr.py` invocation | merge through `testing/merge_pr.py`, which stays the only merge path |
| `waiting` | a check is still running, or GitHub has not finished computing the merge state | the pending check names and their state | nothing; a pending check past the threshold is named as a check to restart |
| `young` | nothing above is true and the head is younger than the threshold | the check state, the merge state and the head age | nothing yet |

`BEHIND` is mergeable on purpose: `testing/merge_pr.py` clears it server-side
through the pull-request update API with the head sha pinned, so a green PR that
main outran is still a merge and not a rebase chore.

## The three refusals

These are the rules that keep the tool from tidying up wrong, and each has a
canary in `--self-test`:

1. **It never moves a branch.** `forbidden_verbs()` scans this file's own source
   for a push, a force flag, a server-side branch move and a hard reset, and the
   self-test plants a push and a conflict side into a copy and requires both to
   be named. A tool that decides what is redundant must not also rewrite the
   thing it decided about.
2. **It never resolves a conflict.** The same scan refuses the two conflict-side
   flags and any merge of one branch into another. A `DIRTY` PR is named with
   its files and left alone; resolving it is a judgement about which side is
   right, and that judgement is the owner's.
3. **It never closes a PR a live card names.** `closeable()` is asked at the
   moment of the write, and `parked` and `in-flight` are decided *before*
   `superseded`, so a live card's claim cannot be lost to a branch that happens
   to look redundant. The self-test has a canary for each: a parked PR and an
   in-flight PR both refuse the close, and a superseded PR with no card allows
   it.

Only `close-superseded` is ever performed. `merge` is `testing/merge_pr.py`'s
action and the tool prints the command instead of running it; `resolve-conflict`,
`inspect-red` and `rescue-worktree` are tasks for a person.

## Where each rule came from

Every verdict above was paid for on 2026-12-05 and 2026-12-06, and the canary
column is what stops the rule from quietly disappearing.

| the incident | the rule it became | the canary |
|---|---|---|
| `#184` sat open although `#183` had landed the same work | `superseded` needs a local proof: the head is an ancestor of main, or every touched file moved on main and head equals main byte for byte | `merged-base-redundant` (files moved) and `merged-head-ancestor` (ancestor) |
| `#193` was `DIRTY` because `#190` merged the change underneath it | a local proof outranks GitHub's merge state, so a stale `DIRTY` cannot hide a redundant PR | `conflicted-and-superseded` |
| `#187` had a green pipeline and red goldens for six hours | `green-and-ignored` needs every check green; a red pipeline is `red-and-abandoned`, never a merge | `green-and-behind` and `red-and-abandoned` |
| `#165` was blocked on opening the live board | a blocked sentence about a PR is `parked`, and the line names the card | `parked` |
| `t_1d3a3bd4` and `t_08dab252` each ended with work sitting in a worktree | `unpushed-work` names the card and the branch and pushes nothing | `unpushed-work`, plus the forbidden-verb scan |
| the first live run parked every PR this card's own evidence paragraph listed | `parked` needs the blocked word and the reference in one sentence; a list of numbers is not a claim | `parked` (the sentence shape), and the live run itself |
| the first live run treated a card that merely mentioned a PR as its owner | `in-flight` needs the branch or the card id, not a bare number | `in-flight` |
| the first live run compared a PR branch with `origin/main` and called three pushed branches "nothing was pushed" | `unpushed-work` compares with `origin/<branch>`; only a branch with no remote is compared with main | `unpushed-work` |
| the first live run reported every worktree on the host | ignored files are not unpushed work, and a tree whose path names no board card belongs to `testing/worktree_sweep.py` | the fixture's terminal-card row that stays quiet |
| an adversarial pass wrote "this is not blocked on #165" and the tool parked #165 | a denial is not a blocked claim: `not`, `never`, `no longer`, `nothing is`, `n't` and `un-` before the blocked word cancel the sentence | the five `denial:` checks in `--self-test` |

## What it deliberately does not decide

- **No push, no rebase, no conflict resolution, no merge.** See the refusals.
- **No closure on age alone.** A red PR with no card and no commits for the
  threshold is a line for the owner. Exit 1 means "here is the list", which is
  why the verdict reads `red-and-abandoned` and the action reads `inspect-red`.
- **Nothing about a tree the board has never heard of.** Those are the sweep's,
  and the sweep keeps or removes them by content.
- **Nothing about a branch cut before the public root commit.** With no merge
  base there is no diff against main worth reading; the archive holds that
  history and the sweep keeps the tree.
- **Nothing about an issue number that happens to be an open PR.** GitHub shares
  numbering, so a card quoting issue `#110` reads as a reference to PR `#110`.
  The evidence line quotes the sentence, so a wrong attribution is visible in
  the output rather than silent in a decision.

## The live run at 2026-12-06T03:33Z

`origin/main` was `ffe7977`. The board had 11 open PRs and 137 linked
worktrees; the run produced 14 lines:

```
pr_triage — 14 item(s), threshold 2h, now 2026-12-06T03:33:34+00:00
  [t_30a43cd3] unpushed-work — card t_30a43cd3 (blocked) on avatars/frame-head-region at /home/ian/.hermes/kanban/boards/notthott/workspaces/t_30a43cd3/wt: uncommitted changes; nothing was pushed
  [t_595f8205] unpushed-work — card t_595f8205 (blocked) on site/shape-vs-host at /home/ian/notthott/.worktrees/t_595f8205: the branch is not on origin, 3 commit(s) not on origin/main; nothing was pushed
  #102 in-flight — card t_3ea0a491 (blocked) names it: "PR #102 open (`site/spell-template-prose`), closes #98. ..."
  #157 in-flight — card t_3141a5c8 (blocked) names it: "Checkpoint — implementation committed and pushed, PR #157 open on `site/unnamed-item-rows` (head fcac74a), CI running."
  #165 in-flight — card t_fcfe07a9 (blocked) names it: "**The card gave up, but the work exists as PR #165 — and it is blocked on a real defect, not on ceremony.**"
  #108 conflicted — mergeStateStatus DIRTY; conflicts in 5 file(s): testing/fixtures/chat-read-model/golden/item-868.html, testing/site_gates.py, wow-site/comments.py, wow-site/data/comments/item.json (+1 more); base moved by ffe7977 fix(site): a comment's year matches its page's era (#193)
  #110 conflicted — mergeStateStatus DIRTY; conflicts in 1 file(s): wow-sync/router/scripts/archive_avatars.py; base moved by dc7fb1a claims: every assertion names its falsifier, by class (#186)
  #139 red-and-abandoned — pipeline:FAILURE; last commit 3.3h ago (threshold 2h); no live card names it
  #160 red-and-abandoned — pipeline:FAILURE; last commit 3.5h ago (threshold 2h); no live card names it
  #145 waiting — vendor (no client art in version control):IN_PROGRESS still running; the head has not moved for 4.3h, so this is a check to restart, not to wait for
  #196 waiting — checks red, merge state BLOCKED; a human decides what GitHub is waiting for
  #187 young — checks red, merge state BEHIND, last commit 0.4h ago — younger than the 2h threshold
  #191 young — checks red, merge state BEHIND, last commit 0.3h ago — younger than the 2h threshold
  #195 young — checks green, merge state CLEAN, last commit 0.1h ago — younger than the 2h threshold
pr_triage: 6 actionable of 14 item(s) — 2 unpushed-work, 3 in-flight, 2 conflicted, 2 red-and-abandoned, 2 waiting, 3 young
```

That is the shape of the answer: the two trees nobody is holding, three PRs a
card still owns, two conflicts with their files named, two red heads past the
threshold, and four that are young or waiting for a check.

## What this run does not prove

No open PR was redundant at that moment, so `--close-superseded` printed
`nothing to close` and the closure itself is proven by the fixture only: the
`merged-base-redundant`, `merged-head-ancestor` and `conflicted-and-superseded`
canaries each produce `close-superseded`, and the `parked` and `in-flight`
canaries each refuse it with the card named. A real closure is therefore one
run away, not one change away — the next PR whose content main already carries
is closed by `python3 testing/pr_triage.py --close-superseded` with the evidence
in the comment.
