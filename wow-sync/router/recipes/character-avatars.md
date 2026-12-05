# recipe: the comment cast's appearances — one producer, one embedder, one renderer

> **Before changing anything here, read
> [`model-geometry.md`](model-geometry.md).** It documents the M2/`.skin` layout,
> the full geoset-group table (including `1703` = Death Knight eye glow and `19xx`
> = undead bones/jaw), how customization choices resolve to geometry and pixels,
> how the body page is composited from per-section layers, and which blend and
> combiner modes make a material look flat or glowing. Every one of those has cost
> a debugging round in this repo; do not re-derive them from a render.

## Who decides what

Three jobs, and only three. The split is the point of this file: an earlier
attempt had two randomisers — `make_cast.py`'s roster and a second one beside it
for faces — and a person's look could be drawn two ways. It is now one:

| job | file | does |
|---|---|---|
| **producer** | `wow-sync/router/scripts/avatars/looks.py` → `character_looks.json` | resolves every member's skin, face, hair and class armour from the client's own tables, seeded from the `seed` `make_cast.py` already publishes |
| **embedder** | `wow-site/data/comments/make_cast.py` → `cast.json` | keeps the roster rules it already documented, and embeds the producer's record as `look` on each member; nothing else |
| **renderer** | `archive_avatars.py` (driver) + `avatars/avatar_look.py`, `avatars/avatar_armour.py` (look → job) + `avatars/render_bust.js` (draws it) + `wow-site/avatars.py` (read side) | reads the look and draws it. It makes no choice and has no default of its own |

**A real player's character is never presented as a commenter.** The cast is
simulated; nothing in the commenter path reads `wow-sync/databases/characters/`,
armory output or an addon dump, and `testing/site_gates.py` fails the build if a
module on that path so much as names one (`commenter-provenance`). That is a
mechanism, not a promise in a docstring.

## The producer

```bash
cd ~/notthott
D=wow-sync/databases/polestar/data/sources/client-tables/1.60.1.71139
F=wow-leveling/router/polestar/polestar/rust/target/release/forge
DEFS=wow-leveling/router/polestar/polestar/data/sources/wowdbdefs

# once per client build: the appearance tables beside Item.csv
for t in ChrCustomizationOption ChrCustomizationChoice ChrCustomizationElement \
         ChrCustomizationGeoset ChrCustomizationReq ChrModel; do
  [ -s "$D/$t.csv" ] || $F gamedata export --table $t --wow wow-client \
      --defs "$DEFS" --out "$D/$t.csv"
done

# resolve, then embed: two commands, in this order, both deterministic
python3 wow-sync/router/scripts/avatars/looks.py --tables "$D"
python3 wow-site/data/comments/make_cast.py
```

`looks.py --check` rebuilds in memory and compares with the committed
`character_looks.json`, exiting 1 on drift — that is what makes "rebuilt twice is
byte-identical" a gate instead of a claim.

### How a choice is made

For each customisation slot the member's `ChrModel` offers (a `ChrModel` is one
race and one sex, so another race's or sex's options cannot appear):

```
ChrCustomizationOption(ChrModelID)
  -> ChrCustomizationChoice(ChrCustomizationOptionID)
  -> ChrCustomizationChoice.ChrCustomizationReqID -> ChrCustomizationReq
```

A choice is takeable when **its own requirement row** permits it. The row's
`ReqType` names the kind of gate, as this checkout's own
`wowdbdefs/meta/enums/ChrCustomizationReqType.dbde` defines it: `1 ClassReq`,
`2 NPC`, `3 ChrCustomizationReqChoice`, `4 Transmog`. A simulated commenter is
a player, so a choice whose kind is 2 (NPC) or 4 (Transmog) is refused, as is a
kind the build does not name; for kinds 0, 1 and 3 **every gate the row carries**
is read:

* `ClassMask` — `-1`/`0` is any class, otherwise the member's class bit;
* `RaceMasks_0`/`RaceMasks_1` — one 64-bit mask in two 32-bit halves, low half
  first (race 1 is bit 0). `-1`/`-1` and `0`/`0` are the client's two spellings
  of "any race"; anything else requires the member's race bit;
* `RegionGroupMask` — nonzero is one client region, `1 << (group - 1)`; the cast
  holds no client region, so the choice is refused;
* `OverrideArchive` — `-1` or `0` is the ordinary client; `1` is the
  alternate-data CVar (the `Fresh` undead skins) and is refused;
* `ReqAchievementID`, `ReqQuestID`, `ReqItemModifiedAppearanceID` — things a
  simulated player does not hold.

`ChrCustomizationReqOverrideArchive.dbde` names value 1 `CVar OverrideArchive=0`,
which reads backwards. The column's own `.dbd` comment — `-1: allow any,
otherwise must match OverrideArchive cvar` — plus the data settle it: the `Fresh`
undead skin choices sit under `OverrideArchive 1` and are the alternate set, the
`Bony` ones under 0. The `.dbd` is what the producer follows.

The seed then picks from the filtered pool, ordered by `UiOrderIndex` then id.
Each entry records its raw `req_type` so the kind is visible beside the ids it
names.

`ChrCustomizationReq.dbd` annotates the field `ReqType &1: Class required`, but
the build's own enum names 3 `ChrCustomizationReqChoice`, and 3 is the kind the
ordinary player options carry (requirement 141, 5629 choices, `ClassMask -1`).
So `ReqType` is read as the enum's names, not as a bitfield.

Two lessons from the first attempt are encoded here and must stay:

* **A choice is gated by its own requirement row, not by its index.** Filter
  first, then pick. The Death Knight eye colours are in a human's Eye Color list
  and are gated on `ClassMask 32`; counting "the Nth option" dressed a priest in
  a glow.
* **A gate the simulated player does not hold is refused, not taken last.** In
  build 1.60.1.71139 every `eye_style` choice the player models offer sits under
  requirement 12, a ReqType-2 (NPC) row, so that axis is named in `unresolved`
  on every member and no eye style is invented for it. The same rule takes the
  alternate-client choices out of the undead pools: `Fresh` skin types (choice
  6529, requirement 4975, `OverrideArchive 1`) are not a default client's, so
  those members wear `Bony` (6527), and the undead-male skin-colour pool is the
  six ordinary swatches rather than twelve.

Armour is real: `ItemModifiedAppearance` → `ItemAppearance` → `ItemDisplayInfoID`
(the same join the item pages and icons use) over the items this build ships in
the slot, legal at the member's level, permitted by `AllowableClass`, and inside
the class's armour proficiency (`AllowableClass` on a tier piece reads 32767 —
"any class may wear it" — so the mask alone would put a rogue in plate). Below
40 the game has granted leather, not mail or plate: warrior/paladin drop to
leather, hunter/shaman to leather, rogue/druid stay leather, cloth stays cloth,
and `SkillLineAbility` (spell 9077 "Leather", `ClassMask 1103`) agrees. The
producer wears the heaviest weight the member has been granted and seeds within
it, so a low-level warrior is not dressed in a robe. `gear: tier` takes
raid-quality pieces, `gear: levelling` the ordinary end of the band.

A member the tables cannot resolve gets **no look** and a reason in `refused`;
`cast.json` carries `"look": null` and the reason. There is no default
appearance and no hand-written table to fall back to.

## The renderer: the look decides, the renderer draws

`cast.json` already carries the resolved record; nothing below reads the seed.
Three files turn one member's `look` into pixels, and the fourth drives them:

| file | answers |
|---|---|
| `avatars/avatar_look.py` | which M2 and `.skin`, which geosets, which body/hair/eye pages |
| `avatars/avatar_armour.py` | which item-display pages, which armour geoset ranges |
| `avatars/render_bust.js` | the rasteriser: one job in, one PNG out |
| `archive_avatars.py` | the driver: `cast.json` → jobs → one node process |

```bash
export FORGE=... DEFS=... LISTFILE=... WOW_CLIENT=~/notthott/wow-client
python3 wow-sync/router/scripts/archive_avatars.py --plan         # draws nothing
python3 wow-sync/router/scripts/archive_avatars.py --sizes 44 88  # the cast
python3 wow-sync/router/scripts/archive_avatars.py --only tusk --force
```

Renders land in `wow-sync/databases/comment-avatars/` as `<cast-id>.png` and
`<cast-id>@2x.png`, the two names `wow-site/avatars.py` reads; a warm run skips
what is already there unless `--force`. A member with `"look": null` is listed
and skipped, never given a default.

**A member whose armour the client cannot draw is refused, not drawn.** The
look names a chest piece and the pages that paint it are not in this install:
the bake writes no PNG, removes any PNG an earlier run left under that id, and
lists the member under `refused` with the display id and the texture pages that
failed. The site then serves its class-coloured disc, which is the honest
answer. A bare-chested bust of a plate-wearing warrior is the thing
`wow-site/avatars.py` forbids — not an absence, an assertion — and it was the
whole of the first bake.

The distinction is between *the tables say no chest piece* (bake it) and *the
tables say a chest piece and we could not draw it* (refuse). A slot counts as
undrawn when any of its sections on this model's page has no page, so half a
garment is refused too.

Every run writes `wow-sync/router/data/comment-avatars.json` — one line per cast
member: rendered, cached, refused, skipped, no look, or not selected by a
narrowed run — and commits with the code. It is the artifact a diff can show;
the PNGs never are. The last step of every bake is its own `--verify`, which
re-reads the record against the cast and the cache and goes red on a PNG written
for a member whose armour did not resolve, a PNG with no report line, a report
line whose PNG is gone, or a refused member's PNG still in the cache:

```bash
python3 wow-sync/router/scripts/archive_avatars.py --verify   # draws nothing
```

Refusing is a legitimate outcome and exits 0. A resolution *error* (a body page
that cannot be extracted, a stale listfile row) does not, and is reported
separately as `skipped`.


The rasteriser needs `@wowserhq/format` in `wow-sync/router/scripts/icons/node_modules`
(`npm install --omit=dev` there, the same install `item-icons.md` describes;
`WOWSER_FORMAT` can point at another copy). Nothing else, and no render step
runs at request time.

Four rules that were each a bug before they were a rule:

* **key sections by position, never by geoset id** — one hairstyle can be several
  sections sharing an id and differing in index range and texture slot;
* **alpha-test the eye decal at the client's `224/255`**, the value the alpha-key
  materials use;
* **bind the jaw to the page its mask samples** — the undead mandible is group
  `19xx`, not the jaw option's `01xx`;
* **accept size-suffixed names** (`foo_hd.blp`, `foo_HD.blp`, `foo.blp`) — the
  listfile does not spell one way.

Armour reaches the renderer as the item the look names, never as a class colour
or a dyed garment.

### Verdict on the renderers

| option | verdict |
|---|---|
| `wowmodelviewer/wowmodelviewer` (GPL-3.0) | **cannot run here.** Upstream README: Windows 10/11 x64 only, viewport is Unity with a DirectX 11/12 renderer, installed per-user, driven by menus. No CLI, no headless mode, and no `wine` on this host. |
| Blender + `ThatAsherGuy/WoWbjectImporter` (GPL-3.0) | not attempted: stale 2022, WotLK-era M2. These models are MD21 / M2 v272, which that importer predates. |
| `Miorey/wow-model-viewer` (JS) | **no licence**, not used, not vendored. |
| in-repo software rasteriser (`render_bust.js`) | runs headless, deterministic, ~1.1 s per 640 px bust. |

### How the face is built

**Trap.** An HD character M2 contains *every* customisation variant as its own
geoset: 27 body/head geosets here (hair styles, beards, moustaches, sideburns,
brows, ear shapes) plus ~85 armour shells. Drawing them all is a pile of every
haircut at once with no face.

**Bind a texture per batch.** The model names ~11 texture slots and every batch
picks one by index; the `TXID` chunk carries the fileDataIDs. Job surfaces are
named `body`, `hair` and `eye` and the renderer resolves each against the model's
own texture types — type 19 is the eyeball atlas, which is why the eye is its own
surface and not a fourth layer on the body page.

**Composite the pages the UVs address.** In this build UV2 is all zeros and no
batch is layered, so the client builds two pages per look and the model samples
them:

- body page = the skin colour's atlas, then the armour component rects, then the
  face, brow and jaw pages painted into the head rect (`CharComponentTextureLayouts`
  section types 9/10, halved — the tables describe the layout doubled and the
  M2's UVs reach only `u=0.5`);
- hair page = the tiling colour sheet (`hair<style>_<colour>_hd.blp`) under the
  style's cap: material target 12, then 11, then the nearest shipped legacy
  filename;
- eye = one BLP whose two halves the eyeball geoset addresses directly.

**The eye is biased, not moved.** Every selectable face shape ships a closed lid
about 2 mm proud of the eyeball, so the eye slot alone is depth-biased 4 mm
(`EYE_DEPTH_BIAS`); 15 mm read googly in the experiment, and without the bias
every bust is blind.

### Geoset selection

The same table chain the producer walked, read instead of re-picked:
`look.axes[].choice` → `ChrCustomizationElement.ChrCustomizationGeosetID` →
`ChrCustomizationGeoset` → `GeosetType * 100 + GeosetID`. The head shell **3202**
is added only when no Face Shape choice owns it, or the undead head renders open.

### Armour

`look.armour.<slot>.display` → `ItemDisplayInfoMaterialRes` → the
`TextureFileData` pages per component section, ranked by body fit (`_m`/`_f`
before `_u`), painted into the body page's component rects; the shells come from
the slot's geoset ranges (10xx chest, 11xx legs, 13xx robe, 5xx and 20xx feet).
Only slots that resolve a page contribute a shell, so a robe class does not draw
the chest plate and a barefoot look does not draw boots.

**Measured limit on this host: the client holds no item texture data.** Every
probed `item/texturecomponents/` fileDataID answers "encoding key not in local
storage", while `forge gamedata check` reports the install otherwise complete
(2 map files of 22,055 missing). A run of the full cast against it refuses all
100 members: of 300 named slots, 295 have no complete set of pages (a few
individual pages do decrypt — four members had one or two of their slots
resolve), and no PNG is written. `wow-sync/router/data/comment-avatars.json` is
that run's report, committed. The resolution path is unchanged: when those pages
exist the same look resolves them and the same bake writes dressed renders, and
nothing in the refusal has to be undone. Picking a replacement item in the
renderer would be a second producer, which is the bug this recipe exists to
prevent.

## Measured cost (16-thread host)

| what | number |
|---|---|
| 100 members at 44 + 88 px, cold (extraction included) | **196 s wall** |
| the same cast again, a second independent cold cache | **191 s wall** |
| of which rasterising | ~0.5 s per bust once the model is parsed |
| one 44 px PNG | 1.4-4.5 KB (median 3.6 KB) |
| one 88 px PNG | 5.3-16 KB (median 12.9 KB) |
| determinism | 200 files, sha256 identical across the two cold caches |
| forge concurrency | capped at 4; this host returns spurious write failures above ~6 |

A warm run into the same renders directory is a `stat` per file: nothing is
re-extracted and nothing is redrawn unless `--force`.

The skin fileDataID is not guessed: read it from the model's own `SFID` chunk.
The `_hd00.skin` filename in the listfile is stale often enough to matter.

## Licence posture

Unchanged: Blizzard art is display-only. Everything extracted sits under the
gitignored client-table root; renders sit in a gitignored cache; nothing is
committed, goldened or vendored. `testing/vendor_gate.py` fails the build if a
`.blp` or extracted PNG enters version control. `character_looks.json` is row
ids — option, choice, item, appearance, display — not art, and it is the only
client-derived file that is committed.

The tables this recipe reads are the client's own DB2 exports (`forge gamedata
export`), read through the local `WoWDBDefs` checkout that already carries the
attribution in `ATTRIBUTION.md`; the community format documentation behind
`model-geometry.md` is credited there. Nothing here adds a new source to credit.
