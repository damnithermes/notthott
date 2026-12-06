# Signals: how "looks wrong" becomes detectable

A page can be byte-golden, assert every block kind, answer every route and still
look wrong to a visitor. The purple autocomplete was exactly that: the markup was
right, the JS ran, the route answered, and nothing in this repository could see
the colour — because the colour was decided by the cascade, and every check we
owned read something else.

This is the ordered list of signals that close that gap. The order is
**determinism first, then cost**: a signal that flakes gets muted by the people
who read it, and a muted signal is worse than none because it looks like
coverage. Cheap and exact before broad and flaky.

## 1. Static cascade audit — built, `testing/style_gate.py`

No browser, no network, no database. It reads the four authored sheets and the
markup sources, resolves specificity the way CSS 2.1 does, and answers three
questions a render audit cannot:

- `colour-literals` — is every colour a token value from `tokens.css`? A literal
  that is not a token is either declared in the gate's exemption table with a
  reason, or owned wholesale by `tooltip.css` (which the design system records
  as owning the card's inside). Both counts print on every run, and an
  exemption that stops occurring is a finding, so the table cannot rot into a
  licence.
- `visited-optout` — does a component that paints its own text keep that colour
  once the link is visited? `.suggest__row { color: var(--ink) }` is `(0,1,0)`;
  `a:visited { color: var(--link-visited) }` is `(0,1,1)`, so the component
  loses and an already-visited suggestion turned purple. The gate resolves the
  resting and visited winner for every anchor the renderer emits and fails
  unless the component wins in both states.
- `visited-scope` — does a `:visited` rule repaint a component? An opt-out that
  sets a *different* colour fails, and the base `a:visited` rule may live only in
  the two sheets that document it (`tokens.css`, `theme-2006.css`).

The component set is derived, not listed: the anchor classes come out of
`wow-site/render/html.py` and `wow-site/static/suggest.js`, and a class is only
checked once a sheet gives it a `color`. An anchor with no colour of its own is
an ordinary link and may take the visited colour — that is what a link is for.

Cost: milliseconds, no dependency, identical bytes on two runs. This is the one
to build first because it is the only signal that can see a visited-state bug at
all (see below), and because the bug class is a *specificity* bug: the fix is one
line and the check is arithmetic.

```bash
python3 testing/style_gate.py                 # the tree
python3 testing/style_gate.py --self-test     # planted defects must go red
python3 testing/style_gate.py --probe suggest__row
python3 testing/style_gate.py --json
```

`--probe` is the before/after a reviewer asks for:

```
# before the fix
resting: .suggest__row { color: var(--ink) } (0,1,0, theme-2006.css:171)
visited: a:visited { color: var(--link-visited) } (0,1,1, theme-2006.css:48)
verdict: FAIL — the visited state repaints it

# after
resting: .suggest__row { color: var(--ink) } (0,1,0, theme-2006.css:171)
visited: .suggest__row:visited { color: var(--ink) } (0,2,0, theme-2006.css:172)
verdict: PASS — the component keeps its colour
```

### Why visited-state bugs belong to signal 1, not to a browser

Browsers deliberately hide visited state. `getComputedStyle` reports the
*unvisited* colour for a visited link, and CSS restricts which properties a
`:visited` rule may set (colour, background, border, outline) precisely so a page
cannot read browsing history. So:

- a headless render audit (signal 2) sees the unvisited colour and passes;
- a screenshot (signal 5) taken in a fresh profile has no visited links, and
  seeding history is per-profile, slow and flaky;
- a probe (signal 3) that clicks a link and re-reads the colour reads the
  unvisited value by design.

A browser cannot be the oracle for this bug class. The cascade can, statically,
because the question is which declaration *would* win, not what the browser
reports. That is signal 1's remit and it stays there.

### Where signal 1 stops

Layout, spacing, z-index, overflow, JS timing, computed contrast and anything
that depends on the DOM at runtime are out of its reach. Contrast ratios are
already `testing/design_gate.py`'s table, and the surface map and token names are
its too — this gate reads the same `tokens.css` but answers a different question.
`rgb()`/`rgba()` literals are not covered yet; the alpha tints in masks and
shadows are the known remainder, named here so a later rule can add them.

## 2. Headless render audit

Render the real page through the view layer with the pinned fixture and assert
on the served DOM: every block kind drew, every anchor has a target, every
refusal names a code, every absence carries its registry phrase. No browser
engine needed; the HTML is the artifact.

- Proves: the page a visitor receives is the page the renderer meant.
- Cost: seconds, plus the read model.
- Determinism: high, given the pinned fixture; the live database makes it
  medium.
- Cannot see: anything the cascade or the browser computes, and any visited
  state.

`site_gates.py` already does a byte-golden version of this for six surfaces.
Signal 2 generalises it to structural assertions so a design change does not
force a golden rewrite.

## 3. Interaction probes

Drive the real UI with a browser/CDP session: type into the search box, move the
suggestion highlight with the arrow keys, press Enter, press Escape, tab through
the nav, open and close the dialog.

- Proves: the script actually runs and the keyboard contract holds.
- Cost: a browser in CI, seconds to minutes per scenario.
- Determinism: medium at best — debounce timing, focus order and animation are
  all race-shaped unless the probe waits on state, not on a clock.
- Cannot see: visited colour (see above).

Deliberately not in CI yet. A flaky probe that is retried until green teaches the
loop nothing.

## 4. Truth rules

Take a claim a page makes and check it against the data behind it: the count in
the sentence equals the rows, the "not recorded" line is true, the quality class
matches the item's quality, the build stamp matches the pin.

- Proves: the page does not lie about the model, which no render check can see.
- Cost: the query, on the live model.
- Determinism: high for a fixed model; needs the data that CI does not carry.
- Cannot see: appearance, and anything the page never states.

This is the signal that would have caught a count that was right by accident in
a fixture and wrong on the live table.

## 5. Visual regression

Screenshot each surface at two widths against a stored image and diff pixels.

- Proves: the thing a visitor actually sees, including the residue no rule names.
- Cost: a browser, an image store, and a review step when a diff is real.
- Determinism: medium — font rasterisation and anti-aliasing vary by host, so the
  baseline is per-host, and a baseline blessed from a broken render blesses the
  bug.
- Cannot see: visited state, hover/focus state without driving them, and any
  surface whose data is not pinned.

## 6. Client-side error capture

`window.onerror` and `unhandledrejection` report to a sink, alongside the
surface that failed.

- Proves: a script threw for a real visitor, which no static check can promise.
- Cost: a few bytes per page and a sink to keep.
- Determinism: discovery is non-deterministic by nature; it names what happened,
  not what should have.
- Cannot see: a visual defect that throws nothing, and it only reports after a
  visitor has already been hit.

## 7. Server telemetry

Status codes, 404s, latency per route, and the closed set of refusal codes.

- Proves: the routes the loop cannot reach are failing in production, and how
  often.
- Cost: cheapest at runtime, and the oldest signal — it needs traffic.
- Determinism: low; a quiet hour looks like a healthy one.
- Cannot see: anything that answered 200 and looked wrong.

## Stable hooks make signals 2-6 cheap

A probe that finds elements by class name breaks when the design changes, and a
visual diff that cannot name the row it moved is a picture, not a diagnosis. The
renderer already emits some inert hooks a probe can rely on:

| hook | emitted today | what a probe does with it |
|---|---|---|
| `data-item-id` | item cells and links | name the row behind a link without parsing the href |
| `data-quality` | quality names | assert the tier a row carries |
| `data-source` | the availability chip | assert whose number a drop rate is |
| `data-reason` | refusals | assert the closed-set code an answer carries |
| `data-refusal` | refusals | find the refusal without reading prose |
| `data-mark`, `data-line`, `data-slot` | chat turns | address one block inside a turn |
| `data-roadmap-state`, `data-roadmap-theme` | `/roadmap` | address one roadmap cell |

Three more are proposed, and belong to whichever card builds signal 2:

- `data-surface` on the page root — `item`, `search`, `roadmap`, `timeline`.
  A probe states which page it is on instead of matching `<body>` shape.
- `data-facet` on a component root — `search-suggest`, `item-card`,
  `tooltip`. One name per component, so a probe can say "the suggestion list"
  without knowing its class names.
- `data-row-id` on a repeated row — the stable id the row is *about*, not the
  index it happens to hold. A visual diff and an interaction probe then agree on
  which row moved or was hit.

Rules for hooks, or they become a second skin: they are emitted by the renderer,
not written by CSS; no stylesheet may select on them; they carry ids and closed
set codes, never prose or personal data. Signal 1 can grow a check that no rule
selects on `[data-surface]` when signal 2 lands.

## What is built now

Signal 1 only, plus this list. Signals 2-7 are documented so the next card can
pick one without re-deriving the ordering, and so nobody builds signal 3 first
and concludes the purple row is unfindable.
