### Added

- **The skin now has a reference it can be measured against.** `lab/design/reference/`
  archives five whole-page captures of the site this design imitates — an item
  page, a second item page chosen because every image in it survives the archive,
  a search result list, a spell page and a standalone tooltip — taken from
  Internet Archive snapshots at a 1280px viewport and 1x scale, and recorded in
  `PROVENANCE.md` with the six fields the card requires (file, source URL,
  capture instant, snapshot id, sha256, archivist). A capturing step reads the
  rendered DOM at the same moment, so type, density and link colour are measured
  values rather than remembered ones. The captures are reference-only: not
  linked from a page, not copied into the served tree, and credited in
  `ATTRIBUTION.md`. `t_0a556602`.

- **`testing/design_reference.py`** prints the delta for palette, type ramp,
  density and link/visited colour, decoding the PNGs with the standard library so
  it needs no imaging dependency. It lives under `testing/` because the proof
  gate recognises capability scripts only there and in a module's
  `router/scripts/`, and an instrument left in `lab/` would never be adjudicated.
  It refuses a capture with no provenance row, a capture whose sha256 disagrees
  with its row, and a probe sidecar whose hash disagrees with its row — the
  numbers come from the sidecars, so a hash over the pixels alone would leave
  them editable. `--self-test` plants all three and requires each refusal. A
  frozen `expected.json` and `--replay` hold the six summary numbers against
  future drift. `t_0a556602`.

- **`docs/design-system.md` §3.8** carries the measured report. It states the
  findings the archive contradicted: our body type is three pixels denser than
  the reference and a whole family away, our rows are the same height but a third
  wider per cell, the cream palette is ours rather than the archive's (74.69% of
  the captured pixels are white), the reference's links were saturated blue until
  the AA pass replaced them, and the 2px table bevel the `cosplay` direction was
  accused of exaggerating was in fact there. `t_0a556602`.
