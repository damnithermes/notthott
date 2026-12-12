# G03 — A red self-test is read as passing: exit status is ignored and the FAILED line's denominator is taken as the count

- **Attacks:** A6a, A6b, A6c
- **Class:** parser / exit status
- **Claim broken:** the count ratchet catches a canary that has gone quiet
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `triage.py: add `checks.append(("planted: must-fail", False, "planted"))` before the `failures = ...` line`
2. `python3 testing/triage.py --self-test   # rc=3, 'FAILED — 1 of 46 checks'`
3. `python3 testing/gates_ratchet.py --check --counts`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 1 tighten ... | TIGHTEN triage · self_test_count: 45 -> 46. Variants: exit(1) with 'PASS — 45 checks' -> GREEN; 'FAILED — 45/46 checks passed' -> GREEN.

## Expected

RED: a self-test whose own exit status is non-zero is not a green canary

## Where

testing/gates_ratchet.py:190-197 (reads stdout/stderr text only, never the return code); :171-172 COUNT_RE takes the first number before 'checks' (the denominator 46 in 'of 46 checks') or the numerator of 'N/M'.

## Impact (analyst view, unruled)

The ratchet reports GREEN while the lane itself is red; the lane's red is the only signal left.
