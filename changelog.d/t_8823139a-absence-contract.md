### Fixed

- **An absence is a named null, not a plausible number.** Four auction surfaces
  printed a value the engine never measured: a missing recipe count said "0
  recipes in scope", a missing `known` flag said "learn needed", a missing floor
  said "0%" and "25" minutes, and a ledger with no version lent the build id the
  version's slot. The substitution happened in the builders, so the fix is a
  contract there: `wow-auction/router/scripts/absent.py` owns the closed set
  `not_computed` / `no_data` / `not_applicable`, a watched field carries a value
  or `null` plus a reason in its block's `nulls` map, and the reader records
  `known_state` so "the payload did not answer" stops reading as "the character
  knows none". `auction_plan.py` refuses `known_recipes_not_recorded` instead of
  pricing every recipe as unknown; `absent.py --self-test` builds each schema's
  document, proves it passes, then breaks every watched field in turn and
  requires the check to name it. `wow-site/view.py`'s `ABSENT_TEXT` is the one
  place a code becomes words, and `testing/site_gates.py` gains
  `absence-phrases`, which plants a zero count in the renderer and requires the
  case to go red. `t_8823139a`.

