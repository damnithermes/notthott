### Removed

- **The skill-use contract.** The proof gate no longer requires a `Skill-use:` header naming a loaded skill. A capability proof block opens on `Script:` (or `Capability:`, so the wrong-field fault keeps its own finding), an attack block opens on `Attack:`, and a docs-only change declares `Not-applicable: <reason>`. The retired skills themselves (`deterministic-answers`, `adversarial-skill-validation`) are no longer referenced by the gate; `Skill-use:` bodies still parse, because the parser accepts the legacy prefix.

### Changed

- **`process_watchdog.py`: the session scope is inert.** With no skill contract a transcript proves nothing the gate can check, so `--session`/`--transcript` record `not-applicable` with that reason instead of adjudicating loaded skills. Card and PR scopes are unchanged apart from the header.
- **`no-skill-use-evidence` is now `no-proof-evidence`.** `pr_preflight.py`'s fault table and both replay fixtures were renamed to match; every other finding code is unchanged.
- **`docs/qa/process/SKILL-USE.md` is deleted.** `docs/qa/PREFLIGHT.md` carries the block shapes and the codes.

### Fixed

- **`testing/agy_packet.py` drafted an `Attack:` block headed by a retired skill name.** The drafted block now opens on its own first field.
