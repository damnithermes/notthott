# WowDBDefs — terms

This is the version-controlled copy of the terms. The definitions live in the vendored
Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/wowdbdefs/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names
`wow-leveling/terms/wowdbdefs/LICENSE.md` so a fresh clone can read them.

## Licence

Upstream: https://github.com/wowdev/WoWDBDefs. The licence is composite, and the file
beside this one says which part is which:

- the data under `definitions/` is CC BY-SA 4.0;
- the code is BSD-3-Clause.

What this project reads is the data (table and field definitions), so CC BY-SA 4.0 is the
term that binds the use; the definitions are read at build time, not republished in bulk.

## Changing this

A new definitions commit means re-reading `LICENSE.md` at that commit and replacing the copy
here if the split changed.
