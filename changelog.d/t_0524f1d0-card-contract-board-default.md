### Fixed

- **`testing/card_contract.py --board` read the wrong database.** It defaulted to `~/.hermes/kanban.db`, a different and usually empty board, so it printed PASS on zero rows. It now defaults to `boards/notthott/kanban.db` and refuses (exit 2, named) when the board has no live cards. `--self-test` grows four canaries: the default is the notthott path, an empty board exits 2 instead of passing, a clean board exits 0, and an untemplated board exits 1.
