### Added

- The `/search` box suggests as you type. `GET /suggest?q=` answers JSON rows
  from the same read-model document `/search` renders — at most 8, one per kind,
  ranked exact name, then prefix, then a contains match, with kind order in
  `SEARCH_KIND_LABELS` breaking ties — so a suggestion is always a page the site
  answers. `wow-site/static/suggest.js` draws the list after 120 ms of debounce,
  moves the highlight with the arrow keys, opens the highlighted entity on
  Enter and closes on Escape. No index ships to the browser, and a form with no
  script is unchanged: an unmatched line still lands on `/search`'s "No
  results". `site_gates.py`'s `search-suggest` case holds the route, its ranking
  and its ids against the read model; the self-test plants a missing route, a
  flattened ranking and an id the model does not hold.
