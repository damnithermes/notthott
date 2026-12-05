### Added

- **`changelog.py --extract`: the migration for branches that predate the
  fragments.** Run on the branch it belongs to, it reads the entries that branch
  added under `## [Unreleased]` relative to its merge base with `origin/main`,
  writes them to `changelog.d/<name>.md` and restores `CHANGELOG.md` to that
  base. The branch then merges cleanly instead of conflicting on one append-only
  file. It refuses `nothing-to-extract` when the branch added no entry and
  `fragment-heading` when an entry sits under a heading outside Keep a
  Changelog's set, rather than guessing where it belongs. Proved on a real
  repository in `--self-test`: extraction, the base bytes coming back, the
  fragment parsing, and both refusals.
