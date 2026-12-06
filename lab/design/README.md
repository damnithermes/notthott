# The era/modern seam

Three static mockups of the same two surfaces, built to answer one question: how
much of 2026 can sit under the 2006 skin before it stops looking restored and
starts looking broken?

The proposal is a line, not a redraw:

> **Structure and chrome stay era. Interaction and accessibility go modern.**

That line is cheap to say and expensive to get wrong, so it is drawn three ways
here — `restored` (the recommended reading), `archive-2026` (the body handed to
Bootstrap), and `cosplay` (the control: all era, no manners) — and each draws the
same item page and the same `/pulse` page so the comparison is between treatments
of one body, not between three different pages.

## Files

| File | What it is |
|---|---|
| `tokens-modern.css` | The proposal. Loaded last: radius and a hairline through `--bs-border-radius*`, a focus ring that survives both schemes, native dark through `prefers-color-scheme` (no toggle, no script), 44px targets, tabular numerals, and no motion when the reader asked for none. |
| `mockups/restored/{item-19019,pulse}.html` | Era palette and chrome untouched; the modern layer beneath. |
| `mockups/archive-2026/{item-19019,pulse}.html` | Era banner and headings; body re-laid in Bootstrap's container, grid and type scale, in the era's colours. |
| `mockups/cosplay/{item-19019,pulse}.html` | Deliberately one notch too 2006: bevels, a pixel-ish mono face, square edges, a gradient banner. The control. |
| `screenshots/` | One per direction per surface, plus the recommended direction in dark. 1280px wide, full page, captured in Chromium. |
| `build_mockups.py` | Generates all six pages from one body. `--check` fails when a checked-in page drifts. |
| `contrast.py` | Computes every palette pair in both schemes from the two token files. |
| `literals.py` | Counts the colour literals in the hand-written sheets that the dark block cannot reach. |
| `check_mockups.py` | The card's criteria as one command: pages generated, three stylesheets and no script, no important flag, dark media-driven with no toggle, and `design_gate.py` green over the layer's CSS. |

## The three directions

| direction | what changes | at which token | what stays era | what it costs on the 22 hand-written surfaces | screenshot |
|---|---|---|---|---|---|
| **`restored`** *(recommended)* | Geometry, focus, dark, targets, numerals. No colour, type, density or markup change in light mode. | `--nt-radius` 0→4px; `--bs-border-radius-sm/lg` 3/6px; `--bs-border-width` 1px; `--bs-border-color-translucent` a `color-mix` of `--nt-rule`; `--nt-focus` and the whole `--nt-` palette gain a `prefers-color-scheme: dark` reading; `--nt-hit` 44px. | Everything the eye reads as 2006: cream paper, Verdana 13px, `#369` links, 1px rules, the dense `2px 6px` table, the gold banner label, the square wordmark, the comment block's banner-and-hairline shape. | Nothing structural. The two sheets must stop hardcoding what the layer replaces: 32 literal colour declarations (9 in `style.css`, 23 in `theme-2006.css`) stay cream in dark until they read a token, and the two hardcoded `border-radius: 0` on inputs and buttons keep square corners on the 22 surfaces until deleted. No golden changes; no markup changes. | ![restored, item page](screenshots/restored-item.png) |
| **`archive-2026`** | The body is re-laid: Bootstrap's container and 12-column grid, 16px/1.5 body, 8px table padding, 15px table text. | `--nt-type-base` 13→16px, `--nt-leading` 1.45→1.5, `--nt-type-table` 12→15px, `--nt-cell-pad` `2px 6px`→`8px`; the body gains `container-fluid`/`row`/`col-xl-8` wrappers. | The banner, wordmark, tagline and every heading keep the era face, size and rule; the palette is untouched; the tooltip card is untouched. | Every one of the 22 surfaces has its markup re-wrapped and its density changed, and the six byte-compared goldens (`ask-thunderfury`, `item-868`, `set-1`, `spell-1022`, `leveling-48-alliance`, `plan-canary`) are re-baselined. It is a re-layout of the whole site wearing era colours, not a layer. | ![archive-2026, item page](screenshots/archive-2026-item.png) |
| **`cosplay`** | Everything that makes it look 2006 is pushed one further: a navy gradient banner, gold uppercase links, 2px `outset` bevels on every table and control, `Courier New` at 12px, square corners declared element by element. | `--nt-font-sans` to Courier New; `--nt-type-base` 12px; explicit `border-radius: 0` on every block it draws. The layer still loads, so focus and targets still work — the look is the only thing rejected. | Nothing is "kept"; this direction keeps the *joke* and drops the restraint. | Both hand-written sheets rewritten rather than migrated, and the 32 literals become 32 more literals — the dark block reaches none of them. Rejected on sight: it is the pastiche the brief forbids, not the archive it imitates. | ![cosplay, item page](screenshots/cosplay-item.png) |

The same two surfaces in the other direction: [restored `/pulse`](screenshots/restored-pulse.png),
[archive-2026 `/pulse`](screenshots/archive-2026-pulse.png),
[cosplay `/pulse`](screenshots/cosplay-pulse.png), and the recommended direction
in a dark scheme: [item](screenshots/restored-item-dark.png),
[`/pulse`](screenshots/restored-pulse-dark.png).

## Open a mockup

From disk, no server and no build step:

```
lab/design/mockups/restored/item-19019.html
lab/design/mockups/restored/pulse.html
lab/design/mockups/archive-2026/item-19019.html
lab/design/mockups/archive-2026/pulse.html
lab/design/mockups/cosplay/item-19019.html
lab/design/mockups/cosplay/pulse.html
```

Each page links exactly three stylesheets — `vendor/bootstrap/bootstrap.min.css`,
`wow-site/static/tokens.css`, and `../../tokens-modern.css` — and one inline
`<style>` block that stands in for `style.css` and `theme-2006.css`, which a
mockup may not load. The inline block sits where those two sit on a real page:
after `tokens.css`, before the modern layer.

Two honest limits of a page opened from disk:

- **The comment avatars are the class-coloured disc.** The populated avatars are
  renders under `wow-sync/databases/comment-avatars/`, which is gitignored
  (client-derived art, display-only). `avatars.py` draws this disc when that cache
  is cold, so the mockup shows a state the live page really has — not an
  invented stand-in.
- **The item icon is absent.** Same reason: the icon file is client art and is not
  committed. Its `alt` is empty on the live page, so nothing is announced; the
  card keeps its shape without it.

## What the layer does, in numbers

| Behaviour | Value | How it is declared |
|---|---|---|
| Radius | 3 / 4 / 6px | `--bs-border-radius-sm`, `--bs-border-radius` and `--nt-radius`, `--bs-border-radius-lg` |
| Hairline | 1px at 55% of the rule colour | `--bs-border-width`, `--bs-border-color-translucent: color-mix(...)` |
| Focus ring | 2px, offset 1px, no `box-shadow` | `outline` on `:focus-visible` (the property itself is not a variable in 5.3.3) |
| Ring colour, light / dark | `#336699` / `#9cc8ff` | `--nt-focus`, remapped inside the dark block |
| Ring contrast, both schemes | 5.31–6.00 light, 8.19–10.25 dark on the five surfaces it lands on | computed by `contrast.py` |
| Dark scheme | the visitor's setting | `color-scheme: light dark` plus one `@media (prefers-color-scheme: dark)` block; no toggle, no storage, no script |
| Hit targets | 44px minimum | `--nt-hit` on nav links, `button`, `.btn`, `[role="button"]`; square for `.btn-close` |
| Numerals | tabular | `font-variant-numeric: tabular-nums` on every table cell and `.num` |
| Reduced motion | `transition: none; animation: none` | one media block naming the selectors the sheets animate |

Nothing in `tokens-modern.css` carries an important flag. The layer wins by being
last and by variable value; where it cannot win, that is a declaration the
migration has to delete, and the comparison sheet prices it rather than hiding it.

## Proof

Every number below came from a command in this directory, on 2026-12-05.

```
$ python3 lab/design/check_mockups.py
PASS generated — all six pages match build_mockups.py
PASS stylesheets — three per page, no script
PASS important — zero in tokens-modern.css
PASS dark — media-driven, no toggle, no script
PASS design_gate — PASS theme-important (0 !important in the site's CSS)
PASS — the seam mockups meet the card's criteria

$ python3 testing/design_gate.py
PASS — the design system, its tokens and the router agree (docs/design-system.md)

$ python3 testing/docs_gate.py
PASS - site-first intent intact: visitor/server split, one market one book, operator defaults labelled

$ python3 lab/design/build_mockups.py --check
PASS — all six mockups match the generator

$ python3 lab/design/contrast.py | tail -1
PASS — 30 pairs, both schemes, every one over its floor

$ python3 lab/design/literals.py | tail -1
total: 59   (32 of them in the two sheets the card names; the other 27 are
             tooltip.css, which is already dark by design)
```

Measured in Chromium against the built pages, both schemes:

- **Keyboard focus** — tabbing from the top of `/pulse` and `/item/19019` reaches
  the wordmark, skip link, four nav links, the close control, the search field,
  the submit button and every body link. Every stop computes `outline: 2px solid`
  `rgb(51, 102, 153)` in light and `rgb(156, 200, 255)` in dark, with
  `box-shadow: none`. No stop is ringless.
- **Hit targets** — `nav .nav-link` 44px, `button` 44px, `.notice__close` 44×44,
  the search input and its submit 44px.
- **Numerals** — every `td`/`th` computes `font-variant-numeric: tabular-nums`.
- **Reduced motion** — an element whose transition is declared in the era-sheet
  position computes `transition: opacity 0.2s` normally and `transition: none /
  0s`, `animation: none` under `prefers-reduced-motion: reduce`; removing the
  emulation restores it. Inline styles are not part of this claim.
- **390px** — all six pages measure `scrollWidth == innerWidth` at 390×844.
- **Dark** — with only the media preference changed, the page background computes
  `rgb(23, 24, 27)`, panel `rgb(31, 33, 38)`, ink `rgb(233, 230, 222)`; no
  surface stays cream because every colour the era sheet uses here reads a token.

The `/pulse` numbers are fixture data. The page is `t_d719d13e`'s; the fields and
their words are the receipt seam already fixed in
`docs/qa/autonomy/WATCHDOG.md` §2 and §5 (`run_at`, `finished_at`,
`probes_attempted`, `probes_expected`, `outcomes`, `canary.state`), and the four
silences are §1's. A mockup that invented those names would be proposing a
different page.

## What this does not do

- It does not migrate a surface. `theme-2006.css` and `style.css` are unchanged;
  the mockups reproduce them inline because the card allows three stylesheets.
- It does not add a token to `tokens.css`. The dark reading and the hit-target
  floor live in `tokens-modern.css`, loaded last.
- It does not build `/pulse`. It draws what that card's page would look like in
  each direction, from the seam the watchdog document already fixed.
- It does not validate the 22 hand-written surfaces in a browser. The cost column
  is measured at the sheet level; the per-surface proof belongs to the migration
  card that deletes the literals.
