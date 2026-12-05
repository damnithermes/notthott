#!/usr/bin/env python3
"""The client's item icons, read from the extraction cache. Standard library only.

`wow-sync` extracts each icon from the game client and decodes it to PNG
(`wow-sync/router/scripts/client_icons.py`, cache under
`wow-sync/databases/polestar/data/sources/client-tables/<build>/icons/`). This
module is the site's read side: it finds the cache for the newest build that has
one and answers an icon file data id with those bytes.

The cache is display material, not shipped data: it is gitignored, it only
exists on a host that ran the extractor, and a checkout without it still serves
every page. A missing icon is answered with a named placeholder — a 64x64 tile
that says which file is missing. Nothing here invents art, draws a fallback
from another item or reaches the network.

`NOTTHOTT_ICONS` points the reader at a different cache directory. The gate uses
it to exercise both branches (a cached PNG and the placeholder) without needing
the 49 GB client on the CI host.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES_ROOT = ROOT / "wow-sync/databases/polestar/data/sources/client-tables"

# One icon is ~4 KB; anything an order of magnitude larger is not an icon and
# is not served as one.
MAX_BYTES = 1_000_000
VERSION = re.compile(r"^\d+(\.\d+)*$")


def _version_key(name: str) -> tuple:
    return tuple(int(part) for part in name.split(".") if part.isdigit())


def tables_root() -> Path:
    override = os.environ.get("NOTTHOTT_ICONS")
    if override:
        return Path(override).expanduser()
    return TABLES_ROOT


def find_icons_dir(root=None) -> Path | None:
    """The icons directory of the newest build that has one, or None.

    An override names the cache itself (the directory holding `<fdid>.png`),
    which is what makes a checkout without the client testable.
    """
    override = os.environ.get("NOTTHOTT_ICONS")
    if override:
        path = Path(override).expanduser()
        return path if path.is_dir() else None
    base = Path(root) if root is not None else TABLES_ROOT
    if not base.is_dir():
        return None
    builds = [d for d in base.iterdir()
              if d.is_dir() and VERSION.match(d.name) and (d / "icons").is_dir()]
    if not builds:
        return None
    return max(builds, key=lambda d: _version_key(d.name)) / "icons"


def png(fdid: int) -> bytes | None:
    """The PNG bytes for one icon file data id, or None when none is cached."""
    directory = find_icons_dir()
    if directory is None:
        return None
    path = directory / f"{int(fdid)}.png"
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        return path.read_bytes()
    except OSError:
        return None


def placeholder(fdid: int) -> bytes:
    """A named tile for an icon this host does not hold.

    It is a label, not art: the file id it stands in for is written on it, so a
    visitor sees which icon is missing instead of a broken image or a picture of
    some other item.
    """
    label = f"file {int(fdid)}"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" '
        'viewBox="0 0 64 64" role="img" '
        f'aria-label="icon not extracted: {label}">'
        '<rect x="0.5" y="0.5" width="63" height="63" rx="4" fill="#0b1030" '
        'stroke="#37479f"/>'
        '<text x="32" y="30" text-anchor="middle" font-family="sans-serif" '
        'font-size="9" fill="#8f9bc9">no icon</text>'
        '<text x="32" y="41" text-anchor="middle" font-family="sans-serif" '
        f'font-size="7" fill="#5d6ba8">{label}</text>'
        "</svg>"
    ).encode("utf-8")
