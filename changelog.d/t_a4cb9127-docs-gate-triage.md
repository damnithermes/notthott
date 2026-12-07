### Fixed

- **`testing/docs_gate.py`:** `docs/qa/TRIAGE.md` now sits in `RULE_DOCS`, so a
  rename of `testing/triage.py` or `testing/fixtures/triage/cases.json` turns
  `path-missing` instead of letting the runbook rot silently. The self-test
  plants that rename and requires the violation to name the document.
