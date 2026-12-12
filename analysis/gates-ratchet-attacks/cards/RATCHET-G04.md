# G04 — The count is whatever the tool prints: a self-test can pin its own count (design limit)

- **Attacks:** A2b
- **Class:** self-reported oracle
- **Claim broken:** the count ratchet detects fewer planted defects
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `triage.py: remove one `check(...)` call (wrap with `if False:`) and change the PASS print's `{len(checks)}` to the literal `45``
2. `python3 testing/gates_ratchet.py --check --counts`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 0 tighten, 0 neutral, 0 loosen, 0 unpermitted (one check skipped; printed 45)

## Expected

RED: 44 checks run, so a loosen

## Where

testing/gates_ratchet.py:177-198 — the count is parsed from the tool's own text; nothing re-derives it. The only defence is human review of the tool file, and triage.py is CODEOWNERS-gated, but numbers_gate.py and signed_set_check.py (pinned to 33) are not.

## Impact (analyst view, unruled)

The count is a claim the tool makes about itself. Owner review of the tool file is the only control; the parser cannot close this.
