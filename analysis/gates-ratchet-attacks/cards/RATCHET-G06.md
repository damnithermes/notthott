# G06 — `--record --why` moves any loosen to the baseline with no reviewer and no check of the reason

- **Attacks:** A3a (and the PINNED/CODEOWNERS survey)
- **Class:** baseline move (the known hole)
- **Claim broken:** a loosening cannot be silent
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `in a scratch copy: testing/gates.py, chat-search lane 'seal': True -> False`
2. `python3 testing/gates_ratchet.py --check     # RED: LOOSEN ... seal: True -> False`
3. `python3 testing/gates_ratchet.py --record --why 'owner approved (attack)'   # rc=0`
4. `python3 testing/gates_ratchet.py --check     # GREEN`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RED, then record rc=0, then RATCHET: GREEN — 0 tighten, 0 neutral, 0 loosen, 0 unpermitted

## Expected

a loosen that needs a human citation should need more than a non-empty string

## Where

testing/gates_ratchet.py:360-362 (only `--why` non-empty is checked), :372-383 (every loosen gets the --why text as its citation), :386 (writes the file). Governance (checked, not verified against the live ruleset): CODEOWNERS covers testing/gates.py and testing/gates_parity.py only; testing/gates_ratchet.py and testing/fixtures/gates-ratchet/ are not in CODEOWNERS (grep: no match) nor in testing/trust_root.py PINNED (lines 62-100); .github/workflows/ci.yml never invokes gates_ratchet (grep: no match).

## Impact (analyst view, unruled)

Quantified: to close this, the owner would need to add testing/gates_ratchet.py, testing/fixtures/gates-ratchet/baseline.json and cases.json to CODEOWNERS (three lines) and to PINNED (then repin), and wire `--check` into ci.yml. Without the CODEOWNERS lines, a PR that changes only baseline.json, or only the count side of a non-owner tool, can merge through ordinary review. A registry or semantics change still needs an owner-gated file (gates.py, gates_parity.py). Whether the ruleset enforces code-owner review was not checked.
