# G10 — The tool's own bytes are unpinned, and `--check` never runs the self-test

- **Attacks:** A4a, A4b, A4c
- **Class:** tool self-protection
- **Claim broken:** a change cannot weaken the gate itself
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `_asserting() body replaced with `return True`; add a lane 'python3 -c pass' to gates.py; `python3 testing/gates_ratchet.py --check` -> GREEN; `python3 testing/gates_ratchet.py --self-test` -> 18/20, RED`
2. `SWALLOWS = () and lane cmd 'python testing/census.py --self-test --check || true': --check -> GREEN; intact tool -> RED; self-test 19/20 on the deleted copy`
3. `blocking = [] before the check() call in main(): RATCHET printed RED, exit status 0`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

As above: --check GREEN with a free-pass lane; self-test FAILS on each weakened copy; exit status 0 while printing RED.

## Expected

the gate must refuse when its own rules are weakened, and nothing should be able to change its verdict path unnoticed

## Where

testing/gates_ratchet.py:157-168 (_asserting), :49 (SWALLOWS), :589-598 (main verdict and exit). Nothing in the repo pins these bytes: testing/trust_root.py PINNED (lines 62-100) and CODEOWNERS list neither testing/gates_ratchet.py nor the baseline; .determinism.toml:466-470 declares it as a consumer gate with `missing = []`, which is a declaration and not a digest (testing/determinism.py contains no sha256, digest or hashlib use, checked by grep).

## Impact (analyst view, unruled)

Only the tool's own self-test stands between a weakened tool and a green --check, and --check does not run it. Covered by nothing today.
