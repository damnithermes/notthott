"""dump.py — a visitor's dump, read as data, summarised, and thrown away.

The route is `/upload`: a file input posts the `HermesAddon.lua` the game wrote,
this module reads it in memory and returns a plan — who is in the file, at what
level, with how many completed quests. Nothing is written: no `wow-character/`
folder, no temp file, no cache, no log of the contents. Persistence is a
separate decision with a separate privacy question, and it has not been made.

Why this is safe to run on a stranger's file:

* the reader (`lua.py`) is a table-literal reader. No `eval`, no `compile`, no
  Lua interpreter, so a dump cannot execute anything;
* every bound is enforced while reading and named when it trips
  (`MAX_UPLOAD_BYTES`, `LIMITS`, `MAX_CHARACTERS`);
* every failure is a `Refusal` with a code from `lua.CODES`, rendered as a page.
  A traceback would mean a bug here, and `testing/chat_gates.py` fails on one.

The format belongs to the addon (`DUMP-FORMAT.md`); this reader is an
independent conforming implementation, which is what the module boundary asks
for: `wow-chat` never reaches into `wow-sync/router/`.
"""
from __future__ import annotations

import datetime
import time

import lua
import possession

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_CHARACTERS = 200
READ_SECONDS = 5.0
FIELD_CHARS = 120
MAX_NAMES = 12
MAX_PART_HEADER_BYTES = 64 * 1024
MAX_PARTS = 8

LIMITS = lua.Limits(max_chars=MAX_UPLOAD_BYTES, max_depth=64,
                    max_nodes=200_000, max_entries=100_000, wall_seconds=2.0)

STATUS = {
    lua.TOO_LARGE: 413,
    lua.TOO_SLOW: 408,
    lua.TOO_MANY_CHARACTERS: 422,
    lua.TOO_DEEP: 422,
    lua.UNPARSEABLE: 400,
    lua.NOT_A_TABLE: 400,
    lua.NO_CHARACTERS: 400,
}

TEXT = {
    lua.TOO_LARGE: (
        "That file is bigger than anything the addon writes, so it was not "
        "read. A real dump is well under a megabyte; the cap here is "
        f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MiB."
    ),
    lua.TOO_MANY_CHARACTERS: (
        f"The file claims more than {MAX_CHARACTERS} characters. One account "
        "holds a handful, so this was refused rather than read."
    ),
    lua.TOO_DEEP: (
        f"The file nests tables deeper than {LIMITS.max_depth} levels, which no "
        "dump of this format does. It was refused rather than followed."
    ),
    lua.TOO_SLOW: (
        f"Reading the file took longer than {LIMITS.wall_seconds:g} seconds, so "
        "it was stopped rather than left running."
    ),
    lua.UNPARSEABLE: (
        "This is not a readable dump: the file is not the Lua data table the "
        "addon writes, or it is damaged. Nothing was kept."
    ),
    lua.NOT_A_TABLE: (
        "The file's top level is not the HermesAddonDB table a dump is, so "
        "there is no character data in it to read."
    ),
    lua.NO_CHARACTERS: (
        "This is a dump with no characters in it. The addon writes one block "
        "per character that has run it, so an empty characters table means the "
        "capture happened before any character was recorded."
    ),
}

PLAIN_TYPES = ("", "text/plain", "application/octet-stream", "application/lua",
               "application/x-lua")


# ------------------------------------------------------------------ bodies

def read_limited(stream, length, deadline=READ_SECONDS, clock=time.monotonic):
    """Read exactly `length` bytes, or refuse by name. Never reads past it."""
    if length > MAX_UPLOAD_BYTES:
        raise lua.Refusal(lua.TOO_LARGE,
                          f"the request announced {length:,} bytes, over the "
                          f"{MAX_UPLOAD_BYTES:,}-byte cap")
    started = clock()
    chunks = []
    remaining = length
    while remaining > 0:
        if clock() - started > deadline:
            raise lua.Refusal(lua.TOO_SLOW,
                              f"the body was still arriving after {deadline:g}s")
        chunk = stream.read(min(65536, remaining))
        if not chunk:
            raise lua.Refusal(lua.UNPARSEABLE,
                              f"the body ended {remaining:,} byte(s) short of its "
                              "Content-Length")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def field_bytes(content_type, body):
    """The dump bytes out of a request body: a form's `dump` part, or the body."""
    known = (content_type or "").split(";", 1)[0].strip().lower()
    if known == "multipart/form-data":
        return _multipart_field(content_type, body)
    if known in PLAIN_TYPES:
        return body
    raise lua.Refusal(lua.UNPARSEABLE,
                      f"the upload arrived as {known!r}, which is not a form or "
                      "a plain body")


def _multipart_field(content_type, body):
    boundary = ""
    for parameter in (content_type or "").split(";")[1:]:
        name, _, value = parameter.strip().partition("=")
        if name.strip().lower() == "boundary":
            boundary = value.strip().strip('"')
    if not boundary or len(boundary) > 70:
        raise lua.Refusal(lua.UNPARSEABLE, "the form body names no usable boundary")
    separator = b"--" + boundary.encode("latin-1", "replace")
    chunks = body.split(separator)
    if not 3 <= len(chunks) <= MAX_PARTS * 2 + 2:
        raise lua.Refusal(lua.UNPARSEABLE, "the form body is not a multipart form")
    for chunk in chunks[1:-1]:
        if chunk.startswith(b"--"):
            break
        head, marker, content = chunk.partition(b"\r\n\r\n")
        if not marker:
            continue
        if len(head) > MAX_PART_HEADER_BYTES:
            raise lua.Refusal(lua.TOO_LARGE, "a form part has an implausible header")
        disposition = b""
        for line in head.split(b"\r\n"):
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-disposition":
                disposition = value
        if b'name="dump"' not in disposition:
            continue
        return content[:-2] if content.endswith(b"\r\n") else content
    raise lua.Refusal(lua.UNPARSEABLE, "the form carried no file field named 'dump'")


# -------------------------------------------------------------------- plan

def plan(body, content_type=""):
    """A document for `view.blocks("dump-plan", ...)`; never raises."""
    try:
        return plan_bytes(field_bytes(content_type, body))
    except lua.Refusal as refusal:
        return refusal_document(refusal.code, refusal.detail)


def plan_bytes(raw):
    try:
        if not raw:
            raise lua.Refusal(lua.UNPARSEABLE, "the upload was empty")
        text = decode(raw)
        root = lua.parse(text, LIMITS)
        characters = characters_of(root)
        rows = [_summary(key, characters[key]) for key in sorted(characters, key=str)]
    except lua.Refusal as refusal:
        return refusal_document(refusal.code, refusal.detail)
    return {
        "state": "plan",
        "code": "",
        "detail": "",
        "refusal": "",
        "characters": rows,
        "levels": sorted({row["level"] for row in rows if isinstance(row["level"], int)}),
        "limits": limit_facts(),
        # The claim is a digest, never the id it came from: `server.py` moves it
        # straight into a cookie and drops it, and nothing renders it. A dump
        # without the key yields "", so no cookie is set for it.
        "claim": possession.digest((root if isinstance(root, dict) else {}).get("NotthottInstall")),
        "counts": {},
        "built_at": "",
    }


def blank_document():
    document = {
        "state": "empty",
        "code": "",
        "detail": "",
        "refusal": "",
        "characters": [],
        "levels": [],
        "limits": limit_facts(),
        "claim": "",
        "counts": {},
        "built_at": "",
    }
    return document


def refusal_document(code, detail):
    code = code if code in lua.CODES else lua.UNPARSEABLE
    return {
        "state": "refusal",
        "code": code,
        "detail": _detail(detail),
        "refusal": TEXT[code],
        "characters": [],
        "levels": [],
        "limits": limit_facts(),
        "claim": "",
        "counts": {},
        "built_at": "",
    }


def status(document):
    return STATUS.get(document.get("code"), 200) if document.get("state") == "refusal" else 200


def limit_facts():
    return {
        "bytes": MAX_UPLOAD_BYTES,
        "characters": MAX_CHARACTERS,
        "depth": LIMITS.max_depth,
        "seconds": LIMITS.wall_seconds,
    }


def decode(raw):
    if len(raw) > MAX_UPLOAD_BYTES:
        raise lua.Refusal(lua.TOO_LARGE,
                          f"the upload is {len(raw):,} bytes, over the "
                          f"{MAX_UPLOAD_BYTES:,}-byte cap")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        offset = error.start
        byte = raw[offset] if offset < len(raw) else 0
        raise lua.Refusal(lua.UNPARSEABLE,
                          f"the file is not UTF-8 text: byte {byte:#04x} at "
                          f"offset {offset}")
    if text.startswith("\ufeff"):
        text = text[1:]
    return text


def characters_of(root):
    if not isinstance(root, dict):
        raise lua.Refusal(lua.NOT_A_TABLE,
                          f"the top-level value is {_kind(root)}, not a table")
    characters = root.get("characters")
    if characters is None:
        raise lua.Refusal(lua.NO_CHARACTERS, "the dump has no 'characters' table")
    if not isinstance(characters, dict):
        raise lua.Refusal(lua.NOT_A_TABLE,
                          f"'characters' is {_kind(characters)}, not a table")
    if not all(isinstance(key, str) for key in characters):
        # A positional table is a list of blocks, not a map keyed
        # "<Name>-<realmId>", which is the only shape the format defines.
        raise lua.Refusal(lua.NOT_A_TABLE,
                          "'characters' is a list of blocks, not a table keyed by "
                          "character name and realm")
    if not characters:
        raise lua.Refusal(lua.NO_CHARACTERS, "the dump's 'characters' table is empty")
    if len(characters) > MAX_CHARACTERS:
        raise lua.Refusal(lua.TOO_MANY_CHARACTERS,
                          f"the dump claims {len(characters):,} characters; this "
                          f"reader takes {MAX_CHARACTERS}")
    return characters


def _summary(key, block):
    sections = block if isinstance(block, dict) else {}
    character = sections.get("character")
    if not isinstance(character, dict):
        character = {}
    key_text = _text(key)
    name = _text(character.get("nameFull")) or _text(character.get("name")) or key_text
    return {
        "key": key_text,
        "name": name,
        "name_complete": " " in name,
        "level": _level(character.get("level")),
        "race": _text(character.get("race")),
        "class": _text(character.get("class")),
        "faction": _text(character.get("faction")),
        "zone": _text(character.get("zone")),
        "realm": key_text.rpartition("-")[2] or _text(character.get("realmId")),
        "captured": _stamp(sections.get("dumpedAt")),
        "addon": _text(sections.get("addonVersion")),
        "completed": _entries(sections.get("completedQuests")),
        "open_quests": _entries(sections.get("quests")),
        "professions": _names(sections.get("professions")),
        "gear": _entries(sections.get("equipment")),
        "reputations": _entries(sections.get("reputation")),
        "sections": _entries(sections),
        "disabled": _names(sections.get("disabledSections")),
        "stale": sections.get("clientUnloaded") is True,
    }


def _kind(value):
    if isinstance(value, dict):
        return "a table"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, (int, float)):
        return "a number"
    if value is None:
        return "nil"
    return "a " + type(value).__name__


def _text(value):
    if isinstance(value, str):
        cleaned = "".join(char if char >= " " and char != "\x7f" else " "
                          for char in value)
        return " ".join(cleaned.split())[:FIELD_CHARS]
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else repr(value)
    return ""


def _level(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not float(value).is_integer():
        return None
    level = int(value)
    return level if 0 < level <= 255 else None


def _entries(value):
    """How many entries a table holds; `None` when the section was not captured."""
    if isinstance(value, dict):
        return len(value)
    return None


def _names(value):
    """The `name` of each entry, in the dump's own order, capped for the page."""
    if not isinstance(value, dict):
        return []
    names = []
    for entry in value.values():
        if not isinstance(entry, dict):
            continue
        name = _text(entry.get("name"))
        if name:
            names.append(name)
        if len(names) >= MAX_NAMES:
            break
    return names


def _stamp(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    seconds = int(value)
    if not 1 <= seconds <= 4102444800:   # 1970-01-01 .. 2100-01-01
        return ""
    moment = datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _detail(detail):
    text = _text(detail)
    return text[:300]
