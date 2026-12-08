# v1.0 parity: the five not-yet rows, decided

`wow-site/CAPABILITIES.md` once carried five `not-yet` rows. This record is
the decision for each, per Cubert's adjudication `tm_11d50357e0c7`
(2026-12-07): ship small on an amended claim where the evidence supports
one, record the remainder explicitly out with a named blocker, and never
leave a `not-yet` row pointing at an archived card. Phase A (#275) gave the
roadmap projection its `shelved` state; this phase flips the three rows
that were still `not-yet` and verifies the two already shipped.

Exit state: `grep -c '| not-yet' wow-site/CAPABILITIES.md` is **0**. No row
in the matrix is `not-yet`.

## 1. Repair cost on an item — shipped (this change)

- **Decision:** shipped on the item page. `wow-site/repair.py` computes
  `floor(cost x max_durability x DurabilityQuality[2q+2])` — the client's
  `DurabilityCosts` cell for the item level and subclass, the client's
  quality multiplier, and the read model's `max_durability` — and
  `wow-site/view.py` draws the bill at full durability beside the client
  section, with the cost cell, both build stamps and the read model's
  `built_at` on the line.
- **Evidence:** the extract+join landed in #271 (`r_items.max_durability`
  from the sha-verified CMaNGOS subset, 8,163 rows); the formula is exact
  to the copper on the hand-checked cases in
  `testing/fixtures/read-build-durability/expected.json` (868: 6,562;
  19019: 37,125; 19972: 720; 12414: 4,675), replayed through the page by
  the `repair-cost` case in `testing/site_gates.py`, which recomputes the
  bill from the fixture row itself.
- **User-visible surface:** `/item/{id}` (`item-page`), and the
  `repair_cost` ask intent routing repair questions to the same page.
- **Remaining out:** a read model built before #271 has no column. Until
  the host rebuilds it, those pages print the named unknown — "repair cost
  not in this read-model snapshot (built_at …); the durability extraction
  landed, rebuild pending" — never a zero bill and never an omission.
  Blocker: the host `wow_read_build.py` rebuild (an operations step, not a
  code gap). Every other missing input (no extract row, no client row, a
  zero cost cell) is likewise a named refusal on the page.

## 2. Price and supply on an item — shipped, claim amended (#269)

- **Decision:** shipped CLI-first on a single-window claim only:
  `wow-auction/router/scripts/wow_price_supply.py --json` prints
  `wow-auction-price-supply/1` — the cheapest listed unit price in the one
  snapshot the cache holds, beside its listing count, units, retrieval
  stamp and age, and the market scope. Zero listings refuse `zero_listings`
  and print no price. The row makes no direction-of-movement,
  central-tendency or completed-sale claim.
- **Evidence:** #269 built the reader over the existing snapshot cache;
  `testing/price_supply_gate.py` asserts every printed field and the
  reader's self-test greps its own output for banned claim words.
- **User-visible surface:** none by design (CLI-first, `—` route in the
  matrix); the entry point is the documented command.
- **Remaining out:** dated history. The sync replaces the cache wholesale
  and keeps no dated rows, so no series can exist. Named blocker: sync
  cadence/retention. Revisit trigger: the sync keeps dated snapshot rows;
  until then a point before the first capture or after the last would be
  invented history.

## 3. Drop heatmap — shipped (#270, verified, not redone)

- **Decision:** shipped CLI-first in #270. `wow-site/drop_heatmap.py`
  prints, per zone, the best loot-table drop chance beside its
  distinct-NPC-template count — the denominator — and the pinned dump's
  spawn count for those templates when the dump is held, else that count
  recorded as not recorded.
- **Evidence:** #270 (`feat/wow-site: drop heatmap CLI with the
  denominator beside every rate`); the matrix row has been `shipped`
  since. This change flips nothing here; it re-verifies the row against
  the matrix and the roadmap projection.
- **User-visible surface:** none by design (CLI-first).
- **Remaining out:** an observed kill rate. No kill denominator exists in
  any held dataset, so chances are labelled loot-table probabilities, not
  kill rates. Blocker: a kill-count source; the row claims no more than
  the tables support.

## 4. Vendor watch — shipped (#268)

- **Decision:** shipped. The TSM vendor price reader is vendored in-repo
  (`wow-auction/router/scripts/tsm_vendor.py`, #268), so the site's JSON
  path (`wow_vendor_watch.py --json` printing
  `wow-auction-vendor-watch/1`) needs no HUD skill scripts and answers
  from a clean clone.
- **Evidence:** #268; the row's status flips `not-yet` → `shipped` in this
  change because the reader it waited on now exists in this tree.
- **User-visible surface:** `/vendor-watch`.
- **Remaining out:** the executive brief's HUD formatting helpers. They
  are external, host-only scripts, lazy-imported in brief mode only; a
  host without them refuses `missing_dependency` by name (Cubert: that
  refusal is honest behaviour for brief mode, not a shipped-claim gap for
  the JSON path the site dispatches).

## 5. Stats dashboard — shipped (#277, verified, not redone)

- **Decision:** shipped in #277 by build card `t_d7e65215` (intake
  `t_a323f301`): `/stats` counts the read model's rows live, read-only, at
  the `built_at` stamp, every figure linked to the search page for its
  kind.
- **Evidence:** #277 already flipped this row to `shipped`; this change
  confirms the projection (matrix row, receipts, roadmap snapshot) agrees
  and does not rebuild it.
- **User-visible surface:** `/stats` (`stats-dashboard/1`).
- **Remaining out:** a per-skill count. The read model records no
  `required_skill`, so no per-skill figure is drawn and the page says so.
  Blocker: a `required_skill` column in the read model.

## Exit state

Zero `not-yet` rows remain in `wow-site/CAPABILITIES.md`. Of the original
five: one shipped here (repair), one shipped on an amended claim with
dated history explicitly out (#269), one shipped in #270 (heatmap), one
shipped on the vendored reader (#268), and one already shipped and
verified (#277). Every remainder above names its blocker and its revisit
trigger; none is a `not-yet` row pointing at a dead card.
