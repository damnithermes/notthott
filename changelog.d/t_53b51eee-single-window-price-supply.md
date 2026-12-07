### Added

- **Price and supply in the one snapshot window the cache actually holds.**
  `wow-auction/router/scripts/wow_price_supply.py 4601` reads the current
  `ah_cache.db` snapshot through `ah_contract.py` — the module's one reader —
  and prints `wow-auction-price-supply/1`: the cheapest listed unit price
  (`min_unit_copper`, beside its formatted `min_unit`), the listing sample
  behind that price (`listings`, `units`), the snapshot's own stamp and age
  (`meta.retrieved_at` against a `--now` reference instant, never a clock in
  the logic), and the resolved market scope (region, faction, ruleset,
  house, realm, market key). The cache is replaced wholesale on each sync, so
  it holds exactly one window and the document says so; it prints no
  direction-of-movement, central-tendency or completed-sale claim, and its
  self-test greps every rendered output for those claim words. An item with
  no listing in the window refuses `zero_listings`, stating the snapshot
  stamp and the zero count, and names no price. It ships CLI-first (em-dash
  route in `wow-site/CAPABILITIES.md`): stdlib only, deterministic at a
  pinned `--now`, `BINDINGS` with `--self-test`/`--replay`/`--check-bindings`/
  `--header`/`--deopt`, and a hand-checked replay expectation over the
  committed `ah_contract` canary (item 1000: 300c behind 4 listings, 20
  units). `testing/price_supply_gate.py` is the named consuming gate
  (`docs/qa/TELEMETRY.md`): it asserts every printed field against the
  hand-checked canary and the zero-listings refusal, and its `--self-test`
  plants a corrupted cheapest price and a dropped `listings` field so a
  blinded gate cannot pass; CI runs it from `testing/capability_gate.py`'s
  `CONSUMING_GATES`. The dated-history claim stays blocked on the sync
  keeping dated snapshots; the amended matrix row for the reduced claim is
  handed to card `t_a230b7de` rather than flipped here.
