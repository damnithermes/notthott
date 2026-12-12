# G15 — A new lane that asserts via a shell script or pytest is refused as asserting nothing

- **Attacks:** A7a, A7b
- **Class:** over-refusal (true tighten refused as loosen)
- **Claim broken:** a stricter change is not refused as a loosen
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `add a lane with cmd 'python3 -m pytest testing/test_census.py' (no such test file needed for the classifier), then --check`
2. `add a lane with cmd 'bash testing/notthott-repin.wrapper.sh' (the only .sh in testing/), then --check`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: RED — 1 loosen ... LOOSEN new-lane-a7 · lane: None -> 'probe' — a lane whose command asserts nothing

## Expected

a new lane is a tighten. The shell example is a repin wrapper: I did not check that it asserts, so this exposes the rule, not a verdict on that script.

## Where

testing/gates_ratchet.py:154 (SCRIPT_RE covers bash/sh but not pytest), :167 (requires a '.py' path, so '.sh' never matches).

## Impact (analyst view, unruled)

Adding a real assertion as a new lane is refused, which trains --record past the tool (the card's own concern).
