# Attacks on `--verify-anchor` (Dwight, adversarial seat)

Target: `testing/numbers_gate.py --verify-anchor` as shipped on `origin/main`
at `4182e8f9` (PR #446, commit `f09f406e`). Attacked there because this
worktree's base (`512992e5`) predates #446 and does not contain the tool.

Scope: read-only on the live tree. Every mutation is applied to a temp copy of
the two pinned files (`wow_read.db`, `client_items.sqlite3`); the committed
blob is read through the production `git show HEAD:` loader.

Run:

    DWIGHT_REPO=<checkout of origin/main> python3 analysis/verify-anchor-attacks/attacks.py
    DWIGHT_REPO=<checkout of origin/main> python3 analysis/verify-anchor-attacks/kill_test.py

Output: `results/attacks.txt`, `results/kill_test.txt` (captured run).
Cards: `cards/VA0N.md`. Cards are drafts; a subagent cannot create kanban
cards, so the parent files them.

## Attack table

| # | Attack | Observed | Verdict |
|---|--------|----------|---------|
| 0 | baseline, unmutated copy | PASS rc=0 | control |
| 1 | stale/count-changing: one `r_zones` row deleted | FAIL rc=1 naming `r_zones 1404 -> 1403 rows` | catches it. Not a gap |
| 2 | same count, two `r_zones` names changed | FAIL rc=1 naming `r_zones 1404 -> 1404 rows`, digest moved | catches it. Not a gap |
| 3 | `r_items.built_at` rewritten to per-row values (32011 rows) | PASS rc=0 | **real gap, VA01** |
| 4 | plain table `r_price_fts` (name ends `_fts`) with rows | PASS rc=0 | **real gap, VA05** |
| 5 | fts5 virtual table `notes_fts` with content | FAIL rc=1 (`notes_fts_content` "added") | fails loud via the shadow table. Not a gap (the silent-skip branch in `read_model_content` is still dead-looking code, not a PASS path) |
| 6 | `read_model_meta.hotfix_stale` changed | PASS rc=0 | documented exclusion. Observation, needs Cubert ruling (see below) |
| 7 | garbage bytes as `wow_read.db` | traceback `sqlite3.DatabaseError`, rc=1 | non-zero, no PASS. **minor gap, VA06** (unnamed; contract says unreadable -> 3) |
| 8 | zero-byte `wow_read.db` | FAIL rc=1 naming dropped tables | catches it. Not a gap |
| 9 | client sqlite missing | UNVERIFIED rc=3 | matches contract. Not a gap (note: UNVERIFIED line printed twice; cosmetic) |
| 10 | `--home` empty dir | UNVERIFIED rc=3 naming both paths | matches contract |
| 11 | control: client sqlite present | PASS rc=0 | control |
| 12 | `--home` at live tree | PASS rc=0, no mutation | control |
| 13 | same-code: buggy `_table_content` (r_zones forced to 0 rows) used by BOTH recorder and verifier; real row deleted | PASS rc=0 | **real gap, VA02** |
| 13b | same committed text, unpatched verifier | FAIL rc=1 naming `r_zones 0 -> 1403` | shows 13 is a same-code blind spot, not a flaky check |

Plus, not a numbered attack but filed:

- **VA03**: no CI lane or gate runs `--verify-anchor` or `--anchor-self-test`
  (grep, see card). Low: CI's `--provenance-anchor` already covers row/sha drift.
- **VA04**: the PASS output does not name the home, the read model file, or
  the table list it read. `NOTTHOTT_CONTRACT_HOME` / `NOTTHOTT_HOME` silently
  redirect `--home`.

## Plant restore (attack 6 of the brief)

`kill_test.py` SIGKILLs `--anchor-self-test` at 0.05 / 0.3 / 0.7 / 1.2 / 1.8 s
and sends SIGINT and SIGTERM at 0.8 s. The clone's `git status --porcelain`
is empty after every run and the tracked fixture is unchanged. Caveat: the
self-test finishes in under 0.3 s on this host, so only the 0.05 s kill lands
mid-run; the other timings are after completion. Nothing in the self-test
mutates the repo tree (all plants are on copies in a TemporaryDirectory), so
there is no restore step to fail. The residual is a stale temp dir after
SIGKILL, which is outside the repo.

## Exit codes (attack 7 of the brief)

No path found that returns 0 on a refused or unreadable source. Attacks 7-10
all returned non-zero. VA06 is the one wording gap (exit 1 with a traceback,
not a named UNVERIFIED 3).

## Observation for Cubert (not a card; a ruling, not a defect claim)

- `hotfix_stale` (and `built_at`, `objectives_checked_at`) are dropped from the
  `read_model_meta` digest by design. Attack 6 shows a change to
  `hotfix_stale` verifies PASS. Whether `hotfix_stale` carries data is a
  product/data question; Dwight does not rule on it.

## Gates (on origin/main 4182e8f9, run in a clone)

- `testing/gates_ratchet.py --check`: rc=0, `RATCHET: GREEN — 5 tighten, 6 neutral, 0 loosen, 0 unpermitted`.
  Note the parent reported RED on its own branch; on main it is GREEN.
- `testing/capability_gate.py`: rc=0, final line `PASS — every reachable capability resolves`.
- `testing/docs_gate.py`: rc=0, `PASS - site-first intent intact`.
- `numbers_gate.py --self-test`: PASS (6 canaries). `--anchor-self-test`: PASS (6 controls).
