### Added

- **A page cannot state a snapshot's stamp and deny it.** The reader half
  (`_auction_freshness`) landed in #31, but two string checks inside the
  professions and flip-scan cases were the only cover: they looked for "when
  read" and refused one wording, so they could not see `/vendor-watch`, `/plan`,
  the report, or a chip quoting a different stamp. `testing/site_gates.py` now
  has `provenance-agreement`: on every page whose own copy carries a snapshot,
  build or fetch stamp, no provenance chip or footer receipt may call the same
  stamp unrecorded, and a chip that names a stamp must name one the notice
  printed. It renders the six auction screens and the item, quest, NPC,
  timeline, gaps, set and spell pages; each auction screen must still state its
  stamp, so a fixture that stopped carrying freshness turns the case red rather
  than skipping it. Two `--self-test` canaries plant a descriptor that reads a
  different key and one that quotes a different stamp. `t_b24bd066`, #92.

