# G13 — REQUIRED and FOUR_JOBS are recorded in the baseline but never diffed

- **Attacks:** A8c, A8d
- **Class:** semantics field not read
- **Claim broken:** the executor's semantics tables are pinned
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `gates_parity.py:44: drop 'pipeline' from REQUIRED; python3 testing/gates_ratchet.py --check -> GREEN`
2. `gates_parity.py:45: drop 'trust-root' from FOUR_JOBS; --check -> GREEN`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 0 tighten, 0 neutral, 0 loosen, 0 unpermitted (both cases)

## Expected

RED (a required job removed; a four-job stakeholder dropped)

## Where

testing/gates_ratchet.py:124-125 (captured into live_state and recorded), :271-304 (diff_semantics reads only lane_statuses, witness_lanes, additions, renames). Baseline holds semantics.required_jobs and semantics.four_jobs (checked in baseline.json).

## Impact (analyst view, unruled)

Two of the six semantics fields are pinned on paper and unpinned in fact. Also the attack reaches gates_parity.py, which is CODEOWNERS-gated, so the owner review is the only control there.
