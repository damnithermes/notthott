#!/usr/bin/env python3
"""fetch_pages.py — obtain a client page this install never downloaded.

`forge gamedata file` reads a fileDataID out of the local CASC storage; when the
install streamed only the art it has rendered, a page it never fetched answers
`encoding key … is not in the local storage`. Nothing in the tree could obtain
one. This tool does, and it says what it could not obtain.

The install already carries every coordinate needed, so none is hard-coded:

    .build.info                       product row: Build Key, CDN Key, CDN Path,
                                      CDN Hosts / CDN Servers, Version
    Data/config/<aa>/<bb>/<hash>      build config (`root`, `encoding`) and the
                                      CDN config (`archives`, the archive list)
    Data/data/<bucket><version>.idx   the local index: 9 key bytes -> (archive,
                                      offset, size), version 7
    Data/data/data.NNN                the local archives
    Data/indices/<hash>.index         the CDN archive index: 16-byte encoding
                                      key -> (archive offset, encoded size)

A page is fetched by its encoding key from the archive its index names, and is
accepted only when the bytes are BLTE, every chunk decodes to the size its table
declares, and the decoded file's MD5 equals the content key the root gave for
that fileDataID. A page that fails any of those is a named refusal and leaves
the install untouched — never a zero-byte file a bake could mistake for art.

What it writes, and nothing else:

  * a new page archive `Data/data/data.NNN` (the next free number), append-only;
  * one 18-byte entry appended to that key's bucket index and its entry count
    moved by one. Existing entries are never rewritten or re-sorted.

That is the storage `forge gamedata file --wow <install>` reads, so the proof
that a page really arrived is forge answering with bytes.

Usage:

    fetch_pages.py --install ~/notthott/wow-client --fdid 164480
    fetch_pages.py --install ~/notthott/wow-client --fdids pages.txt --json
    fetch_pages.py --self-test

(`--fdids` takes a file: a JSON list of ids, or one id per line.)

Exit codes:

    0   every requested page is present or was fetched and verified
    1   at least one page is unobtainable or stale; each is named in the report
    2   usage
    3   the install cannot be read (no .build.info, no product row, no configs,
        no local index) — a fact about the host, not about a page

`--cdn-dir DIR` reads `<hash>` and `<hash>.index` from a directory shaped like a
CDN instead of talking to one. `--self-test` builds exactly that in a temporary
directory, so the fetch path, the idempotence and the corrupt-page refusal are
proven with no client install and no network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
import tempfile
import urllib.error
import urllib.request
import zlib
from pathlib import Path

USER_AGENT = "notthott-fetch-pages/1 (+https://github.com/damnithermes/notthott)"
TIMEOUT = 30

# Locale bits of the MFST root (wowdev.wiki TACT, Root). enUS is what the cast's
# pages are beneath; a page that only has another locale row is still usable,
# which is why `ckey_of` falls back to the first entry it sees.
LOCALES = {"enUS": 0x2, "enGB": 0x2, "koKR": 0x4, "frFR": 0x10, "deDE": 0x20,
           "zhCN": 0x40, "esES": 0x80, "zhTW": 0x100, "esMX": 0x1000,
           "ruRU": 0x2000, "ptBR": 0x4000, "itIT": 0x8000}

CONTENT_LOW_VIOLENCE = 0x80
CONTENT_NO_NAME_HASH = 0x1000_0000


class Gap(Exception):
    """A named refusal: `code` is for a caller, `detail` is for a human."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def hexs(key: bytes) -> str:
    return key.hex()


def parse_key(text: str) -> bytes:
    text = text.strip().lower()
    if len(text) != 32:
        raise Gap("bad_key", f"{text!r} is not a 32-hex-digit key")
    try:
        return bytes.fromhex(text)
    except ValueError as exc:
        raise Gap("bad_key", f"{text!r}: {exc}") from exc


# --------------------------------------------------------------------- BLTE

class BlteError(Gap):
    pass


def blte_decode(data: bytes) -> bytes:
    """The decoded bytes of a BLTE blob, or a named refusal.

    Every chunk is checked against the decompressed size its table declares:
    a page whose table and bytes disagree is not the page the index named, and
    accepting it is how a bake gets a texture that renders as noise.
    """
    if len(data) < 8 or data[:4] != b"BLTE":
        raise BlteError("not_blte", f"first bytes are {data[:4]!r}, not BLTE")
    header_size = struct.unpack_from(">I", data, 4)[0]
    if header_size == 0:  # one raw chunk, no table
        chunk = data[8:]
        if chunk[:1] != b"N":
            raise BlteError("bad_single_chunk", f"mode {chunk[:1]!r}, not 'N'")
        return chunk[1:]
    if len(data) < 12 or header_size > len(data):
        raise BlteError("truncated", "chunk table header runs past the file")
    fmt = data[8]
    count = struct.unpack_from(">I", data, 8)[0] & 0xFFFFFF
    entry = {0x0F: 24, 0x10: 40}.get(fmt)
    if entry is None:
        raise BlteError("unknown_chunk_table", f"chunk table format {fmt:#x}")
    if 12 + count * entry > header_size:
        raise BlteError("truncated", "chunk table overruns its header")
    pos = header_size
    out = bytearray()
    for i in range(count):
        at = 12 + i * entry
        compressed = struct.unpack_from(">I", data, at)[0]
        declared = struct.unpack_from(">I", data, at + 4)[0]
        end = pos + compressed
        if end > len(data):
            raise BlteError("truncated", f"chunk {i} runs past the file")
        body = data[pos:end]
        mode, payload = body[:1], body[1:]
        before = len(out)
        if mode == b"N":
            out += payload
        elif mode == b"Z":
            try:
                out += zlib.decompress(payload)
            except zlib.error as exc:
                raise BlteError("bad_zlib", f"chunk {i}: {exc}") from exc
        elif mode == b"F":
            out += blte_decode(payload)
        elif mode == b"E":
            name = payload[1:1 + payload[0]][::-1].hex().upper() if payload else "?"
            raise BlteError("encrypted", f"chunk {i} needs TACT key {name}, which this host does not have")
        else:
            raise BlteError("unknown_chunk_mode", f"chunk {i}: mode {mode!r}")
        if len(out) - before != declared:
            raise BlteError("chunk_size_mismatch",
                            f"chunk {i} decoded to {len(out) - before} bytes, table says {declared}")
        pos = end
    return bytes(out)


# ----------------------------------------------------------------- install

def read_build_info(install: Path) -> list[dict]:
    path = install / ".build.info"
    try:
        text = path.read_text()
    except OSError as exc:
        raise Gap("no_install", f"{path}: {exc}") from exc
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise Gap("no_install", f"{path} is empty")
    header = [cell.split("!", 1)[0] for cell in lines[0].split("|")]
    rows = []
    for line in lines[1:]:
        cells = line.split("|")
        rows.append({name: (cells[i] if i < len(cells) else "") for i, name in enumerate(header)})
    return rows


class Storage:
    """Read the local CASC storage, and append one verified page to it."""

    def __init__(self, install: Path, product: str = "wowf", locale: str = "enUS"):
        self.install = Path(install)
        self.data = self.install / "Data"
        self.product = product
        self.locale = LOCALES.get(locale)
        if self.locale is None:
            raise Gap("unknown_locale", f"{locale!r} is not a CASC locale")
        rows = read_build_info(self.install)
        info = next((row for row in rows if row.get("Product") == product), None)
        if info is None:
            have = ", ".join(f"{row.get('Product')} {row.get('Version')}" for row in rows) or "nothing"
            raise Gap("no_product", f"{self.install}: no {product!r} row in .build.info (have: {have})")
        self.version = info.get("Version", "")
        self.build_key = info.get("Build Key", "")
        self.cdn_key = info.get("CDN Key", "")
        self.cdn_path = (info.get("CDN Path") or "").strip().strip("/")
        self.cdn_servers = self._endpoints(info)
        if not self.build_key or not self.cdn_key:
            raise Gap("no_cdn_coordinates", f"{self.install}: .build.info row has no Build Key / CDN Key")
        self.build = self.read_config(self.build_key)
        self.cdn = self.read_config(self.cdn_key)
        self.archives = [name for name in self.cdn.get("archives", "").split() if name]
        if not self.archives:
            raise Gap("no_archives", f"CDN config {self.cdn_key} lists no archives")
        self._enc = (0, 0, 0, 0)
        self.index = self._read_index()
        try:
            enc = parse_key(self.build["encoding"].split()[1])
        except (KeyError, IndexError) as exc:
            raise Gap("no_encoding_key", f"build config {self.build_key} has no encoding ekey") from exc
        self.encoding = self.read_ekey(enc)
        self._parse_encoding()
        try:
            root_ckey = parse_key(self.build["root"].split()[0])
        except (KeyError, IndexError) as exc:
            raise Gap("no_root_key", f"build config {self.build_key} has no root") from exc
        root_ekey = self.ekey_of(root_ckey)
        if root_ekey is None:
            raise Gap("no_root", f"root content key {hexs(root_ckey)} is not in the encoding file")
        self.root = self.read_ekey(root_ekey)
        self.root_blocks = self._parse_root()

    # -- coordinates ----------------------------------------------------

    @staticmethod
    def _endpoints(info: dict) -> list[str]:
        """The CDN endpoints the install itself names, longest-lived first.

        `CDN Servers` holds full URLs with `?maxhosts=…` queries; `CDN Hosts` is
        the bare fallback. Both are the install's own answer, never this file's.
        """
        out = []
        for cell in (info.get("CDN Servers") or "", info.get("CDN Hosts") or ""):
            for token in cell.split():
                if token.startswith(("http://", "https://")):
                    out.append(token.split("?", 1)[0].rstrip("/"))
                elif token and "." in token:
                    out.append("https://" + token.rstrip("/"))
        seen, unique = set(), []
        for url in out:
            if url not in seen:
                seen.add(url)
                unique.append(url)
        return unique

    def read_config(self, key: str) -> dict:
        path = self.data / "config" / key[:2] / key[2:4] / key
        try:
            text = path.read_text()
        except OSError as exc:
            raise Gap("no_config", f"{path}: {exc}") from exc
        out = {}
        for line in text.splitlines():
            if line.startswith("#") or "=" not in line:
                continue
            name, _, value = line.partition("=")
            out[name.strip()] = value.strip()
        return out

    # -- local index ----------------------------------------------------

    def _read_index(self) -> list[list[tuple]]:
        newest = [None] * 16
        folder = self.data / "data"
        try:
            names = list(folder.iterdir())
        except OSError as exc:
            raise Gap("no_local_index", f"{folder}: {exc}") from exc
        for path in names:
            name = path.name
            if not name.endswith(".idx") or len(name) != 14:
                continue
            try:
                bucket, version = int(name[:2], 16), int(name[2:10], 16)
            except ValueError:
                continue
            if bucket < 16 and (newest[bucket] is None or version > newest[bucket][0]):
                newest[bucket] = (version, path)
        out = []
        for bucket, item in enumerate(newest):
            if item is None:
                raise Gap("no_local_index", f"{folder}: no .idx for bucket {bucket:02x}")
            out.append(self._parse_idx(item[1]))
        return out

    @staticmethod
    def _parse_idx(path: Path) -> list[tuple]:
        raw = path.read_bytes()
        if len(raw) < 0x28 or struct.unpack_from("<H", raw, 8)[0] != 7:
            raise Gap("bad_local_index", f"{path}: not a version 7 index")
        size_len, offset_len, key_len, offset_bits = raw[12], raw[13], raw[14], raw[15]
        if (size_len, offset_len, key_len) != (4, 5, 9) or not 0 < offset_bits < 40:
            raise Gap("bad_local_index", f"{path}: unexpected entry layout")
        entries_size = struct.unpack_from("<I", raw, 0x20)[0]
        body = raw[0x28:0x28 + entries_size]
        entries = []
        for at in range(0, len(body) - 17, 18):
            entry = body[at:at + 18]
            packed = int.from_bytes(entry[9:14], "big")
            entries.append((entry[:9], packed >> offset_bits, packed & ((1 << offset_bits) - 1),
                            struct.unpack_from("<I", entry, 14)[0]))
        entries.sort(key=lambda row: row[0])
        return entries

    @staticmethod
    def bucket_of(key: bytes) -> int:
        x = 0
        for byte in key[:9]:
            x ^= byte
        return (x & 0xF) ^ (x >> 4)

    def locate(self, ekey: bytes):
        bucket = self.index[self.bucket_of(ekey)]
        lo, hi = 0, len(bucket)
        while lo < hi:
            mid = (lo + hi) // 2
            if bucket[mid][0] < ekey[:9]:
                lo = mid + 1
            else:
                hi = mid
        if lo < len(bucket) and bucket[lo][0] == ekey[:9]:
            return bucket[lo][1], bucket[lo][2], bucket[lo][3]
        return None

    def read_slot(self, ekey: bytes) -> bytes:
        loc = self.locate(ekey)
        if loc is None:
            raise Gap("absent", f"encoding key {hexs(ekey)} is not in the local storage")
        archive, offset, size = loc
        path = self.data / "data" / ("data.%03d" % archive)
        try:
            with path.open("rb") as handle:
                handle.seek(offset)
                raw = handle.read(size)
        except OSError as exc:
            raise Gap("missing_archive", f"{path}: {exc}") from exc
        if len(raw) != size:
            raise Gap("stale", f"encoding key {hexs(ekey)}: {path} holds {len(raw)} of {size} bytes")
        if raw[:4] == b"BLTE":
            return blte_decode(raw)
        if len(raw) < 34:
            raise Gap("stale", f"encoding key {hexs(ekey)}: slot is {len(raw)} bytes, too small for a header")
        stored = raw[:16][::-1]
        if stored[:9] != ekey[:9] and not (stored == b"\x00" * 16 and raw[30:34] == b"BLTE"):
            raise Gap("stale", f"encoding key {hexs(ekey)}: its slot holds {hexs(stored)} (Scan and Repair owns this)")
        return blte_decode(raw[30:])

    def read_ekey(self, ekey: bytes) -> bytes:
        return self.read_slot(ekey)

    # -- encoding file and root ----------------------------------------

    def _parse_encoding(self):
        data = self.encoding
        if len(data) < 22 or data[:2] != b"EN" or data[3] != 16 or data[4] != 16:
            raise Gap("bad_encoding", "encoding file: bad header")
        page_kb = struct.unpack_from(">H", data, 5)[0]
        page_count = struct.unpack_from(">I", data, 9)[0]
        espec = struct.unpack_from(">I", data, 18)[0]
        index = 22 + espec
        pages = index + page_count * 32
        if pages + page_count * page_kb * 1024 > len(data):
            raise Gap("bad_encoding", "encoding file: truncated")
        self._enc = (index, pages, page_kb * 1024, page_count)

    def ekey_of(self, ckey: bytes):
        index, pages, page_size, page_count = self._enc
        data = self.encoding
        first = lambda i: data[index + i * 32:index + i * 32 + 16]
        lo, hi = 0, page_count
        while lo < hi:
            mid = (lo + hi) // 2
            if first(mid) <= ckey:
                lo = mid + 1
            else:
                hi = mid
        if lo == 0:
            return None
        page = data[pages + (lo - 1) * page_size:pages + lo * page_size]
        at = 0
        while at + 22 <= len(page):
            count = page[at]
            if count == 0:
                break
            if page[at + 6:at + 22] == ckey:
                return page[at + 22:at + 22 + 16]
            at += 22 + count * 16
        return None

    def _parse_root(self) -> list[tuple]:
        root = self.root
        at_u32 = lambda at: struct.unpack_from("<I", root, at)[0]
        if len(root) < 12 or root[:4] != b"TSFM":
            raise Gap("bad_root", "root: not an MFST root (pre-8.2 roots are not supported)")
        header = at_u32(4)
        if 0x18 <= header <= 0x40:
            pos, version = header, at_u32(8)
        else:
            pos, version = 12, 0
        blocks = []
        while pos < len(root):
            count = at_u32(pos)
            if version >= 2:
                locales = at_u32(pos + 4)
                content = at_u32(pos + 8) | at_u32(pos + 12) | (root[pos + 16] << 17)
                pos += 17
            else:
                content = at_u32(pos + 4)
                locales = at_u32(pos + 8)
                pos += 12
            deltas = pos
            ckeys = deltas + count * 4
            end = ckeys + count * 16 + (0 if content & CONTENT_NO_NAME_HASH else count * 8)
            if end > len(root):
                raise Gap("bad_root", "root: a block overruns the file")
            if not content & CONTENT_LOW_VIOLENCE:
                blocks.append((count, locales, deltas, ckeys))
            pos = end
        return blocks

    def ckey_of(self, fdid: int):
        """The content key of `fdid`, for the install's locale, else its first."""
        first = hit = None
        for count, locales, deltas, ckeys in self.root_blocks:
            cur = 0xFFFFFFFF
            for i in range(count):
                cur = (cur + 1 + struct.unpack_from("<i", self.root, deltas + i * 4)[0]) & 0xFFFFFFFF
                if cur < fdid:
                    continue
                if cur == fdid:
                    key = self.root[ckeys + i * 16:ckeys + i * 16 + 16]
                    if first is None:
                        first = key
                    if locales & self.locale:
                        hit = key
                break  # ascending inside a block
            if hit is not None:
                break
        return hit or first

    # -- verify and install --------------------------------------------

    def verify(self, ckey: bytes):
        """`present` (with its size) when the local slot is this file, else None-ish.

        A slot that is indexed but does not decode to the content key is a
        `stale` refusal: an incomplete install, which Scan and Repair owns.
        """
        ekey = self.ekey_of(ckey)
        if ekey is None:
            return None, None
        if self.locate(ekey) is None:
            return None, ekey
        decoded = self.read_slot(ekey)
        if hashlib.md5(decoded).digest() != ckey:
            raise Gap("stale", f"encoding key {hexs(ekey)} is indexed but decodes to another file")
        return decoded, ekey

    def pages_archive(self) -> int:
        """The next free `data.NNN`: append-only, never an archive already used."""
        numbers = []
        for path in (self.data / "data").iterdir():
            match = re.fullmatch(r"data\.(\d{3})", path.name)
            if match:
                numbers.append(int(match.group(1)))
        number = (max(numbers) + 1) if numbers else 0
        if number >= 1024:
            raise Gap("no_archive_slot", "all 1024 archive slots are used; this storage cannot take a page")
        return number

    def put_page(self, ekey: bytes, blte: bytes, ckey: bytes) -> dict:
        """Append `blte` to a page archive, index it, then prove it reads back."""
        bucket = self.bucket_of(ekey)
        idx_path = self._newest_idx_path(bucket)
        raw = idx_path.read_bytes()
        if raw[15] != 30:
            # The entry packs archive in the high bits and offset in the low 30;
            # a different split would write an entry forge decodes as garbage.
            raise Gap("index_layout", f"{idx_path}: offset is {raw[15]} bits, not the 30 this writer packs")
        entries_size = struct.unpack_from("<I", raw, 0x20)[0]
        if 0x28 + entries_size + 18 > len(raw):
            raise Gap("index_full", f"{idx_path}: no room for another entry; let the client rewrite it")
        archive = self.pages_archive()
        offset = self._archive_size(archive)
        if offset + len(blte) + 30 >= (1 << 30):
            raise Gap("archive_full", f"data.{archive:03d} would pass the index's 1 GiB offset limit")
        header = ekey[::-1] + struct.pack("<I", len(blte) + 30) + b"\x00" * 10
        archive_path = self.data / "data" / ("data.%03d" % archive)
        with archive_path.open("ab") as handle:
            handle.write(header + blte)
            handle.flush()
            os.fsync(handle.fileno())
        # Only now is the page in the install; the index entry is what makes it
        # reachable, and a crash between the two leaves an unreachable tail in a
        # private archive rather than a claim without bytes.
        packed = ((archive << 30) | offset).to_bytes(5, "big")
        with idx_path.open("r+b") as handle:
            handle.seek(0x28 + entries_size)
            handle.write(ekey[:9] + packed + struct.pack("<I", len(blte) + 30))
            handle.seek(0x20)
            handle.write(struct.pack("<I", entries_size + 18))
            handle.flush()
            os.fsync(handle.fileno())
        self.index[bucket].append((ekey[:9], archive, offset, len(blte) + 30))
        self.index[bucket].sort(key=lambda row: row[0])
        # Read it back through the same path forge uses.
        decoded = self.read_slot(ekey)
        if hashlib.md5(decoded).digest() != ckey:
            raise Gap("install_failed", f"data.{archive:03d}@{offset} does not read back as this file")
        return {"archive": archive, "offset": offset, "slot_bytes": len(blte) + 30}

    def _archive_size(self, number: int) -> int:
        path = self.data / "data" / ("data.%03d" % number)
        return path.stat().st_size if path.exists() else 0

    def _newest_idx_path(self, bucket: int) -> Path:
        newest = None
        for path in (self.data / "data").iterdir():
            name = path.name
            if not name.endswith(".idx") or len(name) != 14:
                continue
            try:
                if int(name[:2], 16) != bucket:
                    continue
                version = int(name[2:10], 16)
            except ValueError:
                continue
            if newest is None or version > newest[0]:
                newest = (version, path)
        if newest is None:
            raise Gap("no_local_index", f"no .idx for bucket {bucket:02x}")
        return newest[1]


# --------------------------------------------------------------------- CDN

class Transport:
    """Bytes from the CDN the install names, or from a directory shaped like one."""

    def __init__(self, storage: Storage, cdn_dir: Path | None, cache_dir: Path,
                 hosts: list[str] | None, timeout: int):
        self.storage = storage
        self.dir = Path(cdn_dir) if cdn_dir else None
        self.cache = Path(cache_dir)
        self.hosts = hosts or storage.cdn_servers
        if not self.hosts and not self.dir:
            raise Gap("no_cdn_host", "the install names no CDN host; pass --host")
        self.timeout = timeout
        self.fetches = 0

    def name(self) -> str:
        return f"dir:{self.dir}" if self.dir else ",".join(self.hosts)

    def url(self, name: str, host: str) -> str:
        path = self.storage.cdn_path + "/data/" if self.storage.cdn_path else "data/"
        return f"{host}/{path}{name[:2]}/{name[2:4]}/{name}"

    def read(self, name: str, start: int = 0, length: int | None = None) -> bytes:
        """`name`'s bytes in [start, start+length), from every host in turn."""
        self.fetches += 1
        if self.dir is not None:
            path = self.dir / name
            try:
                blob = path.read_bytes()
            except OSError as exc:
                raise Gap("cdn_unreachable", f"{path}: {exc}") from exc
            if start >= len(blob):
                raise Gap("range_refused", f"{path}: wants byte {start}, file is {len(blob)}")
            return blob[start:] if length is None else blob[start:start + length]
        errors = []
        for host in self.hosts:
            url = self.url(name, host)
            headers = {"User-Agent": USER_AGENT}
            if start or length is not None:
                end = "" if length is None else str(start + length - 1)
                headers["Range"] = f"bytes={start}-{end}"
            request = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return response.read()
            except urllib.error.HTTPError as exc:
                errors.append(f"{url}: HTTP {exc.code}")
            except (urllib.error.URLError, OSError) as exc:
                errors.append(f"{url}: {exc}")
        raise Gap("cdn_unreachable", "; ".join(errors[:3]) or "no CDN host answered")

    def index(self, archive: str) -> bytes:
        """An archive index: the install's own copy first, then the cache, then the CDN."""
        local = self.storage.data / "indices" / f"{archive}.index"
        if local.is_file():
            return local.read_bytes()
        cached = self.cache / "indices" / f"{archive}.index"
        if cached.is_file():
            return cached.read_bytes()
        blob = self.read(f"{archive}.index")
        cached.parent.mkdir(parents=True, exist_ok=True)
        part = cached.with_name(cached.name + ".part")
        part.write_bytes(blob)
        os.replace(part, cached)
        return blob


def entry_in_index(blob: bytes, ekey: bytes) -> list[tuple]:
    """Every (encoded size, archive offset) the index holds for `ekey`.

    The index is a flat array of 24-byte entries (16-byte key, big-endian size,
    big-endian offset) followed by an aligned trailer. Entries are not sorted by
    key in this file, so a page is found by its key, not by a search; a second
    occurrence is a stale index from another build, and the caller's fetch is
    what decides which one is right.
    """
    out = []
    at = blob.find(ekey)
    while at >= 0:
        if at + 24 <= len(blob):
            size, offset = struct.unpack_from(">II", blob, at + 16)
            if 0 < size < (1 << 31) and offset + size <= (1 << 34):
                out.append((size, offset))
        at = blob.find(ekey, at + 1)
    return out


def resolve_locations(storage: Storage, transport: "Transport | None",
                      ekeys: list[bytes]) -> tuple[dict, list[str]]:
    """Where the CDN indices say each page lives: ekey -> [(archive, size, offset)].

    One pass over the archive list for the whole batch: reading 1,400 indices
    once per page would be 1,400 times the work for the same answer.
    """
    wanted = [ekey for ekey in ekeys if ekey is not None]
    locations = {ekey: [] for ekey in wanted}
    attempts = []
    if not wanted or transport is None:
        return locations, attempts
    for archive in storage.archives:
        if not any(not locations[ekey] for ekey in wanted):
            break
        try:
            blob = transport.index(archive)
        except Gap as exc:
            attempts.append(f"index {archive[:8]}: {exc.code}")
            continue
        for ekey in wanted:
            for size, offset in entry_in_index(blob, ekey):
                locations[ekey].append((archive, size, offset))
    return locations, attempts


def fetch_page(storage: Storage, transport: "Transport | None", fdid: int,
               install: bool, locations: dict | None = None,
               index_notes: list[str] | None = None) -> dict:
    """Resolve one fileDataID to a verified page, fetching and installing if needed."""
    page = {"fdid": fdid, "status": "", "ckey": "", "ekey": "", "reason": "", "decoded_bytes": 0}
    ckey = storage.ckey_of(fdid)
    if ckey is None:
        page.update(status="unobtainable", reason=f"fileDataID {fdid} is not in the {storage.product} root")
        return page
    page["ckey"] = hexs(ckey)
    ekey = storage.ekey_of(ckey)
    if ekey is None:
        page.update(status="unobtainable",
                    reason=f"content key {hexs(ckey)} is not in the encoding file")
        return page
    page["ekey"] = hexs(ekey)

    # 1. Already here: never re-fetched, and never trusted without decoding.
    if storage.locate(ekey) is not None:
        try:
            decoded, _ = storage.verify(ckey)
        except Gap as exc:
            page.update(status="stale", reason=f"{exc.code}: {exc.detail}")
            return page
        page.update(status="present", decoded_bytes=len(decoded or b""))
        return page

    if transport is None:
        page.update(status="unobtainable", reason="no CDN transport: the page is not in the install")
        return page

    # 2. Where the archive indices say this encoding key lives.
    attempts = list(index_notes or [])
    if locations is None:
        locations, attempts = resolve_locations(storage, transport, [ekey])
    for archive, size, offset in locations.get(ekey, []):
        try:
            raw = transport.read(archive, offset, size)
        except Gap as exc:
            attempts.append(f"{archive[:8]}@{offset}: {exc.code}")
            continue
        if len(raw) != size:
            attempts.append(f"{archive[:8]}@{offset}: {len(raw)} of {size} bytes")
            continue
        try:
            decoded = blte_decode(raw)
        except Gap as exc:
            attempts.append(f"{archive[:8]}@{offset}: {exc.code}")
            page.update(status="unobtainable" if exc.code == "encrypted" else "corrupt",
                        reason=f"{exc.code}: {exc.detail}")
            continue
        if hashlib.md5(decoded).digest() != ckey:
            attempts.append(f"{archive[:8]}@{offset}: decoded bytes are not the content key")
            page.update(status="corrupt",
                        reason=f"{archive[:8]}@{offset}: decoded {len(decoded)} bytes hash to "
                               f"{hashlib.md5(decoded).hexdigest()[:16]}, root says {hexs(ckey)[:16]}")
            continue
        page.update(status="fetched", decoded_bytes=len(decoded),
                    encoded_bytes=len(raw), archive=archive, offset=offset)
        if install:
            try:
                placed = storage.put_page(ekey, raw, ckey)
            except Gap as exc:
                page.update(status="unobtainable", reason=f"{exc.code}: {exc.detail}")
                return page
            page.update(placed)
        return page
    if page["status"] in ("corrupt", "unobtainable"):
        return page  # a page we found and refused is a more useful answer than "not indexed"
    page.update(status="unobtainable",
                reason=("no archive index lists this page"
                        + (f" ({'; '.join(attempts[:2])})" if attempts else "")))
    return page


# --------------------------------------------------------------------- CLI

def describe(page: dict) -> str:
    head = f"{page['fdid']:>9}  {page['status']:<11}"
    if page["status"] in ("fetched", "present"):
        where = f"data.{page['archive']:03d}@{page['offset']}" if "archive" in page else "local storage"
        return f"{head} {page['decoded_bytes']:>9} B  {where}"
    return f"{head} {page['reason']}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch CASC pages the client install never downloaded, and verify them by decode.")
    parser.add_argument("--install", help="the client folder holding .build.info and Data/")
    parser.add_argument("--product", default="wowf", help="product row of .build.info (default wowf)")
    parser.add_argument("--locale", default="enUS", help="locale whose root row to use (default enUS)")
    parser.add_argument("--fdid", type=int, action="append", default=[], help="a fileDataID (repeatable)")
    parser.add_argument("--fdids", help="a file: a JSON list of ids, or one id per line")
    parser.add_argument("--cdn-dir", help="read <hash> and <hash>.index from this directory, no network")
    parser.add_argument("--host", action="append", default=[],
                        help="CDN base URL to try before the install's own (repeatable)")
    parser.add_argument("--cache", help="index cache (default ~/.cache/notthott/pages-fetch)")
    parser.add_argument("--timeout", type=int, default=TIMEOUT)
    parser.add_argument("--no-install", action="store_true", help="fetch and verify, write nothing")
    parser.add_argument("--json", action="store_true", help="the report document")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.install:
        parser.error("--install is required")

    fdids = list(args.fdid)
    if args.fdids:
        text = Path(args.fdids).read_text()
        try:
            value = json.loads(text)
        except ValueError:
            value = [line.strip() for line in text.splitlines() if line.strip()]
        if isinstance(value, dict):
            value = value.get("fdids", [])
        fdids += [int(item) for item in value]
    fdids = list(dict.fromkeys(fdids))
    if not fdids:
        parser.error("no --fdid and no --fdids")

    install = Path(args.install).expanduser()
    cache = Path(args.cache).expanduser() if args.cache else Path.home() / ".cache" / "notthott" / "pages-fetch"
    try:
        storage = Storage(install, args.product, args.locale)
    except Gap as exc:
        print(f"PAGES FETCH UNAVAILABLE: {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    transport = None
    try:
        transport = Transport(storage, args.cdn_dir, cache, args.host or None, args.timeout)
    except Gap as exc:
        if args.cdn_dir:
            print(f"PAGES FETCH UNAVAILABLE: {exc.code}: {exc.detail}", file=sys.stderr)
            return 3
        transport = None

    pages = []
    locations, index_notes = None, []
    if transport is not None:
        wanted = []
        for fdid in fdids:
            ckey = storage.ckey_of(fdid)
            ekey = storage.ekey_of(ckey) if ckey else None
            if ekey is not None and storage.locate(ekey) is None:
                wanted.append(ekey)
        if wanted:
            locations, index_notes = resolve_locations(storage, transport, wanted)
    for fdid in fdids:
        try:
            pages.append(fetch_page(storage, transport, fdid, install=not args.no_install,
                                    locations=locations, index_notes=index_notes))
        except Gap as exc:
            pages.append({"fdid": fdid, "status": "unobtainable", "reason": f"{exc.code}: {exc.detail}"})

    document = {"ok": all(page["status"] in ("present", "fetched") for page in pages),
                "install": str(install), "product": args.product, "build": storage.version,
                "cdn": {"path": storage.cdn_path, "hosts": transport.name() if transport else "",
                        "fetches": transport.fetches if transport else 0},
                "pages": pages}
    if args.json:
        print(json.dumps(document, sort_keys=True))
    else:
        print(f"install {install}  build {document['build']}  cdn {document['cdn']['hosts'] or 'none'}")
        for page in pages:
            print(describe(page))
        good = sum(1 for page in pages if page["status"] in ("present", "fetched"))
        print(f"{good} of {len(pages)} page(s) present or fetched")
    return 0 if document["ok"] else 1


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    """A fixture CDN and a fixture install: fetch, idempotence, and the red page."""
    failures = []

    def check(name, condition, detail=""):
        if condition:
            print(f"PASS {name}")
        else:
            print(f"FAIL {name}" + (f": {detail}" if detail else ""))
            failures.append(name)

    def key(n: int) -> bytes:
        return bytes(((n * 37 + i * 11) & 0xFF) for i in range(16))

    CK_ENC, CK_ROOT = key(1), key(2)
    # A page's content key is the MD5 of its decoded bytes, so the fixture's
    # good page must be named by the hash of the bytes it serves. The corrupt
    # page is named by the hash of what it should have been: its served bytes
    # decode, and hash to something else, which is exactly the defect to catch.
    GOOD_BYTES, BAD_BYTES = b"the good page", b"not the page the root names"
    CK_GOOD = hashlib.md5(GOOD_BYTES).digest()
    CK_BAD = hashlib.md5(b"what the root names").digest()
    CK_MISSING = key(5)
    EK_ENC, EK_ROOT = key(6), key(7)
    EK_GOOD, EK_BAD, EK_MISSING = key(8), key(9), key(10)
    FDID_GOOD, FDID_BAD, FDID_MISSING = 9001, 9002, 9003
    BUILD_KEY, CDN_KEY = "aa" * 16, "bb" * 16
    ARCHIVE = "cc" * 16

    def blte_raw(payload: bytes) -> bytes:
        return b"BLTE" + b"\x00\x00\x00\x00" + b"N" + payload

    def slot(ekey: bytes, payload: bytes) -> bytes:
        body = blte_raw(payload)
        return ekey[::-1] + struct.pack("<I", len(body) + 30) + b"\x00" * 10 + body

    def encoding_file(pairs) -> bytes:
        pairs = sorted(pairs)
        entries = b"".join(b"\x01" + b"\x00" * 5 + ckey + ekey for ckey, ekey in pairs)
        page_kb, page_count, espec = 4, 1, 0
        header = (b"EN" + bytes([1, 16, 16]) + struct.pack(">H", page_kb) + b"\x00\x00"
                  + struct.pack(">I", page_count) + b"\x00" * 5 + struct.pack(">I", espec))
        # One page whose range starts below every key: the parser's page search
        # only reads the page's first key, so zeros keep a tiny fixture valid.
        index = b"\x00" * 32
        page = entries + b"\x00" * (page_kb * 1024 - len(entries))
        return header + index + page

    def root_file(items) -> bytes:
        out = bytearray(b"TSFM" + b"\x00" * 8)
        deltas, previous = [], None
        for fdid, _ in items:
            # fdid_i - fdid_(i-1) - 1: the root's reader adds one before the delta.
            deltas.append(fdid if previous is None else fdid - previous - 1)
            previous = fdid
        out += struct.pack("<III", len(items), CONTENT_NO_NAME_HASH, LOCALES["enUS"])
        out += b"".join(struct.pack("<i", delta) for delta in deltas)
        out += b"".join(ckey for _, ckey in items)
        return bytes(out)

    def cdn_index(entries) -> bytes:
        blob = bytearray()
        for ekey, size, offset in entries:
            blob += ekey + struct.pack(">II", size, offset)
        blob += b"\x00" * (-len(blob) % 16)
        blob += b"\x01\x00\x00\x04\x04\x04\x10\x08" + struct.pack(">I", len(entries)) + b"\x00" * 8
        return bytes(blob)

    def local_idx(entries) -> bytes:
        body = bytearray()
        for ekey, archive, offset, size in sorted(entries):
            packed = ((archive << 30) | offset).to_bytes(5, "big")
            body += ekey[:9] + packed + struct.pack("<I", size)
        header = bytearray(0x28)
        struct.pack_into("<H", header, 8, 7)
        header[12], header[13], header[14], header[15] = 4, 5, 9, 30
        struct.pack_into("<I", header, 0x20, len(body))
        return bytes(header) + bytes(body) + b"\x00" * 4096

    def build_fixture(root: Path) -> tuple[Path, Path]:
        install = root / "install"
        cdn = root / "cdn"
        (install / "Data" / "config").mkdir(parents=True)
        (install / "Data" / "data").mkdir(parents=True)
        (install / "Data" / "indices").mkdir(parents=True)
        cdn.mkdir(parents=True)

        def config(key_text: str, body: str):
            path = install / "Data" / "config" / key_text[:2] / key_text[2:4] / key_text
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)

        fields = ["Branch", "Active", "Build Key", "CDN Key", "Install Key", "IM Size",
                  "CDN Path", "CDN Hosts", "CDN Servers", "Tags", "Armadillo",
                  "Last Activated", "Version", "KeyRing", "Product"]
        config(BUILD_KEY, "# Build Configuration\n\n"
                          f"root = {CK_ROOT.hex()}\n"
                          f"encoding = {CK_ENC.hex()} {EK_ENC.hex()}\n"
                          "build-name = FIXTURE\n")
        config(CDN_KEY, "# CDN Configuration\n\n"
                        f"archives = {ARCHIVE}\n")
        row = ["us", "1", BUILD_KEY, CDN_KEY, "", "", "tpr/wow",
               "example.invalid", "https://example.invalid/?maxhosts=2",
               "", "", "", "0.0.0.1", "", "wowf"]
        (install / ".build.info").write_text(
            "|".join(f"{name}!STRING:0" for name in fields) + "\n" + "|".join(row) + "\n")

        # Local storage: the encoding and root files, and their index entries.
        enc_slot, root_slot = slot(EK_ENC, encoding_file(
            [(CK_GOOD, EK_GOOD), (CK_BAD, EK_BAD), (CK_MISSING, EK_MISSING), (CK_ROOT, EK_ROOT)])), slot(
            EK_ROOT, root_file([(FDID_GOOD, CK_GOOD), (FDID_BAD, CK_BAD), (FDID_MISSING, CK_MISSING)]))
        (install / "Data" / "data" / "data.000").write_bytes(enc_slot + root_slot)
        entries = [(EK_ENC, 0, 0, len(enc_slot)), (EK_ROOT, 0, len(enc_slot), len(root_slot))]
        # One index file per bucket, each holding the keys that hash into it; a
        # storage with a missing bucket is an incomplete install, not a fixture.
        for bucket in range(16):
            mine = [entry for entry in entries if Storage.bucket_of(entry[0]) == bucket]
            (install / "Data" / "data" / f"{bucket:02x}0000000a.idx").write_bytes(local_idx(mine))

        # The fixture CDN: one good page, one page whose bytes hash to something
        # else, and an index naming both. `--install` writes into `install`.
        good, bad = blte_raw(GOOD_BYTES), blte_raw(BAD_BYTES)
        (cdn / ARCHIVE).write_bytes(good + bad)
        (cdn / (ARCHIVE + ".index")).write_bytes(cdn_index(
            [(EK_GOOD, len(good), 0), (EK_BAD, len(bad), len(good))]))
        return install, cdn

    with tempfile.TemporaryDirectory(prefix="fetch-pages-") as tmp:
        root = Path(tmp)
        install, cdn = build_fixture(root)

        # 1. The fixture install is readable and resolves a key from its own files.
        try:
            storage = Storage(install)
        except Gap as exc:
            print(f"FAIL fixture install: {exc.code}: {exc.detail}")
            return 1
        check("fixture-build", storage.version == "0.0.0.1", storage.version)
        check("fixture-resolves-root", storage.ckey_of(FDID_GOOD) == CK_GOOD)
        check("fixture-index-is-empty-of-the-page", storage.locate(EK_GOOD) is None)

        cache = root / "cache"
        def cli(*argv):
            return run_cli(["--cache", str(cache), *argv])

        # 2. The good page is fetched from the fixture CDN and installed.
        bucket = Storage.bucket_of(EK_GOOD)
        before = struct.unpack_from("<I", storage._newest_idx_path(bucket).read_bytes(), 0x20)[0]
        report = cli("--install", str(install), "--cdn-dir", str(cdn), "--fdid", str(FDID_GOOD), "--json")
        document = json.loads(report["stdout"] or "{}")
        page = (document.get("pages") or [{}])[0]
        check("fetch-exit-0", report["code"] == 0, report["stderr"])
        check("fetch-status", page.get("status") == "fetched", str(page.get("reason")))
        check("fetch-decodes-page", page.get("decoded_bytes") == len(b"the good page"), str(page))
        again = Storage(install)
        check("fetch-installs", again.locate(EK_GOOD) is not None)
        try:
            decoded, _ = again.verify(CK_GOOD)
        except Gap as exc:
            check("fetch-reads-back", False, f"{exc.code}: {exc.detail}")
            decoded = b""
        check("fetch-reads-back", decoded == b"the good page", repr(decoded))

        # 3. Idempotent: with the CDN gone, the page is still answered `present`
        #    and nothing is fetched.
        offline = cli("--install", str(install), "--cdn-dir", str(root / "gone"),
                      "--fdid", str(FDID_GOOD), "--json")
        document = json.loads(offline["stdout"] or "{}")
        page = (document.get("pages") or [{}])[0]
        check("idempotent-present", page.get("status") == "present", str(page.get("reason")))
        check("idempotent-no-fetch", document.get("cdn", {}).get("fetches") == 0,
              str(document.get("cdn")))
        check("idempotent-exit-0", offline["code"] == 0, offline["stderr"])

        # 4. A page that decodes to the wrong bytes is refused, named, and never
        #    installed — a zero-byte or wrong page must not read as success.
        corrupt = cli("--install", str(install), "--cdn-dir", str(cdn), "--fdid", str(FDID_BAD), "--json")
        document = json.loads(corrupt["stdout"] or "{}")
        page = (document.get("pages") or [{}])[0]
        check("corrupt-page-exit-1", corrupt["code"] == 1, corrupt["stdout"])
        check("corrupt-page-refused", page.get("status") == "corrupt", str(page.get("reason")))
        check("corrupt-page-not-installed", Storage(install).locate(EK_BAD) is None)

        # 5. No network, no half-write: the page is named unobtainable.
        # A cache written by an earlier run must not stand in for a CDN that is
        # gone: this run starts from an empty one.
        gap = cli("--install", str(install), "--cdn-dir", str(root / "gone"),
                  "--cache", str(root / "cache-offline"), "--fdid", str(FDID_MISSING), "--json")
        document = json.loads(gap["stdout"] or "{}")
        page = (document.get("pages") or [{}])[0]
        check("offline-exit-1", gap["code"] == 1, gap["stdout"])
        check("offline-named", page.get("status") == "unobtainable" and "cdn_unreachable" in page.get("reason", ""),
              str(page.get("reason")))
        check("offline-writes-nothing", Storage(install).locate(EK_MISSING) is None)

        # 6. A page the root does not carry is a fact about the id, not a crash.
        unknown = cli("--install", str(install), "--cdn-dir", str(cdn), "--fdid", "123456", "--json")
        document = json.loads(unknown["stdout"] or "{}")
        page = (document.get("pages") or [{}])[0]
        check("unknown-fdid-named", page.get("status") == "unobtainable" and "root" in page.get("reason", ""),
              str(page.get("reason")))

        # 7. The installed index grew by exactly one entry and stayed readable.
        raw = again._newest_idx_path(bucket).read_bytes()
        after = struct.unpack_from("<I", raw, 0x20)[0]
        check("index-entry-added", after == before + 18, f"{before} -> {after}")
        check("index-still-v7", struct.unpack_from("<H", raw, 8)[0] == 7)

        # 8. No CDN hostname is hard-coded: the coordinates are the install's.
        source = Path(__file__).read_text()
        forbidden = ("battle" + ".net", "blizzard" + ".com", "level" + "3")
        named = [host for host in forbidden if host in source]
        check("no-hardcoded-host", not named, f"{named} written in the tool")

        # 9. The fixture's `present` answer must not be reachable for a page that
        #    is absent from the whole fixture: the canary for a fetch that lies.
        check("canary-absent-is-not-present", Storage(install).locate(EK_MISSING) is None)

    print(f"fetch_pages: {len(failures)} failure(s)")
    return 1 if failures else 0


def run_cli(argv: list[str]) -> dict:
    """Run this script as the CLI does, so exit codes are the real ones."""
    import subprocess
    done = subprocess.run([sys.executable, str(Path(__file__).resolve()), *argv],
                          capture_output=True, text=True, timeout=300)
    return {"code": done.returncode, "stdout": done.stdout, "stderr": done.stderr}


if __name__ == "__main__":
    sys.exit(main())
