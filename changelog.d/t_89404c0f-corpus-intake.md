### Added

- **Corpus intake is automatic: Ian's in-game WoW questions are mined from
  Hermes sessions into reviewable candidates, weekly, with no model calls.**
  `testing/corpus_intake.py` reads `~/.hermes/state.db` read-only, keeps
  question-shaped user lines from sessions tied to this repo or carrying WoW:
  Forever vocabulary, and appends the ones not already in the corpus to
  `lab/chat/question-corpus/candidates.jsonl` (`{text, session_id, message_ts,
  source}`), advancing a watermark so a second run yields nothing. Candidates
  are never corpus: `testing/fixtures/question-corpus/questions.json` still
  grows only by a reviewed PR, and `question_gate.py` output is byte-identical
  before and after mining. A weekly `hermes cron` job (Mondays 09:00 ET,
  `--no-agent`, silent on no-change) runs the miner and opens exactly one
  "corpus intake review" kanban card when the candidate file grew. Proves
  itself with `python3 testing/corpus_intake.py --self-test` (a planted WoW
  question is mined, a planted non-question and a planted non-WoW question are
  not, and the watermark and corpus dedupe hold).
- **The review card template, so the promotion path is repeatable.** Title:
  `corpus intake review <YYYY-Www>`. Body: "The weekly miner appended N
  candidate(s) to lab/chat/question-corpus/candidates.jsonl (watermark
  advanced to ts). Do: (1) read the new rows at the tail of candidates.jsonl —
  each is a verbatim user line with its session id and timestamp, and the
  provenance is the evidence; (2) keep rows that are real in-game WoW: Forever
  questions a player would ask (lookup, route, price, source, mechanic) and
  drop meta questions about the workshop, agent instructions, and card echoes;
  (3) for each keeper add a row to
  testing/fixtures/question-corpus/questions.json following the existing
  schema (id, src "hermes-session", url null, date from message_ts, family,
  path, quote = the verbatim text, quote_scope "body"); (4) run
  `python3 testing/question_gate.py --self-test && python3
  testing/question_gate.py && python3 testing/docs_gate.py && python3
  testing/portability.py`; (5) land through the normal PR flow — one PR per
  review batch, never an edit to the corpus outside a PR. If every candidate
  is junk, close the card with a comment saying so and add the worst pattern
  to the miner's META_NOISE/HARD_NOISE lists instead."
