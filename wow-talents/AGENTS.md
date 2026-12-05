# wow-talents — module contract

The client's talent trees, the per-talent score and the evidence tier behind it.
Facts come from the tables, scores come from the client's own effect fields, and
every score prints the tier that produced it.

## What this module owns

- `build.py` — reads `Talent`, `TalentTab`, `ChrClasses`, `NumTalentsAtLevel`,
  `Spell`, `SpellEffect` and `SpellName` from a client export at one build and
  writes one document per build. Tree, tier, column, rank list, prerequisites
  and the text of every rank all come straight from the tables.
- `data/talents-<build>.json` — the committed document for each build. A second
  build adds a second file and changes nothing else; the site reads the newest
  and prints its build on the page.
- `MODULE.md` — how the three layers are computed and where each fact comes from.
- `tests/` — the contract test: determinism, ordering, the class mask, the tier
  span, and planted defects that fail by name.

## What it may write

Only `data/` inside itself. It reads `client-tables/` and never writes there. It
never writes `wow-site/`, which owns the renderer, and it never fetches: the
client tables are game data read from a local install.

## Rules

- **No clock, no model.** A document rebuilt tomorrow is byte-identical, and
  nothing here calls a model at build time or at request time.
- **A score always carries its basis and its tier.** Tier 1 is combat samples
  recorded on Forever; tier 2 is `wowsims/forever` at 60; tier 3 is a Classic Era
  parse, mechanics only; tier 4 is cited 1.12 theorycraft, never used to score a
  Forever talent; tier 5 is `model, uncalibrated`, extrapolated down the rank
  list. A value with no tier is not printed.
- **Never divide a stored value across ranks.** The client stores one effect row
  on rank 1 for most talents and no `SpellEffect` rows on ranks 2..n. Where that
  one value's basis is not in the tables, the document prints it as a stored fact
  and scores nothing.
- **Nine classes or the build is refused**, by name, with the classes it found.
- **The page is renderer-neutral.** This module emits a document with
  `kind: talents`; `wow-site` maps it to blocks and draws it. With JavaScript off
  the renderer must still draw every row.
- **Every level below 60 is modelled**, and says so: `modelled from rank scaling,
  calibrated at 60`, never presented as measured.

## Run

```bash
python3 wow-talents/build.py --check
python3 wow-talents/tests/test_talents.py
```
