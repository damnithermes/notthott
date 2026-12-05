### Added

- **An auction page's provenance chip is held to its own age notice.** The six
  auction routes carry the snapshot's freshness block under three roofs (`as_of`
  on the report, `snapshot.freshness` on the plan and /flips, a top-level
  `freshness` on the three screens), and one reader reaching for the wrong roof
  is what printed the age and "time unrecorded" on the same page. `site_gates.py`
  now has `auction-detail-agreement`, which asserts the page against itself on
  all six routes: wherever a notice carries the snapshot stamp, no chip on that
  page may deny it, at least one block chip must repeat the stamp (the footer
  receipt does not count), and every chip naming the snapshot must quote the
  same stamp. Three canaries plant the pre-fix second reader, a chip quoting
  another stamp, and a page whose chips were dropped entirely. `t_f5a0901c`.

### Fixed

- **Four `site_gates.py` self-test plants never ran on a green tree.** The
  `if tuple(canaries) != CANARY_LABELS` block closed the `with tempfile` body
  early, so the plan-schema, traceback, plan-no-write and machine-mode plants
  were nested inside it and executed only when the declared count was already
  wrong. The comparison now runs after every plant and all six labels are
  declared, so the self-test reports 77 canaries and the four plants are held by
  it again. Reviving the machine-mode plant also re-pointed it at the
  `json_mode` switch the dispatch grew in #82, so it plants the same defect
  (the engine answers in text mode) rather than a literal that no longer
  exists.
