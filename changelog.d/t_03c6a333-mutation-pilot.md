### Added

- **Formula-mutation probes in the `ah_contract.py` self-test.** The existing
  self-tests corrupt input data, but no test mutated the formula — replay could
  lock a systematically wrong formula in byte-perfectly. Two probes now copy
  the module source to a temp dir, mutate the production pricing helpers text
  (`market_unit` → single cheapest unit price; `median_int` → min listing
  price), import the mutated copy under a distinct name with the original
  scripts dir on `sys.path`, and require the mutated read on the canary
  fixture to differ from the hand-derived expectation (item 1000
  `market_unit` 300 vs 400; item 1003 `median_unit` 5000 vs 500000) and the
  replay comparison against
  `testing/fixtures/auction-readers/ah-contract-expected.json` to refuse the
  mutated output by name. The real module file is never touched and temp dirs
  are cleaned up. The self-test's final line is now counted
  (`self-test: N/N checks passed, planted defects refused by name`).
