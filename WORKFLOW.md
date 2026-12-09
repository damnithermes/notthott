# WORKFLOW - the notthott.bot operating contract (v1.0 / v1.1)

Status: ACTIVE - landed 2026-12-07. The owner's four decisions A1-A4 are
reproduced verbatim below and stand. This document is the SINGLE authoritative
workflow source. AGENTS.md remains the product contract; .hermes.md,
CONTRIBUTING.md, changelog.d/README.md, the roster and routing skills, and the
roadmap snapshot are derived context sources that are updated in the SAME change
as this file and point here rather than copying it. There is no second control
plane.

## 1. Owner decisions (verbatim, clarify exercise 2026-12-07)

A1. Q "How should the project state be frozen before the reset begins?"
    A "Pin the served commit to current origin/main via testing/promote.py - reversible, one command, documented"
A2. Q "What should happen to the 56 live kanban cards?"
    A "Archive every non-done card, keep done cards"
A3. Q "How should the written contracts be updated for the v1.0/v1.1 workflow?"
    A "Rewrite the rule files wholesale around the new workflow"
A4. Q "How should work restart from the plan?"
    A "Write a fresh top-level contract doc and dispatch from that"

## 2. The plan (verbatim reproduction - this is the clause Q4 omitted)

== REFINED PLAN P — notthott.bot, v1.0 / v1.1 (2026-12-07) ==

P1. Deliverable. "A Thundercougarfalconbird isn't really one until we're v1.0 or
better. We need notthott.bot to be a Thundercougarfalconbird." The ship is the
whole product, not a PR. v0.9.1 ("Planet Alpha") is a beta and not yet a real
ship.

P2. Version map.
 - v1.0 = Wowhead parity. Scope: "Only World of Warcraft: Forever"
   Bar: every `not-yet` row in wow-site/CAPABILITIES.md
   either shipped or explicitly out of scope with a card id; the 62-question
   corpus answered by a tool for every class, never by prose; deterministic
   (replay, bindings, provenance header, self-test, empty-case refusal);
   best data source (precedence ladder, client wins conflicts, source + age on
   every number); attribution complete; all gates green from a clean clone.
   A scored oracle must exist before any pass-rate claim, because the torture
   ledger's 63 rows are unscored today.
 - v1.1 = polish, and start making "the ask" shiny. "the ask" is the no-AI
   chat functionality on the site: `/ask?q={q}` and `/chat`, already shipped
   (CAPABILITIES.md:33-34). v1.1 polishes it, never replaces it. Scope: write
   the "plain words understands forum phrasing" scope statement into
   CAPABILITIES.md; grow INTENTS/RULES for the ask:unrouted#unreadable gap;
   sharpen slot clarifications and menu/refusal UX; polish /chat history, copy
   and accessibility; hold /ask performance. Start, don't finish.
 - v1.1 is where the product is "parked in the garage"; v1.0 is where it
   becomes a real Thundercougarfalconbird.

P3. Non-negotiable engineering constraints (both releases).
 - Every website answer is a deterministic capability; no model in the loop.
 - Everything reproducible, provenance-backed, sound data science, not AI
   vibe slop; every number carries source and age.
 - Always pull from the best data source available, honouring the precedence
   ladder in docs/data-precedence.md; the client wins conflicts.
 - Use the API access given (wow_character_sync.py --armory, armory_parse.py,
   Blizzard Forever API, characters.json for slugs), never a scraped Armory
   or Wowhead page.
 - Wowhead MCP is a verification oracle with an hourly quota, never a runtime
   source; needing it at answer time means a missing capability/data row — card it.
 - Attribution is a deliverable (ATTRIBUTION.md + vendor/MANIFEST.json).
 - Rules live in files and gates, not chat promises.

P4. "Progress by radio" = Ian using bleeding-edge builds. `main` is the trunk
and the release source; the deploy tick runs every 15 minutes and serves the
pin when one is set, otherwise `origin/bleeding-edge` (the demo ref), so a
green merge reaches the demo within 15 minutes of the land tick moving the
edge. Observed behavior from those builds is the feedback loop. No status pings
to Ian.

P5. Decision routing / no pestering.
 - Conformance, code-behaviour, proceed/continue, work-item scope and priority,
   routine engineering choices, deploy/capture conformance, acceptance -> Cubert,
   who MUST decide and proceed.
 - Cold documented rule-application -> Scruffy (agy); FALSE is final, file a
   dated receipt, never re-ask for TRUE.
 - Routine engineering choices -> Hermes (this session).
 - The one legitimate radio moment is the v1.0 sign-off (AGENTS.md section
   Version numbers: v1.0.0 requires documented compatibility, two consecutive
   passing release candidates, and owner sign-off). v1.1 rides the same cadence
   on our authority. Deploys are agent-authorized when green.

P6. The ask's invariants, which shine must not bend.
 - No model in the loop; an unmatched question returns a menu, never a
   paragraph (lab/chat/DESIGN.md:26-27, README.md:9-10, testing/no_model_gate.py).
 - Three outcomes only: matched / ambiguous / menu (wow-site/ask.py:9-18).
 - CAPABILITIES.md is the source of truth for INTENTS and RULES; audit_manifest
   fails on drift (wow-site/ask.py:16-18).
 - Slots come from route placeholders, never invented; a name is not an id
   (wow-site/ask.py:20-38).
 - Every intent maps to a data family; "no data" is a recorded state
   (docs/data-coverage.md:112-126, testing/coverage_gate.py).
 - Outcomes are machine codes (data-reason), so copy edits stay copy edits
   (changelog.d/t_48eb19ae-ask-reason.md, site_gates.py ask-reason).

P7. Measured starting point for the shine. docs/review/REVIEWS.md:210-231 (r1-7)
records 58 refusals of 63 probes, pass_rate 0.063, ask:unrouted#unreadable 54
sightings, all rows unscored. The review rejects the "contradiction": a refusal
is documented behaviour (menu, never a paragraph), shipped = a visitor's route
returns it, and the ledger's pass_rate cannot be read as correctness. The
review says "If the owner wants 'plain words' to mean 'understands forum
phrasing', that is a scope statement for wow-site/CAPABILITIES.md". v1.1 is
that scope statement — widening a promise, not fixing a bug.

### Scope of the 1.X line (owner, 2026-12-07)

The entire v1.X line supports WoW: Forever only. Other flavors of the game
are pending, not promised. "Wowhead parity" in P2 means parity for the
Forever capability matrix — `wow-site/PAGE-PARITY.md` compares against
`wowhead.com/forever` pages, not everything Wowhead documents — and
`docs/roadmap.md` "Not doing" already records why other versions stay out:
every table is read from one server's pinned build. The question corpus
agrees: cross-version expectations (Classic, SoD, retail, private servers)
are a designed refusal whose right answer is "not in Forever"
(`lab/chat/question-corpus/README.md`, hazard 4).

## 3. The freeze mechanism (R12, R13)

A1 is executed as: from a clean tree where `python3 testing/import_stress.py`
exits 0, `python3 testing/promote.py --tip` writes the pin to
`~/notthott-live/.pinned-commit`. `testing/promote.py` is the sole writer of
that file (R13); the 15-minute deploy tick serves `git archive <the pin>`.
The pin is reversible: deleting `.pinned-commit` returns the host to following
`origin/bleeding-edge` (the demo ref), never to `main` directly. This is a
promotion, not a re-tag — R12's "bump and re-tag only
from a clean tree where python3 testing/import_stress.py exits 0" governs
release tags, which this act does not cut.

Who moves the pin. The loop may remove the pin to restore the edge, or re-pin
the current served sha, when the loop is armed; those are maintenance moves and
need no owner decision. The owner's pin choice is a release act only when it
changes what is served — a deliberate freeze to a named sha for a release or a
halt. A re-pin that leaves the served commit unchanged is not a decision, and
the loop makes it.

## 4. Card ids and the manifest (R7 - the clause A2 omitted)

Every `not-yet <card id>` in `wow-site/CAPABILITIES.md` is KEPT, not stripped.
`testing/capability_gate.py`'s `not-yet-cards` case fails a `not-yet` row with
no card id, so stripping them turns the gate red. Archiving under A2 is a status
change, not a deletion: the card row and its id remain resolvable in the board
database. `testing/card_contract.py --board` excludes archived cards by design
(LIVE_STATUSES = ready, running, todo, blocked, review), so that audit is
unaffected.

Discovered while checking, and required in the same change (R9):
`testing/roadmap_gate.py --check-board` is already red on this tree: the board
fingerprint in `wow-site/data/roadmap.json` is stale, and a `done` card under a
`not-yet` row is refused by name rather than mapped — `done` is deliberately
absent from `STATUS_STATE` because a done card means the matrix was not
updated. `archived` maps explicitly to the public `shelved` state. The same
change MUST regenerate the snapshot with `testing/roadmap_snapshot.py` and
re-run `--check-board` to green. Archiving the non-done cards without this
would multiply that failure.

## 5. Rule changes (R3, R9 - the clause A3 omitted)

"Rewrite the rule files wholesale" is ONE change, not a series. In that same
change:
 - every derived context source is updated (SOUL.md:92): .hermes.md,
   AGENTS.md, CONTRIBUTING.md, changelog.d/README.md, the roster and delegation
   skills, wow-site/CAPABILITIES.md, docs/roadmap.md and the roadmap snapshot;
 - rule files are doc-linted before committing (`python3 testing/docs_gate.py`);
 - the change is committed immediately: .hermes.md says "Uncommitted rules are
   not rules" (R3).

### Protected files and the AGENTS.md handoff

`AGENTS.md` is the product contract, and the loop does not write it: an
unattended run that touches it is refused (`testing/autonomy_permit.py`,
`FORBIDDEN_PATHS`). When a rule change needs a line there, the change drafts the
exact diff — file, old line, new line, why no loop path can write it — and hands
it to the owner as one batched hand step, with every other one-off action in the
same message: a brainrot deletion, a one-time aid consent, a release or
exception. The hand step is report-first and rationed (.hermes.md); it is not a
per-line pester.

### Brainrot cleanup

Brainrot is a line in a rule or context file that unintentionally handcuffs
the agent: a stale instruction still treated as load-bearing after its reason
went. The deletion is Ian's. Hermes spots it and cites it; Hermes does not
defend the line and does not work around it.

1. Spot every candidate line in one pass and report each exact `file:line` in a
   single batched radio message. One message, not one per line.
2. Ian deletes the exact lines himself. Hermes neither deletes them nor rewords
   them, and the diff contains those lines and nothing else.
3. The same change updates every derived context source (R9), doc-lints the rule
   files before committing (`python3 testing/docs_gate.py`), and runs the
   detector/diff check: the named lines are gone, no adjacent line changed, and
   no reworded or substituted line stands in their place. A diff that carries
   any other change is rejected.
4. The change is committed immediately (R3): uncommitted rules are not rules.
5. A second occurrence of the same finding is a mechanism fix, not a second
   deletion: fix the process that produced the line, so the class stops
   recurring instead of being cited one line at a time.

## 6. Dispatch (R1, R2, R4-R6, R8, R10 - the clause A4 omitted)

"Dispatch from that" means the fresh top-level doc defines the lanes, the
acceptance criteria and the v1.0/v1.1 bar. It does NOT bypass the card
machinery:
 - An idea is intake, not dispatch (.hermes.md, R1): a new idea becomes a
   triage card via `hermes kanban create --triage`, never an inline build in
   the turn it arrives.
 - Triage is specified by hand, never with `hermes kanban specify`/`decompose`;
   the `Existing capability:` line is filled by grepping the tree, and
   `python3 testing/card_contract.py --card <id>` must pass before promotion
   (R2; CONTRIBUTING.md:199-211, R10).
 - Every card created since the template landed carries all seven header lines
   (Lane, Base, Owns, Data, Existing capability, Gates, Evidence);
   `python3 testing/card_contract.py --board` audits the live board (R5).
 - Every user-visible change writes `changelog.d/<card>-<slug>.md`, one file
   per card, claimed in `Owns:` (R4, R6). `CHANGELOG.md` belongs to
   `testing/changelog.py --write` at release.
 - Continuous shipping stays: one fragment plus a merge to `main`; `:8080`
   serves it within 15 minutes. A release is a gated milestone, not a unit of
   work (R8).
 - Deploys are agent-authorized when green; routine and conformance decisions
   go to Cubert; the owner's only standing decision is the v1.0 sign-off. Any
   one-off act — a brainrot deletion, a protected-file diff, a one-time aid
   consent — is batched into that same message when it arises, not a per-card
   wait.

## 7. Done bar: handoff, then release/host

Done is two bars, not one. A handoff is green when the handoff bar passes; a
release or host change is done only when the release/host bar passes too. An
unrelated red is a filing obligation, not a blocker: it gets a card and an issue
the moment it is seen, and it does not hold this handoff.

### Handoff bar (the six)

The handoff bar is: `python3 testing/docs_gate.py` PASS, `python3 testing/capability_gate.py` PASS, `python3 testing/claims.py --check-debt` PASS, `python3 testing/roadmap_gate.py --check-board` PASS, `python3 testing/card_contract.py --board` PASS, `python3 testing/promote.py --check` PASS.

Every claim above traces to a file/line or a gate output in this tree.

### Release/host bar

The six are the handoff bar, not a substitute for CI. CI runs every gate in the
Gates table in CONTRIBUTING.md; a red gate in that table is merge-blocking. A
release or host change also needs the release/host preconditions that table
names — a clean tree where `python3 testing/import_stress.py` exits 0, two
consecutive passing release candidates for v1.0.0, the release notes and tag —
and every gate above green on the tree being released.

The six are the minimum a handoff must show. A handoff that skips a Gates-table
gate is not a handoff, and a green handoff does not make a red release gate
green.

## 8. The executor (existing, not new)

The loop that runs this workflow already exists; this document sets its
destination and its decision boundaries, it does not build a second control
plane. `docs/qa/autonomy/PROTOCOL.md` names the six hops - detect, card, fix,
gate, verify, close - and the pieces that own them: `testing/census.py`,
`testing/autonomy_runner.py`, `testing/land.py` (the single writer on the
trunk), `testing/merge_pr.py`, `testing/promote.py` (the sole writer of the
pin), the `~/.hermes/scripts/notthott-deploy.sh` tick, and the permits in
`docs/qa/autonomy/permits/`. `docs/qa/autonomy/CLOSED-LOOP.md` is the partition
of what may fix and merge itself; `CEILING.md` and `ITERATIONS.md` are the
honest record of where the loop stopped.

Work enters as kanban cards. The gateway's own dispatcher claims `ready` cards;
no card is created straight into `todo` or `ready` (R1, R10). Hermes delegates
crew roles by tier: Fry/fast recon, Leela/balanced acceptance, Bender/coder
implementation, Amy/balanced independent verification, Cubert/balanced
proceed-and-continue and deploy conformance. Nothing between `ready` and a green
merge waits on the owner; the owner's only standing decision is the v1.0
sign-off, and any one-off act is batched into that message. `testing/land.py`
is the single writer on the trunk and `testing/promote.py` is the sole writer
of the pin, so landing and promotion do not route through the owner.

## 9. Optional aids and the no-critical-path rule (R14)

A NotebookLM-style research aid is an optional second pass, not a dependency.

- No card, ticket, release step or owner decision may wait on an aid
  answer. If it is unavailable, slow, quota-exhausted, or inconclusive,
  proceed with the repo-only path and record the use as "not used".
- A task that cannot be finished without the aid is a plan defect, not a
  blocker: replan it, or drop the aid requirement.
- The aid never feeds `/ask`, `/chat`, golden pages, capability rows, or
  the deploy path. It is a separate Hermes/CLI tool with its own egress
  and account consent.
- Every aid use is snapshotted (HEAD, git status, per-file size/SHA-256,
  ingest time) and verified at `file:line`; unmapped claims are excluded,
  and local code/tests win. No aid output reaches a commit without a diff
  and the normal card/gate path.
- The first use is one notebook per authority, one smoke, one real question,
  then archive. No cron or recurring pipeline until it earns its keep.
- A card that cannot proceed without the aid is not ready; the aid is not
  on the critical path.

The pilot card must exist with all seven header lines (Lane, Base, Owns, Data,
Existing capability, Gates, Evidence) before any aid use; if it cannot be
created, the aid is not used. Its acceptance criteria carry the owner decisions
of 2026-12-09: the Google account is already connected to the MCP and is the
team's resource, so no new egress consent is needed; the project is open
source, so only secrets (tokens, passwords, credentials) are confidential;
Amy signs `file:line` verification, Cubert owns conformance, and the owner signs
only the v1.0.0 release and exceptions. A card that cannot be specified to that
standard is not ready; the aid is not used.
