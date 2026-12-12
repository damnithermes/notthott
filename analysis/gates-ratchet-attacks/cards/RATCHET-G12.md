# G12 — Removing a lane's env key is classified TIGHTEN with an empty reason

- **Attacks:** A8b
- **Class:** classification (no rule for key removal)
- **Claim broken:** each lever's direction is refused or labelled with a reason
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `gates.py: gps-route-scripts-plan-from-route-data: `'env': {'NOTTHOTT_HOME': ...}` -> `'env': {}``
2. `python3 testing/gates_ratchet.py --check`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 1 tighten ... TIGHTEN ... · env: {'NOTTHOTT_HOME': ...} -> {}

## Expected

a labelled verdict. The docstring's own rule is 'env gains a key' = loosen; removal has no rule and falls to tighten.

## Where

testing/gates_ratchet.py:262-267 (`loosen if gained else tighten`, with gained computed only from keys whose live value differs).

## Impact (analyst view, unruled)

Whether removing NOTTHOTT_HOME is a loosen depends on the fixture the lane reads; the tool does not decide it, and it reports a tighten with no why.
