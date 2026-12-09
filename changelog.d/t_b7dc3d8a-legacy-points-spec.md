### Added

- **The dump's `legacy` section is documented, with direct-vs-derived labels.** `DUMP-FORMAT.md`
  now says what the section carries: `currencies[].available` is the client's own unspent balance
  (`C_Traits.GetTreeCurrencyInfo` · `quantity`), `spent` is the client's counter when present and
  otherwise `Σ nodes[].rank` (exact — client `TraitCost` prices every rank at 1 Legacy Point), and
  earned is derived, never reported. The Legacy config is named by tree id (1187/1188/1189), not
  by `Enum.TraitConfigType`, and the section's absent-vs-zero rule is stated with the rest.
- **`STATE-CONTRACT.md` records that no Legacy file is exported yet** and fixes the labels any
  future one must carry, so a balance cannot arrive computed from `level`, node counts, or a
  guide.
- **Evidence.** Tree/currency/cost joins read from the installed client's own tables
  (`forge gamedata export TraitTree|TraitTreeXTraitCurrency|TraitCost|TraitCurrencySource`,
  1.60.1.71139); the emitted key set read from `Sections/Legacy.lua` and `TraitTree.lua`. The
  live `GetTreeCurrencyInfo` field shape is pinned by the in-game probe attached to card
  t_b7dc3d8a; the docs claim only what the addon reads and what the client tables prove.
