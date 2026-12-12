### Fixed

- **One page per cause, and silence while the loop is paused.** `board-stranded`
  in `testing/board_health.py` is one finding that counts the cards and names the
  oldest five, keyed `board-stranded` so a card joining a stuck queue does not
  reset the alert cooldown. Nine per-card lines for one cause was the 2026-12-12
  alert (nine `teammates`-lane cards, all stranded at once). The reader now also
  reads the operator's pause switches — `~/.hermes/ESTOP` (`hermes pause`), the
  loop's `docs/qa/autonomy/KILL-SWITCH`, and `kanban.max_spawn: 0` — and says
  nothing about stranding while one of them stands, because nothing is supposed
  to move. A pause silences stranding only: a card still cannot close on work
  that never reached main.
- **Squash provenance is not an unlanded claim.** `board-done-unlanded` now
  reads the shas a completion names as the landing (`merge=<sha>`, "merged by the
  owner as squash commit <sha>", "landed as <sha>") instead of every sha in the
  prose. A squash rewrites the branch head, so a card citing `f09f406e` on main
  beside the pre-squash head `62a0061c` was paging as unlanded — `t_b67a6111`
  (PR #446) was that false positive on the live board. Findings are one per card
  naming every local-only sha it cites (`board-done-unlanded|<card>`), not one
  per sha.
- `testing/board_health.py --self-test` plants both regressions: a landed merge
  beside its pre-squash head must stay quiet, and a paused loop must not page
  about stranding. `--replay` carries three new hand-written cases and
  `--check-bindings` flips the new `pause` read, so the reader's own checks prove
  the fields reach the findings by name.
