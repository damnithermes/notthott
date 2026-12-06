#!/usr/bin/env python3
"""avatar_armour.py — the armour a resolved look names, as pages and geosets.

The look record already chose the item. `looks.py` picked it from the client's
own item tables and wrote `look.armour.<slot>` with the item, its appearance and
its `display` id. This file answers only the two questions a renderer has:

* **pixels** — the `TextureFileData` pages that display's sections name, proved
  by extraction into the body page's component rects;
* **geometry** — the M2 geoset-id ranges the slot's is the same numbering as
  `CharComponentTextureSections` `SectionType`:

    0 armUpper   1 armLower   2 hands    3 torsoUpper
    4 torsoLower 5 legsUpper   6 legsLower 7 feet

There is no picker here: no class, level, widening band or item candidate walk.
The producer owns that choice; a renderer that re-ran it would be a second wheel.

A slot the look names whose pages this install cannot produce is **not** drawn
as if the look were bare: `resolve` returns it in `missing`, and the caller
refuses the member. A bust of a plate-wearing warrior in skin is a plausible
wrong answer, and this repository's pinned client copy cannot decrypt a single
item texture page (all 614 the cast names), so that is the common case here.

The record carries the item's provenance (item id, name, level, display) so the
job can say what was drawn, but only `display` decides the pixels.
"""

from __future__ import annotations

import concurrent.futures
import csv

# The M2 sections a slot's garment lives in, as (lo, hi) geoset-id ranges: the
# id is GeosetType * 100 + number, so 10xx is the chest shell, 11xx the legs,
# 13xx the robe, 5xx the boots and 20xx the foot.
GEOSETS = {
    "chest": ((1000, 1100), (800, 900)),
    "robe": ((1300, 1400), (800, 900)),
    "legs": ((1100, 1200),),
    "feet": ((500, 600), (2000, 2100)),
}
# The order a look's slots are resolved in: outermost garment first, so a robe
# is refused on the same terms as a chest piece.
SLOTS = ("chest", "robe", "legs", "feet")


# --------------------------------------------------------------- closure
#
# A range says which geoset *groups* a garment fills; it does not say which body
# group the garment sits on. Every render before this one drew the garment and
# left the body under it suppressed, and an M2 has no geometry behind a
# suppressed section, so the garment floated: a sleeve with no arm, a chest shell
# over a hole, a hand at a frame corner with nothing above it. Two contradictions
# are named, because they are the two ways a set of ids can disagree with a mesh:
#
#   geoset-open     a drawn group joins a group the model presents and this set
#                   does not draw -- the drawn part has nothing to attach to.
#   geoset-doubled  two variants of one group drawn at once. A group's numbers are
#                   alternatives (`22**: torso {1: regular, 2: armoured}`), so
#                   both is one hollow shell inside another.
#
# `ARM_SHELL` is the one fact the tables do not carry: whether the arm between
# shoulder and hand is geoset group 4 or the body group 0. It is measured per
# model, not guessed. With the arm group suppressed and a dressed look's ranges
# drawn, `render_probe.js --cover` reports the pixels of the full silhouette the
# suppression leaves empty: group 4 fills 433 of them on the tauren male, 553 on
# the orc male, 444 on the dwarf male and 0 on every human, night elf, troll and
# the undead. So those models' arm is a separate shell; the others' is in group
# 0 already. Re-derive with the command in `recipes/model-geometry.md`. A stem
# missing from this table renders as it did before, and `testing/avatar_geoset.py`
# fails while the table does not cover every race `avatar_look.RACES` can render.
ARM_SHELL = {
    "dwarffemale": 4, "dwarfmale": 4,
    "gnomefemale": 4, "gnomemale": 4,
    "humanfemale": 0, "humanmale": 0,
    "nightelffemale": 0, "nightelfmale": 0,
    "orcfemale": 0, "orcmale": 4,
    "scourgefemale": 0, "scourgemale": 0,
    "taurenfemale": 4, "taurenmale": 4,
    "trollfemale": 0, "trollmale": 0,
}


def joins(group, arm):
    """The groups a drawn group physically joins, in geoset-group numbers.

    `arm` is the group holding this model's arm shell (`ARM_SHELL`). A sleeve
    lies on the arm whichever group the arm is in, and the hands hang off it, so
    a look that draws either has to draw the arm with them.
    """
    out = []
    if group == 0 and arm:
        out.append(arm)      # the hands are the ends of the arm
    if group == 5:
        out.append(0)        # a boot is the foot's own shell
    if group == 8:
        out.append(arm)      # a sleeve is the arm's outer surface
    if group == 10:
        out.append(22)       # a chest shell is the torso's outer surface
    if group == 13:
        out.append(11)       # a robe hangs off the leg
    return [need for need in out if need != group]


def close(geosets, ranges, stem=""):
    """`ranges` plus the body group every drawn garment joins.

    Returns `(ranges, added)`. The renderer resolves a range against the model's
    own sections, so a group this model does not present adds no geometry: the
    closure can name a requirement, never invent a part.
    """
    arm = ARM_SHELL.get(stem, 0)
    out = [tuple(pair) for pair in ranges]
    seen = {lo // 100 for lo, _ in out} | {int(i) // 100 for i in geosets}
    added = []
    for group in sorted(seen):
        for need in joins(group, arm):
            if need in seen:
                continue
            out.append((need * 100, need * 100 + 100))
            seen.add(need)
            added.append(need)
    return out, sorted(added)


def closure_problems(drawn, present, stem=""):
    """Every way one drawn set contradicts the mesh, by fault name.

    `drawn` and `present` are geoset ids; `present` is every id the model's
    `.skin` holds. A join whose partner the model does not present is vacuous --
    there is no section to draw, so the drawn part floats over nothing.
    """
    arm = ARM_SHELL.get(stem, 0)
    drawn = {int(i) for i in drawn}
    present = {int(i) for i in present}
    groups = {}
    for gid in sorted(drawn):
        groups.setdefault(gid // 100, []).append(gid)
    present_groups = {gid // 100 for gid in present}
    problems = []
    for group, ids in sorted(groups.items()):
        if len(ids) > 1:
            problems.append("geoset-doubled: group %02d draws variants %s"
                            % (group, ids))
        for need in joins(group, arm):
            if need in groups or need not in present_groups:
                continue
            problems.append("geoset-open: group %02d (%s) joins group %02d, "
                            "which this model has and the set does not draw"
                            % (group, ids[0], need))
    return problems


class ArmourError(RuntimeError):
    """A slot the look names that this install's pages cannot draw.

    `missing` is the structured half: slot -> the display id, the sections that
    had no page, and the texture pages that failed, each with the client's own
    words. A caller that refuses the member writes it into the run's report.
    """

    def __init__(self, message, missing=None):
        super().__init__(message)
        self.missing = dict(missing or {})


def _read(path):
    if not path.is_file():
        raise ArmourError(f"no {path.name} in the tables directory")
    with path.open(encoding="utf-8", errors="replace", newline="") as fh:
        return list(csv.DictReader(fh))


class ItemTables:
    """The item-display half of the client's tables, loaded once."""

    def __init__(self, root, texture_files):
        self.material_rows = {}
        for row in _read(root / "ItemDisplayInfoMaterialRes.csv"):
            self.material_rows.setdefault(row["ItemDisplayInfoID"], []).append(
                (int(row["ComponentSection"]), row["MaterialResourcesID"]))
        # MaterialResourcesID -> [fileDataID], from the same TextureFileData the
        # customisation pages come from.
        self.texture_files = texture_files

    def section_files(self, display_id):
        """{section: [fileDataID]} for one ItemDisplayInfo row."""
        out = {}
        for section, material in self.material_rows.get(str(display_id)) or []:
            ids = self.texture_files.get(material) or []
            if ids:
                out[section] = list(ids)
        return out


def body_suffix(path, gender):
    """How well a component page fits this body: 0 exact, 1 unisex, 2 other."""
    name = path.rsplit("/", 1)[-1]
    if name.endswith(f"_{'m' if gender == 'male' else 'f'}.blp"):
        return 0
    if name.endswith("_u.blp"):
        return 1
    return 2


def _prove(client, paths, fdids, memo, notes=None, workers=12):
    """Extract every page in `fdids` that this install can produce, in parallel.

    This is the whole of "proved by extraction": a fileDataID the listfile names
    but the local storage does not hold is not a page, and the renderer treats
    it as absent. Results land in `memo` (one run's cache) and on disk under the
    raw cache, so the second render of the same page is a `stat`, not a forge
    call.

    `notes` keeps why a page is absent, because "not here" has three causes and
    the report has to name the one that happened: the listfile does not name it,
    the forge could not write it (with the client's own message), or the client
    is not there at all. A fileDataID the listfile names but the local storage
    cannot decrypt is exactly the case this repository's pinned copy is in.
    """
    todo = sorted({f for f in fdids if str(f) not in memo})
    if not todo:
        return memo

    def one(fdid):
        path = paths.get(fdid)
        if path is None:  # not even named by the listfile: no page to ask for
            memo[str(fdid)] = None
            if notes is not None:
                notes[str(fdid)] = "the listfile names no path for this page"
            return
        try:
            memo[str(fdid)] = str(client.extract(fdid, ".blp"))
        except Exception as exc:  # LookError, and any forge failure, is "not here"
            memo[str(fdid)] = None
            if notes is not None:
                detail = " ".join(str(exc).split())
                # The client prints its build banner before the refusal; the
                # report wants the sentence that says why the page is absent.
                if "forge gamedata:" in detail:
                    detail = "forge gamedata:" + detail.split("forge gamedata:", 1)[1]
                notes[str(fdid)] = detail[:200]

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(todo))) as pool:
        list(pool.map(one, todo))
    return memo


def _section_pages(items, display_id, section, gender, paths, memo):
    """The extracted page for one display's section, best body fit first, or None."""
    files = items.section_files(display_id).get(section) or []
    ranked = sorted((body_suffix(paths[f], gender), f) for f in files if f in paths)
    for _, fdid in ranked:
        if memo.get(str(fdid)):
            return memo[str(fdid)]
    return None


def resolve(client, items, armour, gender, paths, memo, rects=None, notes=None):
    """The pages each slot of a look's armour paints, keyed by slot.

    Returns `(record, missing)`. `record` is what can be drawn; `missing` names
    every slot the look carries that this install cannot fully draw — the
    display id, the sections with no page, and the texture pages that failed,
    each with the reason. A slot is missing when *any* of the sections the
    display names for this model has no page: a chest shell painted over bare
    sleeves is as invented as a bare chest, and the caller refuses the whole
    member rather than write half a garment.

    `rects` is `ChrComponentTextureSections` for this model. A section the
    display names that this model's page has no rect for is not a refusal —
    there is nowhere to paint it — but a display whose every section is
    off-page draws nothing, which is.
    """
    record, missing = {}, {}
    notes = {} if notes is None else notes
    for slot in SLOTS:
        entry = armour.get(slot)
        if not entry:
            continue
        display = int(entry["display"])
        named = {section for section, _ in items.material_rows.get(str(display)) or []}
        files = items.section_files(display)
        _prove(client, paths, {f for fs in files.values() for f in fs}, memo, notes)
        sections = {}
        for section in sorted(files):
            page = _section_pages(items, display, section, gender, paths, memo)
            if page:
                sections[section] = page
        if rects is None:
            paint = sorted(files)
        else:
            paint = sorted(section for section in files if section in rects)
        gap = [section for section in paint if section not in sections]
        # A section the display names whose material carries no texture row is
        # a dependency with nothing to ask the client for.
        gap += sorted(section for section in named - set(files)
                      if rects is None or section in rects)
        if not paint or gap:
            textures = sorted({fdid for section in files.values() for fdid in section})
            failed = [fdid for fdid in textures if not memo.get(str(fdid))]
            missing[slot] = {
                "display": display,
                "item": entry.get("item"),
                "name": entry.get("name") or "",
                "sections": sorted(set(gap)),
                "textures": failed,
                "why": _why(files, gap, failed, notes, paint),
            }
        if sections:
            record[slot] = {
                "display": display,
                "item": entry.get("item"),
                "name": entry.get("name") or "",
                "level": entry.get("required_level") or entry.get("level"),
                "sections": {str(k): v for k, v in sorted(sections.items())},
            }
    return record, missing


def _why(files, gap, failed, notes, paint):
    """One sentence naming what this install could not draw, in the client's words."""
    if not paint:
        return ("the display's sections are not on this model's texture page, so "
                "nothing would be painted")
    if not files:
        return "the display names no material rows, so there is no page to draw"
    reasons = [notes.get(str(fdid)) for fdid in failed]
    reasons = [one for one in reasons if one]
    if reasons:
        return reasons[0]
    if failed:
        return f"{len(failed)} texture page(s) did not resolve"
    return ("the display names section(s) " + ", ".join(str(s) for s in gap)
            + " with no texture page")



def geosets(record):
    """The M2 geoset id ranges the set needs, as (lo, hi) pairs.

    Only slots that actually resolved contribute: a robe class must not draw the
    chest shell, and a set with no boots must not draw boots.
    """
    out = []
    for slot in SLOTS:
        if slot in record:
            out.extend(GEOSETS[slot])
    return out


def layers(record, rects, order=SLOTS):
    """The body-page layers a set paints, in slot order then section order."""
    out = []
    for slot in order:
        entry = record.get(slot)
        if not entry:
            continue
        for section, blp in sorted((int(k), v) for k, v in entry["sections"].items()):
            if section not in rects:
                continue
            # `over`, not `copy`: a garment page is a 512 atlas whose
            # transparent texels are the parts of the body it does not cover.
            # Copying the page over the body page replaces those texels with
            # nothing, so the chest renders as a hole wherever the item has no
            # cloth -- measured on halvor: 19228 opaque pixels with `copy`,
            # 23417 with `over`, the difference being the chest itself.
            out.append({"rect": rects[section], "blend": "over", "blp": blp})
    return out


def provenance(record, armour=None):
    """The record as the job reports it, with section numbers not paths."""
    out = {}
    for slot, entry in sorted(record.items()):
        source = (armour or {}).get(slot) or {}
        out[slot] = {
            "display": entry["display"],
            "item": entry.get("item") or source.get("item"),
            "name": entry.get("name") or source.get("name") or "",
            "level": entry.get("level") if entry.get("level") is not None
            else source.get("required_level"),
            "sections": sorted(int(k) for k in entry["sections"]),
        }
    return out
