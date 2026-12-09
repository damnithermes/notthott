#!/usr/bin/env python3
"""model_renders.py — the item/creature model render cache, read by the site.

`lab/models/backfill.py` draws one WebP per display id from the client install
and writes `manifest.json` beside the images, one section per kind. This module
is the read side: it answers an item or creature display id with those bytes and
their provenance, or with a named absence that says which half it could not do.
Nothing renders at request time, and nothing here reaches the network.

The creature page needs one hop the item page gets from `client_items`: a
creature id is not a display id. `--index-displays` reads the pinned world
dump's `creature_template_model` rows into `creature-displays.json` in the same
cache, and `npc_display()` answers that hop. It is the same offline pattern as
`wow-site/map_render.py`: the dump is pinned by sha256, the index is gitignored
display material, and the server only reads it.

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
     python3 wow-site/model_renders.py --index-displays [--dump PATH]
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
DISPLAY_INDEX = "creature-displays.json"

# The two kinds the cache holds, and the page each one serves.
KINDS = ("item", "creature")

# A display id is an int32 in the client tables and nothing else is a render.
DISPLAY = re.compile(r"^([1-9][0-9]{0,9})$")
# A 256 px lossless render measures 5-60 KB; a megabyte is already wrong.
MAX_BYTES = 4_000_000

# The pinned world dump `wow-site/map_render.py` already draws from. The same
# sha, because a different dump is a different set of creature template models.
DUMP_NAME = "TDB_full_world_forever_2026_10_14.sql"
DUMP_SHA256 = "3357f62451dcdef27123243c83c76a1a2e3251cf730aea01abf2f7f3d776d341"
CREATURE_MODEL_TABLE = "creature_template_model"

# The two subjects the spike drew (#182), whose bytes a re-render must reproduce.
# These are the spike's committed `lab/models/manifest.json` values, not a dump of
# this module's own output: an expectation written from the tool under test would
# pass through any regression.
SPIKE_SUBJECTS = {
    "item": (30606, "5cbf2cf5b809b26e8c252ea7eb07a423053e27d29650122485f464585f90c609"),
    "creature": (127670, "07999c87275f847df35a863f7e82a25c9bcf3da2d54372fbfc9c1fa0ffcb14a8"),
}

_LOADED: dict = {"key": None, "data": None}
_DISPLAYS: dict = {"key": None, "data": None}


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


def valid_kind(value):
    text = str(value if value is not None else "").strip()
    return text if text in KINDS else None


def manifest():
    """The cache's manifest, re-read when the file changes.

    Thousands of rows are several MB of JSON; parsing that per request would
    cost more than the page. The mtime/size pair is the key, so a backfill that
    lands while the server runs is picked up on the next request without a
    restart.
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


def section(kind):
    """One kind's slice of the manifest: run report, renders and absences."""
    kind = valid_kind(kind)
    if kind is None:
        return {}
    kinds = manifest().get("kinds")
    if not isinstance(kinds, dict):
        return {}
    found = kinds.get(kind)
    return found if isinstance(found, dict) else {}


def row(kind, display_id):
    """The manifest row for one kind and display id, or None."""
    ident = valid_display(display_id)
    if ident is None:
        return None
    rows = section(kind).get("renders")
    if not isinstance(rows, dict):
        return None
    found = rows.get(str(ident))
    return found if isinstance(found, dict) else None


def absence(kind, display_id):
    """The backfill's recorded absence for one kind and display id, or None."""
    ident = valid_display(display_id)
    if ident is None:
        return None
    found = (section(kind).get("absences") or {}).get(str(ident))
    return found if isinstance(found, dict) else None


def webp(kind, display_id):
    """The cached WebP for one kind and display id, or None."""
    found = row(kind, display_id)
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


def answer(kind, display_id, models_status="resolved"):
    """What a page should draw for one kind and display id.

    `rendered` carries the element's geometry so the layout does not shift while
    the image loads; `absent` is `wow-site/absence.py`'s wrapper, whose sentence
    names what is missing. The page draws one or the other — never a broken
    image, never a placeholder silhouette.
    """
    import absence as absence_engine  # the site's engine, not re-implemented

    kind = valid_kind(kind)
    if kind is None:
        return {"status": "absent", **absence_engine.missing(
            "not_recorded", "model_renders.py",
            text="this page has no model kind, so there is no render to draw")}
    if models_status == "unavailable":
        subject = "item" if kind == "item" else "creature"
        return {"status": "absent", **absence_engine.missing(
            "no_data", "wow-site/static/render/manifest.json",
            text=(f"the render cache cannot name a model for this {subject}: the "
                  f"game client's appearance tables are unavailable here"))}
    ident = valid_display(display_id)
    if ident is None:
        return {"status": "absent", **absence_engine.missing(
            "not_recorded", ("ItemModifiedAppearance" if kind == "item"
                             else "CreatureDisplayInfo"),
            text=(f"the client records no appearance for this {'item' if kind == 'item' else 'NPC'}, "
                  f"so there is no model to draw"))}
    found = row(kind, ident)
    if found is None:
        subject = "display" if kind == "item" else "creature display"
        return {"status": "absent", **absence_engine.missing(
            "not_computed", "wow-site/static/render/manifest.json",
            text=(f"no model render was backfilled for {subject} {ident}: the "
                  f"cache holds no row for it"))}
    name = str(found.get("file") or "")
    path = cache_dir() / name
    # A row whose bytes are gone is not a render: pointing the page at it draws
    # a broken image, which reads worse than the sentence that names the hole.
    # One stat per page view; the route re-checks before it serves anything.
    if not name.endswith(".webp") or "/" in name or not path.is_file():
        return {"status": "absent", **absence_engine.missing(
            "not_computed", str(path),
            text=(f"the render cache names a render for {kind} display {ident} "
                  f"but {name or 'its file'} is not on disk, so there are no "
                  f"bytes to draw"))}
    side = int(found.get("out_px") or 256)
    return {
        "status": "rendered",
        "kind": kind,
        "display_id": ident,
        "src": f"/render/{kind}/{ident}.webp",
        "width": side,
        "height": side,
        "build": found.get("build"),
        "sha256": found.get("sha256"),
        "bytes": found.get("bytes"),
        "m2_fdid": found.get("m2_fdid"),
    }


# ------------------------------------------------- the creature display index

def display_index():
    """The npc id -> creature display id map, re-read when the file changes."""
    path = cache_dir() / DISPLAY_INDEX
    try:
        stat = path.stat()
    except OSError:
        return {}
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if _DISPLAYS["key"] == key:
        return _DISPLAYS["data"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    _DISPLAYS.update(key=key, data=data)
    return data


def npc_display(npc_id):
    """The creature display id one NPC draws with, or None.

    `creature_template_model` can name several models for one creature (a rare
    spawn, a holiday skin). The index keeps the first by `Idx` — the row the
    game shows by default — and records how many creatures had more than one so
    the page never claims a single appearance is the only one.
    """
    ident = valid_display(npc_id)
    if ident is None:
        return None
    creatures = display_index().get("creatures")
    if not isinstance(creatures, dict):
        return None
    value = creatures.get(str(ident))
    found = valid_display(value)
    return found


def npc_answer(npc_id):
    """What the NPC page draws: the indexed display's render, or a named absence.

    Three different holes, three different sentences: no index on this host, an
    NPC the pinned dump gives no display, and a display the backfill never drew.
    """
    import absence as absence_engine

    if not display_index():
        return {"status": "absent", **absence_engine.missing(
            "no_data", "wow-site/static/render/creature-displays.json",
            text=("the creature display index has not been built on this host, "
                  "so no NPC model can be named"))}
    display = npc_display(npc_id)
    if display is None:
        return {"status": "absent", **absence_engine.missing(
            "not_recorded", CREATURE_MODEL_TABLE,
            text=(f"the world dump names no creature display for NPC {npc_id}, "
                  f"so there is no model to draw"))}
    return answer("creature", display)


# ---------------------------------------------------------------- the index

def build_display_index(dump: Path, out: Path) -> int:
    """Read `creature_template_model` out of the pinned dump into the cache.

    The dump is the same sha `map_render.py` pins: a different world dump is a
    different set of template models, and answering a page from one while the
    map page draws another would be two claims about one host. Rows are
    `(CreatureID, Idx, CreatureDisplayID, scale, probability, build)`; the
    smallest `Idx` per creature wins, and a later row for the same index never
    overwrites an earlier one.
    """
    if not dump.is_file():
        print(f"FAIL no-dump: no world dump at {dump}", file=sys.stderr)
        return 2
    digest = _sha256(dump)
    if digest != DUMP_SHA256:
        print(f"FAIL dump-drift: {dump} is {digest[:16]}…, the pin is "
              f"{DUMP_SHA256[:16]}…", file=sys.stderr)
        return 2
    prefix = f"INSERT INTO `{CREATURE_MODEL_TABLE}` VALUES "
    found: dict[int, tuple[int, int]] = {}
    multiple: set[int] = set()
    rx = re.compile(r"\((\d+),(\d+),(\d+),")
    with dump.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.startswith(prefix):
                continue
            for match in rx.finditer(line):
                creature, slot, display = (int(match.group(1)), int(match.group(2)),
                                           int(match.group(3)))
                if not display:
                    continue
                seen = found.get(creature)
                if seen is None:
                    found[creature] = (slot, display)
                elif display != seen[1]:
                    multiple.add(creature)
                    if slot < seen[0]:
                        found[creature] = (slot, display)
    out.mkdir(parents=True, exist_ok=True)
    target = out / DISPLAY_INDEX
    staged = target.with_suffix(".json.part")
    staged.write_text(json.dumps({
        "source": DUMP_NAME,
        "sha256": DUMP_SHA256,
        "table": CREATURE_MODEL_TABLE,
        "creatures": {str(key): found[key][1]
                      for key in sorted(found)},
        "multiple_models": len(multiple),
    }, indent=0) + "\n", encoding="utf-8")
    staged.replace(target)
    print(f"indexed {len(found)} creature template model(s) from {DUMP_NAME}, "
          f"{len(multiple)} with more than one model -> {target}")
    return 0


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
    _LOADED.update(key=None, data=None)
    data = manifest()
    if not data:
        print(f"FAIL no-cache: no readable manifest at {directory / MANIFEST}")
        return 1
    problems = 0
    total = 0
    for kind in KINDS:
        part = section(kind)
        rows = part.get("renders")
        if not isinstance(rows, dict) or not rows:
            print(f"FAIL no-cache: the manifest holds no {kind} renders; run "
                  f"`python3 lab/models/backfill.py --kind {kind}`")
            problems += 1
            continue
        total += len(rows)
        for key in sorted(rows, key=lambda value: int(value)):
            found = rows[key]
            name = found.get("file")
            path = directory / str(name or "")
            if str(found.get("display_id")) != str(key):
                print(f"FAIL provenance-incomplete: {kind} key {key} holds "
                      f"display {found.get('display_id')}")
                problems += 1
                continue
            if str(found.get("kind")) != kind:
                print(f"FAIL provenance-incomplete: {kind} key {key} is a "
                      f"{found.get('kind')!r} row")
                problems += 1
                continue
            if not path.is_file():
                print(f"FAIL bytes-mismatch: {kind} display {key} file {name} "
                      f"is missing")
                problems += 1
                continue
            if path.stat().st_size != found.get("bytes"):
                print(f"FAIL bytes-mismatch: {kind} display {key} is "
                      f"{path.stat().st_size} bytes, row says {found.get('bytes')}")
                problems += 1
                continue
            digest = _sha256(path)
            if digest != found.get("sha256"):
                print(f"FAIL sha-mismatch: {kind} display {key} is {digest[:12]}, "
                      f"row says {str(found.get('sha256'))[:12]}")
                problems += 1
        display_id, want = SPIKE_SUBJECTS[kind]
        found = rows.get(str(display_id))
        if not found:
            print(f"FAIL spike-subject-missing: {kind} display {display_id} is "
                  f"not in the cache; run lab/models/backfill.py --kind {kind}")
            problems += 1
        elif found.get("sha256") != want:
            print(f"FAIL spike-hash-drift: {kind} display {display_id} is "
                  f"{str(found.get('sha256'))[:16]}…, the spike drew {want[:16]}…")
            problems += 1
        else:
            print(f"PASS {kind} display {display_id}: {want[:16]}…  "
                  f"{found.get('bytes')} bytes")
    if problems:
        print(f"FAIL — {problems} cache problem(s)")
        return 1
    print(f"PASS — {total} rows agree with their files, and the spike subjects "
          f"for both kinds hash to the bytes the spike drew")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="model render cache, read side")
    parser.add_argument("--check", action="store_true",
                        help="verify every row against its file, and the spike subjects")
    parser.add_argument("--index-displays", action="store_true",
                        help="rebuild creature-displays.json from the pinned dump")
    parser.add_argument("--dump", default=None)
    parser.add_argument("--cache", default=str(CACHE))
    args = parser.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if args.check:
        return check(Path(args.cache))
    if args.index_displays:
        from map_render import dump_path  # the same pin, resolved one way
        return build_display_index(dump_path(args.dump), Path(args.cache))
    data = manifest()
    parts = data.get("kinds")
    parts = parts if isinstance(parts, dict) else {}
    rows = absent = 0
    for part in parts.values():
        if not isinstance(part, dict):
            continue
        carried = part.get("renders")
        gaps = part.get("absences")
        rows += len(carried) if isinstance(carried, dict) else 0
        absent += len(gaps) if isinstance(gaps, dict) else 0
    print(f"{rows} renders, {absent} absences, kinds {', '.join(sorted(parts)) or 'none'}, "
          f"build {data.get('build') or 'unstated'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
