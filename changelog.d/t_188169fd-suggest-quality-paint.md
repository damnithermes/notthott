### Added

- **The search box paints an item's name in its quality colour.** A ranked
  suggestion carries the tier class the server computed (`view.quality_class`),
  and the box's script wears it under the site's `q-` convention: Thunderfury
  (quality 5) reads legendary-orange in the preview and an epic reads purple.
  A row whose quality is not recorded — absent, or a kind with no quality —
  stays unpainted, the same rule the page follows. The `quality-paint` sweep in
  `testing/site_gates.py` extends to the box, and a planted-defect canary
  strikes the class at both ends: `site_gates.py --self-test` plants it and
  demands red.