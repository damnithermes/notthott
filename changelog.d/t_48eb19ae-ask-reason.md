### Added

- **The `/ask` answer region states its outcome as a machine code.** Every page
  the door hands back carries `data-reason` from the closed set in
  `wow-site/absence.py` (`slot-missing`, `unreadable`, `no-route`), with
  `data-slot` naming the facet where the route has one — the missing field on
  the menu page, or the fields a route filled from its own defaults on an
  answered page. The human sentence is unchanged and the code never replaces it,
  so a QA probe can name a defect without reading prose and a copy edit stays a
  copy edit. An unregistered code raises; `testing/site_gates.py` (`ask-reason`)
  walks the answered, refused and fall-through surfaces and its `--self-test`
  drops a code to prove the case red.
