### Added

- A card can declare `Needs: client-tables`; the dispatcher refuses an unmet need before it claims the card (`needs_unavailable`, zero iteration budget) and provisions the host's newest complete build into the workspace for one it can meet.
- `testing/worker_env_gate.py` resolves a card's needs in a workspace, names a gap by code, replays a recorded expectation and carries planted canaries in CI.
- `testing/card_contract.py` audits `Needs:` against the host and reports `needs-unavailable` by name.

### Changed

- The dispatcher preserves a give-up's partial work on a `wip/<card>` branch and names it in the card's result, instead of leaving the workspace ambiguous.
- A provisioned client-tables build directory is ignored by `git`, so a linked build never dirties a workspace or rides into a `wip/<card>` commit.
