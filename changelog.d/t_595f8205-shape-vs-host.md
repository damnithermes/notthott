### Fixed

- **A malformed committed document names itself, instead of blaming the host.**
  `/timeline`, `/talents`, `/roadmap` and `/character/<slug>` index their
  committed documents directly, so a missing key raised inside the renderer and
  `server.py`'s last-resort `except Exception` answered **"The read model is
  unavailable on this host."** — a diagnosis an operator acts on by restarting a
  service that is fine. The shape of every document the site reads is declared
  once, in `wow-site/shape.py`, and asserted where the document is loaded: a
  failure is now a 503 naming the document and the key
  (`timeline:ledger`, `talents:warrior`, `roadmap:snapshot`,
  `character:<slug>`), while a database this host cannot open keeps the existing
  read-model message. The writer asserts the same declaration before it writes
  (`testing/roadmap_snapshot.py`), and `testing/site_gates.py` gains
  `shape-vs-host`: one required key removed from a scratch copy of each of the
  four documents must render a 503 naming the document and the key, a missing
  read model must still say "The read model is unavailable on this host.", and
  every committed document in the tree must pass the reader's declaration.
  `t_595f8205`.

