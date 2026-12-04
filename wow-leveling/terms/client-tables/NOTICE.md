# Client tables saved from a local install — terms

This is the version-controlled copy of the terms. The data it governs lives in the
vendored Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/client-tables/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names this file
because a fresh clone has to be able to read the terms without the vendored pull.

`forge build --save-client` (and `forge data build --client-tables`) writes the client's own DB2
tables as CSV here, under `client-tables/<build>/<Table>.csv`, with `source.json` naming the product,
the build, the install folder they were read from, and the sections that could not be decrypted (the
TACT keys are not held, and the rows in those sections are skipped rather than guessed).

## Terms

Blizzard's game data, read from a local World of Warcraft: Forever install. The position is the same
as `wago/` beside it and the credit ledger's client-files row:

- build-time facts only, never a redistribution of client files;
- the rows are the same facts the generated addon tables carry;
- this folder is a cache of a read, gitignored, and the install remains the source of record;
- `source.json` records what could not be read, so a consumer can see the table is incomplete.

## What we take

Only the tables a build asks for, at the build it was installed at. The encrypted-section notes in
`source.json` are the honest record of a partial table: a new client build means a new folder, never
an in-place edit.
