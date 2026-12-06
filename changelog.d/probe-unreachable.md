### Fixed

- **A dropped connection is a finding, not a crash.** The census and the deploy both fired at `:00`, so the site restarted while `link_gate` was mid-probe and `http.client.RemoteDisconnected` escaped the check — killing the whole run once an hour (`2026-12-05T20:00`, exit 1). Each seed that cannot be fetched now files `probe-unreachable` with the route and the exception, so the loop reports the collision instead of dying in it. The census also moved to `5 * * * *`, five minutes of air after a restart.
