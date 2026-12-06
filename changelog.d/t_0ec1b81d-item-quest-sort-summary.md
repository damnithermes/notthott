### Fixed

- **The item page stops printing the KB's malformed quest source prose.**
  `items.source_summary` composes a quest's QuestSort word into its `Quest:`
  segment (287 of 2,138 live quest summaries carry a middle field that is not
  an area — "Legendary", "Blacksmithing", "Shaman"), and the item page drew
  that prose verbatim in two places: the "Where it comes from" block and the
  item card's source line. When a structured quest row carries the real place
  and category, both now omit the KB prose instead of repeating its
  QuestSort word; summaries of other source kinds, and quest summaries with
  no structured row, are kept as the KB wrote them.
  `testing/site_gates.py`'s `quest-zone-membership` fails if the malformed
  Thunderfury summary is rendered anywhere on `/item/19019` alongside the
  structured reward. Closes #106.
