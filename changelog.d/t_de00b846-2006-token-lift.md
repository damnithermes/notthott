### Changed

- **The two 2006 sheets were lifted onto the token palette.**
  `wow-site/static/style.css` and `theme-2006.css` carried 32 literal colour
  declarations (9 and 23) that a `prefers-color-scheme: dark` reading could
  never reach. Each was rewired to read an `--nt-*` token from `tokens.css`;
  13 tokens with no existing home were added with their dark readings in
  `lab/design/tokens-modern.css`. The two hardcoded `border-radius: 0` on
  inputs and buttons were removed. `lab/design/literals.py` dropped from 59
  to 27 (the rest are `tooltip.css`, dark by design). Light mode stayed
  byte-identical: `testing/site_gates.py`'s `quality-colours` and `about-page`
  cases were taught to resolve tokens across sheets, and a 31-declaration
  Chromium computed-style probe compared the changed declarations against the
  shipped sheets. Proven by `python3 testing/site_gates.py --self-test` and
  `python3 lab/design/literals.py` (style.css 0, theme-2006.css 0,
  tooltip.css 27). No markup, golden or `!important` change.