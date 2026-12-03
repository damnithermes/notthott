# storage-0.2 lab

Sandbox for the two storage refactors. Nothing here touches the live importer,
the live character folders, or the addon: it reads the 34 dumps already on disk
and builds its own database under `out/`.

The dump corpus is not in git (20 MB of copies). `fixtures/dumps.sha256` pins it:
`cd fixtures/dumps && sha256sum -c ../dumps.sha256` restores confidence, and any
dump whose hash is not listed is not part of the corpus the lab was validated on.

## Run

```bash
cd /home/ian/wow-forever/lab/storage-0.2
python3 run_lab.py           # builds out/characters.db, out/wow-character/, out/REPORT.md
python3 torture.py           # adversarial suite, 19 cases, own throwaway database each
python3 analyze_mismatches.py  # evidence for why tooltips/descriptions are not reference
```

`run_lab.py` exits non-zero if any check fails; `torture.py` exits non-zero if any
case fails. Both are safe on the live tree — they write only under `out/`.

## What is being tested

**Reference split (phase 0).** The dump is mostly reference data — item stats,
talent node geometry, the activity list — re-serialized on every logout.
`wowlab/refbuild.py` extracts that into `ref_*` tables keyed by client build,
then re-derives it from every other dump to prove the values agree.

The first version of that check compared tooltips, spell icons and node
descriptions too, and reported 2,088 disagreements. None were copy errors: the
client renders those strings with the character's spell power, transmog and
appearance state baked in, so the same item id legitimately reads differently in
two dumps. They are excluded from the reference tables and from the export.
`python3 analyze_mismatches.py` reproduces that measurement.

**Character state in SQLite (phases 1-2).** `wowlab/schema.sql` holds typed,
snapshot-scoped tables with a `v_latest` view per character. Provenance is a
property of the snapshot row (`source`, `source_sha256`, `addon_version`,
`client_build`, `captured_at`), so no value can exist without a source and an
age. Retention is 3 snapshots per character.

**Exports stay files.** `wowlab/exports.py` renders the quest JSON, the
state report and the roster from SQL, and `run_lab.py` compares the Douglas
export against the live file to prove the DB reproduces what consumers read
today.

**Lean export projection.** `wowlab/lean.py` projects a real dump to the shape
addon 0.22 would emit (state only) and measures it against the dump on disk.
`wowlab/codec.py` is the quest-id codec (sorted delta + varint + base64) with a
round-trip check on every character.

## Adversarial coverage (`torture.py`)

Nineteen cases, each on a throwaway database, written as Lua so the parser is in
the blast radius too:

- **Malformed dumps**: empty file, character block that is a string, truncated
  mid-table, invalid UTF-8 bytes.
- **Hostile values**: duplicate/unsorted/string/float/boolean quest ids, quests
  without an id, duplicate gear slots, items with no slot, bag items with no slot
  or count 0, guild members with no name, non-numeric stats.
- **Identity**: short name adopting into the full-name row, the same name on two
  realms staying separate, a class token change mid-patch not splitting a
  character.
- **Retention and integrity**: prune keeps three and cascades children, re-import
  is idempotent, a failure mid-character rolls the whole snapshot back, foreign
  keys hold.
- **Codec**: 200 random sets round-trip, malformed base64 raises, duplicates
  collapse, and it beats an array.
- **Scale**: 40 characters x 2,000 quests (80,000 rows) in under 30 s.
- **Exports**: zero-quest character renders, unknown slug raises, reference
  rebuild is idempotent.

It found four real defects before this list was green: a non-table character
block crashed the importer, items without a slot aborted the whole import on a
NOT NULL, `count = 0` was silently rewritten to 1, and the same name on two
realms merged into one row.

## Layout

| path | role |
|---|---|
| `fixtures/dumps/` | copies of the 32 `HermesAddon*.lua` dumps (Nov 29 - Dec 2) |
| `wowlab/dumpio.py` | loads the production parser from `wow-sync/router/scripts/` |
| `wowlab/refbuild.py` | reference extraction + lossless verification |
| `wowlab/store.py` | schema, snapshot writes, retention |
| `wowlab/exports.py` | DB -> files the consumers read |
| `wowlab/migrate.py` | adopt folders that exist only as JSON (saint-durgen) |
| `wowlab/lean.py`, `wowlab/codec.py` | addon-side size work |
| `out/` | generated: `characters.db`, exports, `REPORT.md`, `report.json` |

## Re-running against new data

Drop new `HermesAddon*.lua` files into `fixtures/dumps/` and re-run. The lab
prunes to 3 snapshots per character, so adding dumps by hand is safe; the
history views just show the newest three imports.
