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


class ArmourError(RuntimeError):
    pass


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


def _prove(client, paths, fdids, memo, workers=12):
    """Extract every page in `fdids` that this install can produce, in parallel.

    This is the whole of "proved by extraction": a fileDataID the listfile names
    but the local storage does not hold is not a page, and the renderer treats
    it as absent. Results land in `memo` (one run's cache) and on disk under the
    raw cache, so the second render of the same page is a `stat`, not a forge
    call.
    """
    todo = sorted({f for f in fdids if str(f) not in memo})
    if not todo:
        return memo

    def one(fdid):
        path = paths.get(fdid)
        if path is None:  # not even named by the listfile: no page to ask for
            memo[str(fdid)] = None
            return
        try:
            memo[str(fdid)] = str(client.extract(fdid, ".blp"))
        except Exception:  # LookError, and any forge failure, is "not here"
            memo[str(fdid)] = None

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


def resolve(client, items, armour, gender, paths, memo):
    """The pages each slot of a look's armour paints, keyed by slot."""
    record = {}
    for slot in ("chest", "robe", "legs", "feet"):
        entry = armour.get(slot)
        if not entry:
            continue
        display = int(entry["display"])
        files = items.section_files(display)
        _prove(client, paths, {f for fs in files.values() for f in fs}, memo)
        sections = {}
        for section in sorted(files):
            page = _section_pages(items, display, section, gender, paths, memo)
            if page:
                sections[section] = page
        if not sections:
            continue
        record[slot] = {
            "display": display,
            "item": entry.get("item"),
            "name": entry.get("name") or "",
            "level": entry.get("required_level") or entry.get("level"),
            "sections": {str(k): v for k, v in sorted(sections.items())},
        }
    return record


def geosets(record):
    """The M2 geoset id ranges the set needs, as (lo, hi) pairs.

    Only slots that actually resolved contribute: a robe class must not draw the
    chest shell, and a set with no boots must not draw boots.
    """
    out = []
    for slot in ("chest", "robe", "legs", "feet"):
        if slot in record:
            out.extend(GEOSETS[slot])
    return out


def layers(record, rects, order=("chest", "robe", "legs", "feet")):
    """The body-page layers a set paints, in slot order then section order."""
    out = []
    for slot in order:
        entry = record.get(slot)
        if not entry:
            continue
        for section, blp in sorted((int(k), v) for k, v in entry["sections"].items()):
            if section not in rects:
                continue
            out.append({"rect": rects[section], "blend": "copy", "blp": blp})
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
