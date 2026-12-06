### Added

- `lab/persona/`: three personas (the fresh 60, the returning 2006 player, the
  operator), six tasks with done-conditions written before the run, a player
  (`drive.py`) that walks each task's ladder against the served site and records
  every step, and an adjudicator (`check.py`) that reports five findings —
  `answer-contradicts-source`, `left-the-site`, `dead-end`, `took-too-many-steps`,
  `wrong-genre` — each carried by a source outside both the site and the harness.
- `check.py --self-test` plants a contradiction between a page and the client
  table, an off-site hunt and a 404 link, and requires each to be refused by name
  while a clean task passes; `--replay` re-runs the rules over a record and
  requires the same finding set.
- `docs/qa/persona/`: one recorded session end to end and the report of the six
  tasks it was run with, including the scoreboard that compares the owner's
  friction against the harness's findings.
