# recipe: a character bust, headless, from our client — what works and where it stops

> **Before changing anything here, read
> [`model-geometry.md`](model-geometry.md).** It documents the M2/`.skin` layout,
> the full geoset-group table (including `1703` = Death Knight eye glow and `19xx`
> = undead bones/jaw), how customization choices resolve to geometry and pixels,
> how the body page is composited from per-section layers, and which blend and
> combiner modes make a material look flat or glowing. Every one of those has cost
> a debugging round in this repo; do not re-derive them from a render.

Answer to the spike: **the mechanics work headless, the pixels do not.** A 640 px
bust renders in about a second with no GUI, but what comes out is every
customisation geoset stacked on one head with a single body atlas, not a face.
The wall is named at the bottom. Do not run this at scale until it is crossed.

## Verdict on the renderers

| option | verdict |
|---|---|
| `wowmodelviewer/wowmodelviewer` (GPL-3.0) | **cannot run here.** Upstream README: Windows 10/11 x64 only, viewport is Unity with a DirectX 11/12 renderer, installed per-user, driven by menus (File > Load World of Warcraft, Character menu, Screenshot). No CLI, no headless mode. No `wine` on this host either, so not even a Wine + Xvfb detour. |
| Blender + `ThatAsherGuy/WoWbjectImporter` (GPL-3.0) | not attempted: stale 2022, WotLK-era M2. These models are MD21 / M2 v272, which that importer predates. |
| `Miorey/wow-model-viewer` (JS) | **no licence**, not used, not vendored. |
| in-repo software rasteriser (`wow-sync/router/scripts/avatars/render_bust.js`) | runs headless, deterministic, ~1.1 s per 640 px bust. Incomplete: one texture per render, all geosets drawn. |

## Commands (the path that runs today)

```bash
cd ~/notthott
export FORGE=wow-leveling/router/polestar/polestar/rust/target/release/forge
export DEFS=wow-leveling/router/polestar/polestar/data/sources/wowdbdefs

# 1. the three files one look needs (0.3-0.8 s each, most of it opening the client)
$FORGE gamedata file --wow wow-client --fdid 1011653 --out raw/1011653.m2   --defs $DEFS
$FORGE gamedata file --wow wow-client --fdid 1012983 --out raw/1012983.skin --defs $DEFS
$FORGE gamedata file --wow wow-client --fdid 1466454 --out raw/1466454.blp  --defs $DEFS

# 2. one bust, 640 px, transparent background
node wow-sync/router/scripts/avatars/render_bust.js \
  --m2 raw/1011653.m2 --skin raw/1012983.skin --atlas raw/1466454.blp \
  --out bust.png --size 640 --tint 6E5B43

# or, for many looks, the batch driver the cast exporter already uses
node wow-sync/router/scripts/avatars/render_batch.js --manifest jobs.json
```

The skin fileDataID is not guessed: read it from the model's own `SFID` chunk
(`archive_avatars.sfid_of`). The `_hd00.skin` filename in the listfile is stale
often enough to matter.

## Assets for one human male (build 1.60.1.71139)

| asset | fdid | bytes |
|---|---|---|
| `character/human/male/humanmale_hd.m2` | 1011653 | 29.7 MB |
| LOD0 skin, from SFID | 1012983 | 532 KB |
| body atlas `humanmale_hd_skin_color_1.blp` | 1466454 | 351 KB |
| face upper (needed, not yet composited) `humanmalefaceupper00_00_hd.blp` | 1027494 | 176 KB |
| scalp hair texture `scalpupperhair00_00_hd.blp` | 1043094 | 351 KB |

Human male ships **1507 BLPs** in the listfile; a character is not one mesh with
one atlas.

## Measured cost (16-thread host, warm page cache)

| what | number |
|---|---|
| cold, two characters at 640 px, extraction included | **4.62 s wall** |
| of which forge extraction | 0.80 s + 0.81 s |
| of which rasterising | 1.11 s per bust |
| of which path/listfile scan + startup | ~0.8 s |
| warm (raw cache present), two characters | **2.93 s wall**, 1.08 s per bust |
| one 640 px RGBA PNG | 220-244 KB |
| determinism | same sha256 across cold and warm runs, and across two separate raw caches |

Extrapolated: a hundred cast members over 16 base models is a low-minute cold
build, seconds warm. Cost is not the problem.

## The trap, and the wall

**Trap.** An HD character M2 contains *every* customisation variant as its own
geoset: 27 body/head geosets here (hair styles, beards, moustaches, sideburns,
brows, ear shapes) plus ~85 armour shells. `render_bust.js` draws all of them from
one atlas. The result is a pile of every haircut at once, with no face: the head
is a shell whose front opening is covered by a face *texture layer*, not by the
geometry the atlas is sampled with. The committed 44 px cast cache is exactly
this (`databases/comment-avatars-untextured-20261204/`).

**The selection data is not missing.** It is in the client's own tables, and
`forge gamedata export` reads them:

```bash
for t in ChrCustomizationOption ChrCustomizationChoice ChrCustomizationElement \
         ChrCustomizationGeoset ChrModel; do
  $FORGE gamedata export --table $t --wow wow-client --defs $DEFS --out $t.csv
done
```

- `ChrModelID = 2 * (ChrRaces.ID - 1) + 1` for male, `+ 2` for female. Human male
  is ChrModel 1; orc 3/4; dwarf 5/6; night elf 7/8; undead 9/10; tauren 11/12.
- `ChrCustomizationOption` (per model: Skin Colour, Face, Hair Style, Facial
  Hair, Eyebrows, Ears, Face Shape ...) → `ChrCustomizationChoice` (one per
  variant) → `ChrCustomizationElement.ChrCustomizationGeosetID` →
  `ChrCustomizationGeoset` (`GeosetType`, `GeosetID`).
- Real geoset id in the M2 = `GeosetType * 100 + GeosetID` (type 0 stays as is).
  Human male: hair styles 2..17, beards type 1/2/3 → 1xx/2xx/3xx, brows 34xx,
  ears 7xx, face shape 32xx. Verified against per-geoset renders.

**The wall.** Even with the right geosets selected (one hair, one beard, brows,
ears), the head still has no face. The face is a *texture layer stack* on the
head geometry: `humanmalefaceupper*`, `humanmalefacelower*`, the atlas, plus eye
and hair textures — each batch has its own texture and its own layer, and the
model carries a second UV channel for them. `render_bust.js` binds one atlas for
the whole mesh and ignores UV2, so the face plane samples the wrong pixels. The
same is true of hair: every hair geoset has its own `scalpupperhair*` BLP.

## What "done" needs (scoped, not a spike)

1. Parse `TXID` from the M2 (texture fileDataIDs); `@wowserhq/format` 0.28.0 does
   not expose it - 44 ids, offset table at the end of the MD21 payload.
2. Bind a texture per batch (`skin.batches[i].textures`) instead of one atlas.
3. Composite layers in batch order with `UV2` where the layer wants it, alpha
   test where the texture has alpha.
4. Select geosets from the `ChrCustomization*` tables (mapping above).
5. Then framing, which already works: `bustFrame` finds the shoulder line from the
   body's width profile, with the `HUNCHED` set for orc/troll/tauren.

That is a renderer, not a recipe. Estimate: a day for the texture/batch path,
another for customisation selection and armour; WMV's own source (GPL-3.0) shows
the batch/layer semantics and is licence-compatible reference reading.

## Licence posture

Unchanged: Blizzard art is display-only. Everything extracted sits under the
gitignored client-table root; renders sit in a gitignored cache; nothing is
committed, goldened or vendored. `testing/vendor_gate.py` fails the build if a
`.blp` or extracted PNG enters version control.
