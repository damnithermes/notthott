### Changed

- **A source table is drawn only when its row count earns one.** On the item
  page a lone drop, vendor, quest, object, container or crafted row is stated as
  a sentence — "Brontus drops it, at level 27, in The Barrens, rare elite, at up
  to 1.282% of kills." — instead of a heading and five columns over one body
  row. Two or more rows still draw the table unchanged, zero rows keep the
  existing unverified notice, and `testing/site_gates.py`'s `item-sources` case
  asserts all three shapes, with a planted `one-row-source` defect in
  `--self-test`.
