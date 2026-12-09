# Model renders: can the site draw what it describes?

Short answer: yes, from the client install this host already has, using the
rasteriser the avatar pipeline already ships. Two subjects, rendered twice each,
byte-identical, 1.8 s for the pair.

This started as a spike. It renders two things, measures what that cost, and
stops. `lab/models/backfill.py` is the batch that grew out of it: every item
display id the client can draw, once, with provenance on every row.

```
python3 lab/models/spike.py        # exit 0: every subject rendered twice to the same bytes
```

## What it drew

| subject | item / display | M2 file data id | SKIN | textures bound | out | sha256 | bytes |
|---|---|---|---|---|---|---|---|
| Thunderfury, Blessed Blade of the Windseeker | item `19019`, display `30606` | `148234` | `491268` | 6 (slot 4 was empty and was filled from `ItemDisplayInfo.ModelMaterialResourcesID_0` → `148236`) | `out/item-30606.webp` | `5cbf2cf5b809b26e8c252ea7eb07a423053e27d29650122485f464585f90c609` | 13,166 |
| a kobold | creature display `127670` | `124691` | `477655` | 2 (slot 0 filled from `CreatureDisplayInfo.TextureVariationFileDataID_0` → `124693`) | `out/creature-127670.webp` | `07999c87275f847df35a863f7e82a25c9bcf3da2d54372fbfc9c1fa0ffcb14a8` | 54,188 |

Build `1.60.1.71139`, the build `wow-sync/databases/polestar/data/sources/client-tables/`
already pins and the one `source.json` names.

Both names in the first column are read from the client's own `items` table
(`select name from items where id in (38,19019)`), not from recall. The creature
has no name in the client tables this host carries — there is no creature-name
table on disk — so the row names it by display id and the render identifies it:
the candle on the head is a kobold's.

The two renders side by side are what the acceptance criteria ask for: an item
page's subject (the repo's own example page) and a common creature.

## Sources

Every id in a render row comes from this chain, in the order a display id travels
it. `wow-sync/router/recipes/model-geometry.md` § *A non-character model: which
file, which skin, which texture* is the authority for the layout, the byte
offsets and the wowdev citations; this table names the hop and the column, and
nothing here restates the format.

| hop | table.column | carries |
|---|---|---|
| item → display | `items.id` → `models.item_id`, `models.display_id` (`client_items.sqlite3`) | the item's display id |
| display → entry | `ItemDisplayInfo.ID` | the appearance row |
| display → model resource | `ItemDisplayInfo.ModelResourcesID_0` | the M2 resource, or `0` for armour (a texture swap on the body) |
| resource → file | `ModelFileData.ModelResourcesID` → `ModelFileData.FileDataID` | the `.m2` file data id, as a candidate set |
| display → texture | `ItemDisplayInfo.ModelMaterialResourcesID_0` → `TextureFileData.MaterialResourcesID` → `TextureFileData.FileDataID` | the BLP that fills the empty TXID slot |
| creature display → model | `CreatureDisplayInfo.ID` → `CreatureDisplayInfo.ModelID` → `CreatureModelData.ID` → `CreatureModelData.FileDataID` | the creature `.m2` |
| creature display → texture | `CreatureDisplayInfo.TextureVariationFileDataID_0` | the creature's TXID-0 texture |

`backfill.py --check-sources` holds this section to the code in both directions.
A column in `COLUMNS` that the recipe does not name is `sources-undocumented`; a
slot column in the source (`ModelMaterialResourcesID_1`) that `COLUMNS` does not
declare is `sources-unlisted`. Adding a hop is a recipe change first.

The chunk names `SFID` and `TXID` are wowdev's, not ours: the recipe's § *The two
M2 chunks that name other files* gives their byte layout, the reason the scan
starts from the file's last occurrence (a forward search finds a filename string
in the MD21 block first), and the rule that a missing `SFID` is a named gap
rather than a guessed `${basename}0.skin`. A worker changing `sfid_and_txids()`
edits that section.

Only `client_items.sqlite3` ships with the export: it carries the `items`,
`models` and `icon` joins and the build stamp. `ItemDisplayInfo`,
`ModelFileData`, `TextureFileData`, `CreatureDisplayInfo` and
`CreatureModelData` come from `forge gamedata export --table <name>` into
`lab/models/cache/tables/`, which is gitignored like every other client byte.

## Determinism

Two renders per subject in one process, and the whole spike run twice as
separate processes: all four files agree.

- the two PNGs a subject produces hash equal (`png_sha256` in `manifest.json`);
- the two WebPs hash equal (`webp_sha256`);
- a second full `spike.py` invocation produces the same `out_sha256` for both
  subjects — the comparison is against the previous run's manifest, which is
  what rules out a value that is merely stable inside one process.

The encoder is the one place a byte could drift, so it is pinned: lossless WebP
(`lossless=True, method=6, exact=True`). A lossy encoder with an internal
heuristic would make "identical" a claim about the encoder's mood.

## Per render

| | Thunderfury | kobold |
|---|---|---|
| draw (`render_bust.js`, 512 px) | 116.1 / 125.6 ms | 160.7 / 144.4 ms |
| crop, square, resize, encode | 127.8 / 105.5 ms | 173.3 / 175.6 ms |
| **total** | **237.5 ms** | **327.0 ms** |
| bytes | 13,166 | 54,188 |

Both figures are two runs of the same code on the same box (16 threads,
i7-10700), single-threaded per render. They move by ±15 ms between runs; the
bytes do not move at all.

Settings, so the number is reproducible rather than approximate:

- **draw**: 512 px orthographic, no culling, z-buffered, fixed light, camera
  `yaw -75° / pitch 12°` for the sword and `yaw -20° / pitch 8°` for the kobold.
  Framing is the object's own camera-space extent with 6% margin, then clamped to
  `head_fraction` in `[0.2, 0.95]` — `render_bust.js` frames a portrait on a head
  geoset, which no sword and few creatures carry.
- **post**: trim to the alpha bounding box, centre in a square of the long side,
  LANCZOS to 256×256, lossless WebP. No sharpening. No colour adjustment.
- 256 px rather than 128 because 128 loses the sword's break in the blade and the
  kobold's whiskers; both are the identity of the thing being drawn.

Roughly 70 ms of every render is node starting up and parsing the rasteriser
(`node -e ''` is 20–30 ms, requiring the rasteriser is 70 ms). A production run
that drew many models in one process would cut that, so treat 237 ms as an upper
bound, not a floor.

## The renderer, and why this one

`lab/models/render_object.js` is 80 lines and adds framing and texture binding
around `wow-sync/router/scripts/avatars/render_bust.js`. The rasteriser itself is
the existing one, unmodified.

This decision was not reopened. `t_f964acc7` surveyed the vendorable options and
`wow-sync/router/recipes/character-avatars.md` carries the verdict table:

| option | verdict |
|---|---|
| `wowmodelviewer/wowmodelviewer` (GPL-3.0) | cannot run here — Windows-only, Unity viewport, DirectX, no CLI, no headless mode, no wine on this host |
| Blender + `WoWbjectImporter` (GPL-3.0) | stale 2022, WotLK-era M2; these are MD21 / M2 v272 |
| `Miorey/wow-model-viewer` (JS) | no licence |
| in-repo `render_bust.js` | runs headless, deterministic, ~1.1 s per 640 px bust |

The spike inherits the last row. It needed one thing `render_bust.js` did not do:
`draw()` anchors on a head geoset in the 32xx range, which an item never has and
most creatures do not. `render_object.js` measures the model's extent in camera
space instead and frames from that. Everything else — MD21 vertex indirection,
SKIN section handling, the depth test, BLP decode — is the existing code path,
which is also why the item's six texture slots and the kobold's two resolved the
same way a character's would.

Format library: `@wowserhq/format`, resolved from the repo's gitignored
`node_modules` (MIT). `spike.py` finds it in a worktree by walking out to the
primary checkout, so a worker can run this without exporting anything.

## The failure path

`ItemDisplayInfo` has 42,678 rows. Only 3,745 of the 8,582 display ids the
`models` table names carry a model at all: `ModelResourcesID_0 = 0` for the rest.
That is not a bug and not a hole in the data — armour in this era is a texture
swap on the body model, so a chest piece has no M2 of its own and never will.

So the absence is the common case, not the exception, and the spike demonstrates
it on `item 38` (Recruit's Shirt, display `6048`):

```json
{
  "value": null,
  "reason": "not_recorded",
  "source": "ItemDisplayInfo.6048",
  "text": "the build does not carry the model for display 6048 (ItemDisplayInfo.ModelResourcesID_0 = 0)",
  "display_id": 6048,
  "build": "1.60.1.71139"
}
```

That is `wow-site/absence.py`'s own wrapper, produced by importing the engine and
calling `missing("not_recorded", source, text=...)` with the sentence built from
the engine's own `client_fact("model")` wording — the spike quotes the registry
rather than inventing a phrase beside it. No image is written and no page gets a
broken thumbnail: a display id that cannot render produces a named sentence with
a reason code the site's closed set already accepts.

The engine's reason set is `not_recorded | not_computed | no_data |
not_applicable`; "the build has no model for this display id" is `not_recorded`
(a row absent, or the column present and zero), which is what the item cell
already says for a fact the client does not carry.

## The item backfill, measured

One process, `--jobs 12`, into `wow-site/static/render/`, 2026-12-05. The
manifest's `minutes` covers the run from its first display id to the manifest
write; the M2/SKIN/BLP extraction was already warm, so that part is not in it.

| | n |
|---|---|
| display ids walked (distinct `models.display_id`) | 8,582 |
| rendered | 2,772 |
| absent — `no-model` (`ModelResourcesID_0 = 0`: armour, a texture swap) | 4,836 |
| absent — `blank` (model resolved, drew nothing at 512 px) | 590 |
| absent — `no-texture` (material has no BLP this build carries) | 353 |
| absent — `no-file` (file data id names nothing on disk or on wago) | 30 |
| absent — `no-row` (display id missing from `ItemDisplayInfo`) | 1 |
| bytes | 72.0 MB (25.4 KB per render) |
| distinct M2 file data ids among the renders | 720 |
| median draw | 290 ms |

So the item half of the site is 2,772 pictures and 5,810 named absences, and the
absence sentence says which of those two facts it is: `no-model` quotes the
build's own `ModelResourcesID_0 = 0`, `blank` says the model drew nothing rather
than pretending the build has no model, `no-texture` and `no-file` name the file
data id that was missing, and `no-row` says the display id has no row at all.

Two things this run taught:

- **`blank` is not a hole in the data, and it is the class worth a card.** 590
  display ids resolve to an M2 and textures and rasterise to a fully transparent
  frame (`2707`, `3550`, `3727` are three). That is 16% of the 3,746 ids that
  carry a model, so it is the difference between "has a model" and "has a
  picture". Diagnosing them per model (geosets, scale, material chains) is a
  card of its own; this one counts them and names them.
- **Run one backfill at a time.** The raw cache's per-file lock is per process.
  A predecessor's orphan and this session's run overlapped and each renamed the
  other's half-written extraction: 2,008 renders / 9.0 min and 1,506 / 12.24 min
  from those runs, against 2,772 / 3.6 min from a single clean process. Every
  number above is from the clean run.

**Creatures were not run.** 14,210 display ids over 1,019 models, about 77
minutes and 770 MB at 256 px by the spike's measurement. That is an owner
decision with a hosting bill attached, not a default this card takes.

## What a backfill actually costs

The card's premise was 16,875 renders. Measured against the tables, that number
is four things at once, and only one of them is the one that matters:

| counted by | n | at the measured rate | bytes |
|---|---|---|---|
| item rows in `models` | 16,875 | 66.8 min | — |
| distinct item display ids | 8,582 | — | — |
| item display ids with a model | 3,745 | 14.8 min | 49 MB |
| **distinct item model resources** | **954** — 678 with one file, 258 with several, 18 with none | **3.8 min** | — |
| creature display ids (all carry a model) | 14,210 | 77.4 min | 770 MB |
| distinct creature M2 models | 1,019 | 5.6 min | — |

Read the table this way:

- **Items** cost 15 minutes of single-core render time for every item that can
  have a model at all, 3.8 minutes if you key the cache by model — 3,745 display
  ids share 954 M2s, about four items per model, and a shared model differs
  between its displays only by material and texture.
- **Creatures** are the bigger half: 14,210 displays over 1,019 models, 77
  minutes, and 770 MB at 256 px. That is the number to flinch at, not the item
  one.
- **Extraction is one-off and outside the render loop**: 0.25 s per client file
  measured, roughly six files per model set (M2, SKIN, four textures), so about
  24 minutes to pull all 954 item models locally. Fetching the same files from
  `wago.tools` instead costs about 1 s each over the network — 95 minutes — and
  produces byte-identical files: `491268.skin` from wago hashes to
  `4e96b3c77d887296857e8fae735c11a2b532d435b97f9a3977b1f74000509d17`, the same
  hash as the local extract. The fallback source is the same file, not a
  different asset.
- **Table export is noise**: 14,210 rows out of `CreatureDisplayInfo` in 23.7 ms.

These counts are a tool, not a paragraph: `python3 lab/models/census.py` prints
them from the same tables and exits 2 with a named gap if one is missing.

One more thing the counts expose. `ModelFileData` holds 121,133 rows over 73,742
model resources, and 2,756 resources in the whole table own several candidate
files — up to 39 for one. An item's `ModelResourcesID_0` therefore does not name
one file; it names a set. `spike.py` does not take the first or the last of that
set (which is how a render silently draws the wrong object); it fetches the
candidates in file data id order and keeps the one whose magic is `MD20`/`MD21`,
recording the whole candidate list in the manifest. Both subjects here are
one-file resources, so the picker was exercised and not stressed: 258 of the 954
item models are the multi-file kind, and the backfill card is where they get
tested at scale.

So the honest total for items plus creatures keyed by display id is about
**92 minutes of single-core render time and 820 MB**, plus 24 minutes of
one-off extraction on this host. On this box's 16 threads that is under ten
minutes of wall clock, and the work shards trivially — every render is
independent and is a pure function of ids.

The thing that makes the manifest-entry shape work is the split above: a new page
type costs a table name and an id column (`models` for items,
`CreatureDisplayInfo` for creatures), not an asset hunt. The two resolutions in
`spike.py` are 35 lines each and differ only in which table names the M2 and
which one fills texture slot 0.

## The manifest a run leaves behind

One cache serves both pages and every run writes one section per kind, so the
manifest has to survive a run that does not cover the whole kind. Two rules do
that, and both are planted defects in `--self-test`:

- **A run merges into its kind's section; it never replaces it.** The rows it
  did not look at survive. A `--limit` probe, a sweep that died halfway, or a
  named `--display` run therefore cannot delete a finished sweep: an id the run
  *did* derive is replaced by what this run found — absence included, because
  the run's own measurement outranks a stale row — and `run.kept` / `run.covers`
  say how many rows survived and how much of the kind the section now holds.
- **A file no row names is a finding.** `--check-manifest` compares the section
  to the `*.webp` files in the output directory and refuses each orphan by name
  (`orphaned-file: creature-6841.webp has no row in manifest.json`); a run prints
  the same list at the end. The page asks this manifest before it points at the
  model route, so an orphan is a silent 404 rather than a visible one.
- **One display id gets one answer.** A row and an absence for the same id is a
  manifest contradicting itself (`duplicate-row: item:10166 is both a render and
  an absence`), which is what the 2026-12-09 recovery left behind when it rebuilt
  rows from bytes while the old absences stayed. A run that re-derives the id
  keeps one of them.

```
python3 lab/models/backfill.py --self-test
python3 lab/models/backfill.py --check-manifest --out wow-site/static/render
```

An orphan's repair is a full run, which re-derives its provenance. It is never a
row borrowed from a sibling display id: `check_row` refuses a row with no
`m2_fdid`, `texture_fdids` or `renderer`, and inventing those is fabrication.

Measured on this host 2026-12-09, after the manual recovery that rebuilt 1,863
item rows from bytes on disk without provenance: the cache held 12,338 images,
12,331 named by a row, 7 orphaned creature images, 1,863 rows `--check-manifest`
refuses as unprovenanced, and the same 1,863 item ids listed as both a render
and an absence. Those three findings are what a full item run re-derives and
resolves; until it runs, `--check-manifest` is red and says why.

## Licence

The owner ruled on 2026-12-05: **the libre rule governs assets we author, not
Blizzard's artwork presented on a WoW reference site.** Drawing the game's own
model on the game's own item page is the feature. That closes the question; the
mechanism the repo already has closes the distribution question with it.

The rule that matters for this directory:

| origin | served | committed | must carry |
|---|---|---|---|
| `client` | yes, for display | **never** | build id, file data id, attribution line |
| `vendor` | yes | pinned only | version, licence, upstream, hash |
| `human` | yes | yes | author |
| `generated` | **never in a served path** | no | — |

Nothing in `lab/models/` commits a client byte:

- `cache/` (client tables, M2, SKIN, BLP) is gitignored by the **root**
  `.gitignore` — the rule sits beside the icon and avatar rules it copies;
- `out/` (the two WebP renders) is gitignored by the root `.gitignore`'s
  `lab/**/out/`;
- what *is* committed is provenance: `manifest.json` (one row per subject, with
  `origin: client`, the build id, the file data id, the attribution row it
  names, per-file source and size, sha256 of every output, timings) and
  `absence-6048.json`.

A checkout therefore has the recipe and the proof, not the art. Reproduce it with
`python3 lab/models/spike.py` against a client install and the two hashes above
must match.

Attribution for served renders is the repo's existing path
(`ATTRIBUTION.md` / `wow-site/data/credits.json`); a row names the credit it
carries rather than quoting it, and this directory adds no new file for it.

**The class is a gate, not a convention.** `testing/vendor_gate.py` enforces the
table above: `client-art-tracked` refuses a client format or a cached render in
the index (including the `out` render a row names), `client-cache-uncovered`
refuses a checkout where one of the caches stopped being ignored,
`client-row-incomplete` refuses a row with no `origin: client`, build id or file
data id, `client-attribution-missing` refuses one whose credit does not resolve
in a current `credits.json`, and `generated-in-served-path` refuses any tracked
file under `wow-site/static/` that is not authored text. Each one is planted in
the gate's `--self-test`, so the refusals are proven hunting rather than proven
passing.

A backfill adds its provenance manifest path to the gate's `CLIENT_MANIFESTS` in
the same change that ships it; the rows are the same shape as the two here.

## Pointing it somewhere else

Two environment variables move the data source, and nothing else needs one:

- `NOTTHOTT_CLIENT` — the client install (default `~/notthott/wow-client`);
- `FORGE` — the exporter binary (default `forge` on `PATH`), which also reads
  tables and extracts files.

`@wowserhq/format` is resolved from the repo's gitignored `node_modules`, walking
out to the primary checkout when this file is run from a worktree, so a worker
needs no exported environment.

**A host with no client cannot run this, and the fallback does not fix that.**
Resolution needs the tables (`ItemDisplayInfo`, `ModelFileData`,
`CreatureDisplayInfo`, …), and those are exported from the install too. What
`fetch()` covers is a *partial* install: when the tables resolve a file the local
storage does not carry, it requests
`wago.tools/api/casc/<fdid>?build=<build>` and records
`"source": "wago.tools"` for that file instead of `"local"`. That path was
measured rather than assumed — `491268.skin` fetched from wago hashes identically
to the local extract (`4e96b3c7…`), so the fallback serves the same bytes.

Making this runnable on a client-less host means shipping the five exported
tables as a pinned, hashed cache — a decision for the backfill card, not this
spike.

## What this does not establish

- **Animation, poses and effects are not drawn.** The render is the bind-pose
  mesh with its textures. Thunderfury's lightning is a particle effect the client
  emits; this image has none of it, and none of the creature's idle pose.
- **Weapons are sheathed-vs-held ambiguous.** Both renders use the model as
  stored. A weapon on a page probably wants a held angle; that is taste, and this
  spike did not pick one.
- **54 KB per creature render is lossy-free but not small.** 770 MB for the
  creature half is a hosting decision nobody has made yet; q90 lossy or 128 px
  would cut it several-fold and change the determinism story (the encoder would
  need pinning per version).
- **The two subjects are not a random sample.** One weapon (the site's own
  example), one creature. A 3,745-item backfill will hit models that render
  badly — bad geosets, missing textures, odd scales — and the absence path
  currently catches only "no model at all", not "model that draws as a grey
  blob". Counting that class needs the backfill to run and report, which is the
  next card's job if the owner wants one.
