### Added

- `/pulse`, the loop's own record. `testing/loop_export.py` reads the torture
  ledger, one file per scheduled run and the board (`mode=ro`) and writes
  `wow-site/data/loop.json` — 63 question rows, a column per run, a line per
  defect class from sightings to carded, fixed and verified — and the page draws
  that committed artefact and nothing else, so a request never queries the
  board. `site_gates.py`'s `pulse-page` case refuses an artefact older than 24
  hours and proves the page renders the same bytes with no database behind it;
  `loop_export.py --verify` rebuilds from the sources and names a count that
  moved, with `--self-test` planting a hand-edited count, a repaired digest and
  a board ratio that no longer adds up.
