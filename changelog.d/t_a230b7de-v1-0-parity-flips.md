### Added

- **Item pages compute the repair bill at full durability.** `wow-site/repair.py` applies the client's own formula — its `DurabilityCosts` cell for the item level and subclass, times the read model's `max_durability` (joined from the CMaNGOS extract in #271), times `DurabilityQuality[2q+2]` — and the item page prints the copper, the gold formatting and both build stamps. A read model built before the durability column, an item with no extract row, or any other missing input prints a named refusal with the snapshot's `built_at` instead; never a zero bill.

### Changed

- **The capability matrix has no `not-yet` rows left.** Repair cost, price and supply (single-window claim, dated history explicitly out on sync retention), and vendor watch (vendored TSM reader, #268) flip to `shipped` with receipts and the roadmap snapshot regenerated in the same change; the stats row (#277) is verified against the projection. `docs/qa/v1_0_parity.md` records the decision, evidence and named blocker per original row.
