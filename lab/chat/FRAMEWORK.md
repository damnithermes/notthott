# The CSS framework decision

**Decided 2026-12-04, and overruled the same day — by the owner, on purpose.**

The ruling: **Bootstrap's behaviour layer under a 2006 skin.** Not Pico, not
tokens-only, not hand-rolled. The component vocabulary and the accessibility
behaviour that comes with it are the buy; the paint stays ours.

The first verdict in this file was "classless, hand-rolled theme, no framework",
measured against the finished surface. That measurement is kept below, unedited,
because it is still the reason the hand-rolled theme exists and still the
acceptance harness for anything that replaces it. What it did not weigh is what
the owner weighed: **the site is about to grow four surfaces, and hand-writing a
dialog, a disclosure, a popover and a table's keyboard behaviour four more times
is the cost that does not appear on a six-surface comparison.**

`.hermes.md` and `AGENTS.md` constrain the choice before taste gets a vote: **no
build step, stdlib Python, server-rendered HTML, byte-compared goldens.** Every
alternative in the table below fails on one of those constraints, not on looks.
`docs/design-system.md` is the contract that follows from this ruling; this file
is the record of why.

## What the Pico measurement established, and still holds

Two findings, both measured from computed styles in a live browser rather than
read from CSS text, and neither of them is about Pico:

1. **A classless framework styles what it does not need to.** Pico's `aside li`
   padding, `article > header` margin, `[role="search"]` pill group and
   `button[type="submit"] { width: 100% }` all landed on markup that had not
   asked for them. The 35-declaration `pico-bridge.css` exists to stop those
   declarations, and after it **Pico contributed zero visible pixels and zero
   behaviour** on the fixture: thirty selector × property checks, no difference,
   2px of document height from fractional line boxes.
2. **A retheme's real cost is undo declarations, and undo declarations are
   unbounded.** You cannot know how many you need until you have styled the whole
   surface, and Pico's own upgrade can add one. That is a per-page tax paid
   forever, which is exactly the wrong shape for a repo whose promise is "clone
   and run".

Both findings transfer verbatim to any framework that decides what unstyled
markup means. They are why the skin is a **variable mapping** rather than a pile
of selector overrides, and why the undo inventory in `docs/design-system.md` §3.7
is a deliverable with a count instead of a surprise.

## Why Bootstrap is different in kind

Pico infers. Bootstrap **requires**: a `table` is a table because the markup says
`class="table"`, a dialog is a dialog because the markup says so, and a page that
uses none of its classes is a page Bootstrap does not touch at all — which is
exactly what the first measurement found (body stayed Times 16px, `td` padding
stayed 1px, `img` had no max-width, page height 2537px against 2629px with no CSS
at all).

That difference is the whole argument: **Bootstrap is not a tax on pages, it is a
markup contract.** Adopting it costs one deliberate rewrite, paid on the surfaces
we choose, in the order we choose; a framework that styles unstyled markup costs a
small tax on every page, forever, and moves when it upgrades. The first is a
project. The second is an annuity.

## The alternatives, ruled out on reasons a reader can check

| candidate | why not |
|---|---|
| **Tailwind + DaisyUI** | **the better skin** — semantic component classes, CSS-variable themes, nothing to undo. Rejected on one rule only: it needs a Node build step, and the repo's promise is "clone and run with Python". If that rule ever changes, this is the option to revisit — and it is recorded here so the decision is not re-opened by someone who read a blog post instead of this file. |
| **Shoelace / web components** | needs JavaScript to upgrade custom elements, and shadow DOM fights a global theme. Breaks the no-JS render, which every page currently satisfies. |
| **Pico / Water / Simple** | classless, no behaviour, and the Pico measurement above already showed zero visible pixels after 35 undo declarations. A component vocabulary is the thing we are buying; these sell none. |
| **Foundation / UIkit** | heavier than Bootstrap, weaker theming surface in 2026, and no advantage over `--bs-*` variables for the one job that matters here (turning a modern framework into a 2006 page). |

## What Bootstrap costs, named plainly

- **Every renderer's markup.** `wow-chat/render/html.py` is 746 lines of block
  renderers, and each component it draws gets Bootstrap's classes: card, table,
  form, button, nav. That is a one-off rewrite per component, and the components
  are listed in `docs/design-system.md` §4 — nine of them, not "the site".
- **Six byte-compared goldens re-proved.** `testing/fixtures/chat-read-model/golden/`
  holds `ask-thunderfury.html`, `item-868.html`, `leveling-48-alliance.html`,
  `plan-canary.html`, `thanks.html` and `timeline.html`. Every migrated surface
  re-proves its own golden; a golden that changes because of a *class* is the
  expected change, and its diff is the review.
- **Bytes.** Bootstrap 5.3.3 ships 232,803 B CSS / 30,777 B gzip and an 80,721 B /
  23,700 B gzip JS bundle, against the site's current 23,610 B / 7,173 B gzip CSS
  and 10,473 B / 4,151 B gzip JS.
- **Unless it is trimmed to the components used**, which is the implementation
  card's job and the reason the byte number is recorded per surface rather than
  capped (`docs/design-system.md` §2.6).
- **A version to track.** The `--bs-*` names are pinned to a release; when that
  release renames one, `testing/design_gate.py` says so before a page looks wrong.

## Mostly it is a platform polyfill, so write native first

Bootstrap 5.3's JavaScript is largely a compatibility layer for behaviour the
platform now provides. Every component in the contract states the mechanism it
uses; the rule is native first, Bootstrap's JS only where the platform genuinely
has no answer.

1. **Native-first rule.** `<dialog>` (focus trap, Escape, `::backdrop`),
   `popover` (anchored overlays), `details`/`summary` (disclosure),
   `:focus-visible` (focus rings) and `accent-color` (control chrome) cover the
   behaviour these surfaces need. A component that reaches for Bootstrap's JS has
   to say, in the contract, which platform feature it is replacing and why.
2. **Ship per-component JS, never the bundle.** 5.3 publishes individual files;
   the bundle is 80,721 B / 23,700 B gzip and unused here. The contract names
   which components need JS and which do not, and the implementation card ships
   the union of the former. Today that union is empty for every shipped
   component: the tooltip, the chat column and the timeline are our own three
   scripts, and a native dialog needs none.
3. **Theme by variable, not by selector.** Overriding `--bs-*` in `tokens.css`,
   loaded after Bootstrap, is the mechanism. A stylesheet that out-specifies a
   Bootstrap selector is a review defect, and `testing/design_gate.py` can see
   one: rule 1 proves every documented `--bs-` name resolves to the pinned
   release, and rule 5 refuses an `!important` unless the same line names the
   Bootstrap rule it defeats. The exceptions are counted in §3.7 of the design
   system — seven variables, two named selector overrides.
4. **The undo inventory is a deliverable, not a migration surprise.** Corner
   radius, box shadows, the 1rem type scale, the spacing scale, the system font
   stack and gradient buttons are turned off by name in `docs/design-system.md`
   §3.7, each with the variable or selector that removes it.

## Acceptance for any migrated surface

A surface is migrated when all four hold, and the card records the numbers:

1. **Computed-style parity** against the current theme for the properties that
   make it 2006: body font family/size/line-height, table cell padding, control
   border and radius, link colour, focus ring width/colour/offset.
2. **`scrollWidth` equals the viewport at 390px** — 390/390 measured in a
   browser, not eyeballed.
3. **The surface's golden is re-proved**, or the diff is explained line by line
   and `--write-golden` is run deliberately in that commit.
4. **The per-surface byte number is recorded** (HTML plus the shared CSS/JS
   constant) beside the previous value.

`lab/chat/mockups/framework/` and the parity harness stay: they are how (1) and
(2) are checked, and they are the fallback record if this ruling is ever revisited.

## The first verdict, kept as the fallback record

**Decided 2026-12-04, superseded the same day.** The site ships a **classless,
hand-rolled theme** and no CSS framework. `theme-2006.css` is the base: 13px
Verdana/Tahoma, 1px rules, #369 links, 2px/6px table cells. Pico 2.1.1 is the
recorded fallback, with its bridge already written and measured.

The recommendation came from scoring each candidate against the finished surface —
chat column, hover card, comment block, dense tables, imagery, 390px — not against
a static item page.

### The six surfaces

| | Pico 2.1.1 | Bootstrap 5.3.3 | Water.css 2.1.1 | Hand-rolled |
|---|---|---|---|---|
| **Chat column** | partial: controls are good, but `aside` is read as a sidebar (10px `li` padding, block links) and submit buttons are 100% wide — 6 undo rules | none: no effect until the markup is rewritten with Bootstrap classes | partial: controls style, but the fixed 800px body breaks the two-column shell | built for it: history list, answer document, dense table, composer |
| **Hover card** | none, and its `ul`/`p`/`a` rules leak into the card | none | none, same leak | scoped component, no leak |
| **Comment block** | none, and `article > header` adds 13.2px padding and a −20px top margin; `footer` gets 13.2px | none | weak: blockquote/article defaults only | exact |
| **Dense tables** | counterproductive: 10px/20px cells make the page 66% taller (4375px vs 2629px) | none: cells stay at the UA's 1px | closest: 6px cells, zebra rows — but inside the 800px body | 2px/6px, 12px type |
| **Icon and map imagery** | yes: `img { max-width: 100% }`, `figure` reset | none: no image rule | yes: `img { max-width: 100% }` | 3 rules (`img`, icon box, map frame) |
| **390px** | yes: fluid, `scrollWidth` 390 = viewport 390 | partial: grid utilities work only after a class-based rewrite | yes, but 40px gutters and an 800px cap waste the viewport | yes: page → chat → comments, measured 390/390 |

### Measured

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

Note what that paragraph measures and what it does not: it measures a **skin**,
and it is still true — a classless framework has nothing to give a surface that
already has a theme. It says nothing about component behaviour, which is what the
2026-12-04 ruling buys and what no classless framework sells.

### What was measured, and how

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

### Mockups

`lab/chat/mockups/framework/`

- `item-2006.html` + `theme-2006.css` — the skin. Preview at 1280×2100 and
  390×844.
- `item-2006-pico.html` + `pico-2.1.1.min.css` + `pico-bridge.css` — the same
  theme over Pico, for comparison. It renders the same page.
- `build.py` regenerates both pages from one body. `README.md` has the serve and
  screenshot recipe.

Neither mockup carries a Bootstrap build: the skin is framework-agnostic by
construction (it overrides variables, not selectors), so the mockup remains the
parity target for a migrated surface.

## Consequences

- The Pico path stays written and measured. If the owner ever reverses this
  ruling again: pin 2.1.1, vendor it under `vendor/pico/` with a manifest (source
  URL, SHA-256, MIT licence text), load it before `theme-2006.css`, and keep
  `pico-bridge.css` — the parity harness is the acceptance test. One extra
  stylesheet and one upgrade to track.
- The Bootstrap path needs the vendoring, the trimming and the pin, and none of
  that is in this decision: `vendor/MANIFEST.json` and `testing/vendor_gate.py`
  are another card's files, and the implementation card lands the copy after it.
- Nothing here licenses the current dark palette back in. The 2006 brief is the
  owner decision: light page, Verdana/Tahoma, dense tables, #369 links, boxy 1px
  borders. The navy wordmark is kept as the modern nod.
- `docs/design-system.md` is judged against the component contract, not against
  this file. If the two disagree, the design system wins and this record is fixed
  in the same commit.
