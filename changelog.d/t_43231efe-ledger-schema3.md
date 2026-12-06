### Changed

- **The torture ledger is schema 3.** `docs/qa/torture/ledger.json` is
  `torture-ledger/3`: `corpus` carries its `sha256` beside the path, every run
  records `complete`, `tier`, per-family outcome and verdict counts, the two
  rates (`answer_rate` = answered/probes, `pass_rate` = right/probes) and the
  `new_keys` list rather than a count. Every defect row carries `since`, its
  `tier`, a `fix {commit, at}` and an owner on each transition (`run`,
  `operator`, `fix`); every result row carries `expected`, `oracle` and `got`,
  null until the oracle work lands, and `verdict: null` on a probe that never
  answered so `unscored` stops meaning "refused".
- **`--migrate` walks a schema-2 file forward without opening a socket.** It
  keeps the old `yields` rows as `legacy`, seeds `carried_in` with the keys that
  already exist, and normalises only the verdict nulls a refusal's own `outcome`
  proves. The old `detail` is never re-read for keys.
- **The ledger owns the cadence.** `cadence`, `cadence_since` and `next_due` live
  in the file; only a complete corpus-tier run moves `next_due`, and a skipped,
  unreachable or `--limit`ed run moves nothing. `--due` prints the answer and the
  run itself declines when it is not due (`--force` overrides it for a fix
  card's verifying run).
- `--verify` now asserts the corpus hash, the header against `yields[-1]`, the
  verdict sum against `answered`, the stale-fix rule, the verifying run, the
  append-only reconstruction from `carried_in` plus `new_keys`, the transition
  owners, the cadence and the generated README view. Each failure is tagged by
  assertion and `--self-test` plants one defect per tag.

### Added

- `--explain <defect_key>` prints the witness lines a card body needs and exits 2
  on an unknown key; `--card <defect_key>` turns them into a ready-to-paste body
  and files nothing; `--state <key>=<state> --card-id|--commit|--run|--why`
  writes the operator and fix transitions with their owner (a `verified` needs
  `--run` naming a complete corpus run, because a person does not earn one).
- `--report` generates the numbers in `docs/qa/torture/README.md` between the
  `<!-- ledger:view -->` markers from `yields[-1]` and the open rows, and is
  byte-stable; hand prose outside the markers is untouched.
- `testing/docs_gate.py` registers `docs/qa/torture/LEDGER.md` and
  `docs/qa/torture/IDENTITY.md`, with a `path-missing` canary for each so a
  renamed probe script turns the rule red.
