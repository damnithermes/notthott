### Added

- **The four data-contract witnesses are registered lanes.** `testing/gates.py` carries `contract-tier-selection`, `contract-live-reproducibility`, `contract-independent-sqlite-anchor` and `contract-absence-evidence`; `numbers_gate.py` gains `--live-stats` (34 recomputed `/stats` claims) and `--provenance-anchor`. `ci.yml` provisions what they read (the world dump and the contract home) and the pinned `--full` highway witness executes them; `gates_parity.py` lists the four as witness-only lanes, so dropping the witness refuses. No process lane was demoted, skipped or turned into a report.

### Fixed

- **The read-model pin no longer measures the clock.** `--provenance-anchor` pinned `wow_read.db` by file bytes, so it went red after every routine rebuild and would prove nothing when re-recorded from the same file. Measured on two consecutive full rebuilds off identical sources (2026-12-12): every table's rows were identical except the `built_at` build stamp, and `read_model_meta` differed only in `built_at`; the hotfix sweep also writes its ledger key between builds. The client-tables sqlite keeps its sha256 pin (a deterministic build from the pinned CSVs, still matching `b23b6f73…`); the read model is pinned by canonical content — per table, every row in rowid order, with the build stamp and the volatile meta keys dropped. A planted data row still goes red; a routine rebuild stays green with the pins untouched.
- **The anchor self-test plants the cases the byte pin could not survive.** A routine rebuild is green, one moved `r_items` row is red naming its table, the client sqlite's bytes move while its own CSV digest does not, and a missing database exits 3 instead of passing.

### Changed

- `--record-anchor` writes the pin document from the data tree and prints the per-table delta; the diff review in the commit is what says the new bytes are the ones the sources justify.
