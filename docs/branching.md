# Branching: what `beta` means on this repository

> **Superseded in part 2026-12-07 by owner ruling.** The demo no longer defaults
> to `origin/main`: the owner needs a named always-latest ref he can watch and
> Dwight can test, so the demo serves `origin/bleeding-edge` (moved from the
> trunk by the land tick's sync step) and the pin is a freeze, not the default.
> This record stays as the reasoning; the rule that changed is
> [*The demo ref*](#the-demo-ref-2026-12-07) below.

Decision record, 2026-12-05. The owner asked whether the project needs two
long-lived branches, `beta` and `dev`, to serve him a version he can test and to
track what is and is not fixed.

Recommendation: **no second branch. Option D — an explicit promotion record.**
The reasoning, the measurements behind it, and what would reverse it are below.

## What exists today

- `main` is the only line of work. Branches are disposable and land by squash
  merge (`CONTRIBUTING.md`, *Branches and review*); `testing/merge_pr.py` is the
  merge path and refuses a head whose latest run of any check is not green.
- The site the owner tests is a deploy checkout, `~/notthott-live`, rebuilt by
  `~/.hermes/scripts/notthott-deploy.sh` on a 15-minute `hermes cron` job from
  `git archive <the pin>` (or `origin/bleeding-edge` when nothing is pinned),
  then restarted as `notthott-site.service`.
- Two files, two jobs: `~/notthott-live/.pinned-commit` is what the tick is told
  to serve and `~/notthott-live/.served-commit` is what it actually extracted.
  The old script had only the second and read it back as the first, so it served
  "the newest main" — a record cannot also be the instruction, because the next
  tick overwrites it. Both exist now, and `testing/promote.py` writes the pin.
- `v0.9.0` is a tag on `889ecad`, cut from `main` with `RELEASES/0.9.0.md`. It is
  a snapshot, not a served line. Nothing else is tagged.
- One host, four self-hosted runner registrations, three required checks per PR
  (`pipeline`, `portability (static)`, `vendor (no client art in version control)`).

## The three measurements

The repository was created on 2026-12-05 at 01:13 EST, so "this week" is this
repository's first eleven hours. Every number below is the whole population, not
a sample.

### 1. How long `main` stays still

```
$ git log origin/main --since='7 days ago' --format='%ct|%s' | grep -cE '\(#[0-9]+\)'
28
$ python3 -   # gaps between those 28 merge commits
merges 28 span_h 11.0 median_gap_min 11.3 mean_gap_min 24.5 min_gap_min 3.2 max_gap_min 300.1
```

The median gap is 11.3 minutes, and the mean is dragged up by one quiet stretch
from 05:57 to 10:57. In the busiest hour (12:00–12:59 EST) five PRs merged. Main
is not a line that sits between releases; it is a line that moves a dozen times
an hour while cards are running.

### 2. How often the served commit moves

The deploy ticks every 15 minutes and rebuilds only when the tip changed. Taking
the 46 quarter-hour ticks between the first merge and the last, and comparing
each tick with the merge commits that existed by then:

```
$ python3 -   # 15-minute ticks vs merged tips
ticks 46 served_sha_changed 20 share 43 %
```

The sha the owner is testing changed on 20 of 46 ticks, 43%. Since 11:00 EST it
changed on six consecutive ticks (11:00, 11:15, 11:30, 11:45, 12:00, 12:15). That
is the complaint, measured: the ground moves under him every quarter hour that
work is landing.

### 3. How often `main` is red

```
$ gh api --paginate 'repos/damnithermes/notthott/actions/runs?event=push&branch=main&per_page=100' \
    --jq '.workflow_runs[] | [.created_at[0:10],.conclusion] | @tsv' | sort | uniq -c
      1 2026-12-05	failure
     28 2026-12-05	success
```

One red of 29 push runs, 3.4%. The failure is run `47546570820` on the merge of
#35: `pipeline` failed `import_stress` with `FAIL name_from_client folders=[]`
and `FAIL name_separator folders=[]`, both cases worth zero folders — the fixed
scratch path that two runner jobs shared. Four minutes later #52 (`dea1578`) gave
each process its own sandbox root and the same job has been green since. The one
red on main this week was the harness racing itself, not the product, and it was
fixed on `main` in four minutes.

A `beta` branch cannot fix a red `main`; it would only have been red one commit
later.

### 4. What the second frontier would cost

At 12:25 EST, with ten PRs open:

```
$ gh pr list --state open --json number,mergeable,mergeStateStatus
Counter({('CONFLICTING', 'DIRTY'): 7, ('MERGEABLE', 'BLOCKED'): 2, ('MERGEABLE', 'BEHIND'): 1})
```

Seven of ten conflict. The files, from `gh api repos/.../pulls/<n>/files` for all
ten PRs — 90 file-touches, of which 13 files are touched by more than one PR:

| file | PRs that edit it |
|---|---|
| `CHANGELOG.md` | 10 of 10 |
| `testing/site_gates.py` | 10 of 10 |
| `wow-site/view.py` | 7 of 10 |
| `.github/workflows/ci.yml` | 4 of 10 |

The conflict rate is not a general property of parallel work; it is two files
that every card edits by rule (the changelog is append-only and every card adds a
line) or by habit (every site fix adds a case to one gate module). A second
merge frontier would re-resolve both of those files on every promotion into it,
and then again when the beta branch's own commits go back to `main`.

## The options, with their costs

**A. Tags only.** `beta` is the newest tag; the deploy serves the tag. Cost: a
tag is a release artefact here — `VERSION`, `RELEASES/<version>.md`, a changelog
cut, and a version that can never be corrected in place. At the cadence measured
above a tag per served change is twenty releases a day. It buys stability only if
the promotion cadence drops to roughly daily, and it is option D with far more
ceremony.

**B. A long-lived `beta` branch, fed by cherry-picks or merges from main.**
Rejected. It doubles the frontier that already produces seven conflicts in ten
PRs: every promotion has to resolve `CHANGELOG.md` and `testing/site_gates.py`
again, and every fix cherry-picked to beta also has to reach main, so one fix is
resolved twice. It also needs its own CI runs (a second CI surface, which this
project does not want) and a discipline — cherry-pick only what is verified —
that a single maintainer plus an agent fleet has to hold on every merge. The
existing cost of one frontier was a card that burned 100 rebase iterations;
doubling the frontier without first removing the contended files multiplies that
cost rather than relieving it.

**C. Gated fast-forward.** `beta` is only ever `main` at a commit, advanced when
the QA reading pass comes back clean. It cannot drift, because it never holds a
commit main does not. Cost: it is a ref that carries no information a sha does
not — "beta is main at `dea1578`" is a pin with a branch name attached — and it
inherits the all-or-nothing of a fast-forward: one fix cannot be promoted without
everything merged since. It also turns every unrelated merge into a blocker for
the owner's next test round.

**D. No second branch; a promotion record.** The deploy serves the commit named
in `~/notthott-live/.served-commit`. A `promote` command writes it; the 15-minute
tick then rebuilds only when the promoted commit differs from the served one. A
generated notes page lists every merged PR between the old pin and the new one,
with its card id, so "what is and is not fixed" is a query against the two shas.
Cost: promotion is a manual act and all-or-nothing at the pin — a promotion takes
everything merged since the last one, including a change the owner has not read
yet, and holding back a single merge is impossible. The pin alone does not answer
"what is fixed"; that half needs the generated notes, which is a second card and
a second piece of code to keep honest. It also does not touch the conflict rate;
that is the changelog fragments and the gate split, below.

## Recommendation

**Option D.** Pin what is served; do not add a branch. The cost, stated plainly:
promotion becomes a manual command with no partial promotion, and the answer to
"what is fixed" depends on a generated list that has to be correct or it is worse
than no list at all.

The facts that decide it:

- The owner's two wants — a stable thing to test, and a list of what is fixed —
  are a pin and a query. A branch supplies neither on its own; the deploy would
  still have to be told to read it, and the list would still have to be generated.
- Main moves every 11 minutes, so *some* pin is mandatory for any stability. A
  sha is the smallest pin that exists and `~/notthott-live/.served-commit` already
  holds one.
- Main is essentially never red (one harness race in 29 runs), so the "beta is a
  safety net for a broken main" argument has nothing to catch.
- The conflict cost is two files, not parallelism itself. A branch pays that cost
  twice; fragments for `CHANGELOG.md` and a split of `testing/site_gates.py` pay
  it once and help every open PR immediately.
- A branch that is never cherry-picked to is a sha with extra steps. A branch
  that is cherry-picked to is a second integration job for one maintainer.

## The rule that follows

- **`beta` means the commit in `~/notthott-live/.pinned-commit`.** There is no
  `beta` branch and no `dev` branch on this repository. A `dev` branch has no
  meaning here at all: `main` is the only integration line, branches are
  disposable, and `main` is always releasable. `.served-commit` is the record of
  what the host last built, so "is the pin in force yet" is a comparison of the
  two files rather than a claim.
- **Who promotes.** An agent runs `testing/promote.py` for any promotion,
  including re-pinning the current served sha. The owner names a sha only when
  the choice changes what is served — a deliberate freeze to a named commit for
  a release or a halt — and that choice is a release act, not a routine one.
  Merging is not promoting: a merge makes a fix eligible, a promotion is what
  puts it in front of the owner.
- **How.** One command, naming a sha, `--tip` or `--tag <tag>`: it writes
  `.pinned-commit` and `.promotion`, the next deploy tick rebuilds, and the notes
  page (`<live>/docs/beta-notes.md`) is regenerated from `<old pin>..<new pin>`.
  The pin must be an ancestor of `origin/main`, and a tag must peel to one; a
  promote that names anything else is refused with the reason. The command never
  tags, merges or pushes — a promotion is not a release act.
- **What "fixed" means.** A card's fix is *merged* when its PR squash-merged,
  *promoted* when its merge commit is an ancestor of the served sha, and
  *released* when a tag carries it. The notes page reports promoted, because that
  is the only state the owner can observe.
- **Tags stay what they are.** A tag is a release snapshot cut from `main` when
  the owner wants a version boundary. A tag does not promote, and a promotion does
  not tag. `v0.9.0` stays where it is.
- **One site, one dispatcher, one CI surface.** Promotion changes what the single
  deploy checkout serves; it does not create a second deploy, a second queue, or a
  second set of checks.

## The demo ref (2026-12-07)

The owner ruled he needs to always see what is happening, and that Dwight's
testing should run on the same thing. So the demo and the tester share a named
ref:

- `origin/bleeding-edge` is the demo and tester line. The land tick merges one
  green PR per fifteen minutes and then fast-forwards the edge to `main`; when
  Dwight's testing commits are on the branch, `main` is merged *in* (never
  force, never auto-resolved — a conflict leaves the edge unchanged and fails
  the tick loudly).
- With no pin, the deploy tick serves the edge. `testing/promote.py` writes a
  pin to freeze the demo — a release tag, or a tested sha including one Dwight
  put on the edge. Removing the pin returns the host to the edge, never to
  `main` directly: the edge is what the owner and Dwight watch, and main is the
  trunk and the release source.
- Nothing merges the edge into `main`. Dwight's rule: `git fetch origin &&
  git checkout bleeding-edge`, commit, push; anything that releases goes
  through a normal PR to main. A direct-to-branch push still reaches the demo
  through the deploy tick; freeze with a pin when a halt must freeze the demo.
- This is the second tester, and the owner's always-latest requirement: both of
  the triggers recorded under *What would change our mind* have fired.

## What would change our mind

- **A second tester who must run a different build than the owner at the same
  time.** Then either they share the pin, or the project needs a second served
  tree — which is a deploy decision, not a branch decision, and is not proposed
  here.
- **A freeze.** If a change has merged into `main` that must not reach the owner
  while other fixes continue, the pin's all-or-nothing is the wrong shape, and a
  `beta` branch with cherry-picks (B) or a release branch cut at the last good
  commit starts to earn its cost. Say so with the case in hand; do not anticipate
  it.
- **Promotions that routinely have to skip something.** If most promotions need
  "everything except that one", the manual pin is being used as a branch would be
  and the branch is the honest model.
- **A release the owner must hold stable for outside users.** A pinned sha still
  works, but at that point a tag plus a `RELEASES/` entry (option A) is the
  document those users need, and A becomes the right wrapper around D.

## Consequence cards

Ready to create, one line each. None of them is created by this card.

1. **deploy: promote a recorded commit instead of following `origin/main`** —
   `testing/promote.py` writes `~/notthott-live/.pinned-commit` and refuses a sha
   that is not an ancestor of `origin/main`; `~/.hermes/scripts/notthott-deploy.sh`
   rebuilds only when the pin moves. Scope: the deploy script, the new command,
   and the section of `docs/serving.md` that describes the tick.
   **Built 2026-12-05** (`testing/promote.py`, the deploy tick, `docs/serving.md`;
   the first promotion is `v0.9.1` at `34529d5`).
2. **site: `/beta-notes` — every merged PR since the served commit, with its card
   id** — generated from `git log <pin>..origin/main` plus the PR record, behind a
   gate that plants a missing entry and requires it to be named. Scope: a new
   generator, one route, one gate case. **not-yet** — proposed here, no card has
   picked it up.
3. **testing: split `testing/site_gates.py` so a card owns one module's cases** —
   the file is edited by 10 of 10 open PRs and is half the measured conflict
   rate; one gate module per surface (`site`, `chat`, `serve`, …) with a thin
   runner keeps the suite identical. Scope: the split, its runner, and the
   `ci.yml` line that invokes it.
4. **`CHANGELOG.md` fragments** — already open as card `t_30a4b206`; the other
   half of the conflict rate. Listed here so the two fixes are read together, not
   re-carded.

## What this card did not do

No branch, tag, deploy configuration or workflow was created or changed. The only
git object this card produced is the disposable branch carrying this document.
