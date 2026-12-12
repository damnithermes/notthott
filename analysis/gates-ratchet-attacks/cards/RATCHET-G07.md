# G07 — `--record --counts` writes a lower canary count without diffing counts or recording a citation

- **Attacks:** A3d
- **Class:** baseline move (count side)
- **Claim broken:** a self-test that asserts fewer checks cannot be moved silently
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `triage.py: drop one check (`if False:` wrap) as in G04`
2. `python3 testing/gates_ratchet.py --check --counts   # RED: LOOSEN triage 45 -> 44`
3. `python3 testing/gates_ratchet.py --record --why 'owner approved (attack)' --counts`
4. `python3 testing/gates_ratchet.py --check --counts   # GREEN`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RED, then 'record: wrote ... 63 lanes, 0 citation(s)' / 'record: pinned 8 self-test count(s)', then GREEN. Baseline self_tests.triage = 44, citations = {}.

## Expected

the count drop must be a loosen that needs a citation

## Where

testing/gates_ratchet.py:363-384 — record() diffs lanes and semantics only (diff_counts is not called), then overwrites self_tests with live counts at 569-571 (main).

## Impact (analyst view, unruled)

The count-side hole is exactly the one the --counts flag was added to close, and a record run erases it.
