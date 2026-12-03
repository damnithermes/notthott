"""Quest-id codec for the lean export.

A plain Lua array of 621 completed ids costs ~9.9 KB of the dump. A bitmap over
the whole id space is not smaller (quest ids reach ~99k, so 12 KB raw), and a
bitmap over the reference set's ordinal positions breaks whenever a quest is
added to that set.

Sorted delta + varint costs one byte per quest for typical gaps, needs no
reference set, and survives the quest database changing. Base64 makes it safe
inside a Lua string literal.
"""
from __future__ import annotations

import base64
import itertools

_MASK = 0x7F
_CONT = 0x80


def _varint(value: int) -> bytes:
    if value < 0:
        raise ValueError("delta must be non-negative")
    out = bytearray()
    while True:
        chunk = value & _MASK
        value >>= 7
        if value:
            out.append(chunk | _CONT)
        else:
            out.append(chunk)
            return bytes(out)


def _unvarint(data: bytes, pos: int) -> tuple[int, int]:
    value, shift = 0, 0
    while True:
        if pos >= len(data):
            raise ValueError("truncated varint")
        byte = data[pos]
        pos += 1
        value |= (byte & _MASK) << shift
        if not byte & _CONT:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def encode(quest_ids) -> str:
    """Sorted ids -> base64 ('' for an empty set)."""
    ids = sorted({int(q) for q in quest_ids})
    if not ids:
        return ""
    payload = bytearray(_varint(ids[0]))
    for prev, cur in itertools.pairwise(ids):
        payload += _varint(cur - prev)
    return base64.b64encode(bytes(payload)).decode("ascii")


def decode(blob: str) -> list[int]:
    """base64 -> sorted id list. Raises on anything malformed."""
    if not blob:
        return []
    raw = base64.b64decode(blob.encode("ascii"), validate=True)
    first, pos = _unvarint(raw, 0)
    ids, current = [first], first
    while pos < len(raw):
        delta, pos = _unvarint(raw, pos)
        if delta == 0:
            raise ValueError("zero delta: ids must be unique and sorted")
        current += delta
        ids.append(current)
    return ids
