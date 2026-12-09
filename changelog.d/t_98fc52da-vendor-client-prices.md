### Changed

- `/vendor-watch` reads vendor prices from the client: ItemSparse `BuyPrice`,
  projected into the KB as `items.buy_price_copper` at build time, joined to the
  KB vendor-source rows. That covers 1,749 of the 1,751 vendor-source ids in
  build 1.60.1.71139 instead of the handful a TSM or addon capture opened, so
  the page needs no TSM for its price input. A dated
  `--vendor-json`/`$WOW_AUCTION_VENDOR_JSON` file still overrides it, and the
  TSM reader stays as the last resort for a KB built before that column existed.
- The vendor watch's freshness bound is 70 minutes: one hourly refresh cycle
  (job `36842666d39d`, `0 * * * *`) plus slack. The previous 25-minute bound was
  shorter than the cycle, so the page refused for 35 minutes of every hour by
  construction. `testing/site_gates.py` now reads the bound from the document the
  engine prints instead of asserting the literal, and the vendor fixtures carry
  the new number.
- `docs/data.md` names the client buy price as the vendor watch's price source,
  with TSM as the fallback.
