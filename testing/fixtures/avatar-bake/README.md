# Fixture: the cast's armour when the client cannot decrypt a page

The `avatar-bake-refuses` case runs the real driver
(`wow-sync/router/scripts/archive_avatars.py`) against this slice, with
`forge-unreadable` as `FORGE`. It exists to reproduce one measured situation
without the 49 GB client: the tables name an armour texture page, the listfile
names its path, and the client copy cannot produce the bytes.

| file | what it is |
|---|---|
| `tables/` | the ten client tables `avatar_look` and `avatar_armour` open, with one coherent human male (model 1, layout 103) |
| `cast-armoured.json` | one member whose look names a chest piece: display `3278`, section 3, material 900, fileDataID `148822` |
| `cast-bare.json` | the same member with no armour in the look — the tables say there is no chest piece, which is not a refusal |
| `listfile.csv` | `148822` with its `item/texturecomponents/` path, so the failure is the client's, not a missing listfile row |
| `forge-unreadable` | a stand-in for `forge` that prints the client's "encoding key … is not in the local storage" and exits 1 |

The numbers are made up but the shape is the real one: `ChrModel` → layout →
section rect, `ItemDisplayInfoMaterialRes` → `TextureFileData` → a fileDataID.
A change to either resolver's table reading shows up here as a red case, which
is the point.
