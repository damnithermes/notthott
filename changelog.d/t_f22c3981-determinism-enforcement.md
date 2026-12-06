### Added

- `testing/determinism.py --ratchet` — the determinism contract is now an
  enforced gate: AST capability classification (a docstring cannot make a
  capability, a `json.dumps` CLI cannot hide), frozen per-file identities in
  the new `.determinism.toml` (improvement must retire explicitly, a new
  incomplete CLI must freeze an entry, regression and stale entries refuse by
  name), and the clock heuristic demoted to informational — the enforced
  clock test is `--replay`, where a tool reading the wall clock cannot
  reproduce its own bytes. Runs in CI before the product cases; the ruling is
  `docs/decisions/determinism-enforcement.md`.