### Added

- **`testing/determinism.py`** measures the five properties `deterministic-answers`
  asks of every capability script — `--self-test`, `--replay`, `BINDINGS` proved by
  `--check-bindings`, a `--json` header with origin and age, and no clock read inside
  the logic — and prints them as a table. `--self-test` plants four cases and checks
  the classifier itself.

- Measured on `origin/main`: **20 capability scripts, 20 with a self-test, 0 with a
  replay, 0 with bindings, 1 with a complete header, 10 reading a clock inside logic.**
  One property of five, which makes the gap a number instead of a worry.

- Report-only for the softer four. A self-test alone is the precondition, not the
  proof — a hard-coded value is perfectly deterministic — and a gate that fails on
  debt gets switched off.
