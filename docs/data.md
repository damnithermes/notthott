# Where the site's data comes from

Two databases and one build directory, and each has one owner. This page says
which file a reader opens, so a change in layout is a change here.

## The knowledge base

`wow-sync/databases/recipes/wow-forever-db/wow_forever.db` is the full database
Polestar builds (items, quests, NPCs, spells, sets, sources). `wow_read.db` in
the same directory is the read model the site serves search from: generated
tables (`r_items`, `r_quests`, `r_npcs`) and the contentless FTS indexes that
join back on `rowid`.

Both are gitignored. `search.default_paths()` resolves them, and `NOTTHOTT_HOME`
moves the whole tree. A site that cannot open either answers a 503, not a
Traceback.

## The client tables

`wow-sync/databases/polestar/data/sources/client-tables/<build>/` holds what was
read off the game client for one build. The site reads it through
`wow-sync/router/scripts/client_items.py` (the documented CLI), never by
importing it.

A build directory is read in one of two shapes, and both are the same table:

| File in `<build>/` | What it is |
|---|---|
| `ItemSparse.csv`, `Item.csv` | the export (a fresh `forge` run) |
| `client_items.sqlite3` | the export, parsed once: `items`, `icon`, `models` and a `meta` table |
| `icons/<fileDataId>.png` | the client art for the icon ids the table records |
| `source.json` | product, build and the exporter's notes |

**The SQLite is the record.** The export CSVs are inputs: after a build has been
cached, the CSVs are pruned to reclaim disk, and the site answers from
`client_items.sqlite3` instead. `meta` keeps the provenance of the export the
cache was built from (`sha256`, `sparse_size`, `stats`), so the cache still says
which export it describes. `client_items.py --cache-build` writes the cache from
the CSVs; `--stats` prints the build, the file that answered and whether that
was `csv` or `cache`.

A directory with neither a CSV nor a usable cache is a named refusal
(`client_table_unavailable`, exit 3), not "the client has no row for this item" —
and never a page that prints the path it looked in.

`testing/site_gates.py`'s `client-block` case asserts the agreement: it builds
the cache from the committed fixture export, deletes the CSVs, renders the item
page, and requires the same client section the export produced, with the reader's
reported file present. `testing/provenance_gate.py` owns the build id: every
place that names a build must name `meta.build`.

## What a page may say about a missing source

A page names the block that is missing and what it is showing instead ("every
number above is the knowledge base's"). It does not print an exception, a
filesystem path, or a diagnosis of this machine: those go to the server log.
