### Added

- `docs/qa/v0_10-inventory-reconciliation-2026-12-08.md` — the first v0.10.0
  reconciliation: the capability manifest reads 41 rows, all shipped, against the
  direction doc's 42/39/11. The deploy probe (`--deploy ~/notthott-live`, commit
  `7ccf19ebd`) passes all manifest gates and eleven consuming gates, so repair cost and
  price/supply — the two the 2026-12-07 ledger called gaps — are built, gated and
  consumed on the served checkout. Only 2 example rows were answered out of 41, and the
  checkout has no client tables. The full highway is red on one pre-existing lane
  (trust-root pin drift), unchanged by this work.
