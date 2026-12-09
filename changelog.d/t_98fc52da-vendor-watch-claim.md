### Changed

- The capability matrix's vendor-watch row names the price source the code
  actually reads: the client's ItemSparse `BuyPrice` through the KB's
  `items.buy_price_copper`, with a dated `--vendor-json` file as the override
  and TSM SavedVariables as the last resort. The row previously credited the
  vendored TSM reader (`#268`) as the reader and the site's JSON path as the
  reason no HUD script was needed, both of which `#316` replaced.
- The matrix's vendor-price note names the same source and stops quoting a
  fixed 25-minute book bound: the watch's bound is the one its own document
  prints (`limits.max_age_minutes`, 70 minutes — one hourly refresh cycle plus
  slack), and the page renders that number.
- `wow-site/data/receipts.json` and `wow-site/data/roadmap.json` are rebuilt
  from the edited matrix, so the footer receipts and the roadmap still project
  the file they name.
