# Canary drafted home

The smallest tree that serves a drafted leveling guide: one `char_guide.py`
output folder under `wow-leveling/out/canary-drafted/` and an empty
`wow-leveling/router/polestar/polestar` marker, so the route's host check sees
a checkout that could draft.

CI points `NOTTHOTT_HOME` at this directory, because the real `wow-leveling/out/`
is gitignored and a fresh clone has no draft to serve. Without this slice the
gate could only ever test a refusal.

Every value here is invented: quest ids 900011-900015, the zones, and the
character are not imported state. `evidence.json` deliberately carries
`/home/operator/...` paths in `guide_files`, and `plan.md` carries them too, so
the gate can prove neither reaches a visitor's page.
