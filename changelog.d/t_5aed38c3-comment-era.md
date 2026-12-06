### Fixed

- **A comment's year now matches its page's timeline.** The Archive's era is a
  window derived from the page's own row (`source_db`, id space), not a year
  written into a template: content the 2004-2006 game shipped speaks from
  2004-2006, content Forever added speaks from 2026, and a row whose origin
  cannot be pinned carries no year. A template that spells a four-digit year is
  refused by name (`era-literal`), and a rendered year outside the page's
  window is refused by `era-window`. The rule and its evidence are in
  `docs/comment-timeline.md`; `site_gates.py`'s `comment-era` case and its four
  canaries hold it.
