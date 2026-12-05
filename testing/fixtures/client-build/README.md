# The client-build fixtures

The repository does not carry the game client's tables or the Forever server's
quest dumps; they are read from a local install (`ATTRIBUTION.md`). The gates
that answer a question about an item page or a commenter's appearance still
need a build to answer it from, so they read these fixtures instead.

Two different fixtures, two different jobs:

- `exports/`, `versions-71139.txt`, `versions-71140.txt` — the client-build
  watcher's fixture: a recorded version response and the export pairs the
  `ci.yml` step diffs (71139→71140 is a removal, 71139→71141 a grown encrypted
  count). Do not edit them to fit another gate: the pair is pinned by that
  step's exit code.
- `read/` — the read-model fixture. Two build windows shaped like an export
  directory (`Item`, `ItemSparse`, `ItemAppearance`, `ItemModifiedAppearance`,
  and the customisation tables), holding the rows the chat gates assert, with
  authored armour rows so the looks producer has something to dress a roster
  in. `1.60.1.71140` is the same build with one `SellPrice` moved, which is
  what proves an item answer is keyed by the build window and not by the id
  alone.
- `looks/cast.json` — a four-member roster written for the looks producer. Not
  the site's cast: `wow-site/data/comments/cast.json` is, and it is checked by
  `make_cast.py --check`, which needs no client tables.
- `looks/character_looks.json` — the bytes `wow-sync/router/scripts/avatars/
  looks.py` emits for that roster and `read/1.60.1.71139`. `cast-bytes`
  re-runs the producer twice and compares; a hand edit here is a red gate.

The rows are facts (ids, names, numbers), not a copy of an export: they are the
minimum a gate asserts, and the numbers match the real build so the frozen
item page still hashes to its golden. Adding a case that asserts a new item
means adding that item's rows here, not pointing the gate at a local install.
