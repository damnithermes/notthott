### Added

- The site's named 404 is the gap ledger's first real producer. `wow-site/miss.py`
  classifies an absent item, quest, NPC or character at the page that answered it
  and writes one line to the server's log; `wow-learning/notice.py` reads those
  lines out of band, dedupes on the id space plus the id, and writes
  `wow-learning/snapshot/misses.json` for `promote.py`. The site still writes no
  file at request time, and `gaps.json` is untouched until a human runs the
  promoter with `--file`.

### Changed

- `promote.py` accepts `--dry-run` (the flag its own docstring documented) and
  takes a 404 body as a capture for the 404 producer alone; a `--local-evidence`
  origin is a dry-run switch and is refused together with `--file`.
- `testing/learning_gate.py` runs the producer end to end against the real site
  and plants three lies in its log, so a blind or drifted emitter turns the gate
  red instead of passing as silence.
