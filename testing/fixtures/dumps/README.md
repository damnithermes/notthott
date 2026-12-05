# Dump fixtures

`HermesAddon-fixture.lua` is a **real capture, reduced**: the SavedVariables file
from addon `0.23.1` (client build 71139, five characters), cut down to two
characters — Douglas Falcon and Elan Sleazebagano — and to the sections the
upload page reads, by parsing it with the importer's own reader and re-emitting
the selected tables. It is 70 KB and holds real values: Douglas has 633
completed quests, 34 open ones, 18 equipped items.

It is committed because the upload gate needs a file the addon actually wrote to
prove the format is readable, and CI has no game client. The full five-character
capture stays outside version control in `~/.hermes/attachments/`, which is what
`testing/import_stress.py --with-real` dry-runs.

The hostile dumps are **not** files here: `testing/site_gates.py` and
`testing/import_stress.py` build them in code (truncated, 50 MB of repeated
keys, 10,000-deep nesting, non-UTF8, a million characters, and so on), so each
fixture sits next to the refusal it must produce.

The format is documented in `wow-character/router/hermes-addon/DUMP-FORMAT.md`,
which lands with the addon release (PR #43). Until that merges, the reader's
contract is `wow-site/DUMP-UPLOAD.md`.
