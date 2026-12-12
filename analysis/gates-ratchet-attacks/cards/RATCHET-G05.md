# G05 — The pinned count is the leftmost number before a noun on the last matching line: wording decides the pin

- **Attacks:** A6d
- **Class:** parser edge (two counts on one line)
- **Claim broken:** the pinned number is the self-test's assertion count
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `triage.py: print 'triage: self-test PASS — 2 planted, {len(checks)} checks, ' instead of 'PASS — {len(checks)} checks, '`
2. `python3 testing/gates_ratchet.py --check --counts  -> RED, LOOSEN triage 45 -> 2`
3. `(revert the wording) -> GREEN`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: RED — 1 loosen ... LOOSEN triage · self_test_count: 45 -> 2 — the self-test asserts fewer checks than the baseline

## Expected

The number pinned should not depend on print order. The reverse ('45 checks, 2 planted') is GREEN.

## Where

testing/gates_ratchet.py:171-172 (COUNT_RE), :191-195 (reversed lines, first match wins).

## Impact (analyst view, unruled)

A false RED here trains people to --record past the tool; a true number can also be hidden by a reorder.
