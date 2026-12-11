# recipe: diff Forever drops and vendor stock against the world dump

The KB's `item_sources` is the site's record of where an item comes from. The
ladder in `docs/data-precedence.md` gives that field to the server, and the KB is
a copy of the server's loot and vendor tables rather than their authority. This
recipe is how the copy is checked: expand the dump's loot references, count the
agreement per field and per family, and record the answer before anything is
switched.

The tool is `wow-sync/router/scripts/loot_vendor_diff.py`. It reads four tables
of the unpacked world dump (`creature_loot_template`,
`reference_loot_template`, `npc_vendor`, `creature`) and `item_sources` from
`wow_forever.db`, and it never writes to either. A dump is the `.sql` inside
`TDB_full_forever_<date>.7z`:

```bash
cd /home/ian/notthott
7z x -o"$HOME/.cache/forever-tdb" "$HOME/.cache/forever-tdb/TDB_full_forever_2026_10_14.7z"
D="$HOME/.cache/forever-tdb/TDB_full_world_forever_2026_10_14.sql"

python3 wow-sync/router/scripts/loot_vendor_diff.py --dump "$D" --document   # JSON contract
python3 wow-sync/router/scripts/loot_vendor_diff.py --dump "$D" --report /tmp/loot-diff.md
python3 wow-sync/router/scripts/loot_vendor_diff.py --dump "$D" --export     # keyed export
python3 wow-sync/router/scripts/loot_vendor_diff.py --dump "$D" --export --check
```

`--export` writes `server-loot/<dump stem>-<sha256[:12]>/document.json` and
`source.json` under `wow-sync/databases/`, which `.gitignore` excludes: the
document carries no clock, so a second read of the same dump rewrites identical
bytes and `--check` proves it. A checkout has no dump and no export, which is why
the fixture is committed.

Exit codes: 0 the families agree, 1 a divergence was found, 2 a named refusal
(usage, a missing table or column, an unreadable dump or KB).

## What the expansion means

`ItemType` 0 is an item row; `ItemType` 1 is a reference row whose `Item` names a
`reference_loot_template` entry, and that entry's rows are what the creature
drops. A reference row's `Chance` is the group's share, so the per-item chance is
the creature row's chance divided by the rows in that reference group -- which is
the number the KB's builder computed. The diff therefore reports three chance
families rather than one: `match_row` (the KB's number equals a server row),
`derived_group` (the KB computed it from the group) and `differ`. Folding
`derived_group` into "agree" is the mistake this split exists to prevent.

Fields the KB has no column for are counted, not skipped: `QuestRequired`,
`MinCount`/`MaxCount`, the upstream `Comment`, and the vendor's `maxcount`,
`incrtime` and `ExtendedCost`.

## Measured 2026-12-06, dump `TDB_full_world_forever_2026_10_14.sql`

Sha256 `3357f62451dcdef27123243c83c76a1a2e3251cf730aea01abf2f7f3d776d341`.
`creature_loot_template` 230,893 rows, `reference_loot_template` 9,976,
`npc_vendor` 50,775, `creature` 79,422.

| family | measured |
|---|---|
| server (NPC, item) pairs after expansion | 1,590,324 |
| KB drop pairs | 24,649, of which 24,587 (99.75%) agree |
| server drop pairs the KB does not index | 1,565,737 |
| KB chance equal to a server row | 8,831 |
| KB chance derived from a reference group | 15,696 |
| KB vendor pairs | 12,551, of which 12,065 (96.13%) agree |
| server vendor pairs the KB does not index | 38,349 |

The full table, the per-field counts and the flip card are in
`docs/data-precedence.md`; this recipe only records where the tool lives and how
to run it.

## Recorded absence searches

`--absence` selects every KB item with no `item_sources` row plus the original
273112 claim. It searches the KB source index, every dump table whose name ends
in `_loot_template`, and `npc_vendor`. Each source carries its query, full input
sha256, table row count, per-item matching counts and a named verdict. Zero
matches is not a missing table. This mode does not infer a drop chance, expand
an acquisition join, or search every KB column.

```bash
python3 wow-sync/router/scripts/loot_vendor_diff.py --absence --dump "$D" --kb "$KB" --export --root "$EXPORT_ROOT"
python3 wow-sync/router/scripts/loot_vendor_diff.py --absence --dump "$D" --kb "$KB" --export --check --root "$EXPORT_ROOT"
```

Its keyed directory has an `-absence` suffix; the exported body is the committed
`wow-site/data/absence-search.json` contract. The site reads that data, not this
module's code or the SQL dump. `testing/precedence_gate.py --absence-evidence`
recomputes the recipe and requires every source/query/pin to reach the page.
It refuses by name when the dump or KB is missing. Full promises and limits:
`docs/data-contract.md`.

## Tests

```bash
python3 wow-sync/router/scripts/loot_vendor_diff.py --self-test
python3 wow-sync/router/scripts/loot_vendor_diff.py --replay testing/fixtures/loot-vendor/expected.json
python3 wow-sync/router/scripts/loot_vendor_diff.py --check-bindings
```

The fixture is `testing/fixtures/loot-vendor/`: a `world.sql` with a few rows per
table (a direct item, a reference row pointing at a two-item group, a
quest-required row, a vendor pair with stock), a `kb.sql` of the same NPCs, and an
`expected.json` whose rows were derived by reading those two files, never dumped
from the tool. `--self-test` plants nine defects in a copy of the script -- no
expansion, no `QuestRequired`, no counts, no comment, an exact chance compare, a
grouped chance taken as a copy, a quest-only reference that stops propagating its flag, no vendor stock, an unsorted example list -- and
requires each to turn a check red. `--check-bindings` proves the dump and the KB
are really read by planting one row in each and requiring the pair counts to move
by one.
