### Added

- The addon's `exploration` section captures the fog rectangles the client has
  revealed, per Kalimdor and Eastern Kingdoms zone map, with one read-only
  `C_MapExplorationInfo.GetExploredMapTextures` call per map and the client build
  stamped beside the geometry.
- The dump import now writes `<given>-exploration.json`: each explored rectangle is
  joined to `WorldMapOverlay` on `(UiMapArtID, w, h, x, y)`, so a zone answers
  with the area ids it has explored and the area ids it is missing. Two overlay
  rows sharing one geometry key are refused as ambiguous, an unmatched rectangle
  is counted as unresolved, and a zone with unresolved rectangles never claims
  completeness.
- `testing/exploration_capture_gate.py` proves the wiring, the join, the fixture
  expectation and every honesty rule, and plants each defect in `--self-test` so
  the gate cannot pass by finding nothing.
- The gate is a registry lane (`testing/gates.py`), so the highway witness that
  already runs every lane runs it: the exploration gate was written and gated
  locally but no CI job executed it, which is a gate that rots. `gates_parity.py`
  records it as a permitted witness-only addition beside the commit-identity
  lane, and the two signed adaptation patches carry the same bytes.
