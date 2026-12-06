#!/usr/bin/env python3
"""spike.py — draw an item and a creature from the game's own data, twice.

One command, no network in the render path unless the local client storage is
missing a file (then `wago.tools/api/casc/<fdid>?build=<build>`, recorded per
file in the manifest). Everything it reads is named by file data id and build:

    python3 lab/models/spike.py            # both subjects, two runs, manifest

Chain, all from the client's own tables (exported by `forge gamedata export`):

    item       display_id -> ItemDisplayInfo.ModelResourcesID_0
                          -> ModelFileData.FileDataID              (the M2)
               display_id -> ItemDisplayInfo.ModelMaterialResourcesID_0
                          -> TextureFileData.FileDataID            (the texture
                             the client puts in the M2's TXID-0 slot)
    creature   display_id -> CreatureDisplayInfo.ModelID
                          -> CreatureModelData.FileDataID          (the M2)
               display_id -> CreatureDisplayInfo.TextureVariationFileDataID_0
                          -> same, fills the TXID-0 slot

Exit 0 when every subject rendered twice to identical bytes, 1 when a render
failed, 2 when the data is not there (a named gap, never a blank image).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = Path(__file__).resolve().parent
WOW = Path(os.environ.get("NOTTHOTT_CLIENT", Path.home() / "notthott" / "wow-client"))
def _defs() -> Path:
    """The WoWDBDefs checkout forge needs.

    A worker checkout carries the licence stub only (`LAB`'s tree has
    `wowdbdefs/LICENSE.md` and no definitions), so the candidate list walks out
    to the main checkout before giving up. `manifest.json` is the marker: the
    stub does not have one.
    """
    env = os.environ.get("WOWDBDEFS")
    candidates = [Path(env)] if env else []
    rel = Path("wow-leveling/router/polestar/polestar/data/sources/wowdbdefs")
    candidates += [ROOT / rel] + [p / rel for p in ROOT.parents]
    for path in candidates:
        if (path / "manifest.json").is_file():
            return path
    raise SystemExit(f"spike: no WoWDBDefs checkout in {[str(c) for c in candidates]}")


DEFS = _defs()
FORGE = os.environ.get("FORGE", "forge")
BUILD = "1.60.1.71139"
WAGO = "https://wago.tools/api/casc/{fdid}?build=" + BUILD
# Every row this manifest writes is a `client` row: the art is Blizzard's,
# served for display and never committed. The credit is a row in ATTRIBUTION.md,
# named here rather than paraphrased, so `testing/vendor_gate.py` can resolve it
# against `wow-site/data/credits.json` and a reworded ledger turns that red.
ORIGIN = "client"
ATTRIBUTION = "WoW: Forever client files (DB2 tables, DBCache, WDB caches)"

# The two subjects this spike renders, and the one it proves cannot be rendered.
SUBJECTS = [
    {"kind": "item", "name": "Thunderfury, Blessed Blade of the Windseeker",
     "item_id": 19019, "display_id": 30606,
     "camera": {"yaw": -75, "pitch": 12}},
    {"kind": "creature", "name": "a kobold (creature display 127670)",
     "display_id": 127670,
     "camera": {"yaw": -20, "pitch": 8}},
]
ABSENT = {"kind": "item", "name": "Recruit's Shirt", "item_id": 38, "display_id": 6048}

TABLES = {
    "item": ["ItemDisplayInfo", "ModelFileData", "TextureFileData"],
    "creature": ["CreatureDisplayInfo", "CreatureModelData"],
}

SIZE = 512          # render size; the site crops to 256 (see README)
FINAL = 256
WEBP_QUALITY = None  # lossless: bytes must not depend on an encoder heuristic

# The rasteriser needs @wowserhq/format, which is a gitignored node_modules tree.
# A checkout has it; a worker worktree does not, and the library sits in the
# primary checkout one or two directories up. Resolve it once, here, and hand it
# to every child, so a worktree run needs no exported environment.
FORMAT_REL = Path("wow-sync/router/scripts/icons/node_modules/@wowserhq/format")


def _format_lib() -> Path:
    env = os.environ.get("WOWSER_FORMAT")
    candidates = [Path(env)] if env else []
    candidates += [ROOT / FORMAT_REL] + [p / FORMAT_REL for p in ROOT.parents]
    for path in candidates:
        if (path / "package.json").is_file():
            return path
    raise SystemExit(f"spike: no @wowserhq/format in {[str(c) for c in candidates]}")


FORMAT = _format_lib()


def _format_version() -> str:
    try:
        return json.loads((FORMAT / "package.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


# ---------------------------------------------------------------- plumbing

def run(argv, **kw):
    done = subprocess.run([str(a) for a in argv], capture_output=True, text=True, **kw)
    return done


def tables_table(name: str, cache: Path) -> Path:
    path = cache / f"{name}.csv"
    if path.is_file() and path.stat().st_size > 32:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    done = run([FORGE, "gamedata", "export", "--wow", WOW, "--table", name,
                "--defs", DEFS, "--out", path])
    if done.returncode != 0 or not path.is_file():
        raise SystemExit(f"spike: forge could not export {name}: "
                         f"{(done.stderr or done.stdout).strip()[:300]}")
    return path


def rows(path: Path) -> list:
    import csv
    with path.open(encoding="utf-8", errors="replace") as fh:
        return list(csv.DictReader(fh))


def by_id(path: Path, key: str = "ID") -> dict:
    return {r[key]: r for r in rows(path)}


def candidates_by_resources(path: Path) -> dict:
    """ModelResourcesID -> every candidate FileDataID carrying that model.

    121,133 rows over 73,742 model resources: most resources own exactly one
    file, but 2,756 own several (up to 39). Guessing the first or last is how a
    render silently draws the wrong object, so the caller gets the whole list and
    `pick_m2` decides by magic bytes.
    """
    out: dict[str, list[int]] = {}
    for row in rows(path):
        fdid = (row.get("FileDataID") or "").strip()
        res = (row.get("ModelResourcesID") or "").strip()
        if fdid and res:
            out.setdefault(res, []).append(int(fdid))
    return {k: sorted(v) for k, v in out.items()}


def pick_m2(candidates: list[int], raw: Path, provenance: dict) -> tuple[int, Path] | None:
    """The candidate that is actually an M2, by its own magic (MD20 / MD21)."""
    for fdid in candidates:
        path = fetch(fdid, ".m2", raw, provenance)
        if path is None:
            continue
        if path.read_bytes()[:4] in (b"MD20", b"MD21"):
            return fdid, path
    return None


def fetch(fdid: int, suffix: str, raw: Path, provenance: dict) -> Path | None:
    """One client file: local storage first, wago.tools only when it is absent."""
    target = raw / f"{fdid}{suffix}"
    if target.is_file() and target.stat().st_size > 16:
        provenance[str(fdid)] = {"source": "local", "bytes": target.stat().st_size}
        return target
    raw.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    done = run([FORGE, "gamedata", "file", "--wow", WOW, "--defs", DEFS,
                "--fdid", fdid, "--out", part])
    if done.returncode == 0 and part.is_file() and part.stat().st_size > 16:
        part.replace(target)
        provenance[str(fdid)] = {"source": "local", "bytes": target.stat().st_size}
        return target
    local_error = (done.stderr or done.stdout).strip().splitlines()
    part.unlink(missing_ok=True)
    curl = run(["curl", "-sS", "--fail", "-o", part, WAGO.format(fdid=fdid)])
    if curl.returncode == 0 and part.is_file() and part.stat().st_size > 16:
        part.replace(target)
        provenance[str(fdid)] = {
            "source": "wago.tools", "bytes": target.stat().st_size,
            "local_refusal": local_error[-1][:200] if local_error else "",
        }
        return target
    part.unlink(missing_ok=True)
    provenance[str(fdid)] = {"source": "absent",
                             "local_refusal": local_error[-1][:200] if local_error else "",
                             "wago_error": (curl.stderr or "").strip()[:200]}
    return None


def sfid_and_txids(m2: Path) -> tuple[int, list[int]]:
    """The M2's own SKIN fileDataID (SFID) and its texture slots (TXID)."""
    data = m2.read_bytes()
    at = data.rfind(b"SFID", max(0, len(data) - 4 * 1024 * 1024))
    if at < 0:
        raise SystemExit(f"spike: {m2.name} carries no SFID chunk")
    sfid = struct.unpack("<I", data[at + 8:at + 12])[0]
    tx = []
    at = data.rfind(b"TXID")
    if at >= 0:
        n = struct.unpack("<I", data[at + 4:at + 8])[0] // 4
        tx = [struct.unpack("<I", data[at + 8 + i * 4:at + 12 + i * 4])[0] for i in range(n)]
    return sfid, tx


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- resolution

def resolve(subject: dict, cache: Path) -> dict:
    """display id -> the file data ids that make the render, or a named gap."""
    if subject["kind"] == "item":
        info = by_id(tables_table("ItemDisplayInfo", cache)).get(str(subject["display_id"]))
        if info is None:
            return {"gap": "no-model", "detail": "ItemDisplayInfo has no row for this display id"}
        mres = (info.get("ModelResourcesID_0") or "0").strip()
        if mres in ("0", ""):
            return {"gap": "no-model",
                    "detail": f"ItemDisplayInfo.ModelResourcesID_0 = {mres or '0'}"}
        candidates = candidates_by_resources(tables_table("ModelFileData", cache)).get(mres, [])
        if not candidates:
            return {"gap": "no-model", "detail": f"ModelFileData holds no file for resource {mres}"}
        tex_by_res = {}
        for row in rows(tables_table("TextureFileData", cache)):
            tex_by_res.setdefault(row.get("MaterialResourcesID", ""), row.get("FileDataID", ""))
        mat = (info.get("ModelMaterialResourcesID_0") or "0").strip()
        return {
            "model_fdid": candidates[0],
            "model_candidates": candidates,
            "filled_texture_fdid": int(tex_by_res[mat]) if tex_by_res.get(mat) else None,
            "model_resources_id": int(mres),
            "material_resources_id": int(mat) if mat not in ("0", "") else 0,
        }
    disp = by_id(tables_table("CreatureDisplayInfo", cache)).get(str(subject["display_id"]))
    if disp is None:
        return {"gap": "no-model", "detail": "CreatureDisplayInfo has no row for this display id"}
    model = by_id(tables_table("CreatureModelData", cache)).get(disp["ModelID"])
    if model is None:
        return {"gap": "no-model", "detail": f"CreatureModelData has no ID {disp['ModelID']}"}
    var = int((disp.get("TextureVariationFileDataID_0") or "0").strip() or 0)
    return {
        "model_fdid": int(model["FileDataID"]),
        "model_candidates": [int(model["FileDataID"])],
        "filled_texture_fdid": var or None,
        "creature_model_id": int(disp["ModelID"]),
    }


# ---------------------------------------------------------------- one render

def render_once(job: dict, out_png: Path, work: Path) -> dict:
    job = dict(job, out=str(out_png))
    job_path = work / f"{out_png.stem}.job.json"
    job_path.write_text(json.dumps(job, indent=2) + "\n", encoding="utf-8")
    started = time.perf_counter()
    env = dict(os.environ, WOWSER_FORMAT=str(FORMAT))
    done = run(["node", LAB / "render_object.js", "--job", job_path], env=env)
    ms = (time.perf_counter() - started) * 1000
    if done.returncode != 0 or not out_png.is_file():
        raise RuntimeError(f"render failed: {(done.stderr or done.stdout).strip()[:400]}")
    stats = json.loads(done.stdout.strip().splitlines()[-1])
    stats["ms"] = round(ms, 1)
    stats["png_bytes"] = out_png.stat().st_size
    stats["png_sha256"] = sha256(out_png)
    return stats


def to_webp(png: Path, webp: Path) -> dict:
    """Trim to the drawn pixels, square the box, downscale, encode losslessly."""
    from PIL import Image
    if webp.is_file():
        webp.unlink()
    started = time.perf_counter()
    image = Image.open(png).convert("RGBA")
    box = image.getchannel("A").getbbox()
    if box is None:
        raise RuntimeError(f"{png.name} drew nothing")
    trimmed = image.crop(box)
    side = max(trimmed.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(trimmed, ((side - trimmed.width) // 2, (side - trimmed.height) // 2))
    final = square.resize((FINAL, FINAL), Image.LANCZOS)
    final.save(webp, "WEBP", lossless=True, method=6, exact=True)
    return {
        "crop_px": trimmed.size, "square_px": side, "out_px": FINAL,
        "resize": "LANCZOS", "sharpen": "none", "webp_lossless": True,
        "webp_bytes": webp.stat().st_size, "webp_sha256": sha256(webp),
        "postprocess_ms": round((time.perf_counter() - started) * 1000, 1),
    }


# ---------------------------------------------------------------- absence

def absence_sentence(subject: dict, resolved: dict) -> dict:
    """The site's own absence wrapper: {value, reason, source, text}.

    `wow-site/absence.py` owns this shape and refuses a reason it does not know.
    An absent model is `not_recorded` (the build has no value for this fact) and
    the sentence starts from the engine's own `client_fact` wording, so the
    spike quotes the registry instead of inventing a phrase beside it. A render
    never falls back to a broken image.
    """
    sys.path.insert(0, str(ROOT / "wow-site"))
    import absence  # the site's engine, imported rather than re-implemented
    text = (f"{absence.client_fact('model')} for display {subject['display_id']} "
            f"({resolved['detail']})")
    entry = absence.missing("not_recorded", f"ItemDisplayInfo.{subject['display_id']}", text=text)
    entry["display_id"] = subject["display_id"]
    entry["build"] = BUILD
    return entry


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=str(LAB / "cache"))
    ap.add_argument("--out", default=str(LAB / "out"))
    ap.add_argument("--runs", type=int, default=2)
    args = ap.parse_args()
    cache, out = Path(args.cache), Path(args.out)
    raw, work = cache / "raw", cache / "work"
    for d in (cache / "tables", raw, work, out):
        d.mkdir(parents=True, exist_ok=True)
    spike_started = time.perf_counter()

    manifest = {"build": BUILD, "client": str(WOW), "renderer":
                {"entry": "lab/models/render_object.js",
                 "rasteriser": "wow-sync/router/scripts/avatars/render_bust.js",
                 "format_lib": f"@wowserhq/format {_format_version()}",
                 "licence": "MIT"},
                "render_px": SIZE, "out_px": FINAL, "subjects": [], "absent": None}
    failures = 0

    for subject in SUBJECTS:
        resolved = resolve(subject, cache / "tables")
        if resolved.get("gap"):
            print(f"spike: {subject['name']} is a named gap: {resolved['detail']}", file=sys.stderr)
            failures += 1
            continue
        provenance: dict = {}
        picked = pick_m2(resolved["model_candidates"], raw, provenance)
        if picked is None:
            print(f"spike: none of {resolved['model_candidates']} is an M2 the build carries",
                  file=sys.stderr)
            failures += 1
            continue
        m2_fdid, m2 = picked
        resolved = dict(resolved, model_fdid=m2_fdid)
        skin_fdid, txids = sfid_and_txids(m2)
        skin = fetch(skin_fdid, ".skin", raw, provenance)
        if skin is None:
            print(f"spike: M2 {m2_fdid} names SKIN {skin_fdid} and the build does not carry it",
                  file=sys.stderr)
            failures += 1
            continue
        surfaces = {}
        filled = resolved.get("filled_texture_fdid")
        for slot, txid in enumerate(txids):
            fdid = txid or filled
            if not fdid:
                continue
            blp = fetch(int(fdid), ".blp", raw, provenance)
            if blp is not None:
                surfaces[str(slot)] = {"blp": str(blp)}
        job = {"m2": str(m2), "skin": str(skin), "surfaces": surfaces, "size": SIZE,
               **subject["camera"]}
        runs = []
        for n in range(args.runs):
            png = work / f"{subject['kind']}-{subject['display_id']}-run{n}.png"
            stats = render_once(job, png, work)
            webp = work / f"{subject['kind']}-{subject['display_id']}-run{n}.webp"
            stats.update(to_webp(png, webp))
            runs.append(stats)
        final = out / f"{subject['kind']}-{subject['display_id']}.webp"
        final.write_bytes((work / f"{subject['kind']}-{subject['display_id']}-run0.webp").read_bytes())
        identical = len({r["png_sha256"] for r in runs}) == 1 and \
                    len({r["webp_sha256"] for r in runs}) == 1
        if not identical:
            failures += 1
        manifest["subjects"].append({
            **{k: subject.get(k) for k in ("kind", "name", "item_id", "npc_id", "display_id")},
            "build": BUILD, "origin": ORIGIN, "attribution": ATTRIBUTION,
            "resolved": resolved, "files": provenance,
            "m2": {"path": str(m2.name), "sha256": sha256(m2)},
            "skin_fdid": skin_fdid,
            "surface_slots": sorted(int(s) for s in surfaces),
            "camera": {"yaw_deg": subject["camera"]["yaw"],
                       "pitch_deg": subject["camera"]["pitch"]},
            "render_ms": [r["ms"] for r in runs],
            "postprocess_ms": [r["postprocess_ms"] for r in runs],
            "png_sha256": [r["png_sha256"] for r in runs],
            "webp_sha256": [r["webp_sha256"] for r in runs],
            "webp_bytes": [r["webp_bytes"] for r in runs],
            "identical": identical,
            "out": str(final.relative_to(ROOT)),
            "out_sha256": sha256(final),
            "out_bytes": final.stat().st_size,
        })

    resolved = resolve(ABSENT, cache / "tables")
    if resolved.get("gap"):
        entry = absence_sentence(ABSENT, resolved)
        manifest["absent"] = entry
        (LAB / f"absence-{ABSENT['display_id']}.json").write_text(
            json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    else:
        print("spike: the absence subject resolved to a model; the demo is wrong",
              file=sys.stderr)
        failures += 1

    manifest["runs_per_subject"] = args.runs
    spike_ms = (time.perf_counter() - spike_started) * 1000
    manifest["spike_wall_ms"] = round(spike_ms, 1)
    (LAB / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                       encoding="utf-8")
    for s in manifest["subjects"]:
        print(f"{s['kind']:8} {s['display_id']:>7}  {s['render_ms']} ms  "
              f"{s['webp_bytes']} B  identical={s['identical']}  {s['out_sha256'][:16]}")
    if manifest["absent"]:
        print(f"absence  {manifest['absent']['display_id']:>6}  {manifest['absent']['text']}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
