### Fixed

- **The roadmap and the capability matrix now name every surface the 1.0 bar
  names.** `docs/roadmap.md` gains "where this NPC stands, on the map" under
  know-where-you-are, and `wow-site/CAPABILITIES.md` carries its row with the
  `npc-map-page` schema and `/npc/{id}/map` route `docs/design-system.md`
  already fixes, parked under the open card `t_0396ed2d`. `/roadmap` and `/gaps`
  draw the row, so the NPC-map surface is visible on both pages instead of
  existing only in the design document.
- **The repair-cost row names a card that is still open.** `t_771213be` shipped
  the rest of the item page and the matrix went stale behind it: the row pointed
  at a done card, and `testing/roadmap_gate.py --check-board` refused the
  projection for it. The row now names `t_91222e2b`, the split card that carries
  the missing per-item durability, so the board half of the gate passes with the
  row still honest about what cannot be computed.
