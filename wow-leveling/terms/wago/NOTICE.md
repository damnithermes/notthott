# wago.tools client-table mirror — terms

This is the version-controlled copy of the terms. The data it governs lives in the
vendored Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/wago/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names this file
because a fresh clone has to be able to read the terms without the vendored pull.

wago.tools (https://wago.tools) serves World of Warcraft client tables as CSV exports. `forge data
sources` writes them under `wago/<build>/<Table>.csv` (and `<locale>/` for localized names).

## Terms

wago.tools publishes no licence for the mirror, and none is invented here. The tables are Blizzard's
game data; the terms that bind them are Blizzard's. What this project relies on is use as facts for
interoperability, the same position the credit ledger takes for the client's own files:

- the CSV cache is build-time input only, and no CSV is redistributed;
- `data/forever/` holds facts read from them (ids, names, levels, coordinates, prices);
- the addon ships generated numbers in Lua, never a table export;
- the cache is gitignored and deleted with the checkout.

## What we hold

Only the tables a build reads, at the builds it reads them for. `forge data sources` never re-fetches
a cached file, so the folder is a cache, not a copy of record: deleting it costs a download.

## If terms appear that forbid this use

The cache goes and the build reads the client's tables through `forge gamedata` from a local install
instead; a contributor without a client builds from a data pack. Record the new terms here first, then
make that change — not the other way round.
