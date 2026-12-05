### Fixed

- **The item page reads the client table where the build keeps it.** Every item
  page said **"The game client's item table could not be read"** and printed the
  absolute path it had tried — `[Errno 2] No such file or directory:
  /home/ian/…/ItemSparse.csv` — to a visitor, on all 19,377 rows. The reader
  opened the export CSV; a cached build ships `client_items.sqlite3` and prunes
  the CSVs, so the block was dead everywhere and the icon fell back to its empty
  state. The block now answers from the cache (quality, item level, icon file
  id, vendor prices), names the file that answered, and a missing table is a
  named refusal rather than page text. `testing/site_gates.py` gains
  `client-block`: no rendered page may carry `Errno`, `No such file`, `.csv`,
  `Traceback` or a `/home/` path, and an item whose build row carries an icon
  must render an `<img>`.
