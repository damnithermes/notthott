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
  `t_a323f301` stats) no longer appear as not-yet rows. That is not a mystery this
  document leaves open: the deploy probe resolves the two the QA ledger called gaps
  (below). The other three remain unprobed here.

## What the deploy probe found

`python3 testing/capability_gate.py --deploy ~/notthott-live` passes at deploy commit
`7ccf19ebd`:

- manifest parses, module coverage, entry points, not-yet cards, shipped coverage,
  shipped-row answers, schema orphans — all pass;
- seven consuming gates pass, not eleven: the run prints 14 `PASS consuming-gate:` lines
  because each gate runs a self-test plus a real pass. `repair_cost_gate` reads 10 vendor
  windows (5 repair-capable, 3 with a bill, 2 with no damage at capture) from the committed
  hand-read capture; `item_repair_cost_gate` reads 4 priced items and 2 named refusals from
  the committed pricing table. Both run real readers; deploy copies are byte-identical.
- A route sweep at the deploy gives 33/33 route rows HTTP 200 with a schema, 31 with no
  host-state refusal, 2 refusing on absent state, and 8 that are CLI-first. The 2 "example
  rows answered" is the example-probe count, not coverage — my earlier reading was wrong.

So the 2026-12-07 ledger is not simply stale. It is **behind on the CLI and still current
on the page**: `/item/868` and `/item/19019` both print
`Repair cost unknown: repair cost not in this read-model snapshot (built_at
2026-12-05T18:03:37Z); the durability extraction landed (#271), rebuild pending.`
The gates and the CLIs compute repair cost. The HTTP page does not. "Shipped" is true at
the capability level and false at the page level for that row, and the manifest does not
distinguish the two.

Caveats, corrected against an independent re-run:

- **Client data exists as fixtures.** "This checkout has no `ItemSparse.csv`" was wrong.
  `testing/fixtures/client-build/` carries both; `wow-site/` and the polestar source
  directory carry only `source.json`, and `capability_gate` prints `client_table_unavailable`.
  `repair_cost.py` and `item_repair_cost.py` read neither, which is why those gates pass.
  `wow-site/repair.py` does read client tables — that is the pending path, not a blocker
  for the two gates.
- **The 11:30 latch is unevidenced.** Pin mtime is 11:12 and the lane commit is 10:54.
  Provenance is confirmed (the pin names lane `aced508`, not main); the latch story is not.
- **`ruleset: null`.** The canary is blind to ruleset changes unless a token is available.

## Gate report

`python3 testing/highway.py --full` at `4c4dd7c`: 57 lanes, verdict **red**, one failure.

- `trust-root-pinned-gate-bytes-match-the-manifest` — `.determinism.toml` changed since
  it was pinned (expected `9e764a9a`, found `829d6f15`). `.determinism.toml` was last
  touched in `ea4696e`; neither this commit nor the intent commit touches it.
  The drift is pre-existing and matches the 11:30 kill-switch latch. Land stays halted for it.

All other lanes pass or are cached from the previous full run; cached lanes were not
re-executed and should not be read as re-verified.

## Not verified by this document

- Whether the other 39 shipped rows answer correctly at deploy. One row was exercised as
  an example; the sweep is outstanding.
- Whether the 58 refusals are still current. The 2026-12-05 torture set is three days old
  and its four answers are unscored, not correct.
- No capability was exercised by hand. This is manifest and gate evidence, not a
  behavior-level inventory.

## Consequence for the spec

Two rows are a baseline: built, gated, consumed on the served checkout. The other 39 are
unprobed until the sweep runs, and the missing client tables are an environment constraint,
not a code bug.

## For the v1.0 scope decision

`/ask` is in v1.0 as the honest-failure contract. The measure is the 63-probe set: every
one returns a served answer with a route and a next step. The claim is not that the bar
answers more of them today — 58 refusals is the starting point, not the finish.
