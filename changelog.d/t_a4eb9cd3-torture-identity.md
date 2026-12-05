### Added

- **Torture findings have stable identities.** `testing/torture_probe.py` keys a
  probe by its corpus id (with `question_hash` for change detection) and every
  finding by a question-independent `defect_key`, so a repeat is a sighting on
  the same defect. A defect can reach `verified` only through a complete run that
  passes every live probe it has; a sighting on a `fixed` or `verified` defect
  marks it `regressed` and its card for reopening. The 58 refusals in the
  2026-12-05 run collapse to two defects while the 4/63 answered baseline is
  unchanged.
- **`--verify` is the ledger's own gate.** It refuses a wrong schema, outcome
  arithmetic that disagrees with the rows, a duplicate or missing `probe_key`, a
  malformed `defect_key`, a key that names a corpus id or question, duplicate
  sightings, a carded-or-later state without a card, and a result naming a defect
  row that does not exist.
- **`docs/qa/torture/IDENTITY.md`** documents both keys, the v0 classifier table
  and the state machine. `--migrate` re-runs the corpus against the same beta and
  refuses to write when the committed outcome counts no longer reproduce.

### Changed

- **The torture ledger is schema 2** (`torture-ledger/2`): defects with states,
  sightings deduped on `(run_id, probe_key)`, and per-run `yields` that separate
  new classes from regressions. The old `detail[:200]` is no longer the input to
  classification; the classifier reads the full response body.
