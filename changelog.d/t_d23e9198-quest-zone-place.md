### Fixed

- **A quest's Zone column shows its place, not its QuestSort word.** `r_quests.zone`
  is a QuestSort: an area for 3,260 of 4,243 live quests and a category
  ("Legendary", "Warlock", "Seasonal") for 983, which the quest header and the
  item page's "Rewarded by" table drew as a where. The read model now carries the
  KB's `start_where`/`end_where` and `r_zones` (the map tables' own area names),
  so `/quest/7787` reads `Level 60 · requires 60 · Silithus · Category: Legendary
  · Both` and the reward row prints Silithus under Zone with the sort word in a
  Category column. `testing/site_gates.py`'s `quest-zone-membership` fails on any
  value drawn under a Zone heading that is not a member of `r_zones`.
