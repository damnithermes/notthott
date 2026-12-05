### Added

- **`testing/land.py`: one lander, one PR at a time.** It reads the open queue
  oldest first, skips a red, draft or conflicting head by name, updates a green
  `BEHIND` branch against `origin/main` through the API, waits for the required
  checks on the new head and merges the moment they are green through
  `testing/merge_pr.py` — the same refusal set, never a second merge path. A
  `flock` outside the tree serialises it, so a second invocation exits 0 and
  says the lane is held; a killed lander releases the lock in the kernel. The
  file states why parallel landing is refused: the ruleset requires an
  up-to-date head, so two landers each invalidate the other's checks. Its
  `--self-test` drives the real tick through fake `gh` views: ordering, a red
  head skipped and named, `BEHIND` updated then merged, a conflict named from
  `mergeable`, the update cap, the lock held and released, and a `gh` failure
  reported instead of a traceback.

- **`changelog.d/`: one fragment per change.** A card writes
  `changelog.d/<card>-<slug>.md` instead of appending to `CHANGELOG.md`, so two
  branches touch two files and the conflict that made seven of eight PRs `DIRTY`
  is gone at the source. `testing/changelog.py` parses the fragments, folds them
  into `## [Unreleased]` in Keep a Changelog order at release (`--write`, which
  consumes them), and refuses a heading outside the documented set. `docs_gate.py`
  imports that parser rather than restating it, and gains a canary for a fragment
  with an unknown section and a changelog with no `## [Unreleased]`.

### Changed

- **The changelog is assembled, not contended.** `CONTRIBUTING.md`, the pull
  request template and `testing/README.md` name the fragment as the entry a card
  writes; `CHANGELOG.md` is written by the assembler and no longer the one file
  every card owns.
