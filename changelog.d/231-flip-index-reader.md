### Added

- **The item and NPC pages draw the Forever dump's flip rows (card #231, the
  reader for #459's index).** `wow-site` reads the flip `index.json` when
  `NOTTHOTT_FLIP_INDEX` names it — the index itself or the export directory
  beside it: the pages draw the dump's drop and vendor pairs, the server's
  chance on each row (a grouped reference row at its derived share), the
  knowledge base's displaced percentages kept in `stale` and quoted beside the
  count as stale rather than drawn, and the rows the KB never indexed — while
  the KB's own rows stand wherever the dump holds no pair, and a KB-only pair
  is drawn rather than dropped. Every flip row is attributed to the
  `forever dump` dataset with the dump's file and sha256, the NPC page's loot
  and vendor lists are split into one labelled section per dataset, and the
  drops-coverage notice names which index drew which rows. Unset, absent or
  malformed, the index the pages draw the knowledge base's rows exactly as
  before. The fixture carries a committed slice of the index
  (`testing/fixtures/chat-read-model/flip-index.json`), two frozen pages
  (`flip-item-13349.html`, `flip-npc-99.html`) and a canary that goes red when
  the reader is blinded. Scheduling the export and pointing a production host
  at it remains the separate card it was.
