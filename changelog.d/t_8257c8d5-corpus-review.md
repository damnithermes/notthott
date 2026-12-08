### Added

- **First reviewed batch of session-mined corpus questions: 9 of 39 candidates
  promoted, 30 dropped.** `testing/fixtures/question-corpus/questions.json`
  gains rows I01–I09, verbatim in-game questions mined from the operator's own
  Hermes sessions by `testing/corpus_intake.py` (two route asks, three
  quest-chain asks, two profession asks, one character learn-source ask, one
  economy gear-buy ask). Two map to declared gaps (`npc-location`,
  `object-mechanic`), one to a newly classified path (`spell-page`); the rest
  land on existing capabilities. The 30 dropped rows were workshop and agent
  meta — pipeline planning, tooling questions, card echoes — which is the
  filter the review step exists to apply.
- **`question_gate.py` accepts `hermes-session` provenance.** A corpus row
  mined from the operator's own sessions has no public URL; for src
  `hermes-session` the gate now requires the recorded session id in place of
  an http(s) URL, and the review-card template's `url: null` schema passes the
  provenance check it previously would have failed. All other sources still
  require a real URL, and the self-test's no-URL canary still fails a row that
  lacks provenance.
