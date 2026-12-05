### Fixed

- **An item's description is drawn on its page.** `items.description` is
  populated on 4,875 live rows and the item branch of `wow-site/view.py` read
  none of them: `/item/232454` printed "Emblem of the Wild Gods" and nothing
  about the Shadowtooth Emissary or the Rune Broker. The page now draws the
  row's own text as a `Description` prose block, escaped, with a trailing CRLF
  stripped, and a row whose description is empty draws no block — no class of
  item is suppressed. `testing/site_gates.py`'s `item-description` case proves
  the plain, markup and CRLF shapes on a copy of the fixture, an item with no
  description, every described row of the live build (4,875 of 4,875) and the
  route the finding used; its canary removes the block from the view and
  requires the case red. Found by `t_785beff5`
  (`docs/qa/2026-12-05-v0.9.md`, finding 11).
