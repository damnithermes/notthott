# G02 — Count ratchet silently skips a self-test whose count is None (no count line, timeout, or unpinned tool)

- **Attacks:** A2a, A2c
- **Class:** count ratchet blind spot
- **Claim broken:** a self-test that asserts fewer things is caught by the count ratchet
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `triage.py: insert `sys.exit(0)` as the first statement of main() when '--self-test' is in sys.argv (or replace the PASS print with one that has no number)`
2. `python3 testing/gates_ratchet.py --check --counts`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 0 tighten, 0 neutral, 0 loosen, 0 unpermitted (triage 45 -> None, no finding)

## Expected

RED: a pinned count that becomes None is a canary lost

## Where

testing/gates_ratchet.py:312-313 (diff_counts skips when either side is None); :188 and :197 (self_test_counts sets None on timeout or no match). Baseline pins None for gates_parity, highway and numbers_gate (testing/fixtures/gates-ratchet/baseline.json self_tests), so those three are never counted. --counts is opt-in (line 583) and ci.yml never runs the ratchet.

## Impact (analyst view, unruled)

Deleting the printed count, or a self-test that exits before counting, is green. Three of eight counted tools are never pinned.
