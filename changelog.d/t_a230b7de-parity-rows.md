### Changed

- The capability matrix no longer points any `not-yet` row at an archived card: price/supply and vendor watch read `shipped` (the single-snapshot CLI and the vendored TSM reader both landed), the stats dashboard row names its live triage card, and the repair-cost row names t_a230b7de until its display lands. The `/gaps` page therefore lists only what is genuinely still owed. Decisions and evidence: `docs/qa/v1_0_parity.md`.
- `testing/roadmap_snapshot.py` and `testing/roadmap_gate.py` now refuse a `done` or `archived` card by name with the fix (unedited matrix; flip the row or point it at a live card) instead of a generic unmapped-status message, and the committed roadmap snapshot was regenerated in the same change.
