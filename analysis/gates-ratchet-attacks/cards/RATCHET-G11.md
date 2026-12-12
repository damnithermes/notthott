# G11 — Deleting a lane's 'seal': True key is a silent loosen

- **Attacks:** A8a
- **Class:** lane field (absent key)
- **Claim broken:** seal on -> off is refused
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `gates.py: delete the `'seal': True,` line inside the chat-search lane (id chat-search-join-view-completeness-golden-item-page)`
2. `python3 testing/gates_ratchet.py --check`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 0 tighten, 0 neutral, 0 loosen, 0 unpermitted (no finding)

## Expected

RED: the lane no longer declares seal, which the baseline pins True

## Where

testing/gates_ratchet.py:118 (lane.get(f) gives None for a missing key), :244-245 (fires only when live is `is False`), :246-247 (only `is False`/`is True` pairs).

## Impact (analyst view, unruled)

Seal is a lever the ratchet claims to pin. Dropping the key turns it off without a finding. Lane fields other than LANE_FIELDS (e.g., anything not in line 46) are not pinned at all.
