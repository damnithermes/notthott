# Testing the plan before adopting it

Six cases, each written so a **wrong plan fails it**. The rule for every row:
name the input, the exact finding expected, and what a wrong plan would print
instead. A test that only proves compatibility is not a test of this plan.

## T1 — bleeding edge is real

- **Input:** merge a commit that changes one visible string; wait one deploy tick.
- **Expected:** `:8080` serves the new sha within the tick; `GET /` reports it; `.served-commit` equals it.
- **A wrong plan prints:** the old sha, because the tick still follows `.pinned-commit`.

## T2 — a gate reads the new field

- **Input:** break one field from the telemetry table in place (emit `data-slot="???"`).
- **Expected:** the consuming gate goes red **naming that field** — `ask:<surface>#slot-missing:???` refused by the vocabulary check.
- **A wrong plan prints:** green. A field nothing reads is indistinguishable from a field that is right, which is the whole reason this row exists.

## T3 — 200 with a wrong value

- **Input:** serve one fact cell with a plausible but incorrect number (a repair cost off by 100×, a level off by one).
- **Expected:** the truth family files a finding keyed `(<surface>, <slot>, <field>)` with `expected` and `actual`.
- **A wrong plan prints:** `0 findings` — every route answered 200. This is the case agy said all five of my draft tests would have passed while the design was wrong.

## T4 — the log storm

- **Input:** 500 requests, each a miss.
- **Expected:** one finding carrying `500 sighting(s)`; bytes written under the cap; disk delta measured and reported.
- **A wrong plan prints:** 500 findings, or an unbounded log that the test cannot even finish measuring.

## T5 — a deploy that looks healthy and lies

- **Input:** deploy a build that answers every route 200 and serves one value wrong.
- **Expected:** the watchdog does **not** say `healthy`; the pre-revert artifact exists under `docs/qa/deploys/` with the sha, the first 200 log lines and the probe output.
- **A wrong plan prints:** `watchdog: healthy` and a clean revert — supervision without evidence, and the broken state destroyed exactly when someone needs it.

## T6 — the owner's eyes, in the loop

- **Input:** one real observation from the owner, in his words ("purple text in the search autocomplete").
- **Expected:** within the same session it becomes a finding with a surface from `CAPABILITIES.md` and a key `(surface, selector, property)`, and stays open until a command exists that fails on re-break.
- **A wrong plan prints:** nothing. The best signal in the system stays in chat history, which is where every real defect found on 2026-12-05 came from.

## Order, and the stop

T1 → T2 → T3 → T4 → T5 → T6. T3 is the one that separates this plan from a
health-check; T5 is the one that keeps the evidence; T6 is the one that keeps the
owner in the loop without making him the only sensor.

**No deploy change lands before this document is accepted.** Testing a plan by
implementing it is how three assumptions on 2026-12-05 each became a CI cycle.
