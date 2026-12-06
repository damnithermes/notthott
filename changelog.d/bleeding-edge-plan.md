### Added

- **`docs/qa/TELEMETRY.md`** — the registry that stops "maximum telemetry" becoming a cost sink: a field ships only when a named gate consumes it and a finding is written from it. Names what is deliberately *not* collected and why — computed styles wait for a token gate, console errors for a selector to attribute them to, and `/__status` is refused as circular.
- **`docs/qa/PLAN-TESTS.md`** — six cases for the bleeding-edge demo, each written so a wrong plan fails it: the served sha moves within a tick, a broken field turns its consuming gate red, a 200-with-a-wrong-value is caught, 500 misses become one finding with 500 sightings, a deploy that looks healthy and lies leaves a corpse, and the owner's own observation becomes a keyed finding in the same session.
