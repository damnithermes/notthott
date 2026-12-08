### Added

- **Every determinism identity declares a `kind`.** All 70 `[[file]]` entries
  in `.determinism.toml` now carry one of `true-capability`, `live-reader`,
  `consumer-gate` or `transport-or-driver` — the 54 triple-debt files at the
  buckets classified on `t_52c34674` (29 / 9 / 8 / 8), every other entry a
  true-capability default except `live_read.py`, whose own reason declares a
  live reader. `testing/determinism.py --audit` emits the declared kind per
  row (human and `--json`, with per-kind counts; unlisted files default to
  `true-capability`), and `--ratchet` refuses an unknown kind by name. Kind
  is report-layer only — `inspect()` and the `BINDINGS` write set are
  unchanged, no `missing` list changes, and secondary surfaces are recorded
  in the manifest `reason` lines. The ruling is the new Kinds section of
  `docs/decisions/determinism-enforcement.md`.

### Changed

- `worker_env_gate.py` is declared a `live-reader` whose `--replay` surface
  already exists over recorded rows; confirming its snapshot format and then
  retiring its `bindings`/`header` is left to a follow-up card.
