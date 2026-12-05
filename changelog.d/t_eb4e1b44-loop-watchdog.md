### Added

- `testing/loop_watchdog.py`: the loop now writes a receipt on every scheduled
  run, plants two canaries against the deployed `/ask` door, and an out-of-band
  systemd `--user` timer names the four silences that used to look identical —
  `dead-scheduler`, `dead-worker`, `blind-detector`, `dead-alert-channel` — plus
  `canary-retired` and `suspicious-health`. `--self-test` plants one silence per
  failure mode and requires each name; `docs/qa/autonomy/WATCHDOG.md` is the
  contract, including the single-host limit, the external check it does not
  cover, and the exact seam `/pulse` reads (`t_d719d13e`). The systemd service
  runs from a dedicated worktree pinned to origin/main that the tick refreshes, so
  a branch checked out in the primary tree cannot switch the alarm off.
