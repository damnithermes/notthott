### Changed

- **The census files one issue per class, not per instance.** `testing/census.py`
  grouped nothing: sixteen dead links under one `links-resolve` check became
  sixteen GitHub issues that all described one root cause. Findings now carry
  the failure class their gate measured — a link's HTTP status, a refusal's kind
  (`request`, `operational`, `unclassified`, …), or the gate's own name when it
  measured nothing finer — and are grouped by `(case, class)`. The issue title
  names the case and the class, and the body lists every instance with the value
  its gate measured. A second run over the same class files nothing and rewrites
  the open issue's body, so the instance list is that run's truth; an issue
  filed before keys is claimed by the class of the instance its fingerprint
  names, and rewritten under the key; an issue whose instance is gone keeps its
  own key and the same two-run close retires it. Closes #97 by construction: the
  identity is `census:<case>:<class>`, built by `class_key()` and by nothing
  else, so the two keys that used to disagree cannot both exist, and the
  self-test requires every created card to carry a key the run computed.
- **A refused card's reason reaches the operator.** `card_errors` was recorded
  and never rendered: cron delivered "0 card(s) created" and nothing else, which
  hid a run whose sixteen cards were all refused with the same Kanban trust
  boundary message (#79). `human_report` now prints the reason per refused card,
  and the reason is written into the issue body as well, because once the card
  is refused the issue is the only record of the work.

- **The class canary files one issue, twice over.** The self-test plants one
  class with three instances and drives it twice: exactly one issue, three
  instances in the body, the identical key on both runs, and a second run that
  files nothing. Four regressions — per-instance grouping, a fingerprint key, a
  report that drops the refusal, a key check that never fires — each turn it
  red.
