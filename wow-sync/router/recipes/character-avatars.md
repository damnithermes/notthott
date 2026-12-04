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
| **embedder** | `wow-chat/data/comments/make_cast.py` → `cast.json` | keeps the roster rules it already documented, and embeds the producer's record as `look` on each member; nothing else |
| **renderer** | `wow-chat/avatars.py` (read side, on `main`) + `wow-sync/router/scripts/avatars/render_bust.js` (draws a job, on the #88 re-cut) | reads the look and draws it. It makes no choice and has no default of its own |

**A real player's character is never presented as a commenter.** The cast is
simulated; nothing in the commenter path reads `wow-sync/databases/characters/`,
armory output or an addon dump, and `testing/chat_gates.py` fails the build if a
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
python3 wow-chat/data/comments/make_cast.py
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

A choice is takeable when **its own requirement row** permits it: the class mask
when `ReqType & 1` (the flag WoWDBDefs documents), and no achievement, quest or
appearance requirement, because a simulated commenter has none. The seed then
picks from the filtered pool, ordered by `UiOrderIndex` then id.

Two lessons from the first attempt are encoded here and must stay:

* **A choice is gated by its own requirement row, not by its index.** Filter
  first, then pick. The Death Knight eye colours are in a human's Eye Color list
  and are gated on `ClassMask 32`; counting "the Nth option" dressed a priest in
  a glow.
* **This build's rows carry a second `ReqType` value that nothing documents.**
  Each entry records its raw `req_type`, and choices that only carry an
  unevaluable requirement are ranked last rather than guessed into a look.

Armour is real: `ItemModifiedAppearance` → `ItemAppearance` → `ItemDisplayInfoID`
(the same join the item pages and icons use) over the items this build ships in
the slot, legal at the member's level, permitted by `AllowableClass`, and inside
the class's armour proficiency (`AllowableClass` on a tier piece reads 32767 —
"any class may wear it" — so the mask alone would put a rogue in plate). `gear:
tier` takes raid-quality pieces, `gear: levelling` the ordinary end of the band.

A member the tables cannot resolve gets **no look** and a reason in `refused`;
`cast.json` carries `"look": null` and the reason. There is no default
appearance and no hand-written table to fall back to.

## The renderer, and the wall

The renderer draws a job: an M2 + its `.skin` + the pages the look's choices
name. Four rules that were each a bug before they were a rule:

* **key sections by position, never by geoset id** — one hairstyle can be several
  sections sharing an id and differing in index range and texture slot;
* **alpha-test the eye decal at the client's `224/255`**, the value the alpha-key
  materials use;
* **bind the jaw to the page its mask samples** — the undead mandible is group
  `19xx`, not the jaw option's `01xx`;
* **accept size-suffixed names** (`foo_hd.blp`, `foo_HD.blp`, `foo.blp`) — the
  listfile does not spell one way.

Armour reaches the renderer as the item ids the look names, never as a class
colour or a dyed garment.

### Verdict on the renderers

| option | verdict |
|---|---|
| `wowmodelviewer/wowmodelviewer` (GPL-3.0) | **cannot run here.** Upstream README: Windows 10/11 x64 only, viewport is Unity with a DirectX 11/12 renderer, installed per-user, driven by menus. No CLI, no headless mode, and no `wine` on this host. |
| Blender + `ThatAsherGuy/WoWbjectImporter` (GPL-3.0) | not attempted: stale 2022, WotLK-era M2. These models are MD21 / M2 v272, which that importer predates. |
| `Miorey/wow-model-viewer` (JS) | **no licence**, not used, not vendored. |
| in-repo software rasteriser (`render_bust.js`) | runs headless, deterministic, ~1.1 s per 640 px bust. |

### The trap, and the wall

**Trap.** An HD character M2 contains *every* customisation variant as its own
geoset: 27 body/head geosets here (hair styles, beards, moustaches, sideburns,
brows, ear shapes) plus ~85 armour shells. Drawing them all from one atlas is a
pile of every haircut at once with no face: the head is a shell whose front
opening is covered by a face *texture layer*, not by geometry the atlas is
sampled with.

**The wall.** The face is a texture layer stack, not one atlas: each batch has
its own texture and its own layer, and the body and hair pages are composites.
`render_bust.js` binds one atlas for the whole mesh and ignores the second UV
channel, so the face plane samples the wrong pixels. **Issue #86** (bind a
texture per batch, composite the face and hair pages) is that fix.

Until #86 merges, **no look is shipped**: the producer and `character_looks.json`
land, `cast.json` carries the look, and the site keeps drawing the cold-cache
class disc from `colour`. A look that is not drawn is a look nobody sees wrong.

## Measured cost (16-thread host, warm page cache)

| what | number |
|---|---|
| cold, two characters at 640 px, extraction included | **4.62 s wall** |
| of which forge extraction | 0.80 s + 0.81 s |
| of which rasterising | 1.11 s per bust |
| warm (raw cache present), two characters | **2.93 s wall**, 1.08 s per bust |
| one 640 px RGBA PNG | 220-244 KB |
| determinism | same sha256 across cold and warm runs, and across two separate raw caches |

A hundred cast members over 16 base models is a low-minute cold build, seconds
warm. Cost is not the problem; the face is.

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
