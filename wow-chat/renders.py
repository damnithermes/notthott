#!/usr/bin/env python3
"""renders.py — the character render cache, read by the site.

`wow-sync` fetches the armory's render from the snapshot's own URL, crops the
transparent canvas off it and writes the result to
`wow-sync/databases/character-renders/<slug>.png`
(`wow-sync/router/scripts/character_render.py`). This module is the site's read
side: it answers a slug with those bytes, or with None when this host has no
cache.

The cache is display material, not shipped data: it is gitignored, it exists
only on a host whose armory sync has run, and a checkout without it still serves
the page (the about page says the portrait is not cached rather than drawing a
broken image or a stock photo). Nothing here fetches the network.

`NOTTHOTT_RENDERS` points the reader at a different cache directory; the gates
use it to exercise both branches without depending on the operator's machine.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "wow-sync" / "databases" / "character-renders"

# A character slug is the state folder's own shape. Anything else is not a
# render we hold, and the pattern is what keeps a request out of the filesystem.
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# The cropped render is ~230 KB; a megabyte is already more than the page draws.
MAX_BYTES = 4_000_000


def cache_dir():
    override = os.environ.get("NOTTHOTT_RENDERS")
    if override:
        return Path(override).expanduser()
    return CACHE


def valid_slug(slug):
    return bool(slug) and SLUG.fullmatch(slug) is not None


def png(slug):
    """The cached cropped PNG for one slug, or None when it is not here."""
    if not valid_slug(slug):
        return None
    path = cache_dir() / f"{slug}.png"
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        return path.read_bytes()
    except OSError:
        return None


def meta(slug):
    """The cache's own record (source URL, fetch time, crop box), or None."""
    if not valid_slug(slug):
        return None
    path = cache_dir() / f"{slug}.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None
