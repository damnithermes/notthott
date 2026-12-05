### Added

- `docs/qa/autonomy/CLOSED-LOOP.md` and `docs/qa/autonomy/permits/`: the
  Class A / Class B partition for unattended fixes, the four enrolment
  conditions, the per-class and global merge rate, the blast radius bound and
  the owner-free revert.
- `testing/autonomy_permit.py`: detector/fixer executor for the enrolled
  `stale-ruleset-paragraph` class, `--check-permits` validation (four
  conditions, agy ruling, live three-check names), `--rate`/`--rate-all`, and
  `--revert-plan`. CI runs its self-test and the permit check.
