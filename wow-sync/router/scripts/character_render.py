#!/usr/bin/env python3
"""character_render.py — the armory's full-body render, cropped and cached.

The armory page carries a 3D render of the character on a 1600x1200 canvas that
is almost entirely transparent: the model occupies roughly 330x600 in the
middle. Serving that canvas as-is draws the character at a third of the size the
layout asked for, so this script crops to the alpha bounding box with a small
margin and caches the result.

The URL is the armory snapshot's own (`render.main`, written by
`armory_parse.build_snapshot`). A re-render on Blizzard's side changes the bytes
at the same URL, so every run fetches again and replaces the cache only when the
bytes differ — the page never learns a URL and never hardcodes a crop.

The cache is display material: `wow-sync/databases/character-renders/` is
gitignored, exactly like the client icon cache. Nothing here is committed, and a
checkout without the cache still serves every page (the about page says the
portrait is not cached on this host).

Standard library only: the PNG is decoded and re-encoded here, because a host
that runs the armory sync has Python and nothing else.

Public API:
    decode_png(data) -> (width, height, rgba_bytes)
    alpha_bbox(rgba, width, height) -> (x0, y0, x1, y1)
    crop_box(bbox, width, height, margin) -> (x0, y0, x1, y1)
    crop_png(data, margin) -> (png_bytes, meta)
    refresh(slug, ...) -> dict

Run: python3 wow-sync/router/scripts/character_render.py --slug douglas-falcon
     python3 wow-sync/router/scripts/character_render.py --slug douglas-falcon --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CHARACTERS = ROOT / "wow-character"
CACHE = ROOT / "wow-sync" / "databases" / "character-renders"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
PNG_SIG = b"\x89PNG\r\n\x1a\n"
# 1600x1200 RGBA is under 8 MB raw; anything far past that is not the render.
MAX_SOURCE_BYTES = 8_000_000
MARGIN = 0.04
COLOUR_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


class RenderError(Exception):
    """The render could not be read, decoded or cached. Named, never guessed."""


# ---------------------------------------------------------------- PNG decode

def _chunks(data):
    if not data.startswith(PNG_SIG):
        raise RenderError("not a PNG (bad signature)")
    pos = len(PNG_SIG)
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        start = pos + 8
        end = start + length
        if end + 4 > len(data):
            raise RenderError(f"truncated PNG chunk {kind!r}")
        payload = data[start:end]
        crc = struct.unpack(">I", data[end:end + 4])[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != crc:
            raise RenderError(f"PNG chunk {kind!r} fails its CRC")
        yield kind, payload
        pos = end + 4


def _paeth(left, up, upper_left):
    p = left + up - upper_left
    pa, pb, pc = abs(p - left), abs(p - up), abs(p - upper_left)
    if pa <= pb and pa <= pc:
        return left
    if pb <= pc:
        return up
    return upper_left


def _unfilter(raw, width, height, bpp):
    stride = width * bpp
    if len(raw) < height * (stride + 1):
        raise RenderError("PNG pixel data is shorter than its header says")
    out = bytearray(height * stride)
    prev = bytearray(stride)
    pos = 0
    for row in range(height):
        kind = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += stride + 1
        if kind == 0:
            pass
        elif kind == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif kind == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif kind == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif kind == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                upper_left = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, prev[i], upper_left)) & 0xFF
        else:
            raise RenderError(f"unknown PNG filter type {kind}")
        out[row * stride:(row + 1) * stride] = line
        prev = line
    return out


def decode_png(data):
    """A PNG -> (width, height, RGBA bytes). 8-bit, non-interlaced only."""
    header = None
    palette = None
    transparent = None
    idat = []
    for kind, payload in _chunks(data):
        if kind == b"IHDR":
            if len(payload) != 13:
                raise RenderError("PNG IHDR has the wrong length")
            header = struct.unpack(">IIBBBBB", payload)
        elif kind == b"PLTE":
            palette = payload
        elif kind == b"tRNS":
            transparent = payload
        elif kind == b"IDAT":
            idat.append(payload)
        elif kind == b"IEND":
            break
    if header is None:
        raise RenderError("PNG has no IHDR")
    width, height, depth, colour, compression, filtering, interlace = header
    if depth != 8:
        raise RenderError(f"PNG is {depth}-bit; the armory render is 8-bit")
    if compression != 0 or filtering != 0:
        raise RenderError("PNG uses a compression/filter method this reader lacks")
    if interlace != 0:
        raise RenderError("PNG is interlaced; the armory render is not")
    if colour not in COLOUR_CHANNELS:
        if colour != 3 or palette is None:
            raise RenderError(f"unsupported PNG colour type {colour}")
    if not idat:
        raise RenderError("PNG has no IDAT")
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise RenderError(f"PNG image data does not inflate: {exc}") from exc

    if colour == 3:
        bpp = 1
        indices = _unfilter(raw, width, height, bpp)
        if palette is None or len(palette) < 3 or len(palette) % 3:
            raise RenderError("PNG palette is malformed")
        table = palette
        rgba = bytearray(width * height * 4)
        alpha = transparent or b""
        for i, index in enumerate(indices):
            base = index * 3
            if base + 2 >= len(table):
                raise RenderError("PNG palette index out of range")
            rgba[i * 4] = table[base]
            rgba[i * 4 + 1] = table[base + 1]
            rgba[i * 4 + 2] = table[base + 2]
            rgba[i * 4 + 3] = alpha[index] if index < len(alpha) else 255
        return width, height, bytes(rgba)

    bpp = COLOUR_CHANNELS[colour]
    pixels = _unfilter(raw, width, height, bpp)
    if colour == 6:
        return width, height, bytes(pixels)
    rgba = bytearray(width * height * 4)
    if colour == 2:
        rgba[0::4] = pixels[0::3]
        rgba[1::4] = pixels[1::3]
        rgba[2::4] = pixels[2::3]
        rgba[3::4] = b"\xff" * (width * height)
    elif colour == 4:
        rgba[0::4] = pixels[0::2]
        rgba[1::4] = pixels[0::2]
        rgba[2::4] = pixels[0::2]
        rgba[3::4] = pixels[1::2]
    else:  # colour 0, greyscale
        rgba[0::4] = pixels
        rgba[1::4] = pixels
        rgba[2::4] = pixels
        rgba[3::4] = b"\xff" * (width * height)
    return width, height, bytes(rgba)


# ---------------------------------------------------------------- crop / encode

def alpha_bbox(rgba, width, height):
    """The smallest (x0, y0, x1, y1) holding a non-transparent pixel."""
    alpha = rgba[3::4]
    x0, y0, x1, y1 = width, height, -1, -1
    for y in range(height):
        row = alpha[y * width:(y + 1) * width]
        first = next((i for i, value in enumerate(row) if value), None)
        if first is None:
            continue
        last = next(i for i in range(width - 1, -1, -1) if row[i])
        if first < x0:
            x0 = first
        if last + 1 > x1:
            x1 = last + 1
        if y0 == height:
            y0 = y
        y1 = y + 1
    if x1 < 0:
        raise RenderError("render is fully transparent; there is no model to crop")
    return x0, y0, x1, y1


def crop_box(bbox, width, height, margin=MARGIN):
    """Grow a bbox by `margin` of its own size on every side, clamped."""
    x0, y0, x1, y1 = bbox
    mx = max(1, round((x1 - x0) * margin))
    my = max(1, round((y1 - y0) * margin))
    return (max(0, x0 - mx), max(0, y0 - my),
            min(width, x1 + mx), min(height, y1 + my))


def encode_png(width, height, rgba):
    """RGBA bytes -> a PNG. Filter 0 per row: small enough, and exact."""
    stride = width * 4
    raw = bytearray(height * (stride + 1))
    for y in range(height):
        raw[y * (stride + 1)] = 0
        raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)] = \
            rgba[y * stride:(y + 1) * stride]
    compressed = zlib.compress(bytes(raw), 9)

    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    return b"".join((
        PNG_SIG,
        chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)),
        chunk(b"IDAT", compressed),
        chunk(b"IEND", b""),
    ))


def crop_png(data, margin=MARGIN):
    """The render with its transparent canvas removed, plus what was done."""
    width, height, rgba = decode_png(data)
    bbox = alpha_bbox(rgba, width, height)
    box = crop_box(bbox, width, height, margin)
    x0, y0, x1, y1 = box
    out_w, out_h = x1 - x0, y1 - y0
    stride = width * 4
    cropped = bytearray(out_w * out_h * 4)
    for y in range(out_h):
        src = (y0 + y) * stride + x0 * 4
        cropped[y * out_w * 4:(y + 1) * out_w * 4] = rgba[src:src + out_w * 4]
    meta = {
        "source_width": width,
        "source_height": height,
        "alpha_bbox": list(bbox),
        "crop": list(box),
        "width": out_w,
        "height": out_h,
        "margin": margin,
    }
    return encode_png(out_w, out_h, bytes(cropped)), meta


# ---------------------------------------------------------------- fetch / cache

def fetch(url, attempts=3, timeout=30):
    last = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read(MAX_SOURCE_BYTES + 1)
            if len(data) > MAX_SOURCE_BYTES:
                raise RenderError(f"render at {url} is larger than "
                                  f"{MAX_SOURCE_BYTES} bytes")
            return data
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                raise RenderError(f"no render at {url} (HTTP {exc.code})") from exc
            last = exc
        except RenderError:
            raise
        except Exception as exc:  # network hiccups only
            last = exc
        if attempt + 1 < attempts:
            time.sleep(2 ** attempt)
    raise RenderError(f"render fetch failed after {attempts} tries: {last}")


def _write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def armory_url(slug, root=None, armory_json=None):
    path = Path(armory_json) if armory_json else (
        (Path(root) if root else ROOT) / "wow-character" / slug
        / f"wow-armory-{slug}.json")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RenderError(f"no armory snapshot at {path}: {exc}") from exc
    except ValueError as exc:
        raise RenderError(f"armory snapshot at {path} is not JSON: {exc}") from exc
    render = document.get("render") or {}
    url = render.get("main") if isinstance(render, dict) else None
    if not url:
        raise RenderError(
            f"armory snapshot {path} carries no render.main URL; re-run "
            "`wow_character_sync.py --armory` so the snapshot records it")
    return url


def refresh(slug, root=None, cache=None, url=None, armory_json=None,
            margin=MARGIN, timeout=30, dry_run=False):
    """Fetch the snapshot's render and refresh the cropped cache.

    Returns a manifest for the caller's own output. Bytes are written only when
    they changed; the sidecar is always rewritten so its `fetched_at` is the
    observation time, not the first time this URL returned something.
    """
    source = url or armory_url(slug, root=root, armory_json=armory_json)
    data = fetch(source, timeout=timeout)
    source_sha = hashlib.sha256(data).hexdigest()
    png, meta = crop_png(data, margin)
    png_sha = hashlib.sha256(png).hexdigest()
    target_dir = Path(cache) if cache else CACHE
    png_path = target_dir / f"{slug}.png"
    meta_path = target_dir / f"{slug}.json"
    existing = None
    try:
        existing = png_path.read_bytes()
    except OSError:
        pass
    changed = existing != png
    manifest = {
        "ok": True,
        "slug": slug,
        "source": source,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_bytes": len(data),
        "source_sha256": source_sha,
        "png_bytes": len(png),
        "png_sha256": png_sha,
        "changed": changed,
        "cache": str(png_path),
        **meta,
    }
    if dry_run:
        manifest["dry_run"] = True
        return manifest
    if changed:
        _write_atomic(png_path, png)
    _write_atomic(meta_path, (json.dumps(manifest, indent=1) + "\n").encode("utf-8"))
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Crop a character's armory render and cache it (display only).")
    parser.add_argument("--slug", required=True, help="character slug")
    parser.add_argument("--url", help="render URL (defaults to the armory snapshot)")
    parser.add_argument("--armory-json", help="armory snapshot to read the URL from")
    parser.add_argument("--cache", help="cache directory (default: gitignored build cache)")
    parser.add_argument("--root", help="repository root")
    parser.add_argument("--margin", type=float, default=MARGIN,
                        help="fraction of the model's box to keep on every side")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch and crop, write nothing")
    args = parser.parse_args(argv)
    try:
        manifest = refresh(args.slug, root=args.root, cache=args.cache,
                           url=args.url, armory_json=args.armory_json,
                           margin=args.margin, dry_run=args.dry_run)
    except RenderError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
