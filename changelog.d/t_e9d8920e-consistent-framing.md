### Fixed

- Commenter portraits frame at one camera instead of one per race. `render()`
  anchored the frame on `crown`, the topmost vertex of the whole model, so the
  horns, mohawks and ears that crown above a head each moved the camera: measured
  over the 100-member cast at 88 px, the top of the figure landed anywhere from
  row 2 to row 25, tauren at the bottom of that range (13 members, 5–25). The
  frame now comes from `portraitFrame()`, anchored on the head shell in camera
  space with a fixed 10% allowance above the crown, so every face is the same
  size in the same place and hair taller than the allowance leaves the frame
  instead of moving it. Top-row spread across the cast is 9 px after the change
  (0–9) and the shells all sit at row 9; the remaining variance is hair length.
  `--self-test` holds it: two synthetic models differing only in horn height must
  reach the same camera, and planting the old silhouette anchor fails it with
  `camera moved with the horn: cy 0.476 vs 6.476`. The gate reads no assets and
  runs in a bare checkout, because the renderer's node_modules are a dev
  dependency and a gate that cannot run where the change is reviewed answers
  nothing.
