### Fixed

- **`/roadmap` no longer calls a dead route `shipped`.** `/vendor-watch` has no
  working answer on this host — the route is not served — while the roadmap
  listed it as shipped and linked it. The row now carries the state it actually
  has, with the card that closes it, and the roadmap projection is regenerated
  from the document rather than hand-edited. `testing/capability_gate.py` gains
  a canary that plants a `not-yet` row naming a schema the manifest does not
  have, so a roadmap that drifts from the capability matrix fails instead of
  publishing a claim nobody checks.
