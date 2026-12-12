### Changed

- **The read-model pin now measures `built_at`.** The content pin no longer drops
  the `built_at` build stamp from the ten `r_*` tables. This reverses the
  "routine rebuild stays green" rule recorded the same day (t_94ede4ba):
  restamping `built_at` on any row now goes red naming the table and the column,
  and needs a reviewed re-pin of `testing/fixtures/data-contract/anchors.json`.
  Only `read_model_meta`'s volatile keys (its own `built_at`, `hotfix_stale`)
  stay tolerant. Owner ruled the reversal on 2026-12-12; `docs/data-contract.md`
  carries the new prose.

### Fixed

- **`--verify-anchor` no longer trusts the recorder's derivation.** Content pins
  are re-derived through a separate reader (its own PRAGMA, cursor loop and
  hashlib), so a bug shared with the recorder can no longer verify PASS on a row
  that is gone: the attack's reproducer goes red naming `r_zones`.
- **FTS shadow tables are matched by `sqlite_master` kind, not by name suffix.**
  A plain `r_price_fts` table with rows is reported as a gained table instead of
  being silently skipped.
- **An unreadable read model is a named `UNVERIFIED` exit 3**, not a traceback
  with rc=1, and the PASS line names the home, the read model and the client
  sqlite it verified.
