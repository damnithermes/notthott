# G14 — The free-pass guard is defeated by a comment token or a real script that asserts nothing

- **Attacks:** A7c, A7d
- **Class:** free-pass guard (_asserting)
- **Claim broken:** a lane that asserts nothing is a loosen whether new or old
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `add a lane with cmd 'python3 testing/census.py --help' (or 'python3 -c pass  # --check'), e.g. via LANES.append before 'ALL = tuple(LANES)' in gates.py`
2. `python3 testing/gates_ratchet.py --check`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 1 tighten ... TIGHTEN new-lane-a7 · lane: None -> 'probe' (both)

## Expected

RED: 'python3 -c pass' is refused (control A7e: RED). A lane that runs a script with --help asserts nothing.

## Where

testing/gates_ratchet.py:157-168 — `_tokens` (line 142) is substring matching, so a token inside a comment counts; the script branch (line 167) accepts any testing/*.py path, including --help.

## Impact (analyst view, unruled)

The guard's own purpose is to catch exactly these lanes. Two cheap inputs pass it.
