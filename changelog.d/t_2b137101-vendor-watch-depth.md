### Changed

- **`/vendor-watch` ranks at the depth price, never the cheapest ask.** One
  2,000g unit headlined a flip the book could not pay for, because the screen
  priced every row from the single cheapest listing. `wow-auction-vendor-watch/1`
  now computes `net_at_market = int(market_unit * (1 - cut)) - vendor` from
  `ah_contract.depth_block()`'s `market_unit` — the qty-weighted price of the
  cheapest 15% of units — and orders rows by it, so a book of ten 30g units plus
  one 2,000g ask prices near 30g. A row that clears the money floor but holds
  fewer than 3 units (`thin_depth`) or has no faction-reachable seller
  (`foreign_source`) is demoted, never deleted, into "Leads - verify before
  buying" with the reason spelled out; a row can carry both.
- **The vendor a row names is chosen, not inherited from table order.**
  Faction-reachable first, then name, then NPC id. `where[0]` used to be rowid
  order, so two runs could show different sellers for one item — and the page
  named a Horde seller for items an Alliance vendor stocks.
- **Stock becomes recordable.** `loot_vendor_diff.py --stock-export` writes
  `maxcount`/`incrtime` per (vendor, item) from the pinned Forever world dump to
  `wow-site/data/vendor-stock.json` (12,065 pairs, keyed by the dump's sha256),
  and `--stock-check` rebuilds it byte-identically. A pair the dump does not
  carry says `vendor unlocated`; a server row recording neither count nor
  restock says `unrecorded`; stock is never inferred from a price. The dump
  stays out of git.
- **No aggregate total net exists** anywhere in the document or on the page: a
  per-unit margin does not add up across books of different depth, and summing
  it is what let a single 2,000g ask read as 92% of a screen. Sellers, realized
  sales and listing age stay named as unrecorded.
- **`wow_vendor_watch.py` gains its own proof.** `--replay` compares against
  `testing/fixtures/vendor-watch/expected.json`, whose rows and arithmetic were
  worked by hand from the fixture's offers rather than dumped from the tool;
  `--check-bindings` proves each of the seven varying reads reaches the answer,
  and `--self-test` gains the 2,000g-unit-versus-ten-30g-unit case plus a
  planted qty change that must move both `units` and the ranking.
