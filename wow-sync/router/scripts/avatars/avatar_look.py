#!/usr/bin/env python3
"""avatar_look.py — one resolved `look` record, to a bust job.

The appearance is already decided. `looks.py` owns every choice and writes it
into `character_looks.json`; `make_cast.py` embeds that record as `look` on each
member of `cast.json`. This file answers the other question — which geometry and
which pixels that record names — and never picks a face of its own:

    look.axes[slot].choice -> ChrCustomizationChoice
      -> ChrCustomizationElement
           .ChrCustomizationGeosetID  -> ChrCustomizationGeoset  -> M2 section
           .ChrCustomizationMaterialID -> ChrCustomizationMaterial
                                        -> TextureFileData        -> a BLP

The two composite pages the model samples come out of the same chain:

    body page (1024x512)  = the skin colour's atlas, with the face page painted
                            into the right half (section types 9/10 of
                            CharComponentTextureLayouts, halved)
    hair page (1024x512)  = the tiling strand sheet, under the scalp/style cap
                            when the choice names one

The page geometry is read from the tables, not guessed: the M2's UVs only reach
u=0.5, so the page the model samples is the documented layout halved. The tone
that selects a face variant out of a choice's per-tone family is the chosen skin
choice's position in its own option list (UI order), which is the same index the
client uses.

Usage (through the driver):
    archive_avatars.py --cast wow-site/data/comments/cast.json --sizes 44 88

Nothing here reads the cast, the seed or a requirement table. A look that the
renderer cannot resolve raises `LookError` and costs that member the render; it
is never replaced with a default.
"""

from __future__ import annotations

import concurrent.futures
import csv
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import avatar_armour  # noqa: E402  (same tree, imported after the path is set)

SCRIPTS = Path(__file__).resolve().parent
RENDER = SCRIPTS / "render_bust.js"
BATCH = SCRIPTS / "render_batch.js"

# Race name -> the client's own directory name. Only the races a character can
# be in WoW: Forever; `skyborne` has no ChrRaces row and no cast member.
RACES = {
    "human": "human", "dwarf": "dwarf", "nightelf": "nightelf", "gnome": "gnome",
    "orc": "orc", "undead": "scourge", "tauren": "tauren", "troll": "troll",
}

# The races whose rest pose needs a different camera: an undead male stares at
# the floor, so the camera comes up under the brow.
HUNCHED = {"orc", "troll", "tauren"}
PITCH = {("undead", "male"): -50}

# Per-race exposure for the portrait, as a gamma on the final texel. Tauren fur
# is the darkest material in this build: black on black at 44 px, and the face
# disappears even at 88. A lift is deterministic and to the whole race.
GAMMA = {"tauren": 0.62}

# The material targets. A choice names its pixels by target, not by filename:
#   1 skin   5 face   8 facial detail   10/11 hair colour+cap   25 eyes
EYE_TARGET = 25
JAW_TARGET = 8
FACE_TARGET = 5
BROWS_TARGET = 8
HAIR_COLOUR_TARGET = 10
HAIR_CAP_TARGETS = (12, 11)

# The axis names the producer uses for the slots the page builder reads. A slot
# is christened differently on different models, so each one accepts every
# spelling this build uses.
HAIR_STYLE_AXES = ("hair_style", "hair")
HAIR_COLOUR_AXES = ("hair_color",)
SKIN_AXES = ("skin_color", "skin")
FACE_AXES = ("face",)
BROWS_AXES = ("eyebrows",)
JAW_AXES = ("jaw_features", "jaw", "mouth")
BEARD_AXES = ("facial_hair", "beard", "mustache")
# Eye pixels and eye geometry are separate slots on some models (`eye_style` is
# geometry with no page; `eye_color`/`eye_glow` carry the atlas). The eye page is
# found by the material target, not by the axis name, so no name list is needed.
GEOMETRY_HEAD = 3202


class LookError(RuntimeError):
    pass


def read_csv(path: Path) -> list:
    if not path.is_file():
        raise LookError(f"no {path.name} in the tables directory")
    with path.open(encoding="utf-8", errors="replace") as fh:
        return list(csv.DictReader(fh))


class Tables:
    """The customisation half of the client's tables, loaded once."""

    def __init__(self, root: Path):
        self.races = read_csv(root / "ChrRaces.csv")
        self.models = read_csv(root / "ChrModel.csv")
        self.options = read_csv(root / "ChrCustomizationOption.csv")
        self.choices = read_csv(root / "ChrCustomizationChoice.csv")
        self.elements = read_csv(root / "ChrCustomizationElement.csv")
        self.geosets = read_csv(root / "ChrCustomizationGeoset.csv")
        self.layouts = read_csv(root / "CharComponentTextureLayouts.csv")
        self.sections = read_csv(root / "CharComponentTextureSections.csv")
        self.materials = {r["ID"]: r for r in read_csv(root / "ChrCustomizationMaterial.csv")}
        self.texture_files = {}
        for row in read_csv(root / "TextureFileData.csv"):
            self.texture_files.setdefault(row["MaterialResourcesID"], []).append(
                int(row["FileDataID"]))
        self.choice_rows = {r["ID"]: r for r in self.choices}
        self.geoset_by_id = {r["ID"]: r for r in self.geosets}

    def textures_for(self, choice: dict | None) -> dict:
        """target id -> [fileDataID], in the order the client paints them."""
        if not choice:
            return {}
        out: dict = {}
        for element in self.elements:
            if element["ChrCustomizationChoiceID"] != choice["ID"]:
                continue
            material_id = element.get("ChrCustomizationMaterialID", "0")
            if material_id in ("0", ""):
                continue
            material = self.materials.get(material_id)
            if material is None:
                continue
            target = int(material["ChrModelTextureTargetID"])
            out.setdefault(target, []).extend(
                self.texture_files.get(material["MaterialResourcesID"], []))
        return out

    def choice(self, choice_id) -> dict:
        """The choice row a look names. No pool, no index: the id is the answer."""
        row = self.choice_rows.get(str(choice_id))
        if row is None:
            raise LookError(f"ChrCustomizationChoice {choice_id} is not in the table")
        return row

    def index_in_option(self, choice: dict) -> int:
        """The choice's position in its option's UI order.

        Used only to pick one page out of a per-tone (or per-colour) family. It
        is a read of `UiOrderIndex`, not a second choice: the choice itself is
        already fixed by the look record.
        """
        option_id = choice.get("ChrCustomizationOptionID")
        rows = sorted((r for r in self.choices
                       if r["ChrCustomizationOptionID"] == option_id),
                      key=lambda r: (int(r["UiOrderIndex"]), int(r["ID"])))
        for index, row in enumerate(rows):
            if row["ID"] == choice["ID"]:
                return index
        return 0

    def race_id(self, name: str) -> int:
        key = name.strip().lower().replace("_", "").replace(" ", "")
        for row in self.races:
            if str(row.get("Name_lang", "")).strip().lower().replace(" ", "") == key:
                return int(row["ID"])
        raise LookError(f"no race called {name!r} in ChrRaces")

    def model_id(self, race: str, gender: str) -> int:
        # The client numbers a race's two ChrModels as 2*(race-1)+1 male, +2 female.
        return 2 * (self.race_id(race) - 1) + (1 if gender == "male" else 2)

    def model(self, model_id: int) -> dict:
        for row in self.models:
            if int(row["ID"]) == model_id:
                return row
        raise LookError(f"no ChrModel {model_id}")

    def geoset_ids(self, choice_id) -> list:
        ids = []
        for element in self.elements:
            if element["ChrCustomizationChoiceID"] != str(choice_id):
                continue
            gid = element.get("ChrCustomizationGeosetID", "0")
            if gid in ("0", ""):
                continue
            geoset = self.geoset_by_id.get(gid)
            if geoset is None:
                continue
            kind, number = int(geoset["GeosetType"]), int(geoset["GeosetID"])
            ids.append(kind * 100 + number if kind else number)
        return ids

    def page(self, model_id: int) -> dict:
        """The sample page of this model's body/hair textures: size and head rect."""
        model = self.model(model_id)
        layout_id = model["CharComponentTextureLayoutID"]
        layout = next((r for r in self.layouts if r["ID"] == layout_id), None)
        if layout is None:
            raise LookError(f"ChrModel {model_id} names layout {layout_id}, which is not in the table")
        # The tables describe the layout doubled; the M2's UVs only reach 0.5.
        width, height = int(layout["Width"]) // 2, int(layout["Height"]) // 2
        head = [r for r in self.sections
                if r["CharComponentTextureLayoutID"] == layout_id
                and int(r["SectionType"]) in (9, 10)]
        rect = None
        if head:
            row = head[0]
            rect = [int(row["X"]) // 2, int(row["Y"]) // 2,
                    int(row["Width"]) // 2, int(row["Height"]) // 2]
        return {"size": [width, height], "head": rect}

    def component_rects(self, model_id: int) -> dict:
        """SectionType -> [x, y, w, h] in the body page, for the armour sections.

        This is the whole binding between an armour page and the model: the
        client paints `torsoUpper` at this rect, and the torso, chest and sleeve
        geosets sample exactly this part of the page through the M2's own UVs.
        Section types:
            0 armUpper   1 armLower   2 hands     3 torsoUpper
            4 torsoLower 5 legsUpper   6 legsLower 7 feet
        """
        model = self.model(model_id)
        layout_id = model["CharComponentTextureLayoutID"]
        out = {}
        for row in self.sections:
            if row["CharComponentTextureLayoutID"] != layout_id:
                continue
            section = int(row["SectionType"])
            if section > 7:
                continue
            out[section] = [int(row["X"]) // 2, int(row["Y"]) // 2,
                            int(row["Width"]) // 2, int(row["Height"]) // 2]
        return out


class Client:
    """The listfile, forge and the extracted-file cache."""

    def __init__(self, forge: Path, client: Path, defs: Path, listfile: Path, raw: Path):
        self.forge, self.client, self.defs, self.raw = forge, client, defs, raw
        self.lock = threading.Lock()
        # `forge` opens the client's CASC storage per call and sputters when too
        # many of them run at once: six concurrent extractions is where this
        # host starts returning "could not write" for a page it does hold. A
        # spurious failure cached as "not here" would make two runs disagree,
        # so the limit is a determinism guard, not a speed knob.
        self.forge_slots = threading.Semaphore(int(os.environ.get("NOTTHOTT_FORGE_WORKERS", "4")))
        self.paths = {}
        # Armour component pages are named by the item display tables, not by a
        # race prefix, so they need their own index: an fdid map that only
        # answers for .blp cannot rank a page by body fit.
        self.item_paths = {}
        self._fdid_locks = {}
        if not listfile.is_file():
            raise LookError(f"no listfile at {listfile}")
        with listfile.open("rb") as fh:
            # One 150 MB listfile; decoding only the paths we keep is most of
            # the scan's cost, so match on bytes and decode the survivors.
            for line in fh.read().split(b"\n"):
                cut = line.find(b";")
                if cut <= 0:
                    continue
                path = line[cut + 1:].strip().lower()
                if path.startswith(b"character/"):
                    self.paths.setdefault(path.decode("utf-8", "replace"), int(line[:cut]))
                elif path.startswith(b"item/texturecomponents/"):
                    self.item_paths.setdefault(int(line[:cut]), path.decode("utf-8", "replace"))

    def by_prefix(self, prefix: str) -> list:
        return sorted((p for p in self.paths if p.startswith(prefix)),
                      key=lambda p: self.paths[p])

    def find(self, name: str) -> str | None:
        """A client path by prefix, or None. Only used for legacy page names."""
        prefix = name if name.startswith("character/") else f"character/{name}"
        hits = self.by_prefix(prefix.lower())
        return hits[0] if hits else None

    def fdid(self, path: str) -> int:
        key = path.lower()
        if not key.startswith("character/"):
            key = f"character/{key}"
        fdid = self.paths.get(key)
        if fdid is None:
            raise LookError(f"{path} is not in the listfile")
        return fdid

    def extract(self, fdid: int, suffix: str) -> Path:
        # Two looks of the same person (44 px and 2x) resolve on different
        # threads and want the same pages; without a guard per page, a thread
        # can read the file another is still writing, and the two sizes
        # disagree. The guard is per fileDataID, not global.
        key = (fdid, suffix)
        with self.lock:
            guard = self._fdid_locks.setdefault(key, threading.Lock())
        with guard:
            target = self.raw / f"{fdid}{suffix}"
            if target.is_file() and target.stat().st_size > 16:
                return target
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_suffix(target.suffix + ".part")
            argv = [str(self.forge), "gamedata", "file", "--wow", str(self.client),
                    "--fdid", str(fdid), "--out", str(part)]
            if self.defs:
                argv += ["--defs", str(self.defs)]
            with self.forge_slots:
                done = subprocess.run(argv, capture_output=True, text=True, timeout=180)
            if done.returncode != 0 or not part.is_file() or part.stat().st_size < 16:
                part.unlink(missing_ok=True)
                detail = " ".join((done.stdout + done.stderr).splitlines()[-2:])[:240]
                raise LookError(f"forge could not write {fdid}{suffix}: {detail}")
            part.replace(target)
            return target

    def sfid(self, m2: Path) -> int:
        data = m2.read_bytes()
        at = data.rfind(b"SFID", max(0, len(data) - 4 * 1024 * 1024))
        if at < 0:
            raise LookError(f"{m2.name} carries no SFID chunk")
        return struct.unpack("<I", data[at + 8:at + 12])[0]


def texture_chain(client: Client, tables: Tables, choice: dict | None,
                  target: int, preferred: int = 0):
    """The fileDataID a material target uses, proved by extraction.

    The list a target carries is a per-tone family (a face page per skin tone,
    a hair sheet per hair colour), so `preferred` is the index the client itself
    would use. A stale listfile row costs that index, not the look: the next
    entry is tried before giving up.
    """
    ids = tables.textures_for(choice).get(target) or []
    if not ids:
        return None
    count = len(ids)
    order = [preferred % count] + [n for n in range(count) if n != preferred % count]
    for n in order:
        try:
            return str(client.extract(ids[n], ".blp"))
        except LookError:
            continue
    return None


def _sheet_colour(path: str) -> int:
    """The colour index in `<kind><style>_<colour>_hd.blp`."""
    parts = path.rsplit("/", 1)[-1].split("_")
    try:
        return int(parts[-2])
    except (IndexError, ValueError):
        return 0


def legacy_sheet(client: Client, race_folder: str, kind: str,
                 style: int, colour: int):
    """The nearest shipped legacy page for a race: `<race>/<kind><style>_<colour>`.

    Races differ — some ship one sheet for every style, some only a handful of
    colours — so the exact filename is often absent. The nearest colour is what
    the client itself falls back to. The HD page is the one the model's UVs were
    authored for; the legacy one upscales into a moiré.
    """
    hits = client.by_prefix(f"character/{race_folder}/{kind}{style:02d}_")
    if not hits:
        hits = client.by_prefix(f"character/{race_folder}/{kind}")
    if not hits:
        return None
    hd = [p for p in hits if p.endswith("_hd.blp")]
    if hd:
        hits = hd
    exact = [p for p in hits if _sheet_colour(p) == colour]
    if exact:
        return exact[0]
    return min(hits, key=lambda p: (abs(_sheet_colour(p) - colour), _sheet_colour(p)))


def _first_axis(axes: dict, names: tuple):
    for name in names:
        if name in axes:
            return axes[name]
    return None


def _eye_choice(tables: Tables, axes: dict):
    """The axis that carries an eyeball atlas, found by its material target."""
    for name in sorted(axes):
        choice = tables.choice(axes[name]["choice"])
        if tables.textures_for(choice).get(EYE_TARGET):
            return choice
    return None


def pages_for(client: Client, tables: Tables, race: str, gender: str, axes: dict,
              page: dict, armour: list | None = None) -> dict:
    """The composite pages the body and hair batches sample."""
    folder = f"{RACES[race]}/{gender}"
    size = page["size"]
    head = page["head"] or [0, 0, size[0] // 2, size[1]]

    def chosen(names):
        axis = _first_axis(axes, names)
        return tables.choice(axis["choice"]) if axis else None

    skin_choice = chosen(SKIN_AXES)
    face_choice = chosen(FACE_AXES)
    brows_choice = chosen(BROWS_AXES)
    jaw_choice = chosen(JAW_AXES)
    hair_style = chosen(HAIR_STYLE_AXES)
    hair_colour = chosen(HAIR_COLOUR_AXES)
    tone = tables.index_in_option(skin_choice) if skin_choice else 0
    colour = tables.index_in_option(hair_colour) if hair_colour else 0

    # The body atlas and the face that sits in its head region, both named by
    # the client's material chain rather than by filename.
    body_blp = texture_chain(client, tables, skin_choice, 1, tone)
    if body_blp is None:
        raise LookError(f"{folder} ships no body page for the chosen skin colour")
    body = {"page": size,
            "layers": [{"rect": [0, 0, *size], "blend": "copy", "blp": body_blp}]}

    # The class armour, painted into the component rects of that same page. The
    # garment is not a second surface: the client's own body page is where an
    # armour component lives, and the torso/sleeve/leg geosets sample those
    # rects. Painted after the atlas and before the face.
    for layer in armour or []:
        body["layers"].append(layer)

    for choice, target in ((face_choice, FACE_TARGET), (brows_choice, BROWS_TARGET),
                           (jaw_choice, JAW_TARGET)):
        blp = texture_chain(client, tables, choice, target, tone)
        if blp is not None:
            body["layers"].append({"rect": head, "blp": blp})

    # The hair page: a tiling colour sheet under the style's cap. Target 10 is
    # the colour sheet; the cap arrives on 12 in some builds and 11 in this one
    # (per colour), so both are tried before the legacy filename.
    layers = []
    sheet = texture_chain(client, tables, hair_colour, HAIR_COLOUR_TARGET, 0)
    cap = None
    for target in HAIR_CAP_TARGETS:
        cap = texture_chain(client, tables, hair_style, target, colour)
        if cap is not None:
            break
    if cap is None and hair_style is not None:
        style = tables.index_in_option(hair_style)
        legacy = legacy_sheet(client, RACES[race], "hair", style, colour)
        if legacy is not None:
            try:
                cap = str(client.extract(client.fdid(legacy), ".blp"))
            except LookError:
                cap = None
    if cap is None and hair_style is not None:
        style = tables.index_in_option(hair_style)
        legacy = legacy_sheet(client, RACES[race], "scalpupperhair", style, colour)
        if legacy is not None:
            try:
                cap = str(client.extract(client.fdid(legacy), ".blp"))
            except LookError:
                cap = None
    for page_path, rect in ((sheet, [0, 0, *size]), (cap, head)):
        if page_path is None:
            continue
        layer = {"rect": rect, "blp": page_path}
        if rect is not head:
            layer["blend"] = "copy"
        layers.append(layer)

    hair = {"page": size, "layers": layers} if layers else body
    surfaces = {"body": body, "hair": hair}

    # The eyeball atlas. Its two eyes fill the page's two halves and the
    # eyeball geoset's UVs address each half directly, so this is one BLP, not a
    # composite. A model with no eye page never reaches here with a choice in
    # hand; if its material row cannot be extracted the renderer leaves the eye
    # section out and the bust is exactly what it was before.
    eye_blp = texture_chain(client, tables, _eye_choice(tables, axes), EYE_TARGET)
    if eye_blp is not None:
        surfaces["eye"] = {"blp": eye_blp}
    return surfaces


def _suffix(size: int, sizes: list) -> str:
    """The file-name suffix for one size, from the run's size list.

    A size below the base cannot be a multiple of it: 640 and 44 in one run used
    to give both 44 and 88 the same "@0x" name, so one of the two was silently
    overwritten and never rendered.
    """
    if size == sizes[0]:
        return ""
    if size % sizes[0] == 0:
        return f"@{size // sizes[0]}x"
    return f"@{size}px"


def names_for(member_id, sizes: list) -> list:
    """The two file names one member's render occupies, for these sizes.

    One implementation for the writer and the verifier: the driver's `--verify`
    asks the same function the renderer wrote with, so a name can never drift
    between what was drawn and what is checked.
    """
    return [f"{member_id}{_suffix(size, sizes)}.png" for size in sizes]


def resolve(client: Client, tables: Tables, member: dict, out: Path, size: int,
            items=None, memo=None, notes=None) -> dict:
    """One cast member's look record, to one render job."""
    look = member.get("look")
    if not look:
        raise LookError(f"{member.get('id')}: no look record to render")
    race = str(look["race"]).strip().lower().replace(" ", "").replace("_", "")
    if race not in RACES:
        raise LookError(f"{member.get('id')}: {look['race']!r} is not a race of this build")
    gender = look["gender"]
    model_id = int(look["model"])
    if model_id != tables.model_id(race, gender):
        raise LookError(f"{member.get('id')}: model {model_id} is not {race} {gender}")
    axes = look.get("axes") or {}
    if not axes:
        raise LookError(f"{member.get('id')}: the look names no customisation axes")

    # Geometry: every axis contributes the sections its choice names, and the
    # head shell defaults to 3202 only when no Face Shape choice owns it.
    geosets = [0]
    picked_face = False
    for name in sorted(axes):
        choice = tables.choice(axes[name]["choice"])
        ids = tables.geoset_ids(int(choice["ID"]))
        picked_face = picked_face or any(3200 <= gid < 3300 for gid in ids)
        geosets += ids
    if not picked_face:
        geosets.append(GEOMETRY_HEAD)

    page = tables.page(model_id)
    folder = f"{RACES[race]}/{gender}"
    stem = f"{RACES[race]}{gender}"

    armour_layers, armour_record = [], {}
    armour = look.get("armour") or {}
    if armour:
        if items is None:
            raise LookError("armour needs the item display tables, which this call did not build")
        rects = tables.component_rects(model_id)
        armour_record, armour_missing = avatar_armour.resolve(
            client, items, armour, gender, client.item_paths,
            memo if memo is not None else {}, rects=rects, notes=notes)
        # The look says this member wears a chest piece and this install cannot
        # draw it. There is no PNG that is honest about that: the site's own
        # fallback is the class-coloured disc, and a bare bust asserts a design
        # the tables never named. Refuse the member; the driver writes the
        # report and removes whatever a previous run left in the cache.
        if armour_missing:
            raise avatar_armour.ArmourError(
                f"{member.get('id')}: the look names armour this install has no page for — "
                + ", ".join(f"{slot} (display {detail['display']})"
                            for slot, detail in sorted(armour_missing.items()))
                + "; fetch_pages.py --install <client> --fdid <id> obtains a page "
                  "the client never downloaded",
                armour_missing)
        armour_layers = avatar_armour.layers(armour_record, rects, order=avatar_armour.SLOTS)

    surfaces = pages_for(client, tables, race, gender, axes, page, armour_layers)

    # Geometry the look needs but never names: the arm shell under a sleeve and
    # the feet under a boot. `close` adds the range; the renderer drops a group
    # this model does not have, so nothing is invented for a race whose body
    # group already carries the part.
    ranges, closed_by = avatar_armour.close(
        geosets,
        avatar_armour.geosets(armour_record) if armour_record else [],
        stem)
    m2_fdid = client.fdid(f"{folder}/{stem}_hd.m2")
    m2 = client.extract(m2_fdid, ".m2")
    skin = client.extract(client.sfid(m2), ".skin")
    return {
        "id": member.get("id"),
        "m2": str(m2), "skin": str(skin),
        "size": size, "yaw": -14, "pitch": PITCH.get((race, gender), 5),
        "hunched": race in HUNCHED,
        "gamma": GAMMA.get(race, 1.0),
        "geosets": sorted(set(geosets)),
        "geoset_ranges": [list(pair) for pair in ranges],
        # The model's own answer to "is the arm a separate shell", so the
        # renderer judges closure with the same table the resolver closed with.
        "arm_shell": avatar_armour.ARM_SHELL.get(stem, 0),
        "closed_by": closed_by,
        # A garment fills the lower half of the frame, so the portrait widens to
        # the official avatar's composition: head half the square, cut through
        # the upper chest. Without one, the tighter head-and-shoulders crop.
        "head_fraction": 0.5 if armour_record else 0.42,
        "surfaces": surfaces,
        "armour": avatar_armour.provenance(armour_record, look.get("armour") or {}),
        "out": str(out),
        "model_id": model_id,
    }


def resolve_all(client: Client, tables: Tables, members: list, renders: Path,
                sizes: list, items=None) -> tuple[list, list, list]:
    """Jobs for a whole cast, resolved concurrently because extraction dominates.

    Returns `(jobs, refused, skipped)`. A **refusal** is the resolver's decision
    that this member's look cannot be drawn honestly (armour named, pages not
    here); a **skip** is an error in resolving the member at all (no body page,
    a stale listfile row). They are kept apart because a refusal is the right
    answer and a crash is not: the driver reports both, and only the second one
    makes a run red.
    """
    memo = {}
    notes = {}

    def jobs_for(member):
        names = names_for(member["id"], sizes)
        return [resolve(client, tables, member, renders / names[index], size,
                        items, memo, notes)
                for index, size in enumerate(sizes)]

    jobs, refused, skipped = [], [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(members)))) as pool:
        futures = [pool.submit(jobs_for, member) for member in members]
        for member, future in zip(members, futures):
            try:
                jobs.extend(future.result())
            except avatar_armour.ArmourError as exc:
                refused.append({"id": member.get("id"), "why": str(exc)[:600],
                                "armour_missing": exc.missing})
            except LookError as exc:
                # A cast is bigger than any one head: a race whose atlas row in
                # the community listfile is stale should cost that person their
                # render, not the whole run.
                skipped.append({"id": member.get("id"), "why": str(exc)[:600]})
    return jobs, refused, skipped


def render(jobs: list) -> dict:
    """Draw the jobs in one node process and return its summary."""
    if not RENDER.is_file() or not BATCH.is_file():
        raise LookError(f"no renderer at {RENDER}")
    if shutil.which("node") is None:
        raise LookError("node is not on PATH")
    handle, name = tempfile.mkstemp(prefix="look-", suffix=".json")
    with os.fdopen(handle, "w", encoding="utf-8") as fh:
        json.dump(jobs, fh)
    try:
        done = subprocess.run(["node", str(BATCH), "--manifest", name],
                              capture_output=True, text=True, timeout=1800)
    finally:
        Path(name).unlink(missing_ok=True)
    if done.returncode != 0:
        raise LookError("renderer failed: "
                        + " ".join((done.stdout + done.stderr).splitlines()[-3:]))
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise LookError(f"renderer printed no summary: {exc}")
