### Added

- `testing/style_gate.py`, the first signal in `docs/qa/SIGNALS.md`: a
  browser-free static audit of the cascade. It asserts that every colour literal
  is a value a `tokens.css` custom property declares (with a declared, counted
  exemption table and `tooltip.css` owning its own inside), that every anchor
  component which paints its own text keeps that colour in the visited state,
  and that a `:visited` rule never repaints a component — the base rule may live
  in `tokens.css` and `theme-2006.css` only. The component set is derived from
  `render/html.py` and `static/suggest.js`, so a new anchor is checked the first
  time it paints. `--probe CLASS` prints the resting and visited winner with
  their specificities; `--self-test` plants a reverted opt-out, a purple opt-in,
  an undeclared literal, a base rule in the wrong sheet and a sheetless tree, and
  requires each to go red by name. CI runs both halves beside `design_gate.py`.
- `docs/qa/SIGNALS.md` orders the seven signals a "looks wrong" report needs —
  static cascade audit, headless render, interaction probes, truth rules, visual
  regression, client-side error capture, server telemetry — by determinism then
  cost, and records why visited-state bugs belong to the static audit: browsers
  mask `:visited` in `getComputedStyle` and a fresh profile has no visited links,
  so no browser-based signal can see one.

### Fixed

- An already-visited search suggestion rendered in the visited-link purple.
  `.suggest__row { color: var(--ink) }` is specificity (0,1,0) and
  `a:visited { color: var(--link-visited) }` is (0,1,1), so the global rule won
  regardless of source order. `.suggest__row:visited` now restates the row's own
  colour. The same leak existed on the timeline's row id and the tooltip card's
  link; both restate their colour too.
