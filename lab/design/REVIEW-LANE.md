# The visual review lane

Workshopped with agy, 2026-12-06. This is the design lane's working method: an
agent with eyes may *propose*, but only a computed probe or a human disposes.

## What it is not, decided before anything was built

- **No PNGs in git.** Screenshots flake across font engines and bloat history.
  They live in an untracked bundle and are attached to the review, never
  committed.
- **No vision verdicts.** The agent does not emit pass/fail. It produces
  hypotheses with a selector and a bounding box; a probe or a person decides.

## The artefact

`lab/design/reviews/<sha>/` — untracked:

- `manifest.json` — `{git_sha, route, viewport, state, png_sha256, probe_sha256}`,
  the same provenance shape `testing/design_reference.py` already uses.
- `<surface>-<vp>.png` plus `<surface>-<vp>.probe.json` — the frame beside the
  computed truth: styles, bounding rects, overflow flags, `naturalWidth` of every
  image, and the `:focus-visible` outline.
- `review.md` — one row per finding:
  `surface@vp | selector+bbox | png_sha256 | claim | class | action`.
  A claim without a selector, a bbox and a hash is not a claim.

## The line between computed and judged

**Computed:** anything decidable from the DOM, `getComputedStyle()` or
`getBoundingClientRect()` — overflow, clipping, overlap, broken images, contrast,
focus rings, cascade leaks. These belong in code, not in prose.

**Judged:** anything whose verdict flips when text meaning or player scan
priority changes — hierarchy, density, the restraint of 2006 chrome. These can
never be a rule, and saying so is what keeps the gate honest.

## Why notes cannot become a softer gate

1. **Zero merge authority.** `merge_pr.py` never reads `review.md`. There is no
   score and no verdict in it to read.
2. **One-way ratchet.** A `box-tree` finding graduates into a `--self-test` rule
   in `design_gate.py` or `style_gate.py`. It never lingers as prose.
3. **Strict precedence.** A note cannot waive a red gate, and cannot block a
   green PR without a human card or an edit to `docs/design-system.md`.

## The first three tasks

1. **`testing/design_capture.py`** — drive headless Chromium against
   `testing/serve.py` over `page_gallery.py`'s manifest routes at `1280×800` and
   `390×844`, emitting the bundle. *Proof:* `--self-test` passes on fixture HTML,
   and a live run captures every shipped surface with zero missing probes.
2. **`testing/layout_gate.py`** — assert box-tree invariants over `*.probe.json`:
   overflow, overlap, broken `<img>`, focus ring. *Proof:* `--self-test` plants
   one defect per rule and goes red on each.
3. **A baseline vision pass** over the golden routes, producing `review.md`.
   *Proof:* every row is disposed of — `box-tree` rows promoted to gate tests,
   `taste` rows decided by the owner.
