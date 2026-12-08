### Changed

- **Rule files converge on `WORKFLOW.md`.** Full restatements of decision
  routing (P5), the freeze (§3), idea intake (§6), the done bar (§7) and the
  deploy tick (P4) in `.hermes.md` and `CONTRIBUTING.md` are now one-line
  statements with an explicit pointer to the owning `WORKFLOW.md` section;
  `.hermes.md`'s divergent six-gate list is deleted, and `WORKFLOW.md` §7
  points at the exam-detail gate table in `CONTRIBUTING.md`.
  `testing/docs_gate.py` now enforces single-residence of the canonical
  sentences and the required pointers, driven by
  `testing/canonical-sentences.json`, with planted duplicated-sentence and
  missing-pointer canaries under `--self-test`. `docs/qa/CLAIMS-DEBT.md` is
  regenerated (two rows went stale with their sentences) and
  `wow-site/data/roadmap.json` is refreshed for the moved board.
