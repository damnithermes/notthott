# G16 — A weak lane sharing an id with a strong one is invisible to the ratchet (parity catches it)

- **Attacks:** A5c
- **Class:** reader (duplicate ids)
- **Claim broken:** every lane in the stack is pinned
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `gates.py: insert before the census entry in LANES a second entry with the same id and cmd 'python3 -c pass'; python3 testing/gates_ratchet.py --check -> GREEN`
2. `python3 testing/gates_parity.py -> rc=1 ('duplicate lane ids' / 'lane is not run by any job')`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

ratchet GREEN; gates_parity rc=1

## Expected

ratchet RED on its own, not only through parity

## Where

testing/gates_ratchet.py:118 (dict keyed by id, last wins). testing/gates_parity.py:354-366 is the other defence.

## Impact (analyst view, unruled)

Low: the stack is covered by parity. The ratchet alone is blind to a duplicate.
