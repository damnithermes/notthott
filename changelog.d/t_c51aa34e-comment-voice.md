### Added

- **The Archive now sounds like players, not like a writer.** The item comments
  were 27 well-formed epigrams: *"The effect is the whole item. The rest is a
  handle for the effect."* A WoW player has never typed either clause. The
  voice layer is vendored from
  [mod-ollama-chat](https://github.com/DustinHendrickson/mod-ollama-chat)
  (GPL-3.0, kept under `wow-site/voice/upstream/` with its licence and an
  attribution row) and rewritten for written comments: `voice/registers.json`
  keeps what each class notices and drops the in-world diction,
  `voice/lexicon.json` carries the vernacular per class and level band, and its
  `evidence` table is counted rather than written — `voice/baseline/extract.py`
  reads the two Wowhead comment lists for item 19019 (432 retail, 297 Classic,
  route and counting rule in `voice/baseline/README.md`) and records how many
  comments contain each word; the 15 words neither list attests carry the
  upstream corpus they came from instead of an invented count. The
  27 item templates were rewritten against it, and `comments.py` now draws
  three different classes on a page where the roster can supply them and
  prefers a class-voiced line. The new `comment-voice` gate fails a comment
  with no vernacular token for its own class and level band, an essay tell
  (`handle for`, `the rest is`, a semicolon, an em dash), a comment over 240
  characters, or a page with no comment under 60; its canary plants the owner's
  essay line and requires red.
