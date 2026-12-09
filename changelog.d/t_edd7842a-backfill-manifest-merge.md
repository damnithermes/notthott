### Fixed

- `lab/models/backfill.py` merges every run into its kind's manifest section
  instead of replacing it, so a `--limit` probe, a named `--display` run or a
  sweep that died halfway no longer deletes the rows for display ids it never
  looked at. Before this, a three-id probe orphaned 1,863 rendered files (#339).
- `--check-manifest` refuses a render file that no row names (`orphaned-file`)
  and a display id listed as both a render and an absence (`duplicate-row`),
  and a run prints its orphan count, so a cache holding more images than rows
  is a named finding instead of a silent 404.
