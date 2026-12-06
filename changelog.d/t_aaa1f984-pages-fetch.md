### Added

- **`fetch_pages.py` obtains a client page the install never downloaded.** A
  fileDataID the local storage answers `encoding key … is not in the local
  storage` for used to be unobtainable from the tree: `forge gamedata file`
  reads what is there and nothing fetched what was not. The new script reads the
  install's own `.build.info`, config hashes, root, encoding file and local
  indexes, finds the archive the CDN index names for that encoding key, fetches
  the byte range, and accepts the page only when it is BLTE, every chunk decodes
  to its declared size, and the decoded MD5 equals the root's content key.
  Verified pages are appended to a private `data.NNN` archive and the bucket
  index; anything else is a named refusal and the install is untouched. A page
  already in the local cache is never re-fetched, and with no network the run
  exits with a named gap instead of half-writing. `--self-test` proves the fetch
  path, idempotence, the corrupt-page refusal and the absent hard-coded host
  against a fixture CDN with no network and no client install. Measured on this
  host: display 35618's five `plate_raidpaladin_c_01` pages (152202, 161795,
  161796, 164480, 164481) all fetch and `forge gamedata file` returns BLP2 bytes
  for each; a second run reports all five present and fetches nothing.
- The avatar bake's refusal message now names `fetch_pages.py` instead of
  saying the client cannot draw a page the client simply does not hold locally.
