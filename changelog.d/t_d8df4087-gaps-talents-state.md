### Fixed

- **`/gaps` no longer calls the talent trees unbuilt.** The talents section said
  "no surface reads it yet" while `CAPABILITIES.md` had carried `talents-page`
  as shipped and `/talents/{class}` answered for every class at any level. The
  paragraph keeps the half that is still true — a talent is not a spell grant —
  and now points at the page the matrix names. `testing/site_gates.py` gains
  `gaps-matrix-agreement`: a section declares the matrix rows it is about, every
  declared row is named in its prose and states its row's state (`shipped`, or
  `not-yet` with the card), and a route or schema id the section did not declare
  is refused, so the page's "cannot drift" claim is checkable in both
  directions. Two planted defects prove it. `t_d8df4087`.
