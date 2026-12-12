### Added

- **The Forever dump flip has its index (card #231).** `loot_vendor_diff.py
  --export` now writes `index.json` beside the diff document: every server drop
  pair indexed by item and by NPC — 1,591,542 rows over the 1,590,324 pairs,
  7,778 items and 4,275 creatures the KB never indexed — with the chance drawn
  by its group semantics (a reference group's share over its rows), the KB's
  displaced percentages (1,526 pairs) kept in `stale`, and the quest-only flag,
  the non-1/1 counts, the upstream comments and every `npc_vendor` row's
  `maxcount`/`incrtime`/`ExtendedCost` recorded. Measured on the pinned dump
  (`3357f624…76d341`) on 2026-12-12: `--export --check` rebuilds the index
  byte-identical, and the self-test's 18 checks catch 12 planted defects, three
  of them in the index. `docs/data-precedence.md`'s `source.drop`,
  `source.chance` and `source.vendor` rows now name the index and this card
  instead of the absent t_45b3baa1. The page still draws the KB's rows until
  the read model consumes the index.
