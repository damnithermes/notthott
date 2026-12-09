### Added

- **The vendor's repair bill on one item is a row in the capability matrix.**
  `wow-auction/router/scripts/item_repair_cost.py --json` prints
  `item-repair-cost/1` — floor(cost x max_durability x quality_multiplier), each
  figure beside the `DurabilityCosts` cell, the `DurabilityQuality` multiplier
  and the CMaNGOS `MaxDurability` it was computed from, with a named refusal
  where an input is absent — and `testing/item_repair_cost_gate.py` already
  consumed every field, but `wow-site/CAPABILITIES.md` had no row for it. The
  matrix, the receipts projection and `/gaps` could not see a capability the
  manifest gate was already running. The row is additive and CLI-first (`—`
  route), so the manifest gate holds it to the reader's `--self-test` and replay
  instead of a page that does not exist.

### Fixed

- **The committed pulse artefact is rebuilt from host sources.** Its
  `generated_at` had aged past the 24-hour limit `site_gates.py` (`pulse-page`)
  refuses, so the chat lane was red for any change. `testing/loop_export.py`
  rebuilt it and `--verify` agrees with its sources.
