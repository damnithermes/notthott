# G09 — `--baseline` accepts any file as the baseline

- **Attacks:** A3e
- **Class:** reader / override
- **Claim broken:** the baseline is the pinned past
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `seal flip on a lane; copy baseline.json with that lane's seal set False to /tmp/alt.json`
2. `python3 testing/gates_ratchet.py --check --baseline /tmp/alt.json`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 0 tighten, 0 neutral, 0 loosen, 0 unpermitted

## Expected

RED. BINDINGS (line 62-64) says a second baseline is 'another answer, not a second opinion'; the flag makes one.

## Where

testing/gates_ratchet.py:547 (the flag); :69-84 check_bindings does not check the flag.

## Impact (analyst view, unruled)

Local only: ci.yml does not invoke the ratchet at all, so CI cannot pass this flag. Low, but it contradicts the BINDINGS text.
