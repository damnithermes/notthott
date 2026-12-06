### Added

- `wow-sync/router/scripts/loot_vendor_diff.py` reads the Forever world dump's `creature_loot_template`, `reference_loot_template`, `npc_vendor` and `creature` tables, expands reference drops, and diffs them against the KB's `item_sources` per field and per family, carrying `QuestRequired`, `MinCount`/`MaxCount` and the upstream `Comment`. Its `--self-test` plants eight defects, its fixture runs the expansion in CI without the 600 MB dump, and `--export` writes a clock-free keyed document.
- `docs/data-precedence.md` carries the measured drop, chance and vendor-stock diff, including the finding that the KB's drop chance is derived from a reference group rather than copied from a server row.
