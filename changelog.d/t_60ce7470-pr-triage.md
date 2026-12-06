### Added

- `testing/pr_triage.py` answers one question about every open pull request —
  is this still wanted? — and prints one line per item with a named verdict
  (`unpushed-work`, `parked`, `in-flight`, `superseded`, `conflicted`,
  `red-and-abandoned`, `green-and-ignored`, `waiting`, `young`), the evidence
  for it, and the one action a human should take. It closes only a `superseded`
  PR, only when no live card names it, and it never pushes, resolves or merges.
  A sentence that denies the block ("not blocked on #165") is not read as a
  blocked claim.
- `docs/qa/PR-TRIAGE.md` states each verdict, the evidence it must carry, the
  three refusals and the incident each rule came from, so a reviewer argues with
  the rule instead of the tool.
