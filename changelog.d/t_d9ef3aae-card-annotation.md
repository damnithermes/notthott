### Fixed

- **A card's `Owns:` and `Data:` lines are read the way the template writes
  them.** `CONTRIBUTING.md` puts an annotation on the same line as the value —
  `wow-site/view.py (its canaries)`, `(absolute, read-only)` — and the audit
  split on raw commas, so `(absolute, read-only)` became three path segments and
  a correctly authored card failed `data-unreachable` on its own prose. The split
  is now depth-aware, a trailing parenthetical and the backticks around a path
  are stripped, and `--card <id>` audits the one body whatever the card's status,
  as its docstring already promised. `--self-test` holds both directions: an
  annotated absolute path resolves and is echoed, and an annotated path that does
  not exist is still refused by name. Backticks were also hiding real shared
  lanes, so the board audit now reports `wow-site/comments.py` and
  `wow-sync/router/recipes/model-geometry.md` as owned twice.
