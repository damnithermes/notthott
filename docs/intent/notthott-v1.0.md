# notthott.bot v1.0 — statement of intent

**Status:** owner-ruled, binding. Recorded 2026-12-08. Amended 2026-12-12:
two clauses superseded by `docs/intent/1-0-bar.md` (the ask engine moves into
1.0; one release candidate, not two) — noted in place below.
**Supersedes:** nothing. This is the intent; `docs/qa/2026-12-07-wowhead-killer-direction.md`
stays the implementation plan and must be reconciled against this file, not replaced by it.

This document is law for notthott.bot. If a change contradicts it, the change is wrong
— not the document — unless the owner rules otherwise.

## Outcome

notthott.bot is the Wowhead for WoW Forever players who want to actually use it. One
omnibar: a term runs a search, a question runs `/ask`. Behind it, data assembled from
several sources, with the receipts shown.

## Who it's for

WoW Forever players. That includes someone with no AI agent and just a web browser,
who uploads a character snapshot and gets what they would otherwise get from an
assistant. Other flavors of WoW are out of scope for now; supporting them later is
fine.

## Why now

The `wow-forever` skill already does this work as an assistant: sourced answers,
guides written from data and math rather than old wives' tales, backed by combat logs
and research. The point of the site is that same capability for everyone, not only
when an assistant is in the session.

## What success looks like

A player types in player phrasing and gets an answer they act on without opening
Wowhead afterward. And the site is faster and cleaner to use than Wowhead's menus —
the same information, better presented. Not a nastier version of the same page.

## The binding constraints

1. **No model in the answer path.** The advice is computed and its work is visible.
   If answering something would need a model, that is not an answer — it is the data
   and a refusal. The point of the site is that it can be said to not take a model to
   run, and that must be true of the answer, not just of the page.
2. **Stale is refused, never served with a quiet warning.** Every source carries what
   it is and how old it is. A cache inside a bound is either refreshed or refused;
   there is no third state where stale data is served quietly.
3. **A visitor needs a browser and an uploaded snapshot.** Nothing about v1.0 requires
   the owner or an assistant to be in the room.
4. **Forever only.** No retail or other flavor in v1.0.
5. **No user data on our servers.** Character snapshots and chat history live in
   cookies. The published-privacy-policy option with a stated retention is the
   fallback if cookie-only ever proves impossible.

## v1.0 scope: `/ask`

`/ask` ships in v1.0, as the honest-failure contract: every question the bar cannot
answer still returns a served answer that says what is missing, names the route that
would answer it, and says what to do next. The refusals already on the page are the
shape of that, not the feature.

> Superseded 2026-12-12 by `docs/intent/1-0-bar.md`: the owner ruled the ask
> engine **into** 1.0, built on vendored hassil templates. The clause below is
> kept for the record.

The answer engine is not a v1.0 promise. If the honest-failure surface carries the
63-probe set and the top probes by player value, the answer engine is v1.1 and does
not gate v1.0. Nothing in v1.0 may depend on a model.

## Versions

Version numbers organize the work. They are not a calendar promise and not a handcuff:
scope can move between versions, and a moved item keeps its card and its exit test.
`v1.0.0` still means what the direction doc says — the stability milestone, ~~two~~
**one** release candidate (superseded 2026-12-12, `1-0-bar.md`) and owner sign-off.

## Out of scope for v1.0

- Other flavors of WoW.
- Server-side user data, accounts, or retained chat history.
- Any answer whose correctness depends on a model.

## Open, and not to be guessed

One clause is deliberately unresolved: what "never stale" is measured against. That
means per-source refresh cadence, and what the refusal page says. Those are decisions
for the spec, made by whoever builds them against the actual sources — not invented
here and then treated as settled.

## Relationship to existing records

- `docs/qa/2026-12-07-wowhead-killer-direction.md` — the ordered implementation plan
  and the bar each increment must clear. This file governs whether a plan is allowed
  to exist; it does not replace the plan.
- `docs/qa/2026-12-07-wowhead-comparison*.md` and `docs/qa/torture/` — evidence of
  what is proven today. A capability is not in scope because it is wanted; it is in
  scope because it can be shown working. `/ask` in player phrasing is not proven yet.
- `wow-forever` skills — the source behavior this site productizes.
