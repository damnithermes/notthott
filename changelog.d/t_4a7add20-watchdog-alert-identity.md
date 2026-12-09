### Changed

- `testing/loop_watchdog.py` de-dupes alerts on a clock-free identity instead of the
  delivered text. Every finding carries a stable `key` where it is created
  (`dead-worker|stale-receipt`, `job-failed|<job id>`, `job-silent|<job id>`,
  `dead-alert-channel`, ...), and `filter_fresh()`/`mark_sent()` both read it, so one
  condition pages at most once per `ALERT_COOLDOWN_SECONDS` while the elapsed-minutes
  prose keeps moving. A finding without a key still falls back to `name|detail`.

- The loop producer (torture tick, `8eb71b4fee13`) is now a `JOB_SPECS` entry, so a
  paused producer is named `job-silent` by the job monitor instead of being invisible.
  `dead-worker` for a stale receipt fires only while that record exists and is enabled;
  a missing record still names the worker, so absent evidence never reads as healthy.

- Findings are ordered by `FINDING_ORDER` with a stable sort and no longer collapse by
  name, so two silent or failing jobs are reported as two lines.

### Added

- `--self-test` now drives `filter_fresh()`/`mark_sent()` through a real state
  directory across two ticks: one send for the same condition, a different condition
  still pages inside the window, and every planted finding must carry a `key`.
