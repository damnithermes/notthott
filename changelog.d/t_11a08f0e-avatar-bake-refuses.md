### Fixed

- The avatar bake refuses a cast member whose look names armour this client
  cannot draw, instead of writing a bust of a plate-wearing warrior in bare
  skin. No PNG is written, an earlier render under that id is removed from the
  cache, and the run records the member with the display id and the texture
  pages that failed in `wow-sync/router/data/comment-avatars.json` (committed;
  the renders are not). Refused members draw the site's class-coloured disc,
  which is the cold-cache branch that already existed. `archive_avatars.py
  --verify` runs as the last step of every bake and fails on a PNG written for a
  member whose armour did not resolve, on a PNG with no report line, and on a
  refused member's PNG still in the cache, so the 200 undressed renders that
  shipped on 2026-12-04 cannot be produced again. Measured on the pinned client:
  all 100 members refused, 295 of 300 named slots with no complete set of pages.
