# The CSS framework decision

**Decided 2026-12-04.** Notthott ships a **classless, hand-rolled theme** and no
CSS framework. `theme-2006.css` is the base: 13px Verdana/Tahoma, 1px rules,
#369 links, 2px/6px table cells. Pico 2.1.1 is the recorded fallback, with its
bridge already written and measured.

The recommendation comes from scoring each candidate against the finished
surface — chat column, hover card, comment block, dense tables, imagery, 390px —
not against a static item page.

## The six surfaces

| | Pico 2.1.1 | Bootstrap 5.3.3 | Water.css 2.1.1 | Hand-rolled |
|---|---|---|---|---|
| **Chat column** | partial: controls are good, but `aside` is read as a sidebar (10px `li` padding, block links) and submit buttons are 100% wide — 6 undo rules | none: no effect until the markup is rewritten with Bootstrap classes | partial: controls style, but the fixed 800px body breaks the two-column shell | built for it: history list, answer document, dense table, composer |
| **Hover card** | none, and its `ul`/`p`/`a` rules leak into the card | none | none, same leak | scoped component, no leak |
| **Comment block** | none, and `article > header` adds 13.2px padding and a −20px top margin; `footer` gets 13.2px | none | weak: blockquote/article defaults only | exact |
| **Dense tables** | counterproductive: 10px/20px cells make the page 66% taller (4375px vs 2629px) | none: cells stay at the UA's 1px | closest: 6px cells, zebra rows — but inside the 800px body | 2px/6px, 12px type |
| **Icon and map imagery** | yes: `img { max-width: 100% }`, `figure` reset | none: no image rule | yes: `img { max-width: 100% }` | 3 rules (`img`, icon box, map frame) |
| **390px** | yes: fluid, `scrollWidth` 390 = viewport 390 | partial: grid utilities work only after a class-based rewrite | yes, but 40px gutters and an 800px cap waste the viewport | yes: page → chat → comments, measured 390/390 |

## Measured

| | Licence | Size (raw / gzip) | JS shipped | Classless | Retheme cost on this surface |
|---|---|---|---|---|---|
| Pico 2.1.1 | MIT | 83,319 B / 11,630 B | 0 | yes | 83.3 KB + 35 declarations of undo (`pico-bridge.css`) |
| Bootstrap 5.3.3 | MIT | 232,803 B / 30,777 B | 80,721 B / 23,700 B bundle (unused here) | no | total markup rewrite; not a retheme |
| Water.css 2.1.1 | MIT | 22,668 B / 3,571 B | 0 | yes | must undo `body { max-width: 800px }`, then style the components anyway |
| Hand-rolled | AGPL-3 (this repo) | 10,447 B / 3,128 B | 0 | by construction | 329 declarations, zero undo rules |

Pico's 83 KB is not the argument against it. The argument is the last column:
after `theme-2006.css` and 35 declarations of bridge, **Pico contributes zero
visible pixels and zero behaviour on this surface**. Thirty selector × property
checks (type, colour, cell padding, control chrome, tooltip list, chat blocks,
image sizing) report no difference between the two mockups; document heights
differ by 2px, from fractional line boxes. Paying 83 KB and a pinned upgrade for
parity is the wrong trade.

## What was measured, and how

- The body is the real `/item/19019` render: item card, client table, rewarded-by,
  the same block markup the site emits. Added: the comment block from
  `t_2b4d1c12`, a chat column with history and an answer document, a 10-row
  auction table, the real client-derived icon (`/icon/135349.png`), and the hover
  card from `static/tooltip.css` shown open.
- Each candidate was loaded alone on that fixture (no site CSS), at 1280px and
  390px. Computed styles were read from the live browser, not from the CSS text:
  body type, cell padding, control padding/radius, image max-width, document
  width/height.
- Bootstrap changed nothing: body stayed Times 16px, `td` padding stayed 1px,
  `img` had no max-width, page height 2537px vs 2629px with no CSS. Every
  Bootstrap rule is class-based and our markup carries none of its classes.
- Water.css constrained `body` to 750px inside a 1280px viewport (`max-width:
  800px`), which is fatal to a page whose requirement is a full conversation
  column beside the content.
- Pico's specific leaks, all read from computed styles: `aside li` padding 10px;
  `aside a` `display: block` with negative margins; `[role="search"]` painted as
  a pill group with a 55px icon gutter; `input[type="search"]` given a fixed
  62.5px height from its own 1rem/0.75rem scale; `button[type="submit"]`
  `width: 100%`; `article > header` 13.2px padding and −20px top margin. The
  35-declaration bridge exists to stop those; it adds no look of its own.
- Mobile was measured as `document.documentElement.scrollWidth` against the
  viewport, not eyeballed: 390/390 on both the hand-rolled theme and Pico.

## Mockups

`lab/chat/mockups/framework/`

- `item-2006.html` + `theme-2006.css` — the recommendation. Preview at 1280×2100
  and 390×844.
- `item-2006-pico.html` + `pico-2.1.1.min.css` + `pico-bridge.css` — the same
  theme over Pico, for comparison. It renders the same page.
- `build.py` regenerates both pages from one body. `README.md` has the serve and
  screenshot recipe.

## Consequences

- No `vendor/` entry is needed for this decision: there is no third-party CSS to
  pin. The theme is ours and lives with the site's other CSS at implementation
  (`wow-chat/static/style.css`), still stdlib-only, no build step.
- If the owner overrules this and picks Pico: pin 2.1.1, vendor it under
  `vendor/pico/` with a manifest (source URL, SHA-256, MIT licence text), load it
  before `theme-2006.css`, and keep `pico-bridge.css` — it is written and the
  parity harness is the acceptance test. That path costs one extra stylesheet and
  one upgrade to track.
- Nothing here licenses the current dark palette back in. The 2006 brief is the
  owner decision this mockup implements: light page, Verdana/Tahoma, dense
  tables, #369 links, boxy 1px borders. The navy wordmark is kept as the modern
  nod.
