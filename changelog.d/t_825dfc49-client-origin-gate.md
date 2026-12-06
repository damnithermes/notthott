### Added

- **The client origin class is a gate.** `testing/vendor_gate.py` now refuses, by
  name: `client-art-tracked` (a client format anywhere in the index, an image in
  a render cache, or the `out` render a provenance row names),
  `client-cache-uncovered` (a cache whose `.gitignore` rule was deleted — asked of
  `git check-ignore`, so the file cannot lie), `client-row-incomplete` (a
  `lab/models/manifest.json` row with no `origin: client`, build id or file data
  id), `client-attribution-missing` (no credit line, or one that does not resolve
  in a current `wow-site/data/credits.json`) and `generated-in-served-path` (a
  tracked file under `wow-site/static/` that is not authored text). Every one has
  a planted defect in `--self-test` (28 red, 5 green); the live tree passes.
- **The render cache moved to the root `.gitignore`,** beside the icon and avatar
  rules it copies, and `lab/models/.gitignore` is gone so one file owns the rule.
  `lab/models/manifest.json` rows now declare `origin: client` and the
  `ATTRIBUTION.md` row they carry, which `lab/models/spike.py` writes as well.
