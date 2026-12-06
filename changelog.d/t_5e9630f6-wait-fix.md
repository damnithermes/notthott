### Fixed

- The permit runner's wait loop classified `check 'pipeline' is IN_PROGRESS` as
  a hard refusal, because the pattern matched "in progress" and GitHub spells the
  status `IN_PROGRESS`. The first live cycle therefore left its own green PR
  unmerged. A check still running, an `UNKNOWN` merge state and a queued or
  waiting check are now transient and re-asked; a red check and an
  already-landed head are not. The canaries are the exact strings the live run
  printed.
