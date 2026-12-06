### Fixed

- **The search box suggests on every page, not just the front page.** `/static/suggest.js` was attached to the search page's own block and to no other, so the dropdown worked on `/` and was dead on `/item`, `/quest`, `/npc` — every page a visitor actually lands on from a search result. The script is now emitted by the shell whenever it draws the search form, so the box and the script that fills it cannot drift apart again.
