# How a character model is put together

Reference for anyone changing `wow-sync/router/scripts/avatars/`. Every claim here
comes from the community format documentation or from this build's own tables, and
each section says which. If something below is wrong for this client, fix it here
rather than re-deriving it in a script.

Primary sources:

- [wowdev.wiki M2](https://wowdev.wiki/M2) — the model file: header, vertices,
  textures, texture units, bones.
- [wowdev.wiki M2/.skin](https://wowdev.wiki/M2/.skin) — submeshes, batches,
  indices. This is where "geoset" actually lives.
- [wowdev.wiki Character Customization](https://wowdev.wiki/Character_Customization)
  — geoset groups, the DB2 chain, texture layers. **The geoset table below is
  copied from this page.**
- [wowdev.wiki M2/Rendering](https://wowdev.wiki/M2/Rendering) — blend modes,
  combiners, lighting and fog mode side effects.
- Local `WoWDBDefs` (`wow-leveling/router/polestar/polestar/data/sources/wowdbdefs`)
  — the authoritative column layout for every table named below.

## The files

A character is an `.m2` plus one or more `.skin` files (one per LOD/view; view 0
is what we render). Vertices, bones, textures and materials live in the `.m2`;
**the triangles do not**. Each `.skin` holds:

```
M2SkinProfile
  vertices[]   // indices into the M2's global vertex list
  indices[]    // indices into the skin's own local vertex list
  bones[]      // 4 bone indices per vertex
  submeshes[]  // M2SkinSection — the geosets
  batches[]    // M2Batch — the texture units
```

`M2SkinSection.skinSectionId` **is the geoset id** the customization tables name.
The rest of the section is `indexStart` / `indexCount` — a window into the shared
index buffer.

> Two consequences that have each cost a bug in this repo. A geoset id is **not
> unique among sections**: one hairstyle can be several sections sharing an id and
> differing in index range and texture slot, so sections must be keyed by position,
> never by id. And a batch owns an **index range of one section**, not a whole
> geoset; drawing a batch across the geoset paints one part with another's
> texture.

## Geoset groups

The id is `<group><nn>`: the group is the first two digits, the variant the last
two. `ChrCustomizationGeoset` stores them split as `GeosetType` (group) and
`GeosetID` (variant), and the code recomposes `type * 100 + id`. Copied from
wowdev's Character Customization page:

```
0000: Skin

00**: Headᵛ / Hair: {1-21: various hairstyles}
01**: Beardᵛ / Facial1: {1-8: varies} (usually beard, but not always)
02**: Sideburnsᵛ / Facial2: {1: none (DNE), 2-6: varies}
03**: Moustacheᵛ / Facial3: {1: none (DNE), 2-11: varies}
04**: Glovesᵛ: {1-4}
05**: Bootsᵛ: {1-5}
06**: Shirtᵛ Tail (Draenei Female)ᵘ
07**: Earsᵛ: {1: none (DNE), 2: ears}
08**: Wristbands / Sleevesᵛ: {1: none (DNE), 2: normal, 3: ruffled}
09**: Legsᵛ (Kneepads / Legcuffs): {1: none (DNE), 2: long, 3: short}
10**: Shirt Doubletᵛ (Chest): {1: none (DNE), 2: unknown}
11**: Pant Doubletᵛ: {1: regular, 2: short skirt, 4: armored pants}
12**: Tabardᵛ: {1: none (DNE), 2: tabard}
13**: Robeᵛ (Trousers): {1: legs, 2: dress}
14**: DH/Pandaren female Loinclothᵛ
15**: Capeᵛ: {1-10: various cloak styles}
16**: Facial Jewelryᵛ (nose/earrings)
17**: Eye Effectsᵛ: {1: none (DNE), 2: racial eyeglow, 3: DK eyeglow}
18**: Beltᵛ / bellypack: {1: none, 2: bulky belt, 3: Monk Belt}
19**: Skinᵛ (Bone/Tail) — in Legion this group also holds the Undead bones
20**: Toesᵛ: {1: none, 2: feet}
21**: Skullᵛ
22**: Torsoᵛ: {1: regular, 2: armored torso}
23**: Handsᵛ (attachments)
24**: Head attachments (horns)
25**: Facewearᵛ (blindfolds, runes)
26**: Shouldersᵛ
27**: Helmᵛ
28**: Arm Upperᵛ
32**: Head Swapᵛ (9.0.1+)
33**: Eyesᵛ (9.0.1+)
34**: Eyebrowsᵛ (9.0.1+)
40**: Misc Featureᵛ: Chins (Goblins) / Tusks (Trolls/Orcs)
51**: Eye glow, all races (10.1.5+)
```

A "DNE" variant is a legal choice that exists so the group can be **empty**: the
table still references it, but no section carries that id. Selecting it is how the
game says "hide everything in this group".

**Death Knight eyes are `1703`.** That is the whole rule — no name matching, no
guess. `1702` is the racial glow that night elves and undead legitimately have.
Anything of the form `17xx` where `xx != 2` is not a look this project wants.

**The undead jaw is not in a jaw group.** `Jaw Features` maps through type-1 ids
(`01xx`, "Beard/Facial1") plus a type-2 id, which is why every one of the ten jaw
choices renders a mouth without a mandible. Undead bones and the mandible itself
belong to group `19xx` per the table above. If an undead renders jawless, look
there before touching the jaw option.

## A non-character model: which file, which skin, which texture

A character arrives with a `ChrModel` row naming its `.m2`. An item or a
creature does not: the display entry names a **model resource**, and a second
table turns that resource into file data ids. Every hop below is a column in
this build's own tables; `lab/models/backfill.py --check-sources` refuses a
column this section does not name, so a new hop is a change here first.

```
item        items.id                -> models.item_id -> models.display_id     (client_items.sqlite3)
            display_id              -> ItemDisplayInfo.ID
            ItemDisplayInfo.ModelResourcesID_0
                                    -> ModelFileData.ModelResourcesID -> ModelFileData.FileDataID   (the .m2)
            ItemDisplayInfo.ModelMaterialResourcesID_0
                                    -> TextureFileData.MaterialResourcesID -> TextureFileData.FileDataID

creature    display_id              -> CreatureDisplayInfo.ID
            CreatureDisplayInfo.ModelID
                                    -> CreatureModelData.ID -> CreatureModelData.FileDataID         (the .m2)
            CreatureDisplayInfo.TextureVariationFileDataID_0
                                    -> that file's own id, fed to the .m2's empty TXID slot
```

Three things this chain does that the character path does not:

- **`ModelResourcesID_0 = 0` is the armour case, not a bug.** Armour in this era
  is a texture page composited onto the body model (see *Adding gear* above), so
  a chest piece has no `.m2` of its own. Of the 8,582 item display ids the `models`
  table names, 3,745 carry a model; the other 4,837 are that case.
- **A model resource names a set of files, not one file.** `ModelFileData` holds
  121,133 rows over 73,742 resources and 2,756 resources own several candidates
  (up to 39). Take the candidate whose own first four bytes are `MD20`/`MD21`;
  never the first or the last row, which is how a render silently draws the wrong
  object.
- **A material names a set of textures, not one.** `TextureFileData` holds
  several rows for 2,641 of the item materials (up to four each). Read the whole
  set in file-data-id order and record every candidate; the empty TXID slot takes
  the first, and the row's provenance names the rest.

### The two M2 chunks that name other files

The `.m2` is a 4-byte magic (`MD20`, or `MD21` for modern files) followed by
chunks of `id[4] + size[4] + data[size]`. Two chunks matter here, and both are
wowdev's names, not ours:

- **`SFID`** — `uint32_t skinFileDataIDs[header.nViews]` plus the LOD skins
  (wowdev.wiki M2 §SFID). `SFID[0]` is the view-0 skin, and view 0 is what we
  render, so the scan takes the first `uint32` after the 8-byte header. Before
  Legion the skin was found by filename (`${basename}${view}.skin`); this build
  is 1.60.1.71139, so the chunk is present and the filename rule does not apply.
- **`TXID`** — an array of `{ uint32 fileDataID }`, one per texture slot, that
  replaces in-file texture filenames (wowdev.wiki M2 §TXID). A slot whose value
  is `0` is filled at load time by the display entry — that is what
  `ModelMaterialResourcesID_0` / `TextureVariationFileDataID_0` above are for.

> `?snex`-style tail search warning: these chunks sit at the *end* of the file
> (after the MD21 sub-chunk block), so a search from the front finds a string in
> an embedded filename first. Search from the last occurrence, as
> `sfid_and_txids()` does, and treat a missing `SFID` as a named gap rather than
> falling back to a guessed filename.

### Reading the tables

`client_items.sqlite3` beside the export carries only the display join
(`items`, `models`, `icon`) and the meta build; it does **not** carry
`ItemDisplayInfo` or `ModelFileData`. Those come from
`forge gamedata export --table <name>` into the same build directory, and a
worker who needs one more table exports it there rather than reading the CASC at
render time.

## How a customization choice becomes geometry and pixels

```
ChrCustomizationOption  (one slot: "Hair Style", "Eyes", "Jaw Features", …)
  └─ ChrCustomizationChoice        (the individual looks, ordered by UiOrderIndex)
       ├─ ChrCustomizationElement.ChrCustomizationGeosetID   → geometry
       ├─ ChrCustomizationElement.ChrCustomizationMaterialID → pixels
       └─ ChrCustomizationChoice.ChrCustomizationReqID       → who may pick it
```

- `ChrCustomizationGeoset` rows carry `GeosetType` / `GeosetID`; recompose to the
  id above.
- A choice with **no geoset rows is material-only** — it recolours or retextures
  geometry that is already there. `Eye Style` is exactly this on several models,
  which is why selecting it adds no geometry: the eyeballs are drawn regardless and
  their pixels come from the material.
- **`ChrCustomizationReq` gates a choice by class, race, achievement or quest.**
  This is how Death Knight eyes exist in the table without a Death Knight class in
  the game we are rendering: the choice is gated, not named. A choice whose
  requirement names a class or race outside WoW: Forever must never be selected.
  `ChrCustomizationReq` is **not** in the default export set — export it before
  filtering on it, or the filter silently passes everything.

## Textures: one page per layer, composited

The body is not one texture. `ChrModel.CharComponentTextureLayoutID` names a
layout (`CharComponentTextureLayouts` + `CharComponentTextureSections`) that
divides the body page into labelled rects. The section numbering is the same
numbering as the armour components:

```
0 armUpper   1 armLower   2 hands   3 torsoUpper
4 torsoLower 5 legsUpper  6 legsLower 7 feet
```

Each customization or item contributes a page that is composited **into the rect
its section names**, on top of the skin page. `ChrModelTextureLayer` describes the
blend for each layer; `ChrModelTextureTarget` lists the valid targets (the eye page
arrives on target 25). Get the rect from the layout table — never hard-code pixel
coordinates from a screenshot.

This is also the whole armour story: `ItemDisplayInfo` →
`ItemDisplayInfoMaterialRes` (`ComponentSection` = the section above,
`MaterialResourcesID`) → `TextureFileData` → the component `.blp`. The geometry is
already in the M2 (`04xx` gloves, `05xx` boots, `08xx` sleeves, `09xx` legs,
`10xx` chest, `11xx` pants, `13xx` robe); the pages are what make it look like
clothing. **A geoset with no page bound renders as skin-coloured mesh**, which
reads as nudity, not as armour.

## Eyes and eyelids: the resting pose is a bone, not a constant

wowdev's key-bone list names them outright:

```
285 EXP_L1_Eye1      286 EXP_R1_Eye1
287 EXP_L1_EyeLid1   288 EXP_R1_EyeLid1
289 EXP_L1_EyeLid2   290 EXP_R1_EyeLid2
```

The eyeballs and the eyelids are **bones**, and the lids are animated — closing an
eye is bone 287/288 rotating, not a texture swap. So "eyes open in the normal
resting position" is a question about the *skeleton*, not about which geoset or
page you select.

That matters here because **`render_bust.js` does not skin anything.** It walks the
vertex buffer and draws bind-pose positions; the vertex stride carries
`boneWeights` and `boneIndices` and nothing reads them. Every part of every model
is therefore drawn exactly as it sits in the bind pose, and the eyelid bones never
receive a transform.

Bind pose is not the resting face. It is whatever pose the modeller left the mesh
in, which for these heads has the eyeball sphere sitting proud of the lids — and
the renderer papers over the seam with a hand-tuned depth bias on the eye slot
(4 mm; the comment records that 15 mm "read googly"). That bias is a symptom, not a
solution: a fixed forward offset can only trade a shut eye for a staring one.

What the documentation does **not** give is a number that makes the face read
naturally. That is a pose, and getting it needs one of:

- apply the rest transform of the eye/lid bones (285–290) when writing vertices, or
- select the open-lid geometry / eye-hole variant the model carries, if it has one,
  and let ordinary occlusion do the work instead of a bias.

Do not tune the bias again. It cannot produce a resting eye; it can only pick how
wide the stare looks.

## Adding gear: what is a page, what is a model

Two different mechanisms, and mixing them up is why "just paint the page" fails for
some slots.

**On the body model, as texture layers** — the component sections, composited into
their rects on the body page:

| slot | section | geoset the geometry lives in |
|---|---|---|
| chest / shirt | 3 torsoUpper | `10xx` (chest doublet), `08xx` sleeves |
| robe | 3 torsoUpper | `13xx` |
| legs / pants | 5 legsUpper | `11xx` |
| boots | 7 feet | `05xx`, `20xx` |
| gloves | 2 hands | `04xx` |
| belt | — | `18xx` |
| tabard | — | `12xx` |
| cape | — | `15xx` |

That is the set `avatar_armour.py` draws today: chest, robe, legs and feet. A
component page composited into its section rect is the whole of it — no second model.

**As separate models, at attachment points** — helms, shoulder pads, and anything
else the character wears *outside* its silhouette. wowdev's geoset table says it
plainly:

```
26**: Shouldersᵛ (Present on mawraid_d shoulders for effect textures)
27**: Helmᵛ (present on various Object Component models)
28**: Arm Upperᵛ (present on various Object Component models)
```

Those geosets are not garment geometry on the player model. Helm and shoulder items
are their own `.m2` + `.skin` + textures under `Item/ObjectComponents/`, and
`ItemDisplayInfo` names them per item (helm model, left shoulder model, right
shoulder model). They are positioned by **attachment points**: `M2Attachment`
carries `id`, `bone` and a `position` relative to that bone, and the attachment ids
are shared across character models so a helm lands on a head of any race.

So adding a helm or a shoulder means: load a second model, draw it with its own
`.skin` and page, and transform it onto the attachment's bone and position. That is
a real step up from compositing a rectangle, and it is the point at which this
renderer starts needing a world transform rather than a single model in model space.

**Recommendation for an avatar at 44–176 px:** shoulders earn their cost — they
carry the class silhouette more than any chest texture does. Helms do not: a helm
covers the face, and the face is the entire point of a portrait. If the cast is ever
shown full-body, that ordering reverses.

## Closure: which geoset ids a look must draw, and which it must not

The gear table above says where a garment's *pixels* go. It does not say which ids
the renderer must draw, and that is a different question: an M2 has **no geometry
behind a suppressed section**, so a set of ids can contradict its own mesh even
when every id in it is correct. The rule is therefore not "draw what the look
names" but:

> **A drawn geoset set must be closed under adjacency.** If a group is drawn,
> every group it physically joins is drawn too — or the render names the gap
> instead of shipping a floating part.

Two faults, named, are the two ways a set breaks it:

| fault | what it is | what it looks like on screen |
|---|---|---|
| `geoset-open` | a drawn group joins a group this model has and the set does not draw | a bracer with no forearm, a hand at the frame corner with nothing above it, armour over a hole |
| `geoset-doubled` | two variants of one group drawn at once | one hollow shell inside another — the "second smaller body mass" |

**Where the adjacency comes from.** Not from the group table. The group table is
`<group><variant>`, and one number means different things on different models:
`04xx` is the whole arm on a tauren (measured: 433 filled pixels) and only the
glove on a human, whose arm is inside the body group `00xx`. The joins are
declared in `avatar_armour.joins`:

| drawn group | joins | why |
|---|---|---|
| `00xx` skin (hands and feet) | this model's arm group | the hands are the ends of the arm |
| `05xx` boots | `00xx` | a boot is the foot's own outer surface |
| `08xx` sleeves | this model's arm group | a sleeve is the arm's outer surface |
| `10xx` chest doublet | `22xx` | a chest shell is the torso's outer surface |
| `13xx` robe | `11xx` | a robe hangs off the leg |

`ARM_SHELL` carries the one fact the tables never state — which group holds the
arm between shoulder and hand — per model stem, and it is measured rather than
assumed. Suppress the arm group, draw a dressed look's ranges, and ask which
pixels of the full silhouette the suppression leaves empty:

```bash
DBG_SKIP=401,402,403,404 node render_probe.js --job job.json --cover
```

Group `04xx` owns 433 of those pixels on the tauren male, 553 on the orc male, 444
on the dwarf male and 0 on every human, night elf, troll and undead — so those
three models' arm is a separate shell and the rest carry it in `00xx`. A stem
missing from the table falls back to `00xx`, which renders exactly as it did
before this section existed; `testing/avatar_geoset.py --self-test` fails while
the table does not cover every race `avatar_look.RACES` can serve.

**Where the selection is read from.** Nothing new — three columns already loaded:

| what the renderer needs | column | table |
|---|---|---|
| a slot's garment groups | `ComponentSection`, through the gear table above | `ItemDisplayInfoMaterialRes` |
| a choice's own geometry | `GeosetType` × 100 + `GeosetID` | `ChrCustomizationGeoset` |
| what the model actually has | `M2SkinSection.skinSectionId` | the `.skin` |

`avatar_armour.close()` adds the joined ranges to the job; `render_bust.js`
resolves them against the model's own sections (a group this model lacks adds no
geometry), keeps **one variant per group** — the lowest id the group presents —
and refuses a job whose chosen set still contradicts the mesh, naming the fault.
`archive_avatars.py` writes the ids each render drew into its report line, so
"missing chunk" is a diff between two sets of integers instead of an opinion, and
`testing/avatar_geoset.py --scan` judges the committed report.

**The variant numbers are alternatives, not layers.** `22**: torso {1: regular,
2: armored torso}` and `11**: pant doublet {2: skirt, 4: armored}` are one group
with several silhouettes; drawing two is the doubling above. A range names the
group, so the renderer picks one — and the garment's appearance comes from the
page composited into the component rects either way, never from the variant
number, which no table keys on.

**A garment page composites `over`, never `copy`.** The item page is a 512 atlas
whose transparent texels are the parts of the body it does not cover. Copying it
over the body page replaces those texels with nothing: measured on halvor, 19228
opaque pixels with `copy` and 23417 with `over`, the difference being the chest.
A `copy` layer is the "armour over a hole" fault with the ids all correct.

## Rendering rules worth knowing before debugging by eye

From M2/Rendering:

- **Blend modes.** `0` opaque, `1` alpha-key, `2` alpha, `4` add, `5` mod,
  `6` mod2x. The material's `blendMode` is not a direct lookup; it maps through the
  M2BLEND table on that page.
- **Lighting is disabled by blend mode.** `Blend_Mod` and `Blend_Mod2x` force
  lighting mode 0 — no lighting at all. An additive or modulated material therefore
  looks flat and bright no matter what the vertex normals say. If a face reads as
  "glowing", check the material's blend mode before blaming the texture.
- **Combiners** (`M2COMBINER`) decide how two texture units multiply, add or
  decal together. `Combiner_Opaque` is `in.rgb * tex0.rgb`; `Combiner_Add` adds.
  Two-unit batches are where a "texture is wrong" bug usually lives.
- **Alpha testing** is `GREATEREQUAL` against `alphaRef` (224/255 on WotLK-era
  clients for alpha-key). A texture that disappears at glancing angles is an alpha
  key question, not a geometry one.
- **Winding.** The `.skin` page is explicit: "Triangles are right-handed; for
  left-handed draw calls, the 2nd and 3rd index in every 3-index-triangle-set need
  to be swapped." A part that vanishes when viewed from outside is a winding or
  culling problem — the geometry is there and the normals are fine.

## Reading a model without rendering it

When something is missing, enumerate what the `.skin` actually contains before
changing any selection: each section's `skinSectionId`, triangle count, index
range, and its Z span in model space. A section at the bottom of the head with a
few dozen triangles is the mandible; a section that exists but is never in
`job.geosets` is the bug. That method found the eye page and it is how the jaw
should be found.

Do not guess a geoset id and re-render. The ids are documented above; the model
tells you which ones exist.
