# Telemetry, and the gate that has to read it

`:8080` has one user: the owner. It serves `main` HEAD, auto-deployed, because
serving him a pinned commit eighteen behind main is not stability — it is
testing the wrong code.

That decision makes telemetry the product. A bleeding-edge demo that breaks and
cannot say how is worse than a stale one that works, so every field below exists
for a reader that already exists.

## The rule

**A field ships only when a named gate consumes it and a finding is written from
it.** A field with no consumer is refused at review — "we might want it later" is
how an unfalsifiable cost sink starts. This table is the whole registry.

| field | where it comes from | consuming gate | finding it produces |
|---|---|---|---|
| `data-reason` code | `/ask` answer region (`#153`) | `torture_probe` | `ask:<surface>#<reason>:<facet>` |
| `data-slot` name | `/ask` when a facet is missing | `torture_probe` | `ask:<surface>#slot-missing:<slot>` |
| miss classification line | `wow-site/miss.py` on a 404 (`#155`) | `notice.py` → `promote.py` | one queue entry per named miss |
| route + status | every response | `census --live`, `live_read` | `live:route-answers` |
| served sha | response header **and** `.served-commit` | `live_read` | `live:stale-site` |
| absence literal text | a fact cell whose whole text is `None`/`N/A`/… | `live_read` | `live:absence-words` |
| deploy event | the deploy tick | `loop_watchdog` | `dead-worker` when ticks stop, `dead-scheduler` when the ticker stops |
| `item-repair-cost/1` rows + header | `wow-auction/router/scripts/item_repair_cost.py --json` over the pinned pricing table | `item_repair_cost_gate` (from `testing/capability_gate.py` CONSUMING_GATES) | `item-repair-cost:<assertion>` — copper drift from its named inputs or hand-check, dropped input/header field, fabricated bill on a refused item |

## What is deliberately not collected

Named here so a later reader does not re-add them without an argument:

- **computed-style snapshots** — no visual or token gate exists yet. This one is
  wanted (the purple autocomplete in `t_997d26e2` needs it), so it is blocked on
  that gate existing, not on the field being hard.
- **client console errors** — noisy and unmapped to defect keys; they become
  useful only when a browser gate owns a selector to attribute them to.
- **per-request latency, read-model fingerprints, query plans** — nothing asserts
  a latency SLO or a fingerprint invariant, so they would be decoration.
- **a `/__status` endpoint** — circular. An app that reports its own health is
  the exact case `loop_watchdog` exists to catch from outside.

## Diagnosis-grade evidence

Every finding carries enough to reproduce it without a conversation:
`url or selector`, `expected vs actual`, `build sha`, and the field the value was
read from. A finding that says "the page looks wrong" is a note, not a finding.

## The cap

Telemetry is bounded by construction: one line per defect key per run, with the
cap enforced in `torture_probe` and the census's idempotency key. 500 misses are
one finding with `500 sighting(s)`, never 500 findings. `PLAN-TESTS.md` T4 drives
that case and fails if the cap is missing.
