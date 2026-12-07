# Contributing

Repository policy for `notthott`. `AGENTS.md` covers how the toolchain is
used; this file covers how the repository is run — and how it runs is
`WORKFLOW.md`'s to say. This file executes that contract for contributors: it
is derived context, rewritten around the workflow rather than pointing at it,
and where the two disagree, WORKFLOW.md is the authority.

## How work runs: the WORKFLOW.md contract

`WORKFLOW.md` at the repo root is the single authoritative workflow source. The
rules below restate its operative spine in this file's own voice, so a
contributor reading only this file still knows how a change ships.

**The destination (v1.0 / v1.1).** The ship is the whole product, not a PR:
v0.9.1 ("Planet Alpha") is a beta. v1.0 is Wowhead parity — every `not-yet`
row in `wow-site/CAPABILITIES.md` either shipped or explicitly out of scope
with a card id (`testing/capability_gate.py` refuses a bare `not-yet` row);
every website answer a deterministic capability, no model in the loop
(`testing/no_model_gate.py`); every number carrying source and age. v1.1 is
polish of "the ask" — `/ask` and `/chat` — which polishes never replaces. The
ask's invariants hold under shine: three outcomes only (matched / ambiguous /
menu), slots from route placeholders, and `wow-site/CAPABILITIES.md` as the
source of truth for INTENTS and RULES, enforced by `wow-site/ask.py`'s
audit_manifest.

**Decision routing.** Conformance, code-behaviour, proceed/continue, scope and
acceptance go to the named adjudicators (Cubert decides and proceeds; Scruffy
rules on cold documented rule-application and a FALSE verdict is final — file a
dated receipt, never re-ask). Only product intent, portfolio priority,
irreversible operations, final judgment and signatures go to the owner, batched
into one radio message at a meaningful checkpoint. The owner's one required
contact is the v1.0 sign-off.

**Dispatch.** Work enters as kanban cards, dispatched from the plan: an idea
is intake, not dispatch — a new idea parked in triage via
`hermes kanban create --triage`, never an inline build in the turn it arrives;
triage is specified by hand, and `python3 testing/card_contract.py --card <id>`
must pass before promotion. The card template below is the contract every card
carries; `python3 testing/card_contract.py --board` audits the live board.

**The freeze and the deploy.** `testing/promote.py --tip` pins the served
commit from a clean tree where `python3 testing/import_stress.py` exits 0, and
it is the sole writer of that pin; the 15-minute deploy tick serves
`git archive` of it. No pin means the demo serves `origin/bleeding-edge` — the
branch the land tick keeps at (or ahead of) main, which is also where Dwight's
testing runs — so a green merge is live within about fifteen minutes and
observed behavior from bleeding-edge builds is the feedback loop. Deploys are
agent-authorized when green.

**Shipping.** Continuous shipping stays: one `changelog.d/<card>-<slug>.md`
fragment plus a merge to `main`; `:8080` serves it within 15 minutes. A
release is a gated milestone, not a unit of work (`testing/changelog.py`).
Workers merge through `testing/merge_pr.py <pr>` only — the `main protection`
ruleset requires a pull request and the three checks regardless, and the
script is still the way because it refuses earlier, with a better reason, and
prints the one evidence line a card quotes.

**The done bar.** A change is done when the gates in the table below pass from
a clean clone — `testing/docs_gate.py`, `testing/capability_gate.py`,
`testing/claims.py --check-debt`, `testing/roadmap_gate.py --check-board`,
`testing/card_contract.py --board`, `testing/promote.py --check` — and every
claim in its handoff traces to a file/line or a gate output in the tree. A
claim of done without pasted gate output is not done.

## The issue tracker is the backlog of record

- Anything known-broken, known-slow or deferred gets an issue **the moment it is
  known**. A gate that is red by design, a debt item named in a commit message,
  a data gap noticed while questing — all of it becomes an issue. If it is not
  an issue, it is not tracked, and it will be forgotten by the next session.
- Work starts from an issue. The commit body references it (`closes #12`), so
  closing is done by the commit and the link survives a rebase.
- Titles are `<module>: <imperative phrase>` — `importer: persist the open quest
  log`, `ci: make the portability check blocking`. The module prefix is the
  directory name, so a filtered board maps one-to-one onto the tree.
- The label vocabulary is **closed**: `bug`, `debt`, `data`, `ci`, `contract`,
  `policy`, `blocked`. Adding a label is a policy change; the point of a closed
  set is that `label:debt` means the same thing in six months.

## The issue is the record of the change; the card is the record of the work

The board and the tracker answer different questions. This rule keeps them
agreeing without merging them.

- When a card's handoff changes behaviour an issue covers, the handoff
  **comments the issue** with what landed and the evidence for it — the command,
  the commit, the page. A reader of the issue should never have to find the board
  to learn the issue is out of date.
- When the change finishes the issue, the pull request says `Closes #N`, so the
  merge closes it. A step towards one says `Refs #N`; a change with nothing to
  track says `No issue: <why>`. The template's blank `Closes #` line is none of
  these three.
- The check is `python3 testing/issue_links.py`. Offline it replays recorded
  cases; `--live` reads the open issues and merged pull requests through `gh` and
  refuses two shapes — a merge that names no issue at all, and an open issue a
  merge or commit references with nothing recorded on it since. It reports;
  closing stays a person's act.

## Commits

- Conventional prefixes: `feat:`, `fix:`, `docs:`, `test:`, `build:`, `chore:`,
  `refactor:`. Imperative subject, under 72 characters.
- The body says **why**, and names the evidence. "Verified by X" only if X ran.
- Every commit leaves the tree runnable: `python3 testing/import_stress.py`, the
  guide checker, and the turn-in canaries pass before the commit exists.
- Never commit secrets, the game client, a wholesale upstream checkout (polestar
  and its fixtures are fetched), generated guides, or the dump corpus. `.gitignore`
  is the enforcement; a commit that needs an exception is a bug in the ignore file.
  A single file carried inside the repository is not that — see *Vendoring*.

## Branches and review

- `main` is the trunk and is always releasable. Tags are cut from it.
- Direct commit to `main` for docs, tests, and single-module fixes that pass CI.
- **Pull request required** when a change touches any of: a state contract
  (`wow-character/STATE-CONTRACT.md`), the importer, the guide drafter, or a
  gate (a CI check, a fixture, a canary). Those are the places where a silent
  change costs a whole guide rather than one file.
- Two maintainers means the second person reviews. A solo change waits for CI
  and the author merges with the PR checklist ticked; the checklist is what
  substitutes for a reviewer, so it is not optional.
- A contribution from outside is reviewed on the same terms and needs no
  invitation: an issue for the change, a PR that passes CI, the checklist. If a
  green PR sits unanswered for a week, that is a bug in this project, not in the
  contribution.

## Worker lanes

Cards run in parallel on one machine against one repository. A lane is the set of
paths one worker owns while it works. These rules exist because parallel lanes
without them produce one thing reliably: a tree nobody can explain. Stale
branches, two workers interleaving edits in one checkout, a fix rebuilt hours
after it merged.

- **One card, one branch, one worktree.** A worker cuts a worktree
  (`.worktrees/<card-id>`, or a scratch dir outside the tree) from the base its
  card names, fetches, and confirms `git log -1` before touching anything. The
  primary checkout is never a worker's workspace: it belongs to the owner and to
  whatever they are reading, and it is frequently parked on a stale branch. A
  grep against it answers a question about last week.
- **Every card declares what it owns.** One `Owns:` line: comma-separated paths
  or directory prefixes. Read-only lanes declare `Owns: -`. Two live cards with
  overlapping ownership is a collision, not a coincidence — the later one is
  re-scoped or gated behind the earlier one. A shared file is the signal to split
  the card, not to take turns. A changelog entry is a path too: the card writes
  its own `changelog.d/<card>-<slug>.md`, so the one file every card used to
  append to is gone (see *The card template*).
- **A lane never walks on another lane's branch.** No rebasing, force-pushing or
  resetting a branch this card did not create. If a card needs an unmerged
  change, it is gated by a parent card link, never by stacking on that branch.
  Stacked branches also die at the squash merge: rebasing three of them through
  one merge is where conflicts get resolved by whoever pushes last.
- **`main` takes squash merges, so branches are disposable.** A branch older than
  one merge is behind by construction. Rebase onto `origin/main`, re-run the
  gates, push with `--force-with-lease`, then open the PR. A branch that cannot
  rebase cleanly is re-cut, not patched through conflicts.
- **One integrator.** Workers open PRs. They do not merge, not even a green one,
  and they do not push to `main`. Merging is the owner's job, or one named
  integration card's: a single writer on the trunk. The integrator is
  `testing/land.py`, and it is serialised on purpose: one PR at a time, oldest
  first, holding a lock so two ticks cannot race. The ruleset requires an
  up-to-date head, so two landers each invalidate the other's checks; parallel
  landing is a race by construction, and the file says so.
- **Before building, find the wheel.** A card that proposes a new module, script,
  gate or data source names the thing that already does that job, or the greps
  that found nothing. Reinvention is not caught by review, because a second
  implementation looks correct on its own; it is caught before the card exists.

## The card template

Every card body carries these lines once, at the top, before any prose:

```
Lane: analysis | premise | implementation | docs | integration
Base: origin/main @ <sha>
Owns: wow-site/view.py, testing/fixtures/    (or "-" for read-only lanes)
Data: wow-sync/databases/                    (read but not owned; or "-" for none)
Existing capability: <path this extends> | none — grepped <terms>
Gates: <exact commands the handoff must show green>
Evidence: the one artefact that proves it: a PR, or the gate output for a
          read-only lane. An implementation card that cannot name a PR declares
          `local-only` in its body and says why.
```

`Lane` says whether the card may write at all: `analysis` and `premise` are
read-only, `implementation` writes inside its `Owns` set, `docs` writes documents
only, `integration` merges. `Base` is the revision the worker must confirm it
materialised from — the dispatcher cuts a worktree from the repo's current HEAD,
not from the base the card names. `Data` names the paths the card reads but does
not own: an absolute host path, or a repo-relative path that must exist inside
the card's own workspace. The audit resolves each one and refuses the card when
it cannot, because a worker that cannot reach its data should hear it from the
audit, not from a traceback 0.28 s into the run. `Existing capability` is the
line that stops a card from paying for work twice. `Evidence` is what the handoff
must contain; a card without it closes on a claim, and a branch is proof the work
is correct, never proof the work is reachable.

A trailing parenthetical on any `Owns:` or `Data:` entry is an annotation, not
part of the value — `python3 testing/card_contract.py` strips it (and the
backticks around a path) before resolving, so `wow-site/view.py (its canaries)`
owns `wow-site/view.py` and `(absolute, read-only)` never becomes a second path.

A user-visible change writes `changelog.d/<card>-<slug>.md`, one file per card,
and claims that path in `Owns:`. Two branches adding fragments never conflict,
which is the point: append-only `CHANGELOG.md` guaranteed one conflict per pair of
open PRs. `CHANGELOG.md` belongs to `testing/changelog.py --write`, which folds
the fragments at release, so a card edits it only in a release card. A fragment
is checked by `python3 testing/changelog.py --check`, and its headings are Keep
a Changelog's five.

`python3 testing/card_contract.py --board` audits the live board against this
template and refuses overlapping lanes and any card pointed at the primary
checkout. `--self-test` proves the audit still catches planted violations.

A card created since this section landed must carry all seven lines or the audit
fails; earlier cards are reported as debt. Triage is the deliberate exception: an
idea arriving mid-flight has nothing but the idea, and specifying it is the act
that writes the header. `--card <id>` checks one body before that happens. The
`Data` line arrived after the rest of the template, so cards older than it are
missing-Data debt rather than failures; every card created after it declares its
data.

So an idea is never created straight into `todo` or `ready`. It is parked in
triage, and `Existing capability:` is filled by grepping the tree for the nouns in
the title — `ATTRIBUTION.md`, `wow-leveling/terms/*/NOTICE.md`, `data/sources/*`,
and the module table in `AGENTS.md` — before the card can leave the column. A hit
turns "build X" into "extend X"; a miss is written down as the terms searched.

## Gates

CI must pass all of these on Linux. Windows and macOS are unsupported — the
gates do not run there, so a change that breaks them is not caught.

| Gate | Command | What it refuses |
|---|---|---|
| Importer mutations | `python3 testing/import_stress.py` | a dump shape the importer mishandles |
| Checker self-test | `smoke_check.py --dir <golden> --self-test` | a checker that stops catching planted defects |
| Golden draft | `smoke_check.py --dir wow-leveling/tests/golden/douglas-falcon` | a draft that drifts from its evidence |
| Turn-in zones | `quest_endpoints.py --self-test` | trusting a quest's `zone` field as its turn-in |
| Auction scope | `ah_settings.py --self-test` and `--scope` on the canary settings | a resolver that reads a built-in identity or market |
| Auction planner | `auction_plan.py --self-test` | a plan that spends a reagent stack twice or sells past the book |
| Auction report + stress | `testing/auction_stress.py` | a report that contradicts its own prices, a refusal that tracebacks, or an identity literal back in module code |
| Chat read model | `testing/site_gates.py` | a search that returns NULL names, a view schema with no blocks, or a drifting golden item page |
| Chat intent corpus | `testing/ask_eval.py --self-test` and `testing/ask_eval.py --strict` | a phrasing that no longer reaches the capability it names, an import that is a dependency rather than a module living beside `ask.py`, or a corpus that stops covering an intent |
| Docs: intent and db paths | `testing/docs_gate.py --self-test` and `testing/docs_gate.py` | a rule doc that stops naming the visitor or names a file nobody can open, a credit row without a link or terms, or a 0-byte `.db` at a path `db_paths.py` does not resolve |
| Claims: falsifiers present | `testing/claims.py --self-test` and `testing/claims.py` | a claim with no falsifier — a lineage with no reference artefact, a comparative number with no source, a route the capability manifest does not carry, or a prose rule with no gate — and a debt row dropped while its finding remains |
| Design system | `testing/design_gate.py --self-test` and `testing/design_gate.py` | a `--bs-` name the pinned release does not have, a colour pair under its AA floor, a component with no implementation, a surface the router draws but the map lacks, or a bare `!important` in the site's CSS |
| Timeline ledger | `python3 wow-timeline/tests/test_ledger.py` | a ledger that is not the bytes its inputs produce |
| Issue links | `python3 testing/issue_links.py --self-test` and `python3 testing/issue_links.py` | a merged pull request that names no issue, or an open issue a merge references with nothing recorded on it since |
| PR triage | `python3 testing/pr_triage.py --self-test` and `--replay testing/fixtures/pr-triage/cases.json` | a planted pull-request state whose verdict the tool names wrongly, a verdict with no fixed action, or a branch-moving command inside the tool itself |
| No hardcoded scope | `no_hardcode.py --self-test` and `no_hardcode.py` | a literal market/player value baked into a script |
| Portability | `python3 testing/portability.py` | a literal home path, a CRLF artifact, a cross-module `router/` path |
| Vendoring | `python3 testing/vendor_gate.py` | a tracked file under a `scope` root recorded in `vendor/MANIFEST.json` with no entry, a wrong hash, a licence this tree cannot carry, or a present clone whose `HEAD` is not its recorded commit — the scope and the clone list are the rules in `vendor/README.md` |
| Card contract | `python3 testing/card_contract.py --self-test` | a card audit that stops catching a shared lane, the append-only ledger carve-out, or a card pointed at the primary checkout |
| Process skills | `python3 testing/process_watchdog.py --self-test` and `--scope pr` | a change that reaches a capability script without a proof the skill was used, or a `not-applicable` claim over one |
| Preflight | `python3 testing/pr_preflight.py --self-test` and `--replay testing/fixtures/pr-preflight/cases.json` | a body the PR gate would refuse — a blank line inside a proof block, a proof command that runs a different script, or a proof for a script the diff does not touch — found locally, under the gate's own finding names |
| Attack author | `python3 testing/agy_packet.py --self-test` and `--replay testing/fixtures/agy-packet/cases.json` | a drafted attack whose four fields are thin, a draft for another packet, and a silent author read as a draft |

A new gate arrives with a canary that fails when the gate is blinded. A gate
without a canary is decoration.

### Where the pipeline runs

`.github/workflows/ci.yml` runs on the self-hosted runner `notthott-host`, the
machine that holds this checkout. GitHub-hosted minutes for this private
repository are exhausted, and any minute past the included quota is billable;
self-hosted minutes are not, so the pipeline has a home that costs nothing. The
trade is worth naming: the runner is not a sandbox, and CI here is a **gate, not
isolation**. A job that writes outside its workspace can reach the development
tree, and any branch pushed by a collaborator runs arbitrary code on the host as
the runner's user. That is acceptable only because the repository is private and
the people who can push are the owner and the agent. It would not be acceptable
on a public repository, and the workflow does not pretend otherwise. One runner
means the three jobs serialise: a run queues behind the one before it.

## Vendoring

Nothing is installed here, but not everything is written here. The site may
import a third-party package, and only in one way:

1. Copy the file(s) into `vendor/<name>/`, keeping the upstream licence file.
2. Add an entry to `vendor/MANIFEST.json`: `name`, `version`, `licence`,
   `upstream` (a URL), `files` with a sha256 each, and `python_module` when the
   copy is importable.
3. `python3 testing/vendor_gate.py` and `python3 testing/site_gates.py` must pass.

`vendor/README.md` has the detail, including what does not belong there. A
dependency with a native build step is out: a clone has to run with Python and
nothing else. Blizzard assets are out for a different reason — display only,
never committed.

## Adding a capability

The path through the site, in order, so a new answer is not a scavenger hunt:

1. `wow-site/CAPABILITIES.md` — a row: what a visit can reach, its schema id,
   its route, and a card id while it is still `not-yet`.
2. `wow-site/view.py` — the schema in `SCHEMAS` and the document it builds.
3. `wow-site/server.py` — the route. This file is the only place that knows a URL.
4. `testing/fixtures/chat-intent-corpus/cases.json` — the line a player would
   type, the outcome expected, and `why`. Verbatim player text gets a `source`.
5. `python3 testing/capability_gate.py` and `python3 testing/ask_eval.py`.

If a question cannot be answered yet, say so in the corpus rather than leaving
it out: the case is the issue's acceptance criterion and the roadmap at once.

## Data rule

Every number carries a source and an age. Check the record, not the recollection:
quest turn-ins live in `end.npc` spawn zones, not in the quest's `zone` field;
market prices live in the snapshot with its timestamp, not in what the price was
yesterday. When two sources disagree, report the conflict and leave the value
unresolved — an invented number is worse than a missing one.

## Releases

`VERSION` holds the toolchain version, which is independent of the addon TOC.
A snapshot is tagged `v<version>` on `main` and documented in
`RELEASES/<version>.md`, which pins the verification runs and says what is
deliberately not in version control. `CHANGELOG.md` follows Keep a Changelog.
Bump and tag only from a clean tree where every gate above passes. The v1.0
release additionally requires documented compatibility, two consecutive passing
release candidates, and owner sign-off — the one radio moment the workflow
reserves for the owner.

Release versioning and names follow the convention in `AGENTS.md` §Releases:
SemVer `X.Y.Z` since 2026-12-06, an ordered target blueprint without dates, and
a one-word verified Warcraft proper noun as the human title, recorded in
`RELEASES/NAMES.md`. The convention is non-blocking; `v0.10.0 — Norgannon` is the
pinned name for the inventory work.
