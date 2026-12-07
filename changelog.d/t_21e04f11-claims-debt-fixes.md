### Fixed

- **Three claim-debt sentences now name their falsifier.** `lab/chat/DESIGN.md`
  names the archived Thottbot captures (`lab/design/reference/PROVENANCE.md`)
  its spelling lineage leaned on; `docs/serving.md` marks the ~500 ms
  interpreter-per-page estimate with its source (`testing/serve_gate.py`,
  whose client-cache case holds the 150 ms ceiling against the measured 535 ms
  cold page); `docs/branching.md` marks the proposed `/beta-notes` page
  **not-yet**. The claims baseline (`docs/qa/CLAIMS-DEBT.md`) drops from 35
  rows to 32 — `python3 testing/claims.py` passes with every row live.
