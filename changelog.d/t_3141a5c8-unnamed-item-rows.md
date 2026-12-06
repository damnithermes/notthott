### Fixed

- **An item row the read model holds is a page, even when it has no name.** The
  item route used to answer 404 for the 7,500 live rows the client tables never
  named, which read as "no such item". It now draws the id as the heading, the
  absence registry's own line (`Name not recorded in this build: the client
  tables carry no name for item <id>.`), and the facts the row does carry
  (`item_class`, `subclass`, `quality`, `sell_price_copper`); `testing/site_gates.py`
  proves it with the `item-unnamed` case and its planted-defect canary.
- **A `/timeline` row links an item page only when the page answers.** The served
  set is now the page's own existence test over `r_items` and the knowledge base
  (`search.item_pages`), so an id in neither table is drawn as text carrying its
  reason instead of a link to a 404 — the four live ids 253400, 254380, 257029
  and 257127 among them. `link_gate.py --live` reports 54 linked rows and 4
  named absences, and the `timeline-item-links` case links the same row once the
  model holds it.
