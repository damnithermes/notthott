### Added

- **Two buy-side lookup lines pinned in the intent corpus.** `where do i buy arcane dust` and `who sells linen cloth` now resolve to `search` with the item name as `q`, so the acquisition wording cannot be re-routed away from the item page's `Sold by` section by a later rule. Evidence: `testing/ask_eval.py --strict` 103/103 pass and `--self-test` rejects all 103 corrupted expectations, the two new cases caught by name.
