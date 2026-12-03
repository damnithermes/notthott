# Canary route home (gps route scripts)

The smallest tree that exercises `wow-leveling/router/scripts/gps/forge_plan.py`
and `next_open_quests.py` end to end: one Alliance route in the released
`route-levels.json` shape, the one guide that route points at, a three-line
quest DB, and one dump-backed state folder.

CI points `WOW_FOREVER_HOME` at this directory, because the real polestar
checkout (`wow-leveling/router/polestar/`) is vendored and not in version
control, so a fresh clone has no route model. Without this slice the gate could
only ever test a refusal.

Every value here is invented: quest ids 900001-900003, the levels and the guide
come from nowhere, and the character is not imported state. It is a fixture,
not data. Never plan a route from this tree, and never copy its quest ids into
a real guide.
