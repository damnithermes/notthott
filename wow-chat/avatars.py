"""avatars.py — the comment cast's 3D renders, read from the render cache.

The Archive's commenters are real head-and-shoulders renders built from our own
client (the pipeline in `wow-sync/router/scripts/archive_avatars.py`). That
pipeline writes `<cast-id>.png` at display size into
`wow-sync/databases/comment-avatars/`, which is gitignored: Blizzard art stays
display-only and is never committed, goldened or vendored.

This module is the site's read side. It answers a cast id with PNG bytes, or
with None when this host has not run the renderer. The comment block asks
`has()` before it draws anything: a warm cache draws the render, a cold cache
draws the class-coloured disc from `cast.json`. Nothing is rendered at request
time and nothing is fetched from the network.

`NOTTHOTT_AVATARS` points the reader at a different cache directory; the gates
use it to exercise both branches without the 49 GB client.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "wow-sync" / "databases" / "comment-avatars"

# A cast id is a lowercase slug from `cast.json`. The pattern is what keeps a
# request out of the filesystem.
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# A 44px avatar at 2x is single-digit KB; a megabyte is already far too much.
MAX_BYTES = 1_000_000


def cache_dir():
    override = os.environ.get("NOTTHOTT_AVATARS")
    if override:
        return Path(override).expanduser()
    return CACHE


def valid_slug(slug):
    return bool(slug) and SLUG.fullmatch(slug) is not None


def path(slug):
    """The cached PNG's path, whether or not it exists."""
    return cache_dir() / f"{slug}.png"


def has(slug):
    """True when this host holds a render for that cast member."""
    if not valid_slug(slug):
        return False
    candidate = path(slug)
    try:
        return candidate.is_file() and 0 < candidate.stat().st_size <= MAX_BYTES
    except OSError:
        return False


def png(slug):
    """The cached PNG bytes for one cast member, or None when it is cold."""
    if not has(slug):
        return None
    try:
        return path(slug).read_bytes()
    except OSError:
        return None
