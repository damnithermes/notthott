### Added

- **Item pages compute the repair bill at full durability.** `wow-site/repair.py` applies the client's own formula — its `DurabilityCosts` cell for the item level and subclass, times the read model's `max_durability` (joined from the CMaNGOS extract in #271), times `DurabilityQuality[2q+2]` — and the item page prints the copper, the gold formatting and both build stamps. A read model built before the durability column, an item with no extract row, or any other missing input prints a named refusal with the snapshot's `built_at` instead; never a zero bill.

### Changed

- **The capability matrix has no `not-yet` rows left.** Repair cost, price and supply (single-window claim, dated history explicitly out on sync retention), and vendor watch (vendored TSM reader, #268) flip to `shipped` with receipts and the roadmap snapshot regenerated in the same change; the stats row (#277) is verified against the projection. `docs/qa/v1_0_parity.md` records the decision, evidence and named blocker per original row.
- **The price capability's label matches its shipped scope.** The row now reads how much is listed and at what asking price — the label no longer promises sold-for history the single-window document explicitly refuses.

### Fixed

- **`site_gates.py`'s self-test canaries survived the #272 refactor two commits late.** The description-block and template-withholding plants are re-anchored on the current `view.py` spans, and the gaps-row canary plants its own synthetic `not-yet` row instead of borrowing a live one — a matrix with zero `not-yet` rows had made emptying the list a no-op the gate could not catch.
