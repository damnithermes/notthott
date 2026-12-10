### Fixed

- loop_watchdog: clock-free alert identity + paused-producer rule

- The de-dupe signature for `dead-worker` and `job-failed` findings now strips elapsed time
  so the same condition pages at most once per ALERT_COOLDOWN_SECONDS even when the elapsed
  minutes change. The signature uses regex to normalize patterns like "N min ago" to "X min".

- When the loop's producer (torture tick, job_id `8eb71b4fee13`) has `enabled=false`,
  emit `job-silent` instead of `dead-worker`. This ensures a paused producer produces
  the correct finding that matches its actual state.

- Added three new self-test scenarios:
  - Two ticks 10 minutes apart with only elapsed-minutes text produce exactly one send
  - A producer with `enabled=false` yields `job-silent`, not `dead-worker`
  - An enabled producer with a 2-hour-old receipt still fires `dead-worker`
