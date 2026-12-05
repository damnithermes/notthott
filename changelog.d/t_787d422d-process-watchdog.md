### Added

- `testing/process_watchdog.py` refuses promotion unless the skills in context
  were used: a card, a pull request and a session each have their own check, the
  deterministic proof runs for real (`--self-test`, `--replay`, `BINDINGS`,
  provenance header), and a change that touches no capability script records a
  one-line `not-applicable` instead of writing a token test.
- `testing/agy_verdict.py` rules on the ambiguous items in one batched call,
  caches by `sha256(canonical evidence bundle)` so an unchanged re-check spends
  no calls, refuses a prompt over 130 KB rather than digesting the evidence, and
  fails closed: an unreachable adjudicator blocks, it never passes.
