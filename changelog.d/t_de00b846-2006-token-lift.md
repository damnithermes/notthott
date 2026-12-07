### Changed

- **The 2006 sheets' skin literals are lifted onto the token palette.**
  `wow-site/static/theme-2006.css` carried 41 literal colour declarations and
  `style.css` 8. 18 declarations in `theme-2006.css` and the timeline shadow
  in `style.css` now read `--nt-*` tokens from `tokens.css`; 4 tokens with no
  existing home were added with their dark readings in
  `lab/design/tokens-modern.css`
  (`--nt-btn-face/hover/active`, `--nt-timeline-mark-shadow`). The 13 literals
  the design system keeps outside the palette stay hardcoded — `/about`'s ink,
  prose, signature and dissolve in `style.css` (8), the comment avatar disc and
  rate box in `theme-2006.css` (5) — each named in
  `testing/style_gate.py`'s `LITERAL_EXEMPTIONS`. The two hardcoded
  `border-radius: 0` on inputs and buttons were removed.
  `lab/design/literals.py` now counts `style.css` 8, `theme-2006.css` 23,
  `tooltip.css` 27 (dark by design). Light mode stayed byte-identical:
  `testing/site_gates.py`'s `quality-colours` resolves tokens across sheets,
  and a 31-declaration Chromium computed-style probe compared every changed
  declaration against the shipped sheets. Proven by
  `python3 testing/site_gates.py --self-test` and
  `python3 lab/design/literals.py` (exit 0). No markup, golden or `!important`
  change.