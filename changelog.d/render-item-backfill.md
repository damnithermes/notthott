### Added

- **Item pages can show the item.** `lab/models/backfill.py` renders each distinct item display id into a gitignored cache, one row of provenance per render (display id, M2 file data id, build, texture file data ids, renderer name and version, bytes, sha256), and `wow-site/model_renders.py` reads it back for the server. A display id the cache has no row for draws `absence.py`'s own sentence naming the cache and the display, never a broken image or a silhouette.
- **The `client` origin class is a gate.** `testing/vendor_gate.py` refuses tracked client art, an uncovered cache, an unattributed `client` row, and a `generated` artefact under a served root — 21 planted defects, each refused by name.
- **`--check-sources`.** Every client column the backfill reads must appear in `wow-sync/router/recipes/model-geometry.md`; a column the recipe does not document is refused rather than trusted.
