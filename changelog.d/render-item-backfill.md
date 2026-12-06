### Added

- **Item pages can show the item.** `lab/models/backfill.py` renders each distinct item model into a gitignored cache, one row of provenance per render (display id, M2 file data id, build, texture ids, renderer version, bytes, sha256), and `wow-site/render_item.py` serves the one a page asks for. A display id with no model is the existing absence sentence, not a hole: `model-missing` names the display and the build it was missing from.
- **The `client` origin class is a gate.** `testing/vendor_gate.py` refuses tracked client art, an uncovered cache, an unattributed `client` row, and a `generated` artefact under a served root — 21 planted defects, each refused by name.
- **`--check-sources`.** Every client column the backfill reads must appear in `wow-sync/router/recipes/model-geometry.md`; a column the recipe does not document is refused rather than trusted.
