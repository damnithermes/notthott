### Added

- Every table the client holds is now an index a checkout can read.
  `wow-sync/router/scripts/client_table_index.py` sweeps `forge gamedata list`
  and exports only each table's header, then writes `index.json` beside the
  pinned build's tables: name, fileDataID, row count and columns for 1,160 of
  the client's 1,161 tables, with the one the pinned WoWDBDefs cannot decode
  recorded by name and reason. The sweep resumes per table, `--lookup` answers
  "does the client have X?" without the 49 GB install, and `--check` rebuilds
  from the parts cache and byte-compares.
- `docs/data-coverage.md` maps all 29 `ask.py` intents and all 7 corpus families
  to the client tables and columns that answer them, or records `no data` with
  the reason. `testing/coverage_gate.py` keeps it true: a missing row, an unknown
  table or column, or a verdict with no table and no reason fails CI.
- `wow-learning/promote.py --client-data` asks the index whether a recorded gap
  is buildable from client data, naming the table in the card line it prints, or
  recording `no_data` when the client carries no table for that kind of gap.
