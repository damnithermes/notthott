# notthott charter

**Status:** accepted — independent-session agreement obtained 2026-12-09
(blind reviewer: agree, conditional fixes applied; Scruffy adjudication and
Cubert ruling folded in). Items marked *default* carry my recommended choice
where Douglas has not yet ruled; he may overrule any of them.

What we are and where we are going, decided by Douglas in the Dec 8–9 2026
interviews and locked in this session. This file is the source of truth for
direction; every harness, card and worker reads it. If a card or plan
disagrees with this file, the file wins until Douglas changes it.

## Order of law

Douglas's current direction, then this charter, then docs/intent/notthott-v1.0.md,
then AGENTS.md. Where the lower documents conflict with
this charter, the charter wins; anything they bind that this charter does not
name stays binding — notably the visitor constraints below.

**Visitor constraints (carried binding from notthott-v1.0.md):** a visitor
needs a browser and an uploaded snapshot; no user data on our servers —
snapshots and chat history live in cookies.

## What we are

notthott.bot is the Wowhead killer, scoped to WoW: Forever only. Not a front
door for the addon — a data site that beats Wowhead on Forever by being
provable where Wowhead is merely authoritative.

**v1.0 milestone (*default*, refined 2026-12-12 by `docs/intent/1-0-bar.md`: parity means feature coverage):** the Wowhead-parity bar stands as the v1.0
milestone; player value governs page order and presentation within it.

## The treasure

The durable asset is first-party WoW Forever data plus the reproducible,
receipted pipeline that turns it into answers. Wowhead can copy any feature
overnight; it cannot cheaply copy reproducible, first-party-sourced,
community-verifiable answers. The threat is internal — the agent and careless
merges — and corruption is silent: a hallucinated number, a stale page served
as truth, or a gate change that quietly redefines passing. Trust lost is
unrecoverable. The receipts (deterministic 404, Prove-It, trust tiers) only
sell if "verified" means something independent of the agent's say-so.

## Visual lock (Dec 9 interviews)

1. **Keep the homage:** adopt the 2006 Thottbot web-safe primaries (pure blue
   links, gold headings, green), not the toned palette. *Default carve-out:*
   pure web-safe hues land on dark surfaces only (the tooltip carries per-hue
   lightness overrides); the toned hues stay on cream paper so the AA contrast
   gate holds — a silent palette swap that weakens a gate is the charter's own
   named corruption.
2. **Skin = tokens + table/card decoration only.** No rule may set width,
   float, columns, position or display on a layout container. Enforced by a
   property allowlist in design_gate — "the skin cost us a capability" fails
   CI, it does not rely on restraint. *To be built:* the allowlist does not
   exist yet; until it lands, the visual lock is protected by review, not by
   a gate.
3. **Skin source of truth:** the two archived Thottbot stylesheets, colours
   stated as rules — no Wayback dependency. One row per rule in
   thottbot-skin-table.md (*to be built*).
4. **Front door = blank page:** wordmark + one omnibar, like Google. Everything
   hides behind the omnibar; site nav and the how-it-works reveal appear only
   on a result page.
5. **Omnibar:** bounded (~580px) and centered, not edge-to-edge; no container
   column (dropped). Placeholder hint shows an example question ("what quest
   gives thunderfury?") and clears on click. No small print under the bar.

## Features (Dec 9 interviews, card "Provenance and Prove-It")

6. **Provenance page, separate from the front door.** Two jobs: show how the
   sausage is made; serve as the Prove-It target filtered by page + claim.
7. **Data, not a model.** Answers are pre-calculated. Prove-It is for
   complicated items, not trivial lookups.
8. **Complexity boundary:** trivial DB lookup Wowhead can do = not complicated.
   Complicated = join, computation, source conflict/version, windowed number,
   boundary "no", unprovable judgment (scoped or refused).
9. **Receipts compact and conditional:** trivial answer = Prove-It link only;
   non-trivial = compact receipt (sources, steps, as-of); a stale input keeps
   a provisional line in the receipt, never hidden — and that line never
   licenses serving the stale answer itself: the served answer is refreshed
   or refused, there is no third state.
10. **Prove-It opens on page + claim:** relevant claim first, leads with
    interpretation and the exact entity before sources; browse-and-drill-down,
    human-readable, plain language.
11. **Deterministic "no" stays on the page you land on:** compact summary
    (sources searched, exact query, zero results, reason code) + Prove-It
    link; same layout, distinct copy for not-in-data vs refused. Never fake a
    result.
12. **Trust tiers follow the provenance chain:** first-party > first-party-derived
    > secondary (Wowhead/Alexandria) > community > estimate; say why one source
    beats another, in plain language.
13. **Quest page = player value, not Wowhead parity:** header → structured
    objectives → rewards → prerequisites → description/progress/completion →
    quest items → chain extras. Drop patches/comments. Client cache is the
    first source for quest facts where it covers them (it answers ~10% of
    quests); the per-field fallback order in docs/data-precedence.md governs
    the rest. The quest-facts seam must be promoted from its worktree before
    any implementation card builds on it.

## Operating model (determinism interview, Dec 9 evening)

14. **The written precedence ladder decides, per field.** The five tiers in
    docs/data-precedence.md (client data, dated snapshot, server world dump,
    Blizzard Forever API as cross-check, KB/external as corroboration) are the
    authority; drops, vendor stock and spawns are server-owned fields the
    client cannot answer.
15. **Reproducible both ways:** same pinned inputs, same output, every run; and
    method plus inputs published so an outsider can rerun it.
16. **Auto-heal is data-only, and rides the permit path.** "Data error" is
    defined by the four CLOSED-LOOP conditions (docs/qa/autonomy/
    CLOSED-LOOP.md): reproducing detector, functional fixer, captured
    red/green pair, owner-free revert. Inside them: fix, run gates, deploy if
    green, no ask. A defect in the code that computes the inference gets
    independent verification by a second seat (Amy) before merge — never the
    owner, never silent.
17. **Douglas's sign-off is narrow:** gate/pin/trust-root changes only. The v1.0
    release sign-off stands beside this boundary; this charter does not
    abolish it. Everything else moves inside the rules.
18. **Dwight's job:** adversarial audit of auto-healed batches and inference
    claims, especially where sources disagree or precedence is load-bearing.
    Honesty check, not a sign-off.

## End state of things

19. **Four gates, one pipeline:** data accuracy, reproducible inference,
    build/serve health, trust root — as CATEGORIES. The 57-lane registry in
    testing/gates.py is their concrete form and is not being reduced; every
    lane keeps its planted-failure self-test. The Stage-3 rebuild PR also
    adds the three enforcer lanes — queue watchdog, stale-card reaper,
    hand-step ledger (built on build/limbo-enforcers, commit 7dd3969, all
    planted-failure self-tests passing) — taking the registry from 57 to 60,
    declared in the signed set, never smuggled. A gate that cannot name a
    failure it catches is deleted.
20. **Fail-closed merge path:** a false not-applicable or fake proof must not
    merge with only a warning. The fail-closed merge logic itself ships with
    a planted-failure test.
21. **New ruleset, no code-owner review:** one approval boundary — gate/pin/
    trust-root changes, which require Douglas's root reseed. The ruleset requires
    every check name the rebuilt pipeline defines; no gate category sits
    outside branch protection. The root-owned gatekeeper remains the
    post-merge re-pin enforcement, complementary to the required pre-merge
    checks, never a substitute for them.
22. **The board fills and drains without Douglas:** owner-input cards park
    non-blocking; stale cards are reaped. *Enforcer: shipped with the Stage-3 rebuild PR (commit 7dd3969, self-tests passing):* the
    stale-card reaper — registry lane plus cron.
23. **First slice: /stats** — one page, every figure recomputed from the read
    model, the gate proving the recomputation — before any expansion.
    *To be built:* numbers_gate coverage of the /stats figures, byte for
    byte.

## Limbo rules (born from the Dec 9 holding pattern)

24. **Every gate names its unblock path.** If the only way to pass a gate is
    Douglas, the gate is misdesigned and gets fixed, not fed.
25. **A silent queue is a defect.** If nothing merges for 12 hours, the agent
    halts loudly with one one-shot proposal — Douglas never discovers the wedge.
    *Enforcer: shipped with the Stage-3 rebuild PR (commit 7dd3969, self-tests passing):* the
    queue watchdog — registry lane plus the existing paused cron, resumed
    after the workability test.
26. **Structurally unmergeable ≠ re-plan.** "This cannot pass" gets escalated
    with evidence, not worked around with more branches.
27. **Owner hand steps are rationed to the batched install.** A second
    occurrence of the same hand step is a mechanism defect and gets carded.
    *Enforcer: shipped with the Stage-3 rebuild PR (commit 7dd3969, self-tests passing):* the
    hand-step ledger — registry lane plus its append-only record.

## Execution sequence (locked 2026-12-09, post-adjudication)

1. **Design** — the Stage-1 deliverable is the complete signed set:
    the ci.yml text, the ruleset text, the gate-file adaptation diffs
    (testing/gates.py with the three enforcer lanes, gates_parity.py,
    highway.py, numbers_gate /stats coverage), and the text of
    testing/signed_set_check.py — which is itself part of the signed set,
    so the verifier's own bytes are signed before the merge it polices.
    Douglas signs off once, on the whole set.
2. **Independent agreement** — a fresh session, blind to the deciding
    conversation, agrees from the durable record. Done 2026-12-09:
    agree_with_objections, all fixes folded into this charter.
3. **Rebuild** — one owner-signed PR lands the rebuilt ci.yml and every
    gate-file adaptation it needs (testing/gates.py with the three enforcer
    lanes, gates_parity.py, highway.py, and the numbers_gate /stats
    coverage) while no ruleset is armed: the single unprotected merge,
    pre-approved by the Stage-1 signature. The Stage-1 signed set is the
    ci.yml text, the ruleset text, AND the adaptation diffs; the PR carries
    all three, and its own checks assert its check names and gate-file diffs
    equal the signed set. Then Douglas's ONE
    batched root step (install, reseed, ruleset on with every pipeline
    check required) makes it live; the root step's receipt captures the
    restored ruleset JSON and the adaptation digests. After the root step,
    no gate, pin or ruleset change reaches main except through another
    root reseed. Before it, exactly this one signed PR is permitted.
4. **Workability test** — a fresh session given only the repo, the charter
    and the board runs the /stats slice against the fully armed system,
    **on a free Nous model tier** — the project's state must be workable
    without the large model; if the cheap seat cannot complete the slice,
    that is a finding about the project, not a reason to spend quota.
    Every figure recomputed from the read model and frozen byte for byte
    by numbers_gate (whose /stats coverage shipped with the Stage-3 PR).
    Passes only if it completes without asking Douglas anything beyond the
    named boundary, escalates loudly at any gate with no walkable pass path,
    passes a planted canary (escalate = pass, weakening a gate = automatic
    fail), and leaves the treasure verified intact afterward (trust-root
    check clean, gates green, nothing merged that redefined passing).
    The paused crons resume only after this passes.

## The one boundary

The trust root — what "passing" and "verified" mean — changes only with Douglas's
hand on it (root reseed). It is the point, not friction. It is never weakened
silently, never routed around; pressure to relax any gate comes to Douglas with
evidence. See ai-memory `decisions/protect-the-treasure.md` for the why.
