# notthott charter

**Status:** proposed — pending independent-session agreement (Douglas's requirement, 2026-12-09)

What we are and where we are going, decided by Douglas in the Dec 8–9 2026 interviews
and locked in this session. This file is the source of truth for direction; every
harness, card and worker reads it. If a card or plan disagrees with this file,
the file wins until Douglas changes it.

## What we are

notthott.bot is the Wowhead killer, scoped to WoW: Forever only. Not a front
door for the addon — a data site that beats Wowhead on Forever by being
provable where Wowhead is merely authoritative.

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
   links, gold headings, #00ff00 green), not the toned palette.
2. **Skin = tokens + table/card decoration only.** No rule may set width,
   float, columns, position or display on a layout container. Enforced by a
   property allowlist in design_gate — "the skin cost us a capability" fails
   CI, it does not rely on restraint.
3. **Skin source of truth:** the two archived Thottbot stylesheets, colours
   stated as rules — no Wayback dependency. One row per rule in
   thottbot-skin-table.md.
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
   non-trivial = compact receipt (sources, steps, as-of); stale data keeps a
   provisional line, never hidden.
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
    first source for quest facts (docs/client-data-index.md).

## Operating model (determinism interview, Dec 9 evening)

14. **Two sources, one precedence:** the gate compares site data against both
    the WoW Forever export/API and the game client data; per-field precedence
    is written down. When they disagree, the rule decides.
15. **Reproducible both ways:** same pinned inputs, same output, every run; and
    method plus inputs published so an outsider can rerun it.
16. **Auto-heal is data-only:** data error → fix, run gates, deploy if green,
    no ask. A defect in the code that computes the inference gets review.
17. **Douglas's sign-off is narrow:** gate/pin/trust-root changes only. Everything
    else moves inside the rules.
18. **Dwight's job:** adversarial audit of auto-healed batches and inference
    claims, especially where sources disagree or precedence is load-bearing.
    Honesty check, not a sign-off.

## End state of things

19. **Four gates, one pipeline:** data accuracy, reproducible inference,
    build/serve health, trust root. Every gate has a planted-failure test; a
    gate that cannot name a failure it catches is deleted.
20. **Fail-closed merge path:** a false not-applicable or fake proof must not
    merge with only a warning.
21. **New ruleset, no code-owner review:** one approval boundary — gate/pin/
    trust-root changes, which require Douglas's root reseed.
22. **The board fills and drains without Douglas:** owner-input cards park
    non-blocking; stale cards are reaped.
23. **First slice: /stats** — one page, every figure recomputed from the read
    model, the gate proving the recomputation — before any expansion.

## Limbo rules (born from the Dec 9 holding pattern)

24. **Every gate names its unblock path.** If the only way to pass a gate is
    Douglas, the gate is misdesigned and gets fixed, not fed.
25. **A silent queue is a defect.** If nothing merges for 12 hours, the agent
    halts loudly with one one-shot proposal — Douglas never discovers the wedge.
26. **Structurally unmergeable ≠ re-plan.** "This cannot pass" gets escalated
    with evidence, not worked around with more branches.
27. **Owner hand steps are rationed to the batched install.** A second
    occurrence of the same hand step is a mechanism defect and gets carded.

## The one boundary

The trust root — what "passing" and "verified" mean — changes only with Douglas's
hand on it (root reseed). It is the point, not friction. It is never weakened
silently, never routed around; pressure to relax any gate comes to Douglas with
evidence. See ai-memory `decisions/protect-the-treasure.md` for the why.
