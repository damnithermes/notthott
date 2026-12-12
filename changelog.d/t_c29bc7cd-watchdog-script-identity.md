### Fixed

- `testing/loop_watchdog.py` identifies a cron job by the script it invokes and
  its name prefix, never by a job id. A fleet recreate hands every job a new id,
  so a spec keyed on one reports a healthy host absent at the moment a person
  changed something. `read_jobs` no longer consults the id tier, `JOB_SPECS`
  carries a script and a cadence, and the self-test plants both a dead id that
  must identify nothing and a wrapper matched only by its name prefix.
- The queue watchdog (`notthott-queue-watchdog.sh`, 15 min) is in `JOB_SPECS`,
  so the job that assigns and reclaims board work is watched like the deploy.
- `job-failed` and `job-silent` keys name the spec (`job-failed|land`,
  `job-silent|census`) instead of the id, so a recreate does not read as a new
  condition and reset the alert cooldown.
- `docs/qa/autonomy/WATCHDOG.md` §4b lists scripts and points at
  `hermes cron list` for a live id; `docs/data.md`, `wow_ah_sync.py` and
  `wow_vendor_watch.py` name the schedule and script in place of the dead id.
