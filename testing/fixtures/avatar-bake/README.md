# Fixture: the cast's armour, refused and drawn

Two cases in `testing/site_gates.py` run the real driver
(`wow-sync/router/scripts/archive_avatars.py`) against this slice, without the
49 GB client:

* `avatar-bake-refuses` uses `forge-unreadable`. The tables name an armour
  texture page, the listfile names its path, and the client copy cannot produce
  the bytes — so the bake must refuse the member instead of drawing a bare bust.
* `avatar-bake-renders` uses `forge-drawable` and `node-stub/`. The pages
  extract, the member resolves, and the driver must hand two jobs to the
  renderer, record both names and the armour it drew, and pass `--verify`
  (issue #112: the removal loop used to index a report line that only exists
  after rendering, killing the run on the first drawable member).

| file | what it is |
|---|---|
| `tables/` | the ten client tables `avatar_look` and `avatar_armour` open, with one coherent human male (model 1, layout 103) |
| `cast-armoured.json` | one member whose look names a chest piece: display `3278`, section 3, material 900, fileDataID `148822` |
| `cast-bare.json` | the same member with no armour in the look — the tables say there is no chest piece, which is not a refusal |
| `cast-drawable.json` | the same member again, used where the pages do resolve: it renders, and its armour is in the report |
| `listfile.csv` | the item page (`148822`), the skin page (`148823`) and the M2 (`148900`) with the client's own paths |
| `forge-unreadable` | a stand-in for `forge` that prints the client's "encoding key … is not in the local storage" and exits 1 |
| `forge-drawable` | a stand-in for `forge` that writes the bytes asked for; placeholders shaped only enough for `Client.extract` and `Client.sfid`, since a gate cannot carry the client |
| `node-stub/node` | a stand-in for `node` running `render_batch.js`: reads the manifest and writes a placeholder PNG to every `out`, so the case proves the driver's report, not pixels |

The numbers are made up but the shape is the real one: `ChrModel` → layout →
section rect, `ItemDisplayInfoMaterialRes` → `TextureFileData` → a fileDataID,
and `ChrCustomizationMaterial` → `TextureFileData` → the skin page. A change to
either resolver's table reading shows up here as a red case, which is the point.
