# v0.10.0 inventory reconciliation — 2026-12-08

Deltas only, against `docs/qa/2026-12-07-wowhead-killer-direction.md`.
Baseline: commit `4c4dd7c` on `docs/notthott-v1-intent` (the intent commit, whose diff
is two documentation files).

## What the tree says now

- `wow-site/CAPABILITIES.md`: 41 capability rows, all `shipped`. Four further table
  rows describe modules or state rather than visitor capabilities, and one is the
  gaps page itself. No capability row carries `not-yet`.
- `wow-site/data/roadmap.json`: generated (hashes of doc and board plus a
  timestamp), 35 items, all marked shipped.

## Deltas against the 2026-12-07 direction doc

- The direction doc cites 42 rows, 39 shipped, 11 not-yet. The tree reads 41, 41, 0.
- The five gap cards the direction doc still lists as not-yet (`t_91222e2b` repair,
  `t_17e3c92d` price/supply, `t_9672a1db` heatmap, `t_bf7fd299` vendor watch,
  `t_a323f301` stats) no longer appear as not-yet rows. This file does not decide
  whether that work landed or the manifest was re-marked.
- The 2026-12-07 QA ledger still records repair cost as missing on served pages and
  price/supply as a single window with no history. The manifest says shipped. That
  contradiction is the first thing to test, not a footnote.

## Gate report

`python3 testing/highway.py --full` at `4c4dd7c`: 57 lanes, verdict **red**, one failure.

- `trust-root-pinned-gate-bytes-match-the-manifest` — `.determinism.toml` changed since
  it was pinned (expected `9e764a9a`, found `829d6f15`). `.determinism.toml` was last
  touched in `ea4696e`; neither this commit nor the intent commit touches it.
  The drift is pre-existing and matches the 11:30 kill-switch latch. Land stays halted for it.

All other lanes pass or are cached from the previous full run; cached lanes were not
re-executed and should not be read as re-verified.

## Not verified by this document

- Whether "shipped" is true on the host rather than on `main`. `capability_gate --deploy`
  separates the two; it was not run here (it defaults to `~/notthott-live`).
- The 63-probe torture set is a 2026-12-05 measurement. It is stale as a statement about
  today, and the four answers it records are unscored, not correct.
- No capability was exercised end-to-end. This is manifest-level reconciliation, not a
  behavior-level inventory; AGENTS.md's v0.10.0 wording still requires probing every
  capability marked shipped.

## Consequence for the spec

The spec cannot treat the 41-row matrix as a baseline while the QA ledger says the
opposite on two rows. Resolve that first. It is the cheapest test that decides whether
the tree is a baseline or a claim.
