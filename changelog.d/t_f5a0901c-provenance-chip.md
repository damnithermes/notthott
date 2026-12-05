### Fixed

- **The provenance gate now requires the chip it compares.** `provenance-agreement`
  (#100) rendered the six auction routes and failed a chip that denied the
  notice's stamp or quoted another one, but a page whose chips were all dropped
  passed both checks vacuously: with no detail to read, nothing could
  contradict the notice, and the footer receipt survives the drop while
  repeating the stamp. Each auction route now has to repeat its snapshot stamp
  in at least one block provenance chip. A third self-test canary plants the
  chip drop and requires the case to go red naming the missing chip.
  `t_f5a0901c`.

- **Four `site_gates.py` self-test plants never ran on a green tree.** The
  `if tuple(canaries) != CANARY_LABELS` block closed the `with tempfile` body
  early, so the plan-schema, traceback, plan-no-write and machine-mode plants
  were nested inside it and executed only when the declared count was already
  wrong. The comparison now runs after every plant and the four labels are
  declared, so the self-test reports 86 canaries and the four plants are held by
  it again. Reviving the machine-mode plant also re-pointed it at the
  `json_mode` switch the dispatch grew in #82, so it plants the same defect
  (the engine answers in text mode) rather than a literal that no longer
  exists.
