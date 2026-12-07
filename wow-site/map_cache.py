"""map_cache.py — the survey-chart cache, read by the site.

`wow-site/map_render.py` draws the charts offline, from the pinned world dump
and the pinned client tables, into a host directory outside git. This module
is the read side: it answers a UiMapID with those PNG bytes and a creature id
with its pin document, or with None when this host has no cache — and a None
is a fact the page names, never a broken image.

The cache is display material, not shipped data, exactly like the character
renders: it is gitignored, it exists only on a host whose builder has run, and
a checkout without it still serves the page (the map page says the chart is not
cached rather than drawing a hole). Nothing here fetches the network, imports a
model, or writes a byte: the routes that read it serve what exists and a named
placeholder for what does not.

Layout (all written by the builder, hashed in its manifest):

    <cache>/manifest.json      the dump's name and sha256, the client build,
                                every chart's hash and size
    <cache>/charts/<uiMapID>.png
    <cache>/pins/<npcID>.json

`NOTTHOTT_MAPS` points the reader at a different cache directory; the gates use
it to exercise both branches without depending on the operator's machine.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "wow-sync" / "databases" / "map-charts"

# A chart is one UiMapID; a pin document is one creature. The patterns are what
# keeps a request out of the filesystem: no path is ever built from a query.
UIMAP = re.compile(r"[0-9]{1,10}")
NPC = re.compile(r"[0-9]{1,10}")
# The chart is a 256×256 RGB PNG — a few hundred bytes at this density; a
# megabyte is already far more than a chart anyone asked for.
MAX_BYTES = 4_000_000


def cache_dir():
    override = os.environ.get("NOTTHOTT_MAPS")
    if override:
        return Path(override).expanduser()
    return CACHE


def valid_uimap(uimap):
    return bool(uimap) and UIMAP.fullmatch(str(uimap)) is not None


def valid_npc(npc):
    return bool(npc) and NPC.fullmatch(str(npc)) is not None


def manifest():
    """The cache's own record, or None when this host has no cache.

    The manifest names the dump and the client build every chart came from; a
    served byte is checked against it, so it is read on its own and not just
    trusted from a page that already read it.
    """
    path = cache_dir() / "manifest.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def chart(uimap):
    """The cached PNG for one zone frame, or None when it is not here.

    The manifest's hash is the gate: bytes that do not match the record are
    not served, because a chart is the one image on the site that claims a
    source, and the record is the claim.
    """
    if not valid_uimap(uimap):
        return None
    record = manifest()
    if record is None:
        return None
    entry = (record.get("charts") or {}).get(str(uimap))
    if not isinstance(entry, dict):
        return None
    path = cache_dir() / "charts" / f"{uimap}.png"
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_BYTES:
        return None
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        return None
    return data


def pins(npc):
    """The cached pin document for one creature, or None when it is not here.

    Unlike the chart, the pins carry no image and no hash gate: the document
    is the JSON, read whole and served as the bytes the builder wrote, and a
    creature the dump never recorded has no file for the page to mistake for
    an empty answer.
    """
    if not valid_npc(npc):
        return None
    path = cache_dir() / "pins" / f"{npc}.json"
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict):
        return None
    return document