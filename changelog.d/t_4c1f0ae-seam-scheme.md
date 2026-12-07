### Fixed

- **The scheme now reaches the skin, not just the `--nt` surfaces.** The review
  found the dark map redefined only `--nt-*` while `theme-2006.css` defines and
  consumes its own palette (`--paper`, `--ink`, `--muted`, `--link*`, `--rule`,
  `--hair`, `--cell`, `--band`, `--panel`, the tier colours), so the page stayed
  cream in dark mode and the surfaces that did flip had wrong-contrast text
  (measured 1.09–2.91:1 on the button face, input fill, footer shell and tier
  colours). The dark block now remaps the skin's names to its own readings, so
  the page goes dark; the cream-page defect is what the new coverage rule
  catches.
- **The hairline no longer drifts in light.** `--bs-border-color-translucent`
  was a 55% `color-mix` of `--nt-rule` (compositing to about `#d1ccbd`); it now
  carries the era's own `--nt-hair` in both schemes, so the light value is the
  shipped hair.
- **The layer's claims now match its rules.** The focus ring covers the
  components and compound states Bootstrap's higher-specificity rules would
  out-specify (`.btn.active:focus-visible`, `.is-valid`, `.was-validated`, plus
  the form-check/accordion/toggler/range elements); the radius scale includes
  xl/xxl; `.btn-close` rounds with its button; reduced-motion names the
  Bootstrap-animated controls; tabular numerals cover the live timeline and pulse
  tables.
- **The gate has the missing teeth.** `check_seam` now verifies the static-map
  registration (the linked sheet 404ing was a gap), `color-scheme`, the full
  radius scale, lab↔shipped identity, and — the important one — that every
  colour the skin defines and consumes is remapped inside the dark block, with
  a canary that removes the `--paper` alias and requires the seam case to go
  red naming it. Eight canaries pass; the pre-fix file reports all 18 missing
  names.
- Docs follow: `theme-2006.css`'s header no longer claims the site has no dark
  mode, and `docs/design-system.md` §6 records the skin-name remap, the
  compound focus states, and that its `0` radius rows quote the pre-layer
  sheet.
