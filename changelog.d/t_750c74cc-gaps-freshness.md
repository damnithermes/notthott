### Added

- **`/gaps` names the stale auction dependency, so a refusing market screen is
  visible where a reader looks.** The page asks `ah_contract.py` for the book's
  freshness at both documented bounds (the default 180 minutes and the vendor
  watch's deliberate 25), and draws one line per stale dependency while one
  exists: the source, the snapshot id as the engine prints it, its age in
  minutes counted when the page was drawn, and the command that refreshes it. A
  fresh book draws no line, and an engine that cannot be read is a named absence
  on a 200 page, not a 503. `testing/refusal_census.py` now holds the real stale
  canary page green through `check_gaps` and requires the finding back when the
  line is deleted; `testing/site_gates.py`'s `gaps-page` case dispatches the
  pinned canary market so the page stays byte-identical in the gate.

