### Added

- **The Wowhead-killer direction was written down.** `docs/qa/2026-12-07-wowhead-killer-direction.md` records the thesis that the `HermesAddon` dump — dated, per-character captures of auctions, repairs, trainers and vendor stock — is the moat a static catalog cannot copy; it orders the capture-only capabilities, restates the TELEMETRY.md consuming-gate rule and the SemVer release contract, and fixes an observable done bar. Proven by `python3 testing/claims.py --check-debt`, `python3 testing/docs_gate.py`, `python3 testing/changelog.py --check` and the PR's three required checks.
