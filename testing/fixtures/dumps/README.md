# Dump fixtures

`Notthott-fixture.lua` is a **real capture, reduced**: the SavedVariables file
from addon `0.23.1` (client build 71139, five characters), cut down to two
characters — Douglas Falcon and Elan Sleazebagano — and to the sections the
upload page reads, by parsing it with the importer's own reader and re-emitting
the selected tables. It is 70 KB and holds real values: Douglas has 633
completed quests, 34 open ones, 18 equipped items.

The one edit is the assignment: the capture was written as
`HermesAddonDB = {`, and this copy says `NotthottDB = {` so the fixture proves
the current name. A reader must never key on that name — see the legacy pair
below.

`HermesAddon-fixture.lua` is the **legacy** half: the pre-0.26 capture exactly
as the addon wrote it, with the fork-time root. It is committed on purpose and
both gates read it — `testing/import_stress.py` imports it through
`wow_character_sync.py --dump`, and `testing/chat_gates.py` uploads it to
`/upload` — so "an old dump still works" is a test, not a claim. Do not rename
it, do not re-emit it under the new root, and do not delete it when the last
0.25 install is gone from your own disk; a visitor's copy outlives that.

`Notthott-install.lua` is hand-written, not a capture: the possession-claim
gates need a known installation id and two characters, and `Notthott-fixture.lua`
deliberately carries no `NotthottInstall` so the "pre-change dump" path keeps a
fixture of its own.

`testing/fixtures/dumps/` is the only fixture set: the importer and the upload
reader are held to the same files, which is what keeps two independent
implementations of one format from drifting apart.

The hostile dumps are **not** files here: `testing/site_gates.py` and
`testing/import_stress.py` build them in code (truncated, 50 MB of repeated
keys, 10,000-deep nesting, non-UTF8, a million characters, and so on), so each
fixture sits next to the refusal it must produce.

The format is documented in `wow-character/router/notthott/DUMP-FORMAT.md`,
which lands with the addon release (PR #43). Until that merges, the reader's
contract is `wow-site/DUMP-UPLOAD.md`.
