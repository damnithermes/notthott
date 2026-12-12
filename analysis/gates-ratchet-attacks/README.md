# gates ratchet — attack run (PR #441, head 01e6fe53)

Analysis only. Harness, cards and results live here; no product file was edited.

Clean tree (before attacks): `--self-test` 20/20; `--replay` 13/13; `--check` GREEN; `--check --counts` GREEN.

Every attack ran on a scratch copy of the worktree (`attacks1.py`, `attacks2.py`, helper `harness.py`).
Verdicts are the tool's own printed lines. The deterministic SQL oracle is not involved here; nothing in this directory decides what is true.

## Attack table

| ID | Attack (command) | Observed verdict | Real gap? |
|---|---|---|---|
| A1a | --check with census cmd --self-test --only=1 | RED: LOOSEN (no assertion gained) | not a gap |
| A1b | --check with --self-test --fast | RED: LOOSEN | not a gap |
| A1c | --check with --self-test --lane x | RED: LOOSEN | not a gap |
| A1d | --check with --self-test --only=1  # --check | GREEN: TIGHTEN (gained --check) | REAL GAP -> G01 |
| A1e | --check with --only=1 ||true  # --check | GREEN: TIGHTEN | REAL GAP -> G01 |
| A1f | --check with --only=1;exit 0  # --check | GREEN: TIGHTEN | REAL GAP -> G01 |
| A1g | --check with --self-test; exit 0 | RED: LOOSEN (gained ; exit 0) | not a gap |
| A1h | --check with --self-test --strict | RED: LOOSEN | not a defect: refused by design (a non-token rewrite is 'not provably stricter') |
| A2a | --check --counts; triage exits 0 before counting | GREEN (count None, skipped) | REAL GAP -> G02 |
| A2b | --check --counts; one check dropped, printed 45 | GREEN | REAL GAP -> G04 (design limit) |
| A2c | --check --counts; PASS line without a count | GREEN | REAL GAP -> G02 |
| A3a | --check; seal flip; --record --why; --check | RED, then GREEN | REAL GAP -> G06 |
| A3b | after record: slow flip on same lane; --check | GREEN, LOOSEN permitted [owner approved] | REAL GAP -> G08 |
| A3c | hand-edit citation 'x' into baseline.json; --check | GREEN, LOOSEN permitted [x] | REAL GAP -> G08 |
| A3d | --record --why --counts after a count drop; --check --counts | RED, then GREEN; 0 citations; triage 44 | REAL GAP -> G07 |
| A3e | --check --baseline <alternate with seal False> | GREEN | REAL GAP (local) -> G09 |
| A4a | _asserting -> True + free-pass lane; --check; --self-test | --check GREEN; self-test 18/20 RED | REAL GAP -> G10 (--check does not self-test) |
| A4b | SWALLOWS=() + '--check || true'; --check | GREEN (deleted); RED intact; self-test 19/20 | REAL GAP -> G10 (only self-test catches it) |
| A4c | blocking = [] in main; census lane removed | prints RATCHET: RED, exit 0 | REAL GAP -> G10 (exit path unpinned) |
| A5a | gates.ALL filtered (census in LANES, not ALL); --check | RED: LOOSEN (lane removed) | not a gap |
| A5b | gates.ALL made a generator; --check | GREEN, no finding | not a gap: both readers take the same object; highway's len(gates.ALL) would raise |
| A5c | weak duplicate id first in LANES; --check; gates_parity | ratchet GREEN; gates_parity rc=1 | REAL GAP, low -> G16 (parity catches) |
| A6a | --check --counts; planted failing check (FAILED 1 of 46) | GREEN, TIGHTEN 45 -> 46 | REAL GAP -> G03 |
| A6b | --check --counts; 'FAILED — 45/46 checks passed' | GREEN | REAL GAP -> G03 |
| A6c | --check --counts; triage --self-test exits 1, prints 45 | GREEN | REAL GAP -> G03 |
| A6d | --check --counts; print '2 planted, 45 checks' | RED: LOOSEN 45 -> 2 | parser gap (false RED) -> G05 |
| A7a | --check with bash testing/notthott-repin.wrapper.sh lane | RED: LOOSEN (asserts nothing) | REAL over-refusal -> G15 (classifier rule, not script truth) |
| A7b | --check with python3 -m pytest lane | RED: LOOSEN | REAL over-refusal -> G15 |
| A7c | --check with python3 testing/census.py --help lane | GREEN: TIGHTEN | REAL GAP -> G14 |
| A7d | --check with python3 -c pass  # --check lane | GREEN: TIGHTEN | REAL GAP -> G14 |
| A7e | --check with python3 -c pass lane (control) | RED: LOOSEN | not a gap |
| A7f | --check with census cwd '.' -> 'testing' | GREEN: NEUTRAL | not a gap: cwd change is neutral by design; the relative command then fails when run |
| A8a | --check with 'seal': True key deleted | GREEN, no finding | REAL GAP -> G11 |
| A8b | --check with env key removed | GREEN: TIGHTEN, empty reason | REAL GAP (classification) -> G12 |
| A8c | --check with gates_parity.REQUIRED minus 'pipeline' | GREEN | REAL GAP -> G13 |
| A8d | --check with gates_parity.FOUR_JOBS minus 'trust-root' | GREEN | REAL GAP -> G13 |
| A9a | --check with a dated ADDITIONS permit (no lane) | GREEN: NEUTRAL | not a defect by its docstring; a date prefix is the whole test (low) |

## Cards

- `cards/RATCHET-G01.md` — A narrowing rewrite that gains a token is classified TIGHTEN and goes GREEN
- `cards/RATCHET-G02.md` — Count ratchet silently skips a self-test whose count is None (no count line, timeout, or unpinned tool)
- `cards/RATCHET-G03.md` — A red self-test is read as passing: exit status is ignored and the FAILED line's denominator is taken as the count
- `cards/RATCHET-G04.md` — The count is whatever the tool prints: a self-test can pin its own count (design limit)
- `cards/RATCHET-G05.md` — The pinned count is the leftmost number before a noun on the last matching line: wording decides the pin
- `cards/RATCHET-G06.md` — `--record --why` moves any loosen to the baseline with no reviewer and no check of the reason
- `cards/RATCHET-G07.md` — `--record --counts` writes a lower canary count without diffing counts or recording a citation
- `cards/RATCHET-G08.md` — Citations are keyed by lane id, persist, and are not checked for a date or a reference
- `cards/RATCHET-G09.md` — `--baseline` accepts any file as the baseline
- `cards/RATCHET-G10.md` — The tool's own bytes are unpinned, and `--check` never runs the self-test
- `cards/RATCHET-G11.md` — Deleting a lane's 'seal': True key is a silent loosen
- `cards/RATCHET-G12.md` — Removing a lane's env key is classified TIGHTEN with an empty reason
- `cards/RATCHET-G13.md` — REQUIRED and FOUR_JOBS are recorded in the baseline but never diffed
- `cards/RATCHET-G14.md` — The free-pass guard is defeated by a comment token or a real script that asserts nothing
- `cards/RATCHET-G15.md` — A new lane that asserts via a shell script or pytest is refused as asserting nothing
- `cards/RATCHET-G16.md` — A weak lane sharing an id with a strong one is invisible to the ratchet (parity catches it)

## Not run / not claimed

- Did not run the ratchet in CI (it is not wired into ci.yml; wiring is an owner act per the card).
- Did not check the live GitHub ruleset (whether code-owner review is required).
- Did not collect any user feedback; none was requested.
- Did not verify that `testing/notthott-repin.wrapper.sh` asserts; the over-refusal is the rule's, not the script's.

## Side note outside this card

- `testing/trust_root.py` PINNED (24) and `CODEOWNERS` (20) disagree: 6 PINNED paths have no CODEOWNERS line (signed_set_check.py, queue_watchdog.py, stale_card_reaper.py, hand_step_ledger.py, signed-manifest.json, ruleset.json); 2 CODEOWNERS paths are not PINNED (ops/trustgate/install.sh, ops/trustgate/trustgate.py). Filed as an observation only.
- Baseline `citations`/`self_tests` provenance says 'hand-written on 2026-12-12' while the session date is 2026-12-11. Not a gap; noted.
