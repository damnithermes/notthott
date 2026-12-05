"""avatars.py — the comment cast's appearance, and its cached render.

Two readers live here, and neither one decides anything:

* `look(slug)` is the appearance the cast's own data already carries. The
  producer is `wow-sync/router/scripts/avatars/looks.py`, which resolves each
  member from the client's customisation and item tables into
  `character_looks.json`; `make_cast.py` embeds that record on each member of
  `cast.json`. This module reads it and hands it to whoever draws. It makes no
  choice and has no default: a member with `"look": null` has no appearance,
  because the tables could not resolve one, and inventing a face here is the
  thing the split exists to prevent.

* `has()` / `png()` answer the render cache. A renderer writes `<cast-id>.png`
  and `<cast-id>@2x.png` at display size into
  `wow-sync/databases/comment-avatars/`, which is gitignored: Blizzard art stays
  display-only and is never committed, goldened or vendored. Nothing is rendered
  at request time and nothing is fetched from the network.

A warm cache draws the render and its retina copy; a cold one draws the
class-coloured disc from `cast.json`. A member the bake refused — its look names
armour the client could not draw — is cold by design: there is no file, so the
disc is what a visitor sees, and the bake's report
(`wow-sync/router/data/comment-avatars.json`) says why. That is the honest half
of this module's rule; nothing here widens the cache to cover it.

`NOTTHOTT_AVATARS` points the reader at a different cache directory; the gates
use it to exercise both branches without the 49 GB client.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "wow-sync" / "databases" / "comment-avatars"
CAST = ROOT / "wow-site" / "data" / "comments" / "cast.json"

# A cast id is a lowercase slug from `cast.json`. The pattern is what keeps a
# request out of the filesystem.
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# A 44px avatar at 2x is single-digit KB; a megabyte is already far too much.
MAX_BYTES = 1_000_000

_looks = None


def _load():
    """The cast's looks, read once. A broken file is no looks, never a fallback."""
    global _looks
    if _looks is None:
        try:
            document = json.loads(CAST.read_text(encoding="utf-8"))
            _looks = {member["id"]: member for member in document.get("members") or []
                      if isinstance(member, dict) and member.get("id")}
        except (OSError, ValueError):
            _looks = {}
    return _looks


def cache_dir():
    override = os.environ.get("NOTTHOTT_AVATARS")
    if override:
        return Path(override).expanduser()
    return CACHE


def valid_slug(slug):
    return bool(slug) and SLUG.fullmatch(slug) is not None


def path(slug, retina=False):
    """The cached PNG's path, whether or not it exists."""
    return cache_dir() / (f"{slug}@2x.png" if retina else f"{slug}.png")


def has(slug, retina=False):
    """True when this host holds a render for that cast member."""
    if not valid_slug(slug):
        return False
    candidate = path(slug, retina=retina)
    try:
        return candidate.is_file() and 0 < candidate.stat().st_size <= MAX_BYTES
    except OSError:
        return False


def png(slug, retina=False):
    """The cached PNG bytes for one cast member, or None when it is cold."""
    if not has(slug, retina=retina):
        return None
    try:
        return path(slug, retina=retina).read_bytes()
    except OSError:
        return None


def look(slug):
    """The resolved appearance of one cast member, or None.

    The record is the producer's, unchanged: race, gender, class, level, model
    id, `axes` (option/choice per customisation slot) and `armour` (item,
    appearance and display id per slot). None means the tables could not resolve
    this member — `cast.json` carries the reason — and not "use a default".
    """
    if not valid_slug(slug):
        return None
    member = _load().get(slug)
    return (member or {}).get("look") or None


def look_reason(slug):
    """Why a member has no look, when it has none."""
    if not valid_slug(slug):
        return "not a cast id"
    member = _load().get(slug)
    if member is None:
        return "not in the cast"
    return member.get("look_reason")
