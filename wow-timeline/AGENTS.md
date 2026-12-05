# wow-timeline — module contract

The patch timeline: what changed between client builds, measured rather than described.

## What this module owns

- `build.py` — reads two or more client export directories under
  `client-tables/<build>/` and writes one ledger per build. It diffs table by
  table: rows added, removed and changed, with the columns that changed, capped
  per table with the cap stated in the document rather than applied silently.
- `data/timeline/<build>.json` — the committed ledger for each build.
- `data/timeline.json` — the assembled document the site renders, built from the
  committed ledgers so a checkout with no exports can still prove the page.
- `tests/` — the contract test: determinism, ordering, contract files, document
  assembly.

## What it may write

Only `data/` inside itself. It reads `client-tables/` and never writes there; it
never writes `wow-chat/`, which owns the renderer.

## Rules

- **No clock.** A build's date is the stamp its export recorded in
  `source.json`, never `now`. A ledger rebuilt tomorrow is byte-identical.
- **No model.** Page prose is generated from the diff with a fixed vocabulary.
  Nothing in this module calls a model, at build time or request time.
- **Stable ordering.** Builds by version tuple then build id, changes by table
  name then entity id, sorted JSON keys, LF endings.
- **A build without `source.json` is refused**, not defaulted: an export whose
  provenance is unknown cannot carry a date or a URL.
- **Provenance marks are mandatory** on anything before the first captured
  build: `measured here`, `reported by <source>`, or `no data` with the reason.
- **The page is renderer-neutral.** This module emits a document with
  `kind: timeline`; `wow-chat` maps it to blocks and draws it. With JavaScript
  off the renderer must still draw every row.

## Run

```bash
python3 wow-timeline/build.py --builds 1.60.1.71139 --out data/timeline.json
python3 wow-timeline/tests/test_ledger.py
```
