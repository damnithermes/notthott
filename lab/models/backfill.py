#!/usr/bin/env python3
"""backfill.py — every item display id the client can draw, once, into a cache.

The spike (`lab/models/spike.py`) proved the chain and costed it: 3,745 item
display ids over 954 model resources, 15 minutes of render time or 3.8 if the
model files are fetched once. This is that batch, with the three things a page
needs from a cache: a row per display id, provenance on every row, and a
named absence for the display ids that have no model to draw.

    python3 lab/models/backfill.py --check-sources          # columns vs the recipe
    python3 lab/models/backfill.py --self-test              # six planted defects
    python3 lab/models/backfill.py --check                  # byte-identical re-render
    python3 lab/models/backfill.py                          # the item backfill

Every file it writes goes to a gitignored cache: `wow-site/static/render/` for
the images and their manifest, `lab/models/cache/raw/` for the client files it
had to extract. Nothing here commits a client byte, and `testing/vendor_gate.py`
is what keeps that true: the cache is named in the gate's `CLIENT_ART` list.

Exit 0 on a clean run, 1 when a planted defect survived or a render failed in a
way the run did not classify, 2 on a source docket that disagrees with the code.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = Path(__file__).resolve().parent
RECIPE = ROOT / "wow-sync" / "router" / "recipes" / "model-geometry.md"
BUILD = "1.60.1.71139"
DEFAULT_CACHE = LAB / "cache"
DEFAULT_OUT = ROOT / "wow-site" / "static" / "render"
CLIENT_REL = (Path("wow-sync") / "databases" / "polestar" / "data" / "sources"
              / "client-tables" / BUILD / "client_items.sqlite3")

SIZE = 512
FINAL = 256
# The spike's own cameras. An item is framed on its long axis at a held angle;
# the creature at a flatter one. A batch has no per-item taste, so it uses these
# two and records them on every row.
CAMERA = {"item": {"yaw": -75, "pitch": 12}, "creature": {"yaw": -20, "pitch": 8}}

# Every client column this module reads, and the table it lives in. The recipe is
# the authority for the chain, so `--check-sources` refuses a column the recipe
# does not name and a column in the source outside this list. A worker inventing
# second slot column (`_1`, `_2`) hears it from the tool, not from a reviewer.
COLUMNS = (
    ("items", "id", "the item whose display id is looked up"),
    ("models", "item_id", "client_items.sqlite3: the display join"),
    ("models", "display_id", "client_items.sqlite3: the display join"),
    ("ItemDisplayInfo", "ID", "the display entry"),
    ("ItemDisplayInfo", "ModelResourcesID_0", "the model resource, or 0 for armour"),
    ("ItemDisplayInfo", "ModelMaterialResourcesID_0", "the texture for an empty TXID slot"),
    ("ModelFileData", "ModelResourcesID", "resource -> candidate file data ids"),
    ("ModelFileData", "FileDataID", "the M2 file data id"),
    ("TextureFileData", "MaterialResourcesID", "material -> candidate textures"),
    ("TextureFileData", "FileDataID", "the BLP file data id"),
    ("CreatureDisplayInfo", "ID", "the creature display entry"),
    ("CreatureDisplayInfo", "ModelID", "creature display -> creature model"),
    ("CreatureDisplayInfo", "TextureVariationFileDataID_0", "the creature's TXID-0 texture"),
    ("CreatureModelData", "ID", "the creature model row"),
    ("CreatureModelData", "FileDataID", "the creature M2 file data id"),
)

# A column reference with a slot suffix: the shape a worker copies and bumps.
SLOT_COLUMN = re.compile(
    r"\b(?:Model|ModelMaterial|Texture|TextureVariation)"
    r"(?:ResourcesID|FileDataID)_\d+\b")

# Fields every render row carries. A row missing one is not a row.
REQUIRED = ("display_id", "kind", "origin", "build", "m2_fdid", "texture_fdids",
            "renderer", "bytes", "sha256", "file")
RENDERER_REQUIRED = ("name", "version")

# Failure classes. A run reports these by name; anything else is a crash, which
# is not a classification and exits 1.
FAILURES = ("no-row", "no-model", "no-file", "not-an-m2", "no-skin",
            "no-texture", "blank", "render-failed")


class Failure(Exception):
    """A render that did not happen, classified by name."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------- tables

def _rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        return list(csv.DictReader(handle))


def _clean(value) -> str:
    text = (value or "").strip()
    return "" if text in ("0", "") else text


class Tables:
    """The four CSVs, read once.

    `spike.py` re-reads them per subject, which is fine for two subjects and is
    42,678 rows per item at 3,745 displays. One load, then lookups.
    """

    def __init__(self, directory: Path):
        self.directory = directory
        self._info: dict | None = None
        self._models: dict | None = None
        self._textures: dict | None = None
        self._displays: dict | None = None
        self._creature_models: dict | None = None

    def _table(self, name: str) -> Path:
        path = self.directory / f"{name}.csv"
        if not path.is_file():
            raise SystemExit(
                f"backfill: no {name}.csv in {self.directory}; export it with "
                f"`forge gamedata export --table {name}`")
        return path

    @property
    def info(self) -> dict:
        if self._info is None:
            self._info = {row["ID"]: row for row in _rows(self._table("ItemDisplayInfo"))}
        return self._info

    @property
    def models(self) -> dict:
        if self._models is None:
            found: dict[str, list[int]] = {}
            for row in _rows(self._table("ModelFileData")):
                fdid, res = _clean(row.get("FileDataID")), _clean(row.get("ModelResourcesID"))
                if fdid and res:
                    found.setdefault(res, []).append(int(fdid))
            self._models = {key: sorted(value) for key, value in found.items()}
        return self._models

    @property
    def textures(self) -> dict:
        if self._textures is None:
            found: dict[str, list[int]] = {}
            for row in _rows(self._table("TextureFileData")):
                fdid, mat = _clean(row.get("FileDataID")), _clean(row.get("MaterialResourcesID"))
                if fdid and mat:
                    found.setdefault(mat, []).append(int(fdid))
            self._textures = {key: sorted(value) for key, value in found.items()}
        return self._textures

    @property
    def displays(self) -> dict:
        if self._displays is None:
            self._displays = {row["ID"]: row
                              for row in _rows(self._table("CreatureDisplayInfo"))}
        return self._displays

    @property
    def creature_models(self) -> dict:
        if self._creature_models is None:
            self._creature_models = {row["ID"]: row
                                     for row in _rows(self._table("CreatureModelData"))}
        return self._creature_models


def client_db() -> Path:
    """The item/display join, from this checkout or the primary one.

    The client tables are gitignored, so a worker worktree does not carry them
    while the checkout it was cut from does. Same walk-out `spike.py` uses for
    the WoWDBDefs tree: a worker needs no exported environment.
    """
    env = os.environ.get("NOTTHOTT_CLIENT_ITEMS")
    candidates = [Path(env)] if env else []
    candidates += [ROOT / CLIENT_REL] + [parent / CLIENT_REL for parent in ROOT.parents]
    for path in candidates:
        if path.is_file():
            return path
    raise SystemExit(
        "backfill: no client_items.sqlite3 in "
        + ", ".join(str(path) for path in candidates))


def display_ids(database: Path) -> list[int]:
    """Every display id the item rows name, in ascending order."""
    if not database.is_file():
        raise SystemExit(f"backfill: no client database at {database}")
    conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        return [int(row[0]) for row in
                conn.execute("select distinct display_id from models order by display_id")]
    finally:
        conn.close()


def item_names(database: Path) -> dict[int, str]:
    conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        return {int(row[0]): row[1] for row in
                conn.execute("select id, name from items where name is not null")}
    finally:
        conn.close()


# ---------------------------------------------------------------- resolution

def resolve_item(display_id: int, tables: Tables) -> dict:
    """Display id -> the file data ids that make the render, or a named gap."""
    info = tables.info.get(str(display_id))
    if info is None:
        return {"gap": "no-row",
                "detail": "ItemDisplayInfo has no row for this display id"}
    resource = _clean(info.get("ModelResourcesID_0"))
    if not resource:
        return {"gap": "no-model",
                "detail": "ItemDisplayInfo.ModelResourcesID_0 = 0"}
    candidates = tables.models.get(resource) or []
    if not candidates:
        return {"gap": "no-file",
                "detail": f"ModelFileData holds no file for resource {resource}"}
    material = _clean(info.get("ModelMaterialResourcesID_0"))
    return {
        "kind": "item",
        "model_resources_id": int(resource),
        "material_resources_id": int(material) if material else 0,
        # A resource names a set; `pick_m2` decides by magic bytes. The whole set
        # is recorded so a wrong pick is reviewable, not silent.
        "model_candidates": candidates,
        "texture_candidates": tables.textures.get(material, []) if material else [],
    }


def resolve_creature(display_id: int, tables: Tables) -> dict:
    display = tables.displays.get(str(display_id))
    if display is None:
        return {"gap": "no-row",
                "detail": "CreatureDisplayInfo has no row for this display id"}
    model = tables.creature_models.get(_clean(display.get("ModelID")))
    if model is None:
        return {"gap": "no-file",
                "detail": f"CreatureModelData has no ID {display.get('ModelID')}"}
    fdid = _clean(model.get("FileDataID"))
    if not fdid:
        return {"gap": "no-file",
                "detail": "CreatureModelData.FileDataID = 0"}
    variation = _clean(display.get("TextureVariationFileDataID_0"))
    return {
        "kind": "creature",
        "creature_model_id": int(display["ModelID"]),
        "model_candidates": [int(fdid)],
        "texture_candidates": [int(variation)] if variation else [],
    }


# ---------------------------------------------------------------- fetching

_LOCKS: dict = {}
_LOCKS_GUARD = threading.Lock()


def fetch(spike, fdid: int, suffix: str, raw: Path, provenance: dict):
    """`spike.fetch` behind a per-file lock.

    Two displays share textures often (2,641 materials of the item set own
    several, and far more own the same one across displays), so parallel workers
    reach the same file. The extractor writes `.part` then renames; without the
    lock one worker renames the other worker's half-written file.
    """
    key = (int(fdid), suffix)
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(key, threading.Lock())
    with lock:
        return spike.fetch(int(fdid), suffix, raw, provenance)


def pick_m2(spike, candidates: list[int], raw: Path, provenance: dict):
    """The candidate that is actually an M2, fetched through the locked `fetch`.

    `spike.pick_m2` exists, but it calls `spike.fetch` directly. Under
    `--jobs > 1` two displays sharing one model then race on the same `.part`
    file: one worker renames while the other is still writing, and a third reads
    a half-written M2. The batch drew blanks that a serial run of the same ids
    drew correctly. Every client read in a parallel run goes through `fetch`.
    """
    for fdid in candidates:
        path = fetch(spike, fdid, ".m2", raw, provenance)
        if path is None:
            continue
        if path.read_bytes()[:4] in (b"MD20", b"MD21"):
            return fdid, path
    return None


def surfaces_for(spike, resolved: dict, raw: Path, provenance: dict) -> tuple:
    """slot -> {"blp"} for every texture the model draws, and the slot -> fdid map."""
    picked = pick_m2(spike, resolved["model_candidates"], raw, provenance)
    if picked is None:
        raise Failure("not-an-m2",
                      f"none of {resolved['model_candidates']} starts MD20/MD21")
    m2_fdid, m2 = picked
    try:
        skin_fdid, txids = spike.sfid_and_txids(m2)
    except SystemExit as error:
        raise Failure("no-skin", str(error)) from None
    skin = fetch(spike, skin_fdid, ".skin", raw, provenance)
    if skin is None:
        raise Failure("no-skin", f"the build does not carry SFID {skin_fdid}")
    filled = resolved["texture_candidates"][0] if resolved["texture_candidates"] else None
    surfaces, slots = {}, {}
    for slot, txid in enumerate(txids):
        fdid = int(txid or filled or 0)
        if not fdid:
            continue
        blp = fetch(spike, fdid, ".blp", raw, provenance)
        if blp is not None:
            surfaces[str(slot)] = {"blp": str(blp)}
            slots[slot] = fdid
    if not surfaces:
        raise Failure("no-texture", "every TXID slot is empty and no material filled one")
    return m2_fdid, m2, skin_fdid, skin, surfaces, slots


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def renderer_identity(spike) -> dict:
    """The renderer's name and version: its own bytes, and the format library's.

    No clock and no version constant somebody forgets to bump — the digest of the
    entry script is what changed if a render changes.
    """
    entry = LAB / "render_object.js"
    return {
        "name": "render_object.js",
        "version": sha256(entry)[:16],
        "rasteriser": "wow-sync/router/scripts/avatars/render_bust.js",
        "format_lib": f"@wowserhq/format {spike._format_version()}",
        "licence": "MIT",
    }


def render_display(display_id: int, resolved: dict, spike, raw: Path, work: Path,
                   out: Path, renderer: dict) -> dict:
    """One display id -> one WebP plus its provenance row."""
    provenance: dict = {}
    m2_fdid, m2, skin_fdid, skin, surfaces, slots = surfaces_for(
        spike, resolved, raw, provenance)
    camera = CAMERA[resolved["kind"]]
    job = {"m2": str(m2), "skin": str(skin),
           "surfaces": surfaces, "size": SIZE, **camera}
    png = work / f"{display_id}.png"
    try:
        stats = spike.render_once(job, png, work)
    except RuntimeError as error:
        raise Failure("render-failed", str(error)[:300]) from None
    staged = work / f"{resolved['kind']}-{display_id}.webp"
    try:
        stats.update(spike.to_webp(png, staged))
    except RuntimeError as error:
        raise Failure("blank", str(error)[:200]) from None
    # The kind is in the file name because the two display id spaces are
    # different tables: creature display 30606 and item display 30606 are
    # unrelated objects, and a flat name would let one run overwrite the other.
    final = out / f"{resolved['kind']}-{display_id}.webp"
    staged.replace(final)
    row = {
        "display_id": int(display_id),
        "kind": resolved["kind"],
        "origin": "client",
        "build": BUILD,
        "m2_fdid": int(m2_fdid),
        "m2_sha256": sha256(m2),
        "skin_fdid": int(skin_fdid),
        "texture_fdids": [slots[slot] for slot in sorted(slots)],
        "texture_candidates": resolved["texture_candidates"],
        "renderer": renderer,
        "render_px": SIZE,
        "out_px": FINAL,
        "camera": {"yaw_deg": camera["yaw"], "pitch_deg": camera["pitch"]},
        "bytes": final.stat().st_size,
        "sha256": sha256(final),
        "file": final.name,
        "model_candidates": resolved["model_candidates"],
        "files": provenance,
        "draw_ms": stats.get("ms"),
    }
    if "model_resources_id" in resolved:
        row["model_resources_id"] = resolved["model_resources_id"]
        row["material_resources_id"] = resolved["material_resources_id"]
    if "creature_model_id" in resolved:
        row["creature_model_id"] = resolved["creature_model_id"]
    return row


# ---------------------------------------------------------------- validation

def check_row(row: dict, out: Path, model_exists: bool = True) -> list[str]:
    """Every reason this row is not a render. Empty list = a render.

    The three planted defects `--self-test` ships are one per rule here: a row
    without provenance, a `generated` origin in a served path, and a row for a
    display id whose model the build does not carry.
    """
    problems: list[str] = []
    label = row.get("display_id")
    for field in REQUIRED:
        value = row.get(field)
        if value is None or value == "" or value == []:
            if field == "texture_fdids" and isinstance(value, list):
                continue  # an untextured draw is a rendered row; it is counted, not refused
            problems.append(f"provenance-incomplete: display {label} has no {field}")
    renderer = row.get("renderer") if isinstance(row.get("renderer"), dict) else {}
    for field in RENDERER_REQUIRED:
        if not str(renderer.get(field) or "").strip():
            problems.append(
                f"provenance-incomplete: display {label} renderer has no {field}")
    origin = row.get("origin")
    if origin != "client":
        problems.append(
            f"origin-invalid: display {label} origin is {origin!r}; a client "
            f"render's origin is 'client'")
    if origin == "generated":
        problems.append(
            f"generated-in-served-path: display {label} is origin=generated in "
            f"the served render cache ({row.get('file')})")
    if not model_exists:
        problems.append(
            f"model-missing: display {label} has no model in build {row.get('build')}; "
            f"it is an absence, not a render")
    name = row.get("file")
    if name:
        path = out / str(name)
        if not path.is_file():
            problems.append(f"bytes-mismatch: display {label} file {name} is not in the cache")
        else:
            if path.stat().st_size != row.get("bytes"):
                problems.append(
                    f"bytes-mismatch: display {label} file is {path.stat().st_size} "
                    f"bytes, row says {row.get('bytes')}")
            digest = sha256(path)
            if digest != row.get("sha256"):
                problems.append(
                    f"sha-mismatch: display {label} file is {digest[:12]}, row says "
                    f"{str(row.get('sha256'))[:12]}")
    return problems


def merge_section(previous: dict, current: dict, derived: set[int]) -> dict:
    """This run's section merged into the kind's previous one.

    A run re-derives only the display ids it looked at. A full sweep with
    `--limit`, a sweep that died halfway, or any run whose `wanted` set is
    smaller than the kind's whole set must not delete the rows it never looked
    at: that is how a three-id probe orphaned 1,863 rendered files (issue
    #339). An id this run *did* derive is replaced by what this run found,
    absence included — the run's own measurement outranks a stale row.
    """
    covered = {str(int(value)) for value in derived}
    renders = {key: row for key, row in (previous.get("renders") or {}).items()
               if key not in covered}
    absences = {key: row for key, row in (previous.get("absences") or {}).items()
                if key not in covered}
    kept = len(renders) + len(absences)
    renders.update(current["renders"])
    absences.update(current["absences"])
    merged = dict(current)
    merged["renders"] = dict(sorted(renders.items(), key=lambda pair: int(pair[0])))
    merged["absences"] = dict(sorted(absences.items(), key=lambda pair: int(pair[0])))
    run = dict(current.get("run") or {})
    run["kept"] = kept
    run["covers"] = len(renders) + len(absences)
    merged["run"] = run
    return merged


def orphaned_files(manifest: dict, out: Path) -> list[str]:
    """Every image in the cache directory that no row names.

    A file without a row is served by nobody: the page asks this manifest
    before it points at the model route, so an orphaned file is a silent 404
    rather than a visible one. Only a run that derives a file's provenance can
    repair it, so the answer is a full run, never a row borrowed from a
    sibling display id.
    """
    named: set[str] = set()
    kinds = manifest.get("kinds") if isinstance(manifest, dict) else None
    if isinstance(kinds, dict):
        for section in kinds.values():
            if not isinstance(section, dict):
                continue
            for row in (section.get("renders") or {}).values():
                if isinstance(row, dict) and row.get("file"):
                    named.add(str(row["file"]))
    return sorted(path.name for path in out.glob("*.webp")
                  if path.name not in named)


def check_manifest(manifest: dict, out: Path) -> list[str]:
    problems: list[str] = []
    kinds = manifest.get("kinds")
    if not isinstance(kinds, dict) or not kinds:
        return ["provenance-incomplete: manifest carries no kinds section"]
    for kind, section in sorted(kinds.items()):
        section = section if isinstance(section, dict) else {}
        raw_renders = section.get("renders")
        renders: dict = raw_renders if isinstance(raw_renders, dict) else {}
        for key, row in sorted(renders.items()):
            if str(row.get("display_id")) != str(key):
                problems.append(
                    f"provenance-incomplete: manifest key {kind}:{key} holds display "
                    f"{row.get('display_id')}")
            if str(row.get("kind")) != str(kind):
                problems.append(
                    f"provenance-incomplete: manifest key {kind}:{key} is a "
                    f"{row.get('kind')!r} row")
            problems.extend(check_row(row, out))
        raw_absences = section.get("absences")
        absences: dict = raw_absences if isinstance(raw_absences, dict) else {}
        for key, entry in sorted(absences.items()):
            if entry.get("value", 1) is not None:
                problems.append(f"model-missing: absence {kind}:{key} carries a value")
        # One display id, one answer. A row and an absence for the same id is a
        # manifest contradicting itself; a run that re-derives the id resolves
        # it, so the finding names what the next run repairs.
        for key in sorted(set(renders) & set(absences)):
            problems.append(f"duplicate-row: {kind}:{key} is both a render and "
                            "an absence")
    for name in orphaned_files(manifest, out):
        problems.append(f"orphaned-file: {name} has no row in manifest.json")
    return problems


# ---------------------------------------------------------------- sources

def check_sources(source: str, recipe: str) -> tuple[list[str], list[str]]:
    """Every column the code reads is in the recipe, and every column it names is declared.

    Two directions, because one alone is a half-check: a declared column the
    recipe dropped is a document that no longer describes the code, and a column
    in the source that `COLUMNS` does not hold is a worker inventing a hop.
    """
    problems: list[str] = []
    checked: list[str] = []
    for table, column, _why in COLUMNS:
        checked.append(f"{table}.{column}")
        if f"{table}.{column}" not in recipe:
            problems.append(
                f"sources-undocumented: {table}.{column} is read by the code and "
                f"model-geometry.md does not name it")
    declared = {f"{table}.{column}" for table, column, _why in COLUMNS}
    for name in sorted(set(SLOT_COLUMN.findall(source))):
        if not any(f"{table}.{name}" in declared for table in
                   ("ItemDisplayInfo", "TextureFileData", "CreatureDisplayInfo")):
            problems.append(
                f"sources-unlisted: {name} appears in the source but is not in "
                f"COLUMNS, so --check-sources cannot vouch for it")
    return problems, checked


# ---------------------------------------------------------------- self-test

def _fixture_row(out: Path) -> dict:
    payload = b"RIFF\x1a\x00\x00\x00WEBPVP8 " + b"\x00" * 32
    path = out / "item-30606.webp"
    path.write_bytes(payload)
    return {
        "display_id": 30606, "kind": "item", "origin": "client", "build": BUILD,
        "m2_fdid": 148234, "skin_fdid": 491268, "texture_fdids": [148236],
        "renderer": {"name": "render_object.js", "version": "0" * 16},
        "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
        "file": "item-30606.webp",
    }


def self_test() -> int:
    """Six planted defects, each refused by name, and a clean row that passes.

    Three are provenance rules for one row (`check_row`); three are the
    cache-wide rules this file grew after #339 — a subset run keeps the rows it
    never looked at, a file no row names is a finding rather than an invisible
    orphan, and one display id gets one answer.
    """
    root = Path(tempfile.mkdtemp(prefix="backfill-self-"))
    try:
        out = root / "render"
        out.mkdir()
        clean = _fixture_row(out)
        problems = check_row(clean, out)
        if problems:
            raise SystemExit(f"self-test: the clean row is refused: {problems}")
        print("PASS clean -> a complete row with a matching file is a render")

        no_provenance = dict(clean)
        no_provenance.pop("sha256")
        hits = [p for p in check_row(no_provenance, out) if p.startswith("provenance-incomplete")]
        if not hits:
            raise SystemExit("self-test: a render without provenance survived")
        print(f"PASS render-without-provenance -> {hits[0]}")

        generated = dict(clean, origin="generated")
        hits = [p for p in check_row(generated, out) if p.startswith("generated-in-served-path")]
        if not hits:
            raise SystemExit("self-test: a generated origin in a served path survived")
        print(f"PASS generated-in-served-path -> {hits[0]}")

        hits = [p for p in check_row(clean, out, model_exists=False)
                if p.startswith("model-missing")]
        if not hits:
            raise SystemExit("self-test: a display id with no model survived as a render")
        print(f"PASS display-with-no-model -> {hits[0]}")

        # Issue #339: a run derives only the display ids it looked at, so it
        # must merge into the kind's section instead of replacing it. The test
        # drives `publish_section`, the only writer of the manifest, because a
        # merge helper proved in isolation stays green with the call unhooked.
        twin_file = out / "item-30607.webp"
        twin_file.write_bytes(b"RIFF\x1a\x00\x00\x00WEBPVP8 " + b"\x00" * 40)
        twin = dict(clean, display_id=30607, file=twin_file.name,
                    bytes=twin_file.stat().st_size,
                    sha256=hashlib.sha256(twin_file.read_bytes()).hexdigest())
        renderer = {"name": "render_object.js", "version": "0" * 16}
        publish_section(out, "item", {"run": {"display_ids": 2}, "renders":
                                      {"30606": clean, "30607": twin},
                                      "absences": {}}, [30606, 30607],
                        renderer=renderer)
        manifest = publish_section(out, "item", {"run": {"display_ids": 1},
                                                "renders": {"30606": clean},
                                                "absences": {}}, [30606],
                                   renderer=renderer)
        section = manifest["kinds"]["item"]
        if sorted(section["renders"]) != ["30606", "30607"]:
            raise SystemExit("self-test: a one-id run deleted the row it never "
                             f"looked at: {sorted(section['renders'])}")
        if section["run"].get("kept") != 1:
            raise SystemExit(f"self-test: the merge kept {section['run'].get('kept')} "
                             "rows, expected 1")
        print("PASS limited-run-merge -> a one-id run kept the other row (kept=1)")

        absence = {"30607": {"value": None, "reason": "not_recorded",
                             "source": "ItemDisplayInfo.30607",
                             "text": "the build has no ItemDisplayInfo row for "
                                     "display 30607"}}
        manifest = publish_section(out, "item", {"run": {"display_ids": 1},
                                                "renders": {}, "absences": absence},
                                   [30607], renderer=renderer)
        section = manifest["kinds"]["item"]
        if "30607" in section["renders"] or "30607" not in section["absences"]:
            raise SystemExit("self-test: a re-derived absence kept the stale render row")
        print("PASS re-derived-absence -> the stale render for 30607 is gone")

        # The blindness half: a file no row names used to pass --check-manifest.
        short = {"kinds": {"item": {"renders": {"30606": clean}, "absences": {}}}}
        hits = [p for p in check_manifest(short, out) if p.startswith("orphaned-file")]
        if not any("item-30607.webp" in hit for hit in hits):
            raise SystemExit("self-test: a file no row names survived --check-manifest")
        print(f"PASS orphaned-file -> {next(h for h in hits if '30607' in h)}")

        complete = {"kinds": {"item": {"renders": {"30606": clean, "30607": twin},
                                       "absences": {}}}}
        stray = [p for p in check_manifest(complete, out)
                 if p.startswith(("orphaned-file", "duplicate-row"))]
        if stray:
            raise SystemExit(f"self-test: a complete manifest was refused as "
                             f"orphaned or duplicated: {stray[0]}")
        print("PASS complete-manifest -> every file named by a row, one answer per id")

        both = {"kinds": {"item": {"renders": {"30606": clean},
                                   "absences": {"30606": absence["30607"]}}}}
        hits = [p for p in check_manifest(both, out)
                if p.startswith("duplicate-row")]
        if not any("item:30606" in hit for hit in hits):
            raise SystemExit("self-test: an id listed as a render and an absence "
                             "survived --check-manifest")
        print(f"PASS duplicate-row -> {hits[0]}")

        source = Path(__file__).read_text(encoding="utf-8")
        recipe_ok = RECIPE.read_text(encoding="utf-8") if RECIPE.is_file() else ""
        problems, checked = check_sources(source, recipe_ok)
        if problems:
            raise SystemExit(f"self-test: the live source/recipe pair is red: {problems}")
        print(f"PASS sources -> {len(checked)} columns named in model-geometry.md")

        # Built from pieces so this file does not itself carry the literal the
        # scan refuses: a self-test that plants its defect as a string constant in
        # the module it scans makes every clean run red.
        invented = "ModelMaterialResourcesID_" + "1"
        planted = source + f"\n{invented} = 0\n"
        problems, _checked = check_sources(planted, recipe_ok)
        hits = [p for p in problems if invented in p]
        if not hits:
            raise SystemExit("self-test: an undocumented column survived --check-sources")
        print(f"PASS undocumented-column -> {hits[0]}")
        return 0
    finally:
        import shutil
        shutil.rmtree(root, ignore_errors=True)


# ---------------------------------------------------------------- the check

def check_against_spike(cache: Path, out: Path, limit: int = 0) -> int:
    """Re-render the spike's subjects through this module and compare hashes.

    The expectation is `lab/models/manifest.json`, committed by the spike and
    reviewed by its card: an expectation dumped from this tool would pass
    forever, including through a regression.
    """
    expected_path = LAB / "manifest.json"
    if not expected_path.is_file():
        raise SystemExit(f"backfill: no spike manifest at {expected_path}")
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    spike = _spike()
    tables = Tables(cache / "tables")
    renderer = renderer_identity(spike)
    raw, work = cache / "raw", cache / "work"
    raw.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    failures = 0
    subjects = expected.get("subjects") or []
    if limit:
        subjects = subjects[:limit]
    for subject in subjects:
        display_id = int(subject["display_id"])
        resolved = (resolve_item(display_id, tables) if subject["kind"] == "item"
                    else resolve_creature(display_id, tables))
        if resolved.get("gap"):
            print(f"FAIL {subject['kind']} {display_id}: {resolved['detail']}")
            failures += 1
            continue
        camera = {"yaw": subject["camera"]["yaw_deg"],
                  "pitch": subject["camera"]["pitch_deg"]}
        saved = CAMERA[resolved["kind"]]
        CAMERA[resolved["kind"]] = camera
        try:
            row = render_display(display_id, resolved, spike, raw, work, out, renderer)
        except Failure as failure:
            print(f"FAIL {subject['kind']} {display_id}: {failure}")
            failures += 1
            continue
        finally:
            CAMERA[resolved["kind"]] = saved
        want = subject["out_sha256"]
        got = row["sha256"]
        if got == want:
            print(f"PASS {subject['kind']:8} {display_id:>7}  {got[:16]}…  "
                  f"{row['bytes']} bytes (spike: {subject['out_bytes']})")
        else:
            print(f"FAIL {subject['kind']} {display_id}: {got[:16]}… != {want[:16]}…")
            failures += 1
    return 0 if failures == 0 else 1


def _spike():
    """`lab/models/spike.py`, imported only by the paths that draw something.

    Its import resolves the WoWDBDefs checkout and the format library and exits
    when either is absent, so `--self-test` and `--check-sources` must never
    import it.
    """
    if str(LAB) not in sys.path:
        sys.path.insert(0, str(LAB))
    import spike
    return spike


# ---------------------------------------------------------------- the run

def publish_section(out: Path, kind: str, section: dict, derived: list[int],
                    displays: list[int] | None = None,
                    renderer: dict | None = None) -> dict:
    """Merge one kind's run section into the cache's manifest and write it.

    This is the only writer of `manifest.json`, so the merge rule lives here
    rather than in `run()`: a self-test that proved `merge_section` alone would
    stay green with the call site unhooked, which is the defect it exists to
    catch. One cache serves both pages, so a second kind's run merges into the
    manifest instead of replacing it, and each kind keeps its own run report —
    a creature run must not look like it drew the items.
    """
    target = out / "manifest.json"
    previous: dict = {}
    if target.is_file():
        try:
            previous = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
    kinds = previous.get("kinds") if isinstance(previous, dict) else None
    if not isinstance(kinds, dict):
        # A one-kind cache written before this shape kept its rows at the top.
        kinds = {}
        old_kind = previous.get("kind") if isinstance(previous, dict) else None
        if isinstance(old_kind, str) and isinstance(previous.get("renders"), dict):
            kinds[old_kind] = {key: previous.get(key) for key in
                               ("run", "renders", "absences", "failures")}
    if displays:
        # A named display id is a spot-check or a page pin, not a sweep: the
        # run draws exactly these and merges into the manifest as usual, so a
        # two-model check never has to wait for the whole backfill.
        section["run"]["patched"] = len(derived)
    if isinstance(kinds.get(kind), dict):
        # Every run merges, not only a named-display one: a `--limit` probe or
        # a sweep that died halfway derives a subset, and replacing the section
        # with that subset deletes every row the run never looked at (#339).
        section = merge_section(kinds[kind], section, set(derived))
    kinds[kind] = section
    manifest = {
        "build": BUILD,
        "producer": "lab/models/backfill.py",
        "renderer": renderer or {},
        "render_px": SIZE,
        "out_px": FINAL,
        "kinds": dict(sorted(kinds.items())),
    }
    staged = target.with_suffix(".json.part")
    staged.write_text(json.dumps(manifest, indent=2, sort_keys=False) + "\n",
                      encoding="utf-8")
    staged.replace(target)
    return manifest


def run(kind: str, cache: Path, out: Path, database: Path, jobs: int,
        limit: int, displays: list[int] | None = None) -> int:
    spike = _spike()
    tables = Tables(cache / "tables")
    renderer = renderer_identity(spike)
    raw, work = cache / "raw", cache / "work"
    for directory in (raw, work, out):
        directory.mkdir(parents=True, exist_ok=True)

    if kind == "item":
        wanted = display_ids(database)
        resolve = lambda value: resolve_item(value, tables)
    else:
        wanted = sorted(int(key) for key in tables.displays)
        resolve = lambda value: resolve_creature(value, tables)
    if displays:
        # A named display id is a spot-check or a page pin, not a sweep: the
        # run draws exactly these and merges into the manifest as usual, so a
        # two-model check never has to wait for the whole backfill.
        wanted = sorted({int(value) for value in displays})
    if limit:
        wanted = wanted[:limit]

    started = time.perf_counter()
    renders: dict[str, dict] = {}
    absences: dict[str, dict] = {}
    failed: dict[str, int] = {}
    failure_detail: list[dict] = []
    bytes_total = 0

    def one(display_id: int):
        resolved = resolve(display_id)
        if resolved.get("gap"):
            return display_id, None, resolved
        try:
            return display_id, render_display(display_id, resolved, spike, raw, work,
                                              out, renderer), None
        except Failure as failure:
            return display_id, None, {"gap": failure.code, "detail": failure.detail}
        except Exception as error:  # noqa: BLE001 - classified, not swallowed
            return display_id, None, {"gap": "render-failed",
                                      "detail": f"{type(error).__name__}: {error}"[:300]}

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for display_id, row, gap in pool.map(one, wanted):
            if gap is not None:
                code = gap["gap"]
                if code not in FAILURES:
                    failed["render-failed"] = failed.get("render-failed", 0) + 1
                else:
                    failed[code] = failed.get(code, 0) + 1
                if len(failure_detail) < 40:
                    failure_detail.append({"display_id": display_id, "class": code,
                                           "detail": gap["detail"]})
                # The sentence names what is actually missing. `no-model` is the
                # build's own answer (ModelResourcesID_0 = 0); every other class
                # is this run failing to draw a model the build does carry, and
                # saying "the build does not carry a model" for those would be a
                # false statement beside a real id.
                source_table = ("ItemDisplayInfo" if kind == "item"
                                else "CreatureDisplayInfo")
                if code == "no-model":
                    reason = "not_recorded"
                    text = (f"the build does not carry a model for display "
                            f"{display_id} ({gap['detail']})")
                elif code == "no-row":
                    reason = "not_recorded"
                    text = (f"the build has no {source_table} row for display "
                            f"{display_id}")
                elif code == "blank":
                    reason = "not_computed"
                    text = (f"the model for display {display_id} drew nothing at "
                            f"{SIZE} px, so this site has no picture of it")
                elif code == "no-texture":
                    reason = "not_recorded"
                    text = (f"the build carries no texture page for display "
                            f"{display_id} ({gap['detail']})")
                else:
                    reason = "not_computed"
                    text = (f"the model for display {display_id} could not be "
                            f"drawn ({code}: {gap['detail']})")
                absences[str(display_id)] = {
                    "value": None, "reason": reason,
                    "source": f"{source_table}.{display_id}", "text": text,
                }
                continue
            assert row is not None
            problems = check_row(row, out)
            if problems:
                # A row this module cannot vouch for is a failure of the run, not
                # a render. Report it by name and keep it out of the manifest.
                failed["unprovenanced"] = failed.get("unprovenanced", 0) + 1
                failure_detail.append({"display_id": display_id,
                                       "class": "unprovenanced",
                                       "detail": problems[0]})
                continue
            renders[str(display_id)] = row
            bytes_total += row["bytes"]

    minutes = (time.perf_counter() - started) / 60
    section = {
        "run": {
            "minutes": round(minutes, 2),
            "display_ids": len(wanted),
            "rendered": len(renders),
            "failed": dict(sorted(failed.items())),
            "bytes": bytes_total,
            "jobs": jobs,
        },
        "renders": dict(sorted(renders.items(), key=lambda pair: int(pair[0]))),
        "absences": dict(sorted(absences.items(), key=lambda pair: int(pair[0]))),
        "failures": failure_detail,
    }
    # One cache serves both pages, so a second kind's run merges into the
    # manifest instead of replacing it. Each kind keeps its own run report: a
    # creature run must not look like it drew the items.
    manifest = publish_section(out, kind, section, wanted, displays, renderer)

    print(f"{kind}: {len(wanted)} display ids, {len(renders)} rendered, "
          f"{len(absences)} absent, {bytes_total / 1e6:.1f} MB, {minutes:.1f} min")
    for code, count in sorted(failed.items()):
        print(f"  failed {code:<14} {count}")
    orphans = orphaned_files(manifest, out)
    if orphans:
        # A file with no row is never served; saying the count out loud is the
        # only thing that makes a cache with more images than rows visible.
        print(f"  orphaned       {len(orphans)} image(s) no row names: "
              + ", ".join(orphans[:8]) + (" …" if len(orphans) > 8 else ""))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="backfill model renders into a cache")
    parser.add_argument("--cache", default=str(DEFAULT_CACHE))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--db", default=None)
    parser.add_argument("--kind", choices=("item", "creature"), default="item")
    parser.add_argument("--jobs", type=int, default=min(16, (os.cpu_count() or 4)))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--display", type=int, action="append", default=None,
                        metavar="DISPLAY_ID",
                        help="render only this display id (repeatable)")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--check-sources", action="store_true")
    parser.add_argument("--check", action="store_true",
                        help="re-render the two spike subjects and compare hashes")
    parser.add_argument("--check-manifest", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.check_sources:
        source = Path(__file__).read_text(encoding="utf-8")
        if not RECIPE.is_file():
            raise SystemExit(f"backfill: no recipe at {RECIPE}")
        problems, checked = check_sources(source, RECIPE.read_text(encoding="utf-8"))
        for column in checked:
            print(f"ok   {column}")
        if problems:
            for problem in problems:
                print(f"FAIL {problem}")
            print(f"FAIL — {len(problems)} source problem(s)")
            return 2
        print(f"PASS — {len(checked)} client column(s) are named in model-geometry.md")
        return 0
    cache, out = Path(args.cache), Path(args.out)
    if args.check:
        return check_against_spike(cache, out, args.limit)
    if args.check_manifest:
        target = out / "manifest.json"
        if not target.is_file():
            raise SystemExit(f"backfill: no manifest at {target}; run the backfill first")
        problems = check_manifest(json.loads(target.read_text(encoding="utf-8")), out)
        for problem in problems:
            print(f"FAIL {problem}")
        return 0 if not problems else 1
    database = Path(args.db) if args.db else client_db()
    return run(args.kind, cache, out, database, args.jobs, args.limit,
               args.display)


if __name__ == "__main__":
    sys.exit(main())
