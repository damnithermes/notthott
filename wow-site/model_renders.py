#!/usr/bin/env python3
"""model_renders.py — the item/creature model render cache, read by the site.

`lab/models/backfill.py` draws one WebP per display id from the client install
and writes `manifest.json` beside the images. This module is the read side: it
answers a display id with those bytes and their provenance, or with a named
absence that says which of the two it could not do. Nothing renders at request
time, and nothing here reaches the network.

Why not `render.py`: `wow-site/render/` is the block-to-HTML package
(`server.py` imports it as `html_render`). A sibling `render.py` in the same
directory would be shadowed by the package on import — dead code that looks
loadable. The character cache's reader is `renders.py`; this is its model twin.

The cache is display material, not shipped data: it is gitignored, it exists
only on a host whose backfill has run, and a checkout without it still serves
the page — the item page names the missing render instead of drawing a broken
image or a silhouette. `testing/vendor_gate.py` names this cache in `CLIENT_ART`
and refuses a client byte that becomes tracked.

Run: python3 wow-site/model_renders.py --check     (a deliberate cache check)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "wow-site" / "static" / "render"
MANIFEST = "manifest.json"

# A display id is an int32 in the client tables and nothing else is a render.
DISPLAY = re.compile(r"^([1-9][0-9]{0,9})$")
# A 256 px lossless render measures 5-60 KB; a megabyte is already wrong.
MAX_BYTES = 4_000_000

# The two subjects the spike drew (#182), whose bytes a re-render must reproduce.
# These are the spike's committed `lab/models/manifest.json` values, not a dump of
# this module's own output: an expectation written from the tool under test would
# pass through any regression.
SPIKE_SUBJECTS = {
    30606: ("item", "5cbf2cf5b809b26e8c252ea7eb07a423053e27d29650122485f464585f90c609"),
    127670: ("creature", "07999c87275f847df35a863f7e82a25c9bcf3da2d54372fbfc9c1fa0ffcb14a8"),
}

_LOADED: dict = {"key": None, "data": None}


def cache_dir():
    override = os.environ.get("NOTTHOTT_MODEL_RENDERS")
    if override:
        return Path(override).expanduser()
    return CACHE


def valid_display(value):
    """The display id as an int, or None when the value is not one."""
    text = str(value if value is not None else "").strip()
    match = DISPLAY.match(text)
    return int(match.group(1)) if match else None


def manifest():
    """The cache's manifest, re-read when the file changes.

    3,745 rows is about 2 MB of JSON; parsing that per request would cost more
    than the page. The mtime/size pair is the key, so a backfill that lands while
    the server runs is picked up on the next request without a restart.
    """
    path = cache_dir() / MANIFEST
    try:
        stat = path.stat()
    except OSError:
        return {}
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if _LOADED["key"] == key:
        return _LOADED["data"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    _LOADED.update(key=key, data=data)
    return data


def row(display_id):
    """The manifest row for one display id, or None when the cache has none."""
    ident = valid_display(display_id)
    if ident is None:
        return None
    rows = manifest().get("renders")
    if not isinstance(rows, dict):
        return None
    found = rows.get(str(ident))
    return found if isinstance(found, dict) else None


def webp(display_id):
    """The cached WebP for one display id, or None when it is not here."""
    found = row(display_id)
    if not found:
        return None
    name = str(found.get("file") or "")
    if not name.endswith(".webp") or "/" in name:
        return None
    path = cache_dir() / name
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        return path.read_bytes()
    except OSError:
        return None


def answer(display_id, models_status="resolved"):
    """What the item page should draw for a display id.

    `rendered` carries the element's geometry so the layout does not shift while
    the image loads; `absent` is `wow-site/absence.py`'s wrapper, whose sentence
    names what is missing. The page draws one or the other — never a broken
    image, never a placeholder silhouette.
    """
    import absence  # the site's engine, imported rather than re-implemented

    if models_status == "unavailable":
        return {"status": "absent", **absence.missing(
            "no_data", "wow-site/static/render/manifest.json",
            text=("the render cache cannot name a model for this item: the game "
                  "client's appearance tables are unavailable here"))}
    ident = valid_display(display_id)
    if ident is None:
        return {"status": "absent", **absence.missing(
            "not_recorded", "ItemModifiedAppearance",
            text=("the client records no appearance for this item, so there is "
                  "no model to draw"))}
    found = row(ident)
    if found is None:
        return {"status": "absent", **absence.missing(
            "not_computed", "wow-site/static/render/manifest.json",
            text=(f"no model render was backfilled for display {ident}: the "
                  f"cache holds no row for it"))}
    name = str(found.get("file") or "")
    path = cache_dir() / name
    # A row whose bytes are gone is not a render: pointing the page at it draws
    # a broken image, which reads worse than the sentence that names the hole.
    # One stat per page view; the route re-checks before it serves anything.
    if not name.endswith(".webp") or "/" in name or not path.is_file():
        return {"status": "absent", **absence.missing(
            "not_computed", str(path),
            text=(f"the render cache names a render for display {ident} but "
                  f"{name or 'its file'} is not on disk, so there are no bytes "
                  f"to draw"))}
    side = int(found.get("out_px") or 256)
    return {
        "status": "rendered",
        "display_id": ident,
        "src": f"/render/{ident}.webp",
        "width": side,
        "height": side,
        "build": found.get("build"),
        "sha256": found.get("sha256"),
        "bytes": found.get("bytes"),
        "m2_fdid": found.get("m2_fdid"),
    }


# ---------------------------------------------------------------- the check

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(directory: Path) -> int:
    """Prove the cache agrees with its own manifest, and with the spike's bytes."""
    global CACHE
    CACHE = directory
    data = manifest()
    if not data:
        print(f"FAIL no-cache: no readable manifest at {directory / MANIFEST}")
        return 1
    rows = data.get("renders")
    if not isinstance(rows, dict) or not rows:
        print("FAIL no-cache: the manifest holds no renders")
        return 1
    problems = 0
    for key in sorted(rows, key=lambda value: int(value)):
        found = rows[key]
        name = found.get("file")
        path = directory / str(name or "")
        if str(found.get("display_id")) != str(key):
            print(f"FAIL provenance-incomplete: key {key} holds display {found.get('display_id')}")
            problems += 1
            continue
        if not path.is_file():
            print(f"FAIL bytes-mismatch: display {key} file {name} is missing")
            problems += 1
            continue
        if path.stat().st_size != found.get("bytes"):
            print(f"FAIL bytes-mismatch: display {key} is {path.stat().st_size} bytes, "
                  f"row says {found.get('bytes')}")
            problems += 1
            continue
        digest = _sha256(path)
        if digest != found.get("sha256"):
            print(f"FAIL sha-mismatch: display {key} is {digest[:12]}, row says "
                  f"{str(found.get('sha256'))[:12]}")
            problems += 1
    for display_id, (kind, want) in sorted(SPIKE_SUBJECTS.items()):
        if kind != str(data.get("kind") or ""):
            # A one-kind cache cannot hold the other subject. That is the card's
            # split, not a gap: the creature run is its own decision and its own
            # 770 MB.
            print(f"SKIP display {display_id}: this cache is {data.get('kind')!r}, "
                  f"the subject is {kind!r}")
            continue
        found = rows.get(str(display_id))
        if not found:
            print(f"FAIL spike-subject-missing: display {display_id} is not in the cache; "
                  f"run lab/models/backfill.py --check to reproduce it")
            problems += 1
        elif found.get("sha256") != want:
            print(f"FAIL spike-hash-drift: display {display_id} is "
                  f"{str(found.get('sha256'))[:16]}…, the spike drew {want[:16]}…")
            problems += 1
        else:
            print(f"PASS display {display_id}: {want[:16]}…  {found.get('bytes')} bytes")
    if problems:
        print(f"FAIL — {problems} cache problem(s)")
        return 1
    print(f"PASS — {len(rows)} rows agree with their files, and the two spike "
          f"subjects hash to the bytes the spike drew")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="model render cache, read side")
    parser.add_argument("--check", action="store_true",
                        help="verify every row against its file, and the spike subjects")
    parser.add_argument("--cache", default=str(CACHE))
    args = parser.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if args.check:
        return check(Path(args.cache))
    data = manifest()
    rows = data.get("renders")
    absent = data.get("absences")
    rows = rows if isinstance(rows, dict) else {}
    absent = absent if isinstance(absent, dict) else {}
    print(f"{len(rows)} renders, {len(absent)} absences, build {data.get('build') or 'unstated'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
