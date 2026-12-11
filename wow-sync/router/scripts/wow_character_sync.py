#!/usr/bin/env python3
"""wow_character_sync.py — import/refresh character state from a Notthott.lua
dump or from the WoW Forever armory.

One deterministic run replaces the manual chain:
  1. Parse the dump (pure stdlib; no lupa dependency), or fetch the armory page
  2. Iterate EVERY character in the file (dumps can hold several characters)
  3. Extract quest log + reputation table + armory snapshot + state report into
     wow-character/<slug>/
  4. Reflectance check: payloads verified against the dump before and after write
  5. Gate: completed quest ids vs the polestar canonical quest DB
  6. Render the router recipe; manifest the run under wow-sync/state/

An armory import creates or refreshes identity, gear, professions, specs and
stats only. The armory has no quest log, so such a folder is marked
`.quests-source = armory` and carries no completed-quests file until a dump
import fills it in.

Usage:
    wow_character_sync.py --dump Notthott-23.lua
    wow_character_sync.py --dump Notthott-23.lua --dry-run
    wow_character_sync.py --dump Notthott-23.lua --char money-bananastand
    wow_character_sync.py --dump Notthott-23.lua --force
    wow_character_sync.py --armory "Saint Durgen"
    wow_character_sync.py --armory saint-durgen --dry-run

Exit codes: 0 ok, 1 verification failure, 2 usage/parse error.

Deterministic proof (t_ee7497ce): the rename-touched core is
build_quest_doc — quest-id resolution against the quest DB plus
captured_from naming the file actually read. --self-test / --replay /
--check-bindings / --header exercise that core hermetically and write
nothing; a full import (writes, manifests, hash cache) is covered by
testing/import_stress.py, not by these modes.

    wow_character_sync.py --self-test
    wow_character_sync.py --replay testing/fixtures/wow-character-sync/expected.json
    wow_character_sync.py --check-bindings
    wow_character_sync.py --header
"""

import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import armory_parse  # noqa: E402  (local module: page -> snapshot)
import character_render  # noqa: E402  (local module: render URL -> cropped cache)
import client_items  # noqa: E402  (local module: item id -> name from the client table)

# The workspace root: an explicit override wins, else the directory this script
# lives in decides. A hardcoded path breaks Windows and macOS installs.
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parents[3])
NO_RENDER = False  # --no-render (torture sandboxes have no router/ to render into)
CHARACTERS = ROOT / "wow-character"
QUEST_DB = ROOT / "wow-sync/databases/polestar/data/forever/quests.json"
STATE = ROOT / "wow-sync/state"
ROSTER = ROOT / "wow-sync/router/characters.json"
RENDER = CHARACTERS / "router/render-recipe.py"
CLIENT_TABLES = ROOT / "wow-sync/databases/polestar/data/sources/client-tables"
WORLDMAP_OVERLAY = "WorldMapOverlay.csv"

ET = armory_parse.ET

# wow-character/ holds character state folders, plus router/ (module tooling:
# render recipe, templates, and the notthott/ addon-source fork). Import is
# dump-driven and never scans the folder, so these are inert; this set stops a
# slug collision from writing into them if a character ever shares the name.
RESERVED_DIRS = {"router", "notthott", "templates"}

SCHEMA = "wow-character-sync/1"
# Hand-check date of the committed replay fixture, not a clock read. A real
# import timestamps reports from the block's dumpedAt (capture_datetime);
# --header reads no dump, so the capture age there is unrecorded.
CHECKED_AT = "2026-12-08T00:00:00Z"

# The proof contract covers build_quest_doc: `block` supplies the completed
# ids, the open log and the source filename; `quest_db` resolves ids to
# title/level/zone; `key` is the character key written into the document.
BINDINGS = {
    "reads": {
        "block": {"kind": "source", "varies": True,
                  "why": "one character's dump block: completedQuests, quests (open log), _source"},
        "quest_db": {"kind": "source", "varies": True,
                     "why": "quest id -> title/level/zone resolution table"},
        "key": {"kind": "request", "varies": True,
                "why": "the character key the quest document is built for"},
    },
    "writes": ["character", "captured_from", "completed_count", "ignored_values",
               "resolved", "unresolved_ids", "quests", "log", "log_dropped"],
}
QUEST_DOC_QUEST_FIELDS = ["id", "name", "level", "zone", "route_note"]

# ---------------------------------------------------------------- dump limits

# A dump is a public input now: the site's /upload reads one straight from a
# stranger's browser. So the reader refuses a file by name instead of dying on
# it, and every cap is checked while reading. The codes are the same ones
# `wow-site/lua.py` renders (DUMP-FORMAT.md is the contract both obey); this
# reader keeps its own copy of the rules because a module never reaches into
# another module's router/.
MAX_DUMP_BYTES = 16 * 1024 * 1024
MAX_DUMP_DEPTH = 64
MAX_DUMP_NODES = 750_000
MAX_DUMP_ENTRIES = 500_000
MAX_DUMP_CHARACTERS = 200
DUMP_WALL_SECONDS = 30.0
DUMP_CODES = ("dump_too_large", "dump_too_many_characters", "dump_too_deep",
              "dump_too_slow", "dump_unparseable", "dump_not_a_table",
              "dump_no_characters")


class DumpRefusal(Exception):
    """A dump refused by name: `code` is the contract, `detail` is what was seen."""

    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class LuaParseError(Exception):
    pass


class LuaTable:
    """Raw table: dict of key -> value (int or str keys), normalized later."""

    __slots__ = ("items",)

    def __init__(self):
        self.items = {}


class LuaParser:
    def __init__(self, text):
        self.text = text
        self.i = 0
        self.n = len(text)
        self.depth = 0
        self.nodes = 0
        self.started = time.monotonic()

    def err(self, msg):
        line = self.text.count("\n", 0, self.i) + 1
        raise LuaParseError(f"{msg} at line {line} (offset {self.i})")

    def at(self):
        """The character under the cursor; a truncated file is a parse error."""
        if self.i >= self.n:
            self.err("unexpected end of input")
        return self.text[self.i]

    def node(self):
        self.nodes += 1
        if self.nodes > MAX_DUMP_NODES:
            raise DumpRefusal("dump_too_large",
                              f"the file holds more than {MAX_DUMP_NODES:,} values "
                              f"(offset {self.i})")
        if self.nodes % 8192 == 0 and time.monotonic() - self.started > DUMP_WALL_SECONDS:
            raise DumpRefusal("dump_too_slow",
                              f"reading passed the {DUMP_WALL_SECONDS:g}s limit "
                              f"(offset {self.i})")

    def skip_ws(self):
        t, n = self.text, self.n
        while self.i < n:
            c = t[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif t.startswith("--", self.i):
                if t.startswith("--[[", self.i):
                    end = t.find("]]", self.i + 4)
                    self.i = n if end < 0 else end + 2
                else:
                    end = t.find("\n", self.i)
                    self.i = n if end < 0 else end + 1
            else:
                break

    def parse_file(self):
        self.skip_ws()
        m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", self.text[self.i:])
        if m:
            save = self.i
            self.i += m.end()
            self.skip_ws()
            if self.i < self.n and self.text[self.i] == "=":
                self.i += 1
                self.skip_ws()
            else:
                self.i = save
        val = self.parse_value()
        self.skip_ws()
        if self.i != self.n:
            self.err("trailing content after top-level value")
        return val

    def parse_value(self):
        self.skip_ws()
        if self.i >= self.n:
            self.err("unexpected end of input")
        c = self.text[self.i]
        if c == "{":
            return self.parse_table()
        if c in "\"'":
            return self.parse_string()
        if self.text.startswith("[[", self.i):
            return self.parse_long_string()
        m = re.match(r"(true|false|nil)\b", self.text[self.i:])
        if m:
            self.i += m.end()
            return {"true": True, "false": False, "nil": None}[m.group(1)]
        m = re.match(r"[+-]?(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)",
                     self.text[self.i:])
        if m:
            self.i += m.end()
            raw = m.group(0)
            if raw.lower().lstrip("+-").startswith("0x"):
                return int(raw, 16)
            f = float(raw)
            return int(f) if f.is_integer() and "." not in raw and "e" not in raw.lower() else f
        self.err(f"unexpected token {self.text[self.i:self.i + 20]!r}")

    def parse_string(self):
        quote = self.text[self.i]
        self.i += 1
        out = []
        t, n = self.text, self.n
        while self.i < n:
            c = t[self.i]
            if c == quote:
                self.i += 1
                return "".join(out)
            if c == "\\":
                self.i += 1
                if self.i >= n:
                    self.err("unterminated escape")
                e = t[self.i]
                simple = {"a": "\a", "b": "\b", "f": "\f", "n": "\n",
                          "r": "\r", "t": "\t", "v": "\v", "\\": "\\",
                          '"': '"', "'": "'"}
                if e in simple:
                    out.append(simple[e])
                    self.i += 1
                elif e == "x":
                    digits = t[self.i + 1:self.i + 3]
                    if len(digits) != 2 or any(c not in "0123456789abcdefABCDEF"
                                               for c in digits):
                        self.err("a hex escape is not two hex digits")
                    out.append(chr(int(digits, 16)))
                    self.i += 3
                elif e == "z":
                    self.i += 1
                    while self.i < n and t[self.i] in " \t\r\n":
                        self.i += 1
                elif e.isdigit():
                    d = ""
                    while self.i < n and t[self.i].isdigit() and len(d) < 3:
                        d += t[self.i]
                        self.i += 1
                    if int(d) > 255:
                        self.err(f"escape \\{d} is beyond one byte")
                    out.append(chr(int(d)))
                else:
                    out.append(e)
                    self.i += 1
            else:
                out.append(c)
                self.i += 1
        self.err("unterminated string")

    def parse_long_string(self):
        end = self.text.find("]]", self.i + 2)
        if end < 0:
            self.err("unterminated long string")
        s = self.text[self.i + 2:end]
        self.i = end + 2
        return s

    def parse_table(self):
        if self.depth >= MAX_DUMP_DEPTH:
            raise DumpRefusal("dump_too_deep",
                              f"tables nest deeper than {MAX_DUMP_DEPTH} "
                              f"(offset {self.i})")
        self.depth += 1
        try:
            return self._parse_table()
        finally:
            self.depth -= 1

    def _parse_table(self):
        self.i += 1
        tbl = LuaTable()
        auto = 1
        while True:
            self.skip_ws()
            if self.i >= self.n:
                self.err("unterminated table")
            if self.text[self.i] == "}":
                self.i += 1
                return tbl
            key = None
            if self.text[self.i] == "[":
                self.i += 1
                self.skip_ws()
                if self.at() in "\"'":
                    key = self.parse_string()
                elif self.text.startswith("[[", self.i):
                    key = self.parse_long_string()
                else:
                    key = self.parse_value()
                    if not isinstance(key, (int, float)):
                        self.err("table key must be string or number")
                self.skip_ws()
                if self.at() != "]":
                    self.err("expected ]")
                self.i += 1
                self.skip_ws()
                if self.at() != "=":
                    self.err("expected = after key")
                self.i += 1
            else:
                m = re.match(r"[A-Za-z_][A-Za-z0-9_]*\s*=", self.text[self.i:])
                if m:
                    key = m.group(0)[:-1].strip()
                    self.i += m.end()
            val = self.parse_value()
            if key is None:
                key = auto
                auto += 1
            tbl.items[key] = val
            self.node()
            if len(tbl.items) > MAX_DUMP_ENTRIES:
                raise DumpRefusal("dump_too_large",
                                  f"a table holds more than {MAX_DUMP_ENTRIES:,} "
                                  f"entries (offset {self.i})")
            self.skip_ws()
            if self.i < self.n and self.text[self.i] in ",;":
                self.i += 1


def normalize(o):
    """LuaTable -> dict (string keys kept) or list (dense 1..n int keys)."""
    if isinstance(o, LuaTable):
        keys = list(o.items.keys())
        if keys and all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
            return [normalize(o.items[k]) for k in range(1, len(keys) + 1)]
        return {str(k): normalize(v) for k, v in o.items.items()}
    if isinstance(o, dict):
        return {str(k): normalize(v) for k, v in o.items()}
    if isinstance(o, list):
        return [normalize(v) for v in o]
    return o


def parse_dump(path):
    """Read a dump as data. Every failure is a named `DumpRefusal`."""
    path = Path(path)
    size = path.stat().st_size
    if size > MAX_DUMP_BYTES:
        raise DumpRefusal("dump_too_large",
                          f"{path}: {size:,} bytes, over the "
                          f"{MAX_DUMP_BYTES:,}-byte cap")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise DumpRefusal("dump_unparseable",
                          f"{path}: not UTF-8 text (byte offset {exc.start})")
    if text.startswith("\ufeff"):
        text = text[1:]
    try:
        db = normalize(LuaParser(text).parse_file())
    except DumpRefusal:
        raise
    except LuaParseError as exc:
        raise DumpRefusal("dump_unparseable", f"{path}: {exc}")
    except (ValueError, IndexError, OverflowError) as exc:
        raise DumpRefusal("dump_unparseable",
                          f"{path}: {type(exc).__name__}: {exc}")
    if not isinstance(db, dict):
        raise DumpRefusal("dump_not_a_table",
                          f"{path}: the top-level value is "
                          f"{type(db).__name__}, not a table")
    chars = db.get("characters")
    if chars is None:
        raise DumpRefusal("dump_no_characters", f"{path}: no characters table found")
    if not isinstance(chars, dict):
        raise DumpRefusal("dump_not_a_table",
                          f"{path}: 'characters' is a "
                          f"{type(chars).__name__}, not a table")
    if not chars:
        raise DumpRefusal("dump_no_characters",
                          f"{path}: the characters table is empty")
    if len(chars) > MAX_DUMP_CHARACTERS:
        raise DumpRefusal("dump_too_many_characters",
                          f"{path}: {len(chars):,} characters, over the "
                          f"{MAX_DUMP_CHARACTERS} this importer takes")
    return db, chars


# ------------------------------------------------------------ installation id

# Randomized once per installation by addon 0.25.0 and later, at the dump's top
# level. It names the installation, never the player: it is not an identity and
# not a credential. The importer copies it into `wow-character/<slug>/.install-id`
# so the site can tell which folders a visitor's own dump wrote. A dump (or an
# armory-only folder) without it is ordinary state, never a defect.
INSTALL_ID = re.compile(r"[0-9a-f]{32}\Z")


def install_id_of(db):
    """The dump's installation id as lowercase hex, or None when it carries none."""
    value = db.get("NotthottInstall") if isinstance(db, dict) else None
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    return text if INSTALL_ID.fullmatch(text) else None


# ------------------------------------------------------------ extraction

SLOT_MAP = {
    "shirt": "shirt", "chest": "chest", "legs": "leg", "feet": "foot",
    "back": "back", "mainHand": "weapon", "offHand": "offHand",
    "head": "head", "neck": "neck", "shoulder": "shoulder",
    "waist": "waist", "wrist": "wrist", "hands": "hand",
    "finger0": "leftFinger", "finger1": "rightFinger",
    "trinket0": "leftTrinket", "trinket1": "rightTrinket",
    "ranged": "ranged", "tabard": "tabard",
}

WEAPON_SKILLS = {43, 44, 45, 46, 54, 55, 136, 160, 162, 173, 176, 226, 227,
                 228, 229, 473, 475, 500}
PRIMARY_SKILLS = {171, 164, 333, 202, 182, 186, 393, 197, 165, 755, 773}
SECONDARY_SKILLS = {129, 356, 185, 762}


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _vals(tbl):
    """Iterate a normalized table: dict values for maps, the list itself."""
    if isinstance(tbl, dict):
        return list(tbl.values())
    if isinstance(tbl, list):
        return list(tbl)
    return []


def clean_person_name(raw):
    """A character name as plain "Given Surname" text, or "" when unreadable.

    Addon 0.20.3+ writes the client's own full name, which joins given name and
    surname with a separator glyph. Anything that is not a letter, apostrophe or
    space becomes a space, so the separator never reaches a slug or the roster.
    """
    if not isinstance(raw, str):
        return ""
    text = re.sub(r"[^A-Za-z'\u2019]+", " ", raw)
    return " ".join(text.split())


def full_name_for(key, block):
    """Resolve the full display name: client full name, guild roster, then short.

    `character.name` and the character key both carry the given name only
    ("Money"), and the surname is dropped there by the client. Two sources can
    restore it: `character.nameFull`, which the addon writes from UnitFullName on
    clients whose characters have surnames, and the guild roster, which lists
    members by full name. A character in neither (unguilded, older addon) keeps
    the short name; the roster flags such a row as an incomplete name.
    """
    short = key.rsplit("-", 1)[0]
    character = block.get("character") or {}
    from_client = clean_person_name(character.get("nameFull"))
    if from_client.startswith(short + " ") and len(from_client) > len(short):
        return from_client
    # The who-list section carries WhoInfo.fullName; it is written the moment the
    # client answers a name query, so it can exist even when the character block
    # was collected before that answer arrived.
    who = block.get("who") or {}
    from_who = clean_person_name(who.get("full"))
    if from_who.startswith(short + " ") and len(from_who) > len(short):
        return from_who
    guild = block.get("guild") or {}
    members = guild.get("members") or {}
    iterable = members.values() if isinstance(members, dict) else members
    exact, prefixed = [], []
    for m in iterable:
        if not isinstance(m, dict):
            continue
        name = m.get("name") or ""
        if name == short:
            exact.append(name)
        elif name.startswith(short + " ") and len(name) > len(short):
            prefixed.append(name)
    if exact:
        return exact[0]
    if prefixed:
        return sorted(prefixed, key=len)[0]
    return short


def write_atomic(path, text):
    """Write a state file so a crash can never leave it half-written.

    Written to a sibling temp file, flushed to disk, then renamed over the
    target. A reader sees the old bytes or the new ones, never a truncated JSON.
    The temp name is fixed so a killed run leaves at most one stray file, which
    the next run overwrites.
    """
    path = Path(path)
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def quest_ids_from_block(block):
    """Completed-quest ids in a dump block, plus the count of unusable values.

    A malformed entry (nil, boolean, table, non-numeric string) is counted and
    skipped -- never coerced into an id. The quest doc and the reflectance
    check both call this, so one bad entry can neither crash the import nor
    make the check disagree with what was written.
    """
    cq = block.get("completedQuests") or {}
    if isinstance(cq, dict):
        values = list(cq.values())
    elif isinstance(cq, list):
        values = cq
    else:
        values = []
    usable, ignored = [], 0
    for value in values:
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            ignored += 1          # a malformed dump entry must not become a quest id
            continue
        if isinstance(value, str) and not value.strip().lstrip("+-").isdigit():
            ignored += 1
            continue
        try:
            usable.append(int(value))
        except (TypeError, ValueError):
            ignored += 1
    return sorted(set(usable)), ignored


def open_log_from_block(block):
    """The open quest log as the dump recorded it, plus the count of dropped rows.

    `completedQuests` says what the character has finished. `quests` is what it
    is *holding*: accepted, part-done, or complete and waiting on a turn-in, and
    that second set is where cheap XP lives. Persisting only the first made a
    complete breadcrumb one zone over invisible to every consumer -- the planner
    takes a done-set as input, so it could not recommend a quest the player had
    already done the work for.

    A row without a usable integer id is counted and skipped, never coerced: a
    malformed dump entry must not become a quest. Objectives keep the dump's
    order and only the fields a consumer can rely on.
    """
    raw = block.get("quests")
    entries = raw.values() if isinstance(raw, dict) else raw
    if not isinstance(entries, (list, tuple)) and not hasattr(entries, "__iter__"):
        entries = []
    rows, dropped = {}, 0
    for entry in entries:
        if not isinstance(entry, dict):
            dropped += 1
            continue
        qid = entry.get("id")
        if isinstance(qid, bool) or not isinstance(qid, (int, str)):
            dropped += 1
            continue
        try:
            qid = int(qid)
        except (TypeError, ValueError):
            dropped += 1
            continue
        level = entry.get("level")
        record = {
            "id": qid,
            "name": str(entry.get("title") or ""),
            "level": level if isinstance(level, int) and not isinstance(level, bool) else None,
            "zone": str(entry.get("zone") or ""),
            "complete": bool(entry.get("complete")),
            "objectives": [],
        }
        for objective in entry.get("objectives") or []:
            if not isinstance(objective, dict):
                continue
            row = {"text": str(objective.get("text") or ""), "done": bool(objective.get("done"))}
            for field in ("have", "need"):
                number = objective.get(field)
                if isinstance(number, int) and not isinstance(number, bool):
                    row[field] = number
            record["objectives"].append(row)
        rows[qid] = record
    return [rows[qid] for qid in sorted(rows)], dropped


# ------------------------------------------------------- quest xp reconciliation

# The game pays 1-3% above a quest's base reward at runtime (a bonus the client
# cache does not carry), so a comparison narrower than this would flag every
# turn-in. See `recipes/client-data-mining.md`.
QUEST_XP_THRESHOLD_PCT = 5.0

# Accepted deltas live beside the quest DB: one row per quest, carrying the
# award and row value it was accepted for, the witnesses that were checked and
# the reason. A delta the client cannot arbitrate is recorded here instead of
# being fixed from memory or left as a permanent warning (same recipe file,
# "Accepted deltas").
QUEST_XP_EXCEPTIONS = ROOT / "wow-sync/databases/polestar/data/forever/quest-xp-exceptions.json"


def load_quest_xp_exceptions(path=None):
    """Accepted quest-XP deltas keyed by quest id, or {} when none are filed.

    A malformed file raises rather than reading as "no exceptions": dropping one
    on the floor would turn a documented delta back into an unexplained one,
    which is the failure this file exists to prevent.
    """
    path = Path(path) if path is not None else QUEST_XP_EXCEPTIONS
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as fh:
        doc = json.load(fh)
    rows = doc.get("exceptions") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"{path}: expected an object with an 'exceptions' list")
    out = {}
    for row in rows:
        qid = row.get("id") if isinstance(row, dict) else None
        if isinstance(qid, bool) or not isinstance(qid, int):
            raise ValueError(f"{path}: every exception needs an integer 'id'")
        out[qid] = row
    return out


def quest_xp_observations(block):
    """Turned-in quests with the XP the client says it paid, one row per quest.

    `eventLog.entries` holds a `questTurnedIn` row per turn-in carrying the
    awarded `xp` (the third argument of QUEST_TURNED_IN) and the copper. The same
    quest can appear more than once -- a repeatable, or the same event captured
    again by a later dump -- so rows are grouped by id, the latest award (`at`)
    is the one reported, and `variants` names the distinct values when they
    disagree.

    Returns (rows, dropped). A `questTurnedIn` row without an integer questID or
    a numeric xp is counted in `dropped`, never coerced. Every other event kind
    is skipped without counting: the log is mostly zone, money and accepted
    rows, and counting them as bad would make `dropped` meaningless.
    """
    raw = block.get("eventLog")
    entries = raw.get("entries") if isinstance(raw, dict) else raw
    if isinstance(entries, dict):
        entries = list(entries.values())
    if not isinstance(entries, (list, tuple)):
        return [], 0
    rows, dropped = {}, 0
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("kind") != "questTurnedIn":
            continue
        qid, xp = entry.get("questID"), entry.get("xp")
        if isinstance(qid, bool) or not isinstance(qid, int):
            dropped += 1
            continue
        if isinstance(xp, bool) or not isinstance(xp, (int, float)):
            dropped += 1
            continue
        at = entry.get("at")
        at = at if isinstance(at, (int, float)) and not isinstance(at, bool) else 0
        row = rows.setdefault(qid, {"id": qid, "awards": {}, "at": None})
        row["awards"][int(xp)] = row["awards"].get(int(xp), 0) + 1
        if row["at"] is None or at >= row["at"]:
            row["at"] = at
            row["xp_awarded"] = int(xp)
    out = []
    for qid in sorted(rows):
        row = rows[qid]
        record = {"id": qid, "xp_awarded": row["xp_awarded"],
                  "observations": sum(row["awards"].values())}
        if len(row["awards"]) > 1:
            record["variants"] = sorted(row["awards"])
        out.append(record)
    return out, dropped


def reconcile_quest_xp(key, block, quest_db, exceptions=None):
    """Compare each turned-in quest's awarded XP with the DB's base reward.

    A finding, never a failure: the import does not fail on a mismatch and the
    DB row is not rewritten from one dump (`recipes/client-data-mining.md`, "one
    observation per row"). A quest the DB does not price, or one whose turn-in
    paid nothing (level cap, or a repeatable already paid at this level), is
    listed under `unpriced` -- it is not evidence of a wrong reward.

    A delta filed in `quest-xp-exceptions.json` is honoured only while both
    recorded numbers still match, the award and the row's value: correct the row,
    or let a later build pay a different amount, and the delta comes back as a
    mismatch for review.
    """
    if exceptions is None:
        exceptions = load_quest_xp_exceptions()
    rows, dropped = quest_xp_observations(block)
    within, mismatches, unpriced, accepted = 0, [], [], []
    for row in rows:
        quest = quest_db.get(str(row["id"]))
        base = quest.get("xp") if isinstance(quest, dict) else None
        if isinstance(base, bool) or not isinstance(base, (int, float)) or base <= 0:
            unpriced.append({"id": row["id"], "xp_awarded": row["xp_awarded"],
                             "reason": "no xp in db" if quest else "id not in db"})
            continue
        awarded = row["xp_awarded"]
        if awarded <= 0:
            unpriced.append({"id": row["id"], "xp_awarded": awarded,
                             "reason": "turn-in paid no xp"})
            continue
        delta = (awarded - base) / base * 100.0
        record = {"id": row["id"], "title": quest.get("title") or "",
                  "xp_awarded": awarded, "xp_db": base,
                  "delta_pct": round(delta, 1), "observations": row["observations"]}
        if "variants" in row:
            record["variants"] = row["variants"]
        if abs(delta) > QUEST_XP_THRESHOLD_PCT:
            exception = exceptions.get(row["id"])
            if exception and exception.get("xp_awarded") == awarded \
                    and exception.get("xp_db") == base:
                accepted.append(dict(record, reason=exception.get("reason", "")))
            else:
                mismatches.append(record)
        else:
            within += 1
    return {
        "character": key,
        "threshold_pct": QUEST_XP_THRESHOLD_PCT,
        "observations": len(rows),
        "within_threshold": within,
        "mismatches": mismatches,
        "accepted_exceptions": accepted,
        "unpriced": unpriced,
        "dropped": dropped,
    }


def build_quest_doc(key, block, quest_db):
    ids, ignored = quest_ids_from_block(block)
    resolved = [qid for qid in ids if str(qid) in quest_db]
    unresolved = sorted(set(ids) - set(resolved))
    quests = []
    for qid in resolved:
        q = quest_db[str(qid)]
        quests.append({
            "id": qid,
            "name": q.get("title", ""),
            "level": q.get("level"),
            "zone": q.get("zone"),
            "route_note": "",
        })
    log_rows, log_dropped = open_log_from_block(block)
    # Name the file this capture actually came from. A pre-0.26 dump is still
    # called HermesAddon.lua and its report must say so; Notthott.lua is the
    # default for a block that carries no source at all.
    source_name = Path(block.get("_source", "Notthott.lua")).name
    return {
        "character": key,
        "captured_from": f"{source_name} dump",
        "completed_count": len(ids),
        "ignored_values": ignored,
        "resolved": len(resolved),
        "unresolved_ids": unresolved,
        "quests": quests,
        "log": log_rows,
        "log_dropped": log_dropped,
    }


def build_reputation_doc(block):
    """The dump's reputation table, keyed by faction, or ({}, dropped count).

    The dump stores a list of `{name, standing, value, ceiling, floor}`. The
    table is written as a mapping keyed by faction name, sorted case-insensitively
    so re-importing the same dump is byte-identical. Two things are never
    written: an entry with no usable name (it cannot be rendered) and an entry
    that is not a record at all. Both are counted and reported, never guessed at.
    Numbers are copied as the client reported
    them -- clamping `value` to `ceiling` would hide a client bug behind a
    plausible number. A standing this build does not recognise is kept verbatim:
    a newer client's tier is data, not a parse failure.
    """
    raw = block.get("reputation")
    entries, malformed = [], 0
    if isinstance(raw, dict):
        for key, value in raw.items():
            if not isinstance(value, dict):
                malformed += 1
                continue
            entry = dict(value)
            entry.setdefault("name", key)
            entries.append(entry)
    elif isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                entries.append(entry)
            else:
                malformed += 1

    rows, dropped = {}, malformed
    for entry in entries:
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            dropped += 1
            continue
        name = " ".join(name.split())
        standing = entry.get("standing")
        standing = " ".join(standing.split()) if isinstance(standing, str) else ""
        record: dict = {"name": name, "standing": standing or "Unknown"}
        for field in ("value", "ceiling", "floor"):
            number = entry.get(field)
            if isinstance(number, bool) or not isinstance(number, (int, float)):
                continue
            record[field] = int(number) if float(number).is_integer() else number
        rows[name] = record
    ordered = {name: rows[name] for name in sorted(rows, key=str.casefold)}
    return ordered, dropped


# The observed section is captured by Sections/Observed.lua. "absent (api)" is a
# value, never a zero: the client did not answer and the addon refused to guess.
OBSERVED_ABSENT = "absent (api)"
OBSERVED_SPECS = {
    "xp": {
        "strings": ("zone", "subzone", "kind"),
        "numbers": ("time", "amount"),
        "numbers_or_absent": ("level", "groupSize", "targetLevel"),
    },
    "units": {
        "strings": ("entryGUID", "classification", "zone"),
        "numbers": ("mapID",),
        "numbers_or_absent": ("npcId", "level"),
        "bool_or_absent": ("elite",),
    },
    "drops": {
        "strings": (),
        "numbers": ("itemId", "count", "time"),
        "numbers_or_absent": ("npcId",),
    },
}


def _observed_row(row, spec):
    """Check one captured row against its shape; None means malformed, never coerced."""
    if not isinstance(row, dict):
        return None
    out = dict(row)
    for field in spec["strings"]:
        if not isinstance(row.get(field), str):
            return None
    for field in spec["numbers"]:
        value = row.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        out[field] = int(value) if float(value).is_integer() else value
    for field in spec["numbers_or_absent"]:
        value = row.get(field)
        if value == OBSERVED_ABSENT:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        out[field] = int(value) if float(value).is_integer() else value
    for field in spec.get("bool_or_absent", ()):
        value = row.get(field)
        if isinstance(value, bool) or value == OBSERVED_ABSENT:
            continue
        return None
    return out


def build_observed_doc(block):
    """The dump's observed section, or (None, 0) when it was not captured.

    `observed` holds three passive captures: xp lines, hostile unit level/class
    inside instance maps, and observed drops. A row that does not match its
    declared shape is counted in `dropped` and left out, so every row a consumer
    reads carries every field the contract promises. Absence of the section is
    missing data, not "nothing happened": the document is not written at all.

    Returns (doc, dropped). `doc` carries the three lists plus the addon's
    bounded-buffer summary, its api-absence markers, message diagnostics and the
    one-query ledger, so a truncated session is visible rather than silent.
    """
    raw = block.get("observed")
    if not isinstance(raw, dict):
        return None, 0
    doc, dropped = {}, 0
    for name, spec in OBSERVED_SPECS.items():
        rows = []
        for row in _vals(raw.get(name)):
            checked = _observed_row(row, spec)
            if checked is None:
                dropped += 1
                continue
            rows.append(checked)
        doc[name] = rows
    doc["totals"] = {name: len(doc[name]) for name in OBSERVED_SPECS}
    for key in ("caps", "dropped", "api", "messages", "mapsSeen", "queries"):
        value = raw.get(key)
        if isinstance(value, dict):
            doc[key] = value
    return doc, dropped
# -------------------------------------------------------- exploration (overlay join)

# Exploration is captured as fog-rectangle geometry, because the client's
# GetExploredMapTextures names no areas. The join to WorldMapOverlay is made
# here, against the client table of the capture's build. Two failure modes are
# refused rather than papered over:
#
#   * two overlay rows may share one geometry key — the table really does this
#     (art 2031 carries five rows at 0|0|0|0). A key with more than one distinct
#     area set is ambiguous and its rectangle is never named.
#   * a rectangle with no overlay row is not "unexplored ground"; it is a join
#     miss. It is counted as unresolved and the zone cannot claim completeness.
#
# A missing table is a named refusal, never an empty answer: the zone's stored
# rectangles are all unresolved and `missing` is absent instead of [].
EXPLORATION_RECT_FIELDS = ("textureWidth", "textureHeight", "offsetX", "offsetY")
MAX_UNRESOLVED_RECTS = 20
NO_FOG_MAP = "the client's WorldMapOverlay has no fog rectangles for this map (drawn unfogged)"


def _as_int(value):
    """An int from a dump or CSV cell, or None. Booleans are not numbers here."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _rect_key(values):
    return "|".join(str(value) for value in values)


def find_overlay_table(build=None):
    """Locate WorldMapOverlay.csv for `build`, else the newest build that carries one.

    Returns (path, build, tried). The table is client-derived and never committed
    (vendor_gate), so a checkout without a local export answers with a named
    refusal and every caller keeps its rectangles unresolved. The build is read
    from the directory name (`1.60.1.71139` -> 71139); a table from another build
    is usable but the document records both builds and never claims completeness
    across a mismatch.
    """
    roots = []
    exported = os.environ.get("NOTTHOTT_CLIENT_TABLES", "").strip()
    if exported:
        roots.append(("NOTTHOTT_CLIENT_TABLES", Path(exported).expanduser()))
    roots.append(("checkout", CLIENT_TABLES))
    tried = []
    for label, root in roots:
        if not root.is_dir():
            tried.append(f"{label}: no directory at {root}")
            continue
        if build is not None:
            exact = root / str(build)
            if (exact / WORLDMAP_OVERLAY).is_file():
                return exact / WORLDMAP_OVERLAY, _as_int(build), tried
        candidates = sorted(
            (d for d in root.iterdir() if d.is_dir() and (d / WORLDMAP_OVERLAY).is_file()),
            key=lambda d: d.name)
        if candidates:
            pick = candidates[-1]
            picked_build = _as_int(pick.name.split(".")[-1])
            tried.append(f"{label}: build {picked_build} is the newest with {WORLDMAP_OVERLAY}")
            return pick / WORLDMAP_OVERLAY, picked_build, tried
        tried.append(f"{label}: no {WORLDMAP_OVERLAY} under {root}")
    return None, None, tried


def load_overlay_table(path):
    """artID -> geometry key -> list of area tuples, duplicates kept.

    The value is a list, not one area set: a last-write-wins map silently drops
    every row but the last when two rows share a geometry, which is the defect
    this reader exists to refuse.
    """
    by_art = {}
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            art = _as_int(row.get("UiMapArtID"))
            geometry = [_as_int(row.get(field)) for field in
                        ("TextureWidth", "TextureHeight", "OffsetX", "OffsetY")]
            if art is None or any(value is None for value in geometry):
                continue
            areas = tuple(sorted({area for area in
                                  (_as_int(row.get(f"AreaID_{index}")) for index in range(4))
                                  if area and area > 0}))
            by_art.setdefault(art, {}).setdefault(_rect_key(geometry), []).append(areas)
    return by_art


def _rect_of(entry):
    """A stored rectangle as [w, h, x, y], or None (+ reason) when unreadable."""
    if isinstance(entry, dict):
        values = [_as_int(entry.get(field)) for field in EXPLORATION_RECT_FIELDS]
    elif isinstance(entry, list) or isinstance(entry, tuple):
        values = [_as_int(value) for value in entry[:4]]
    else:
        values = []
    if len(values) != 4 or any(value is None for value in values):
        return None
    return values


def _resolve_zone(ui_map, zone, overlay, client_build, overlay_build):
    """One zone: the areas its resolved rectangles name, and the rest of the zone.

    `explored` is always a fact (a named rectangle is ground the client reported
    as revealed). `missing` is only trusted when `unresolved` is 0; an ambiguous
    key's candidate areas are subtracted from it too, because a rectangle that
    could be either area must not be called unexplored.
    """
    record = {
        "uiMap": ui_map,
        "build": client_build,
        "overlayBuild": overlay_build,
        "buildMatch": (client_build == overlay_build
                       if client_build is not None and overlay_build is not None else None),
    }
    if not isinstance(zone, dict):
        record.update({"status": "read-failed", "reason": "the capture stored no zone record",
                       "unresolved": None})
        return record
    art = _as_int(zone.get("artID"))
    record["artID"] = art
    if zone.get("error"):
        record.update({"status": "read-failed", "reason": str(zone.get("error")),
                       "unresolved": None})
        return record
    raw_rects = zone.get("exploredRects")
    rects = []
    bad = 0
    if isinstance(raw_rects, list):
        for entry in raw_rects:
            rect = _rect_of(entry)
            if rect is None:
                bad += 1
            else:
                rects.append(rect)
    unreadable = _as_int(zone.get("unreadableRects")) or 0
    bad += max(unreadable, 0)
    record["rectsExplored"] = len(rects)

    if art is None:
        record.update({"status": "no-art-id", "unresolved": len(rects) + bad,
                       "missingTrusted": False,
                       "reason": str(zone.get("artIDError") or "the capture stored no UiMapArtID")})
        return record
    if overlay is None:
        record.update({"status": "join-unavailable", "unresolved": len(rects) + bad,
                       "missingTrusted": False,
                       "reason": "no WorldMapOverlay table was available to name this zone's rectangles"})
        return record

    geometry = overlay.get(art)
    if not geometry:
        record.update({"status": "no-fog", "unresolved": bad, "explored": [], "missing": [],
                       "missingTrusted": True, "rectsDefined": 0, "areasDefined": 0,
                       "reason": NO_FOG_MAP})
        if bad:
            record["status"] = "incomplete"
            record["missingTrusted"] = False
        return record

    by_geom = geometry
    all_areas = {area for candidates in by_geom.values() for areas in candidates for area in areas}
    explored, unresolved_rects, ambiguous_areas = set(), [], set()
    unresolved = bad
    for rect in rects:
        key = _rect_key(rect)
        candidates = by_geom.get(key)
        if not candidates:
            unresolved += 1
            if len(unresolved_rects) < MAX_UNRESOLVED_RECTS:
                unresolved_rects.append({"rect": rect, "reason": "no-overlay-row"})
            continue
        distinct = {areas for areas in candidates}
        if len(distinct) > 1:
            unresolved += 1
            ambiguous_areas.update(area for areas in distinct for area in areas)
            if len(unresolved_rects) < MAX_UNRESOLVED_RECTS:
                unresolved_rects.append({"rect": rect, "reason": "ambiguous-geometry"})
            continue
        explored.update(candidates[0])

    missing = sorted(all_areas - explored - ambiguous_areas)
    record.update({
        "explored": sorted(explored),
        "missing": missing,
        "missingTrusted": unresolved == 0,
        "unresolved": unresolved,
        "rectsDefined": sum(len(candidates) for candidates in by_geom.values()),
        "areasDefined": len(all_areas),
    })
    if unresolved_rects:
        record["unresolvedRects"] = unresolved_rects
    if record["buildMatch"] is False:
        record["status"] = "build-mismatch"
        record["reason"] = (f"rectangles are from client build {client_build} but the "
                            f"overlay table is build {overlay_build}; the match is not claimed")
    elif unresolved:
        record["status"] = "incomplete"
        record["reason"] = (f"{unresolved} rectangle(s) could not be named; "
                            f"`missing` is a lower bound, not an answer")
    else:
        record["status"] = "complete"
    if len(rects) == 0:
        record["reason"] = (f"the client returned no explored fog rectangles; "
                            f"this map defines {record['rectsDefined']}")
    return record


def build_exploration_doc(key, block, dump_name=None, overlay=None, overlay_build=None,
                          table_build=None):
    """The exploration document for one character block.

    `overlay` is the loaded WorldMapOverlay map; when it is None the table is
    located for the capture's build, and a capture that cannot find one says so
    by name. Everything the doc claims is either the client's rectangle geometry
    or an area id read from the overlay row that geometry names.
    """
    section = block.get("exploration") if isinstance(block, dict) else None
    character = block.get("character") if isinstance(block, dict) else None
    client_build = None
    if isinstance(section, dict):
        client_build = _as_int(section.get("build"))
    if client_build is None and isinstance(character, dict):
        client_build = _as_int(character.get("clientBuild"))

    doc = {"character": key, "captured_from": dump_name,
           "exploration": {"clientBuild": client_build,
                           "overlayBuild": overlay_build if overlay is not None else table_build,
                           "zones": []}}
    exploration = doc["exploration"]

    if not isinstance(section, dict):
        exploration["status"] = "absent"
        exploration["reason"] = ("the capture carried no exploration section "
                                 "(an addon older than 0.29.0, or the section was disabled)")
        return doc
    if section.get("available") is False:
        exploration["status"] = "unavailable"
        exploration["reason"] = str(section.get("reason") or
                                    "the capture recorded the map API as unavailable, without a reason")
        return doc

    if overlay is None:
        path, found_build, tried = find_overlay_table(client_build)
        if path is not None:
            overlay = load_overlay_table(path)
            overlay_build = found_build
            exploration["overlayBuild"] = overlay_build
        else:
            exploration["status"] = "join-unavailable"
            exploration["reason"] = (f"no {WORLDMAP_OVERLAY} table for client build {client_build}; "
                                     "tried: " + "; ".join(tried))
    zones = section.get("zones")
    if not isinstance(zones, dict):
        join_refusal = exploration.get("reason") if exploration.get("status") == "join-unavailable" else None
        exploration["status"] = "unavailable"
        exploration["reason"] = ("the exploration section carried no zones map"
                                 + (f" ({join_refusal})" if join_refusal else ""))
        return doc

    resolved = []
    for raw_ui_map in sorted(zones, key=lambda value: _as_int(value) or 0):
        ui_map = _as_int(raw_ui_map)
        if ui_map is None:
            continue
        resolved.append(_resolve_zone(ui_map, zones[raw_ui_map], overlay,
                                      client_build, overlay_build))
    exploration["zones"] = resolved

    if exploration.get("status") == "join-unavailable":
        return doc
    complete = bool(resolved) and all(zone.get("status") in ("complete", "no-fog") for zone in resolved)
    exploration["status"] = "complete" if complete else "partial"
    if not complete:
        unresolved = sum(zone.get("unresolved") or 0 for zone in resolved)
        stalled = [zone["uiMap"] for zone in resolved
                   if zone.get("status") not in ("complete", "no-fog")]
        exploration["reason"] = (f"{unresolved} rectangle(s) unresolved; "
                                 f"{len(stalled)} zone(s) not complete: "
                                 + ", ".join(str(ui_map) for ui_map in stalled[:10]))
    return doc


def capture_datetime(block, fallback):
    """When the game state was read, in UTC.

    Report rows cite the capture, not the import run, so re-importing the same
    dump reproduces the same bytes instead of churning every timestamp. Blocks
    without a stamp fall back to the import clock.
    """
    stamp = block.get("dumpedAt")
    if isinstance(stamp, (int, float)) and stamp > 0:
        return datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc)
    return fallback


def clean_item_name(value):
    """A dump's item name with its whitespace collapsed, or ''."""
    return " ".join(value.split()) if isinstance(value, str) else ""


def client_item(item, resolver):
    """The client table's row for a gear record the dump left nameless.

    A capture taken while the client's item cache was cold (the login seed)
    carries the id and slot with an empty name. The id is evidence; the client's
    ItemSparse table answers it or says it cannot. Nothing is guessed for an id
    the table lacks, including the encrypted chunks that read back zero-filled.
    """
    if resolver is None:
        return None
    ident = item.get("id")
    if isinstance(ident, bool) or not isinstance(ident, int):
        return None
    return resolver.lookup(ident)


def build_gear_entry(item, resolver=None):
    """One equipment record: the dump's name first, the client's table second."""
    ident = item.get("id")
    name = clean_item_name(item.get("name"))
    record = None if name else client_item(item, resolver)
    quality = item.get("quality")
    if quality is None and record is not None:
        quality = record.get("quality")
    if name:
        label = name
    elif record is not None:
        label = record["name"]
    elif resolver is not None:
        label = client_items.MISS
    else:
        label = f"id {ident} (name unresolved)"
    entry = {"name": label, "quality": quality, "id": ident}
    if record is not None and record.get("item_level") is not None:
        entry["itemLevel"] = record["item_level"]
    if item.get("subType"):
        entry["subType"] = item["subType"]
    if item.get("stats"):
        entry["stats"] = item["stats"]
    return entry


def gear_resolution(block, resolver):
    """How many gear names the dump and the client table each answered.

    Counted per import so the manifest says whether the client was consulted
    and what it could not answer, instead of a bare list of slots.
    """
    counts = {"items": 0, "named_by_dump": 0, "named_by_client": 0, "unresolved": 0}
    for item in (item for item in _vals(block.get("equipment")) if isinstance(item, dict)):
        counts["items"] += 1
        if clean_item_name(item.get("name")):
            counts["named_by_dump"] += 1
        elif client_item(item, resolver) is not None:
            counts["named_by_client"] += 1
        elif item.get("id"):
            counts["unresolved"] += 1
    return counts


def build_armory_doc(key, block, full_name, slug, captured, resolver=None):
    ch = block.get("character") or {}
    tu = block.get("talents") or {}
    trees = tu.get("trees") or []
    tree_iter = trees.values() if isinstance(trees, dict) else trees
    specs_by_points = []
    for tree in tree_iter:
        if isinstance(tree, dict) and tree.get("name"):
            specs_by_points.append({"name": tree["name"], "points": tree.get("points", 0)})
    specs_by_points.sort(key=lambda t: -t["points"])

    gear = {}
    eq = block.get("equipment") or {}
    for item in (eq.values() if isinstance(eq, dict) else eq):
        if not isinstance(item, dict):
            continue
        slot = SLOT_MAP.get(item.get("slot", ""), item.get("slot", "unknown"))
        # A cold item cache at login leaves the name empty; the client's
        # ItemSparse table names the id, or the entry says unresolved (client).
        gear[slot] = build_gear_entry(item, resolver)

    profs = {}
    prof = block.get("professions") or {}
    for p in (prof.values() if isinstance(prof, dict) else prof):
        if not isinstance(p, dict) or not p.get("name"):
            continue
        skill_id = p.get("skillID")
        if p.get("group") == "weapon" or skill_id in WEAPON_SKILLS:
            group = "weapon"
        elif skill_id in PRIMARY_SKILLS:
            group = "primaries"
        elif skill_id in SECONDARY_SKILLS:
            group = "secondaries"
        else:
            group = p.get("group", "primaries")
        profs[p["name"]] = {
            "skillID": skill_id,
            "rank": p.get("rank"),
            "maxRank": p.get("maxRank"),
            "group": group,
        }

    guild = block.get("guild") or {}
    given, _, surname = full_name.partition(" ")
    return {
        "captured_at_et": captured.astimezone(ET).isoformat(timespec="seconds"),
        "gear": gear,
        "identity": {
            "class": ch.get("class"),
            "faction": ch.get("faction"),
            "guild": guild.get("name"),
            "isOutdated": False,
            "lastUpdated": captured.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "level": ch.get("level"),
            "name": full_name,
            "givenName": given,
            "surname": surname or None,
            "nameComplete": bool(surname),
            "race": ch.get("race"),
            "region": "us",
            "ruleset": "Normal",
            "slug": slug,
            "specsByPoints": specs_by_points,
        },
        "professions": profs,
        "source": f"https://worldofwarcraft.blizzard.com/en-us/forever/us/armory/character/{slug}",
        "specs": [
            {"blizzardActiveFlag": True, "name": s["name"], "points": s["points"], "talents": []}
            for s in specs_by_points
        ],
    }


def build_state_report(key, block, full_name, slug, quest_doc, now, captured, resolver=None):
    ch = block.get("character") or {}
    st = block.get("stats") or {}
    guild = block.get("guild") or {}
    rep = block.get("reputation") or {}
    pvp = block.get("pvp") or {}
    played = block.get("played") or {}
    eq = block.get("equipment") or {}
    profs = block.get("professions") or {}
    dungeons = block.get("dungeons") or {}
    auras = block.get("auras") or {}
    auctions = block.get("auctions") or {}

    prof_lines = [f"{p['name']} {p.get('rank', '?')}/{p.get('maxRank', '?')}"
                  for p in (profs.values() if isinstance(profs, dict) else profs)
                  if isinstance(p, dict) and p.get("name")]
    gear_lines = []
    for i in (eq.values() if isinstance(eq, dict) else eq):
        if not isinstance(i, dict):
            continue
        # A capture taken while the client's item cache was cold (the login seed) carries the id and slot
        # with an empty name. Keep the slot: dropping it turns real gear into "0 slots". The client's
        # ItemSparse table names the id; an id it cannot answer is labelled, never left blank.
        name = clean_item_name(i.get("name"))
        if name:
            gear_lines.append(name)
        elif i.get("id"):
            record = client_item(i, resolver)
            if record is not None:
                gear_lines.append(record["name"])
            elif resolver is not None:
                gear_lines.append(f"id {i['id']} ({client_items.MISS})")
            else:
                gear_lines.append(f"id {i['id']} (name unresolved)")
    rep_lines = [f"{r['name']} {r.get('standing', '?')} {r.get('value', '?')}/{r.get('ceiling', '?')}"
                 for r in (rep.values() if isinstance(rep, dict) else rep)
                 if isinstance(r, dict) and r.get("name")]
    aura_lines = [a["name"] for a in (auras.values() if isinstance(auras, dict) else auras)
                  if isinstance(a, dict) and a.get("name")]
    dcount = len(dungeons.get("activities", {})) if isinstance(dungeons, dict) else 0
    bids = auctions.get("bids") or []
    macros = block.get("macros") or {}
    macro_count = len(macros)

    ts = captured.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        cur = int(ch.get("moneyCopper") or 0)
    except (TypeError, ValueError):
        cur = 0
    gold, rem = divmod(cur, 10000)
    silver, copper = divmod(rem, 100)
    money_txt = f"{gold}g {silver}s {copper}c ({cur} copper)"

    unresolved = quest_doc.get("unresolved_ids") or []
    log_rows = quest_doc.get("log") or []
    log_ready = sum(1 for row in log_rows if isinstance(row, dict) and row.get("complete"))
    talents = block.get("talents") or {}
    dump_name = Path(block.get("_source", "Notthott.lua")).name
    realm = key.rsplit("-", 1)[-1]
    rep_file = (f"`{slug.split('-')[0]}-reputations.json`, " if rep_lines else "")
    obs_file = (f"`{slug.split('-')[0]}-observed.json`, " if isinstance(block.get("observed"), dict) else "")

    return f"""# {full_name} — character-state availability report

Retrieved {now.strftime('%Y-%m-%d')} from `{dump_name}` (dump block `{key}`), captured {captured.strftime('%Y-%m-%d %H:%M:%SZ')}. All timestamps below are UTC; ET = UTC−5. Character slug: `{slug}`, US Forever, Normal ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | {full_name}, id {realm}, level {ch.get('level')}, {ch.get('class')}, {ch.get('faction')}, guild {guild.get('name')} | {dump_name} | {ts} |
| Zone / bind | {ch.get('zone') or 'unknown at capture'} ({ch.get('subZone') or ''}); bind {ch.get('bindLocation')}; map {ch.get('mapID')} | Dump `character` table | {ts} |
| Money | {money_txt} | Dump `character` table | {ts} |
| XP | {ch.get('xp')}/{ch.get('xpMax')} | Dump `character` table | {ts} |
| Rested | restedXp {ch.get('restedXp')} | Dump `character` table | {ts} |
| Quest log | {len(log_rows)} open, {log_ready} ready to turn in | Dump `quests` | {ts} |
| Stats | armor {st.get('armor')}, health {st.get('healthMax')}, strength {st.get('strength')}, agility {st.get('agility')}, stamina {st.get('stamina')}, intellect {st.get('intellect')}, spirit {st.get('spirit')}, melee dmg {st.get('meleeDamageMin')}–{st.get('meleeDamageMax')}, dodge {st.get('dodgeChance')}%, parry {st.get('parryChance')}%, crit {st.get('critChance')}%, AP {st.get('attackPower')} | Dump `stats` | {ts} |
| Equipment | {len(gear_lines)} slots: {', '.join(gear_lines)} | Dump `equipment` | {ts} |
| Professions | {', '.join(prof_lines) if prof_lines else 'none'} | Dump `professions` | {ts} |
| Talents | spent {talents.get('spent', 0)}, unspent {talents.get('unspent', 0)} | Dump `talents` | {ts} |
| Guild | {guild.get('name')}, rank {guild.get('rank')} (index {guild.get('rankIndex')}), online {guild.get('online')}/{guild.get('total')} | Dump `guild` | {ts} |
| Reputation | {'; '.join(rep_lines) if rep_lines else 'none'} | Dump `reputation` | {ts} |
| Auras | {', '.join(aura_lines) if aura_lines else 'none'} | Dump `auras` | {ts} |
| PVP | honor {pvp.get('honor')}/{pvp.get('honorMax')}, honorLevel {pvp.get('honorLevel')}, {pvp.get('honorableKills')} kills | Dump `pvp` | {ts} |
| Dungeons | {dcount} activities listed | Dump `dungeons` | {ts} |
| Played | {f"total {played.get('totalSeconds')} s, level {played.get('levelSeconds')} s" if played.get('totalSeconds') is not None else 'unknown at capture (no played section in this dump)'} | Dump `played` | {ts} |

## Unavailable fields (with evidence)
- **Mail:** dump `mail` key is null (no inbox captured).
- **Currencies / auctions:** `currencies` is empty; `auctions.bids` has {len(bids) if isinstance(bids, list) else 0} entries at capture time.
- **Spell instances:** `spells` lists known spells only; no active-cast state.
- **Macros:** {macro_count} stored; bodies not expanded into state.

## Persisted data
Files in `wow-character/{slug}/`: `{slug.split('-')[0]}-completed-quests.json`,
{rep_file}`{obs_file}`wow-armory-{slug}.json`, `wow-armory-{slug}.log`, this report, `.lastsynced`, `.unresolved-quests`.

Gate: {quest_doc['resolved']}/{quest_doc['completed_count']} completed quest ids resolve in
`wow-sync/databases/polestar/data/forever/quests.json`; unresolved: {', '.join(str(x) for x in unresolved) if unresolved else 'none'}.

Verification: every value above is read from the dump block for `{key}`; no credential-like strings; no empty provenance fields.
"""


def payload_checks(key, block, quest_doc, reputation_doc, armory_doc, unresolved_path_ids, ts,
                   observed_doc=None, observed_dropped=0):
    checks = []
    ch = block.get("character") or {}
    checks.append(("identity name/class/level/faction",
                   armory_doc["identity"]["name"] == full_name_for(key, block)
                   and armory_doc["identity"]["class"] == ch.get("class")
                   and armory_doc["identity"]["level"] == ch.get("level")
                   and armory_doc["identity"]["faction"] == ch.get("faction")))
    ids = set(quest_ids_from_block(block)[0])
    checks.append(("quest id set matches dump",
                   ids == {q["id"] for q in quest_doc["quests"]} | set(quest_doc["unresolved_ids"])))
    checks.append(("quest counts consistent",
                   quest_doc["completed_count"] == quest_doc["resolved"] + len(quest_doc["unresolved_ids"])))
    checks.append(("open log matches dump",
                   [r["id"] for r in open_log_from_block(block)[0]]
                   == [r["id"] for r in quest_doc.get("log") or []]))
    checks.append(("unresolved matches doc", unresolved_path_ids == quest_doc["unresolved_ids"]))
    checks.append(("gear count matches dump",
                   len(armory_doc["gear"]) == len([i for i in _vals(block.get("equipment")) if i])))
    checks.append(("reputation rows are keyed by their faction",
                   all(row["name"] == name and row["standing"]
                       for name, row in reputation_doc.items())))
    # An observed row that lost a field (e.g. an XP line with no group size) is
    # dropped by build_observed_doc. Refuse the run rather than importing a
    # session whose oracle lines do not match the dump.
    checks.append(("observed rows are complete and match the dump",
                   observed_dropped == 0 and (observed_doc is None or all(
                       all(field in row for row in observed_doc[name]
                           for field in (spec["strings"] + spec["numbers"]
                                         + spec["numbers_or_absent"]
                                         + tuple(spec.get("bool_or_absent", ()))))
                       for name, spec in OBSERVED_SPECS.items()))))
    checks.append(("lastsynced present", bool(ts)))
    return checks


def adopt_short_slug(key, folder, dry_run=False):
    """Move a folder slugged by given name alone to the resolved full-name slug.

    A dump that carried no surname created `wow-character/elan/`. Once the same
    character resolves to `elan-<surname>`, its state belongs in the new folder.
    Moves only when the old folder records this exact character key, so two
    characters sharing a given name can never swap folders. A dry run reports
    the move without touching the tree.
    """
    short = key.rsplit("-", 1)[0]
    legacy_slug = slugify(short)
    if folder.exists() or legacy_slug == folder.name or legacy_slug in RESERVED_DIRS:
        return None
    legacy = CHARACTERS / legacy_slug
    if not legacy.is_dir() or existing_owner(legacy) != key:
        return None
    if not dry_run:
        folder.parent.mkdir(parents=True, exist_ok=True)
        legacy.rename(folder)
    return legacy_slug


def write_character(key, block, quest_db, dump_path, dry_run, resolver=None,
                    install_id=None):
    """Write one character folder. `install_id` is the dump's install id, or None.

    It lands in `.install-id` and nowhere else: it must not reach the manifest,
    the report or a log line, because possession evidence that a stranger can
    read is not evidence of anything. A dump that carries no id removes the
    file, following the reputation table's rule — the folder follows the capture
    that wrote it, and an older capture did not confirm an installation.
    """
    full_name = full_name_for(key, block)
    slug = slugify(full_name)
    if not slug or slug in RESERVED_DIRS:
        raise SystemExit(
            f"refusing: character {key!r} resolves to reserved folder {slug!r}; "
            f"wow-character/ non-state folders are never imported")
    folder = CHARACTERS / slug
    migrated_from = adopt_short_slug(key, folder, dry_run)
    now = datetime.datetime.now(datetime.timezone.utc)
    block = dict(block)
    block["_source"] = str(dump_path)

    quest_doc = build_quest_doc(key, block, quest_db)
    xp_doc = reconcile_quest_xp(key, block, quest_db)
    reputation_doc, reputation_dropped = build_reputation_doc(block)
    observed_doc, observed_dropped = build_observed_doc(block)
    exploration_doc = build_exploration_doc(key, block, dump_path.name)
    captured = capture_datetime(block, now)
    armory_doc = build_armory_doc(key, block, full_name, slug, captured, resolver)
    report = build_state_report(key, block, full_name, slug, quest_doc, now, captured,
                                resolver)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    quest_path = folder / f"{slug.split('-')[0]}-completed-quests.json"
    rep_path = folder / f"{slug.split('-')[0]}-reputations.json"
    obs_path = folder / f"{slug.split('-')[0]}-observed.json"
    exp_path = folder / f"{slug.split('-')[0]}-exploration.json"
    armory_path = folder / f"wow-armory-{slug}.json"
    log_path = folder / f"wow-armory-{slug}.log"
    report_path = folder / f"{slug.upper()}-STATE-REPORT.md"
    last_path = folder / ".lastsynced"
    unres_path = folder / ".unresolved-quests"
    install_path = folder / ".install-id"

    old_ids = set()
    if quest_path.exists():
        try:
            old = json.loads(quest_path.read_text(encoding="utf-8"))
            old_ids = {q["id"] for q in old.get("quests", [])} | set(old.get("unresolved_ids", []))
        except (json.JSONDecodeError, KeyError):
            old_ids = set()
    new_ids = {q["id"] for q in quest_doc["quests"]} | set(quest_doc["unresolved_ids"])
    added = sorted(new_ids - old_ids)
    removed = sorted(old_ids - new_ids)
    quest_text = json.dumps(quest_doc, indent=1) + "\n"
    if not quest_path.exists():
        mode = "new"
    elif added or removed:
        mode = "updated"
    elif quest_path.read_text(encoding="utf-8") != quest_text:
        # The completed set can be identical while the document itself grew: a
        # capture that carries the open quest log changes this file with no id
        # moving, and skipping the write would keep the log out of state forever
        # on a character who has not finished anything new.
        mode = "updated"
    else:
        mode = "unchanged"

    checks = payload_checks(key, block, quest_doc, reputation_doc, armory_doc,
                            quest_doc["unresolved_ids"], ts, observed_doc, observed_dropped)
    entry = {
        "character": key,
        "slug": slug,
        "mode": mode,
        "completed": quest_doc["completed_count"],
        "resolved": quest_doc["resolved"],
        "ignored_values": quest_doc["ignored_values"],
        "unresolved": quest_doc["unresolved_ids"],
        "log_rows": len(quest_doc["log"]),
        "log_dropped": quest_doc["log_dropped"],
        "reputations": len(reputation_doc),
        "reputation_dropped": reputation_dropped,
        "observed": observed_doc["totals"] if observed_doc else None,
        "observed_dropped": observed_dropped,
        "exploration": {
            "status": exploration_doc["exploration"]["status"],
            "zones": len(exploration_doc["exploration"]["zones"]),
            "unresolved": sum(zone.get("unresolved") or 0
                              for zone in exploration_doc["exploration"]["zones"]),
        },
        "added_ids": added,
        "removed_ids": removed,
        "lastsynced": ts,
        "folder": str(folder),
        "name_complete": bool((armory_doc["identity"] or {}).get("surname")),
        "gear": gear_resolution(block, resolver),
        "quest_xp": xp_doc,
        "wrote": [],
        "checks": [{"label": label, "ok": ok} for label, ok in checks],
    }
    if migrated_from:
        entry["migrated_from"] = migrated_from

    if dry_run:
        entry["dry_run"] = True
        return entry, checks

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "router").mkdir(exist_ok=True)

    if migrated_from:
        # The folder was renamed; anything still named for the old slug is a
        # stale duplicate of a file we are about to rewrite.
        keep = {p.name for p in (quest_path, rep_path, obs_path, exp_path, armory_path,
                                 log_path, report_path, last_path, unres_path, install_path)}
        dropped = []
        for pattern in ("wow-armory-*.json", "wow-armory-*.log", "*-STATE-REPORT.md"):
            for path in folder.glob(pattern):
                if path.name not in keep:
                    path.unlink()
                    dropped.append(path.name)
        if dropped:
            entry["removed_files"] = sorted(dropped)

    if mode == "updated" and quest_path.exists():
        write_atomic(quest_path.with_suffix(".json.prev"), quest_path.read_text(encoding="utf-8"))

    if mode in ("new", "updated"):
        write_atomic(quest_path, quest_text)
        entry["wrote"].append(quest_path.name)
        write_atomic(folder / ".quests-source", "hermesaddon\n")
        entry["wrote"].append(".quests-source")

    # The reputation table follows the dump that wrote it. Written whenever its
    # bytes differ rather than only when the quest set moved: a folder imported
    # before this file existed gains it on the next dump even when its quests are
    # unchanged. A dump with no reputation section removes it -- an older table
    # was not reconfirmed by this capture, and absence reads as missing data.
    if reputation_doc:
        rep_text = json.dumps(reputation_doc, indent=1) + "\n"
        if not rep_path.exists() or rep_path.read_text(encoding="utf-8") != rep_text:
            write_atomic(rep_path, rep_text)
            entry["wrote"].append(rep_path.name)
    elif rep_path.exists():
        rep_path.unlink()
        entry.setdefault("removed_files", []).append(rep_path.name)

    # The observed document follows the dump that wrote it: a capture whose
    # addon build has no `observed` section removes the older document, because
    # that capture did not reconfirm it. Absence is unknown, never zero XP lines.
    if observed_doc:
        obs_text = json.dumps(observed_doc, indent=1, sort_keys=True) + "\n"
        if not obs_path.exists() or obs_path.read_text(encoding="utf-8") != obs_text:
            write_atomic(obs_path, obs_text)
            entry["wrote"].append(obs_path.name)
    elif obs_path.exists():
        obs_path.unlink()
        entry.setdefault("removed_files", []).append(obs_path.name)

    # The installation id follows the dump that wrote it, like the reputation
    # table: written when the capture names one, removed when it does not, so a
    # pre-change dump never leaves an id standing for a capture it did not take.
    # The value is a file in the folder and nothing else — never the manifest,
    # the state report or a log line.
    if install_id:
        if (not install_path.exists()
                or install_path.read_text(encoding="utf-8") != install_id + "\n"):
            write_atomic(install_path, install_id + "\n")
            entry["wrote"].append(install_path.name)
    elif install_path.exists():
        install_path.unlink()
        entry.setdefault("removed_files", []).append(install_path.name)

    # The quest set can be identical while the snapshot moved (zone, gold, XP,
    # gear, played time). Write each file only when its bytes differ, so an
    # unchanged dump stays byte-stable and a moved character never keeps the
    # previous capture's numbers.
    captured_ts = captured.strftime("%Y-%m-%dT%H:%M:%SZ")
    snapshot = [
        (armory_path, json.dumps(armory_doc, indent=1) + "\n"),
        (exp_path, json.dumps(exploration_doc, indent=1) + "\n"),
        (report_path, report),
        (unres_path, "\n".join(str(x) for x in quest_doc["unresolved_ids"])
         + ("\n" if quest_doc["unresolved_ids"] else "")),
        (log_path, f"pulled from {dump_path.name} ({key}), captured {captured_ts}\n"),
    ]
    changed = []
    for path, text in snapshot:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            write_atomic(path, text)
            changed.append(path.name)
            entry["wrote"].append(path.name)
    entry["snapshot_changed"] = bool(changed)
    write_atomic(last_path, ts + "\n")
    entry["wrote"].append(last_path.name)

    reloaded = json.loads(quest_path.read_text(encoding="utf-8"))
    post_ok = (reloaded["completed_count"] == quest_doc["completed_count"]
               and reloaded["resolved"] == quest_doc["resolved"])
    entry["checks"].append({"label": "post-write reload consistent", "ok": post_ok})
    checks.append(("post-write reload consistent", post_ok))

    try:
        reloaded_rep = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.exists() else {}
    except (OSError, ValueError):
        reloaded_rep = None
    rep_ok = reloaded_rep == reputation_doc
    entry["checks"].append({"label": "post-write reputation reload consistent", "ok": rep_ok})
    checks.append(("post-write reputation reload consistent", rep_ok))

    try:
        reloaded_obs = json.loads(obs_path.read_text(encoding="utf-8")) if obs_path.exists() else None
    except (OSError, ValueError):
        reloaded_obs = "unreadable"
    obs_ok = reloaded_obs == observed_doc
    entry["checks"].append({"label": "post-write observed reload consistent", "ok": obs_ok})
    checks.append(("post-write observed reload consistent", obs_ok))

    # The id is checked on disk rather than in memory: the file is what a
    # consumer reads, and the manifest may not carry the value to compare.
    install_ok = (install_path.exists()
                  and install_path.read_text(encoding="utf-8").strip() == install_id
                  ) if install_id else not install_path.exists()
    entry["checks"].append({"label": "install id file matches the capture", "ok": install_ok})
    checks.append(("install id file matches the capture", install_ok))

    # The exploration document is checked on disk and against its own guard: a
    # zone with an unnamed rectangle may not claim completeness. A corrupt file
    # that still parses but claims a complete join is the failure this catches.
    try:
        reloaded_exp = json.loads(exp_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        reloaded_exp = None
    exp_ok = reloaded_exp == exploration_doc
    exp_zones = (reloaded_exp or {}).get("exploration", {}).get("zones", [])
    exp_claim_ok = all(not (zone.get("status") == "complete" and zone.get("unresolved"))
                       for zone in exp_zones if isinstance(zone, dict))
    entry["checks"].append({"label": "post-write exploration reload consistent", "ok": exp_ok})
    checks.append(("post-write exploration reload consistent", exp_ok))
    entry["checks"].append({"label": "no zone claims completeness with unresolved rectangles",
                            "ok": exp_claim_ok})
    checks.append(("no zone claims completeness with unresolved rectangles", exp_claim_ok))

    if mode in ("new", "updated"):
        entry["rendered"] = False
        if not NO_RENDER:
            subprocess.run([sys.executable, str(RENDER), slug], check=True,
                           capture_output=True, text=True)
            entry["rendered"] = True
    return entry, checks


# ------------------------------------------------------------ armory import

ARMORY_FINGERPRINT_FIELDS = ("identity", "gear", "professions", "specs")


def armory_fingerprint(snapshot):
    """Hash of the parts of an armory snapshot that a re-import could change."""
    payload = {k: snapshot.get(k) for k in ARMORY_FINGERPRINT_FIELDS}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def build_armory_report(snapshot, slug, now, has_quests):
    ident = snapshot["identity"]
    gear_lines = [f"{g.get('name')} ({g.get('quality')})" for g in snapshot["gear"].values()]
    prof_lines = [f"{name} {p.get('rank', '?')}/{p.get('maxRank', '?')}"
                  for name, p in snapshot["professions"].items()]
    spec_line = " / ".join(f"{s['name']} {s['points']}" for s in ident["specsByPoints"])
    stats = ", ".join(f"{k} {v}" for k, v in sorted((snapshot.get("stats") or {}).get("overview", {}).items()))
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    arm = snapshot.get("armory") or {}
    quest_line = (
        "present (imported separately from a Notthott.lua dump)"
        if has_quests else
        "absent — the armory page carries no quest log; run `--dump` to fill it"
    )

    return f"""# {ident['name']} — character-state availability report (armory source)

Retrieved {now.strftime('%Y-%m-%d')} from the Forever armory page `{snapshot['source']}`.
All timestamps below are UTC; ET = UTC−5. Slug: `{slug}`, {ident.get('region', 'us')} Forever,
{(ident.get('ruleset') or 'Normal')} ruleset.

## Available fields
| Field | Value | Source | Retrieved (UTC) |
|---|---|---|---|
| Identity | {ident['name']}, level {ident.get('level')}, {ident.get('race')} {ident.get('class')}, {ident.get('faction')}, guild {ident.get('guild') or 'none'} | Armory character page | {ts} |
| Specs | {spec_line} | Armory `specs` | {ts} |
| Gear | {len(gear_lines)} slots: {', '.join(gear_lines)} | Armory `gear` | {ts} |
| Professions | {', '.join(prof_lines) if prof_lines else 'none'} | Armory `professions` | {ts} |
| Stats | {stats or 'not published'} | Armory `stats.overview` | {ts} |
| Armory freshness | lastUpdated {arm.get('lastUpdated') or 'unknown'}, outdated={arm.get('isOutdated')} | Armory `lastUpdatedTimestamp` | {ts} |

## Quest state
{quest_line}.

## Unavailable fields (with evidence)
- **Completed quests:** the armory payload keys are avatar, class, faction, gear, gender,
  guild, media, name, professions, pvp, race, region, ruleset, specs, stats, surname, url —
  no `quests` key. Quest state exists only in the addon dump.
- **Mail / auctions / currencies / macros:** not exposed by the character page.
- **Reputation:** has its own armory tab (`get_character_reputation`); not fetched here.

## Persisted data
Files in `wow-character/{slug}/`: `wow-armory-{slug}.json`, `wow-armory-{slug}.log`,
this report, `.quests-source` (armory), `.lastsynced`.
{'' if has_quests else 'No completed-quests file yet: the quest gate cannot run until a dump lands.'}

Verification: every value above is read from the armory page payload; nothing is
filled from memory, and no field is asserted without a source.
"""


def armory_checks(snapshot, slug, ts):
    ident = snapshot["identity"]
    gear = snapshot["gear"]
    profs = snapshot["professions"]
    return [
        ("identity name and slug resolve", bool(ident.get("name"))
         and ident.get("slug") == slug and slugify(ident["name"]) == slug),
        ("level/class/race/faction present",
         all(ident.get(k) for k in ("level", "class", "race", "faction"))),
        ("gear slots parsed with names",
         bool(gear) and all(g.get("name") for g in gear.values())),
        ("professions parsed with ranks",
         all(p.get("rank") is not None for p in profs.values())),
        ("armory freshness timestamp present", bool((snapshot.get("armory") or {}).get("lastUpdated"))),
        ("lastsynced present", bool(ts)),
    ]


def write_armory_character(snapshot, page_sha, dry_run):
    """Create or refresh wow-character/<slug>/ from an armory snapshot."""
    slug = snapshot["identity"]["slug"]
    if not slug or slug in RESERVED_DIRS or slugify(snapshot["identity"].get("name") or "") != slug:
        raise SystemExit(f"refusing: armory slug {slug!r} is reserved or inconsistent with the name")
    folder = CHARACTERS / slug
    now = datetime.datetime.now(datetime.timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    armory_path = folder / f"wow-armory-{slug}.json"
    log_path = folder / f"wow-armory-{slug}.log"
    report_path = folder / f"{slug.upper()}-STATE-REPORT.md"
    last_path = folder / ".lastsynced"
    marker_path = folder / ".quests-source"
    quest_files = sorted(folder.glob("*-completed-quests.json"))
    has_quests = bool(quest_files)

    fingerprint = armory_fingerprint(snapshot)
    old_fingerprint = None
    if armory_path.exists():
        try:
            old_fingerprint = json.loads(armory_path.read_text(encoding="utf-8")).get("fingerprint")
        except json.JSONDecodeError:
            old_fingerprint = None
    if not armory_path.exists():
        mode = "new"
    elif old_fingerprint != fingerprint:
        mode = "updated"
    else:
        mode = "unchanged"

    snapshot = dict(snapshot)
    snapshot["fingerprint"] = fingerprint

    checks = armory_checks(snapshot, slug, ts)
    entry = {
        "character": slug,
        "slug": slug,
        "source": "armory-page",
        "mode": mode,
        "level": snapshot["identity"].get("level"),
        "class": snapshot["identity"].get("class"),
        "completed": None,
        "resolved": None,
        "quests_source": "hermesaddon" if has_quests else "armory",
        "armory_lastUpdated": (snapshot.get("armory") or {}).get("lastUpdated"),
        "page_sha256": page_sha,
        "lastsynced": ts,
        "folder": str(folder),
        "wrote": [],
        "checks": [{"label": label, "ok": ok} for label, ok in checks],
    }

    if dry_run:
        entry["dry_run"] = True
        return entry, checks

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "router").mkdir(exist_ok=True)

    if mode == "unchanged":
        write_atomic(last_path, ts + "\n")
        entry["wrote"].append(last_path.name)
        return entry, checks

    write_atomic(armory_path, json.dumps(snapshot, indent=1) + "\n")
    entry["wrote"].append(armory_path.name)
    write_atomic(log_path, f"pulled from {snapshot['source']} (page sha256 {page_sha[:16]}), {ts}\n")
    entry["wrote"].append(log_path.name)
    # A dump-derived report is richer (money, xp, reputation, dungeons); never
    # replace it with the armory-only report when the folder already has quests.
    if not (has_quests and report_path.exists()):
        write_atomic(report_path, build_armory_report(snapshot, slug, now, has_quests))
        entry["wrote"].append(report_path.name)
    if not has_quests:
        write_atomic(marker_path, "armory\n")
        entry["wrote"].append(marker_path.name)
    write_atomic(last_path, ts + "\n")
    entry["wrote"].append(last_path.name)

    reloaded = json.loads(armory_path.read_text(encoding="utf-8"))
    post_ok = (reloaded.get("fingerprint") == fingerprint
               and (reloaded.get("identity") or {}).get("name") == snapshot["identity"]["name"])
    entry["checks"].append({"label": "post-write reload consistent", "ok": post_ok})
    checks.append(("post-write reload consistent", post_ok))

    entry["rendered"] = False
    if not NO_RENDER:
        subprocess.run([sys.executable, str(RENDER), slug], check=True,
                       capture_output=True, text=True)
        entry["rendered"] = True
    return entry, checks


def roster_rows():
    """Build the character roster from what is actually on disk.

    Deriving from the written payloads (not from the dump in memory) keeps the
    roster honest: it can be rebuilt any time with --roster, and it cannot
    disagree with the state folders it describes.
    """
    rows = []
    if not CHARACTERS.is_dir():
        return rows          # nothing imported yet (fresh root): empty roster
    for folder in sorted(CHARACTERS.iterdir()):
        if not folder.is_dir() or folder.name in RESERVED_DIRS or folder.name.startswith("."):
            continue
        armories = sorted(folder.glob("wow-armory-*.json"))
        quests = sorted(p for p in folder.glob("*-completed-quests.json"))
        if not armories:
            continue
        try:
            armory = json.loads(armories[0].read_text(encoding="utf-8"))
            quest_doc = json.loads(quests[0].read_text(encoding="utf-8")) if quests else None
        except (OSError, json.JSONDecodeError):
            continue
        ident = armory.get("identity") or {}
        name = ident.get("name") or ""
        # The name on disk is the authority; older payloads predate the surname
        # fields, and a one-word name means the surname is still unknown.
        surname = ident.get("surname") or (name.split(" ", 1)[1] if " " in name else None)
        key = (quest_doc or {}).get("character") or folder.name
        last_path = folder / ".lastsynced"
        rows.append({
            "slug": folder.name,
            "character": key,
            "realm": key.rsplit("-", 1)[-1] if quest_doc and "-" in key else None,
            "name": ident.get("name"),
            "surname": surname,
            "name_complete": bool(surname),
            "class": ident.get("class"),
            "race": ident.get("race"),
            "level": ident.get("level"),
            "faction": ident.get("faction"),
            "guild": ident.get("guild"),
            "region": ident.get("region"),
            "ruleset": ident.get("ruleset"),
            "quests_source": "hermesaddon" if quest_doc else "armory",
            "completed": (quest_doc or {}).get("completed_count"),
            "resolved": (quest_doc or {}).get("resolved"),
            "unresolved": (quest_doc or {}).get("unresolved_ids") or [],
            "folder": str(folder.relative_to(ROOT)),
            "lastsynced": last_path.read_text(encoding="utf-8").strip()
            if last_path.exists() else None,
        })
    return rows


def write_roster():
    """Rewrite wow-sync/router/characters.json from the state folders."""
    now = datetime.datetime.now(datetime.timezone.utc)
    rows = roster_rows()
    doc = {
        "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "wow-sync/router/scripts/wow_character_sync.py",
        "note": ("Generated from wow-character/<slug>/ (armory identity + completed-quests). "
                 "Do not hand-edit: re-run the importer, or `--roster` to rebuild from disk."),
        "count": len(rows),
        "characters": rows,
    }
    ROSTER.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(ROSTER, json.dumps(doc, indent=2) + "\n")
    return doc


def roster_is_consistent(roster_doc):
    """Re-read the roster from disk and confirm it agrees with its folders."""
    try:
        reloaded = json.loads(ROSTER.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    ok = reloaded.get("count") == len(reloaded.get("characters", [])) == len(roster_doc["characters"])
    for row in reloaded.get("characters", []):
        unres = ROOT / row["folder"] / ".unresolved-quests"
        if unres.exists():
            ids = [int(x) for x in unres.read_text(encoding="utf-8").split() if x.strip()]
            ok = ok and ids == (row.get("unresolved") or [])
    return ok


def run_armory(args):
    """Import one character from the Forever armory page."""
    try:
        snapshot, url, page_sha = armory_parse.snapshot_for(args.armory)
    except armory_parse.ArmoryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    try:
        entry, checks = write_armory_character(snapshot, page_sha, args.dry_run)
    except (SystemExit, subprocess.CalledProcessError) as exc:
        print(f"ERROR: armory import failed: {exc}", file=sys.stderr)
        return 1

    # The page reads the cached render, never the live URL: fetch the snapshot's
    # render now, crop it, and replace the cache when Blizzard re-rendered. A
    # network failure here is reported, not fatal — the character state itself
    # imported cleanly, and the previous cache (or the page's "not cached on
    # this host" line) is still honest.
    render_manifest = None
    if not args.dry_run:
        try:
            render_manifest = character_render.refresh(
                snapshot["identity"]["slug"], root=ROOT,
                cache=ROOT / "wow-sync" / "databases" / "character-renders")
        except character_render.RenderError as exc:
            render_manifest = {"ok": False, "error": str(exc)}

    all_ok = all(ok for _, ok in checks)
    manifest = {
        "source": "armory",
        "armory": url,
        "page_sha256": page_sha,
        "finished": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "characters": [entry],
        "render": render_manifest,
        "ok": all_ok,
    }
    if not args.dry_run:
        roster_doc = write_roster()
        ok_roster = roster_is_consistent(roster_doc)
        manifest["roster"] = {
            "path": str(ROSTER.relative_to(ROOT)),
            "characters": len(roster_doc["characters"]),
            "ok": ok_roster,
        }
        all_ok = all_ok and ok_roster
        manifest["ok"] = all_ok
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        write_atomic(STATE / f"wow-armory-sync-{stamp}.json",
                     json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0 if all_ok else 1


def existing_owner(folder):
    """Character key already recorded as owning a state folder, if any."""
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob("*-completed-quests.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("character"):
            return doc["character"]
    return None


# --- deterministic proof (t_ee7497ce) ---------------------------------------
# Covers build_quest_doc only: it is pure over (key, block, quest_db) and is
# the function the addon rename touches (captured_from). A full import writes
# state, manifests and the hash cache; testing/import_stress.py owns that
# path and is excluded from capability proof by name in process_watchdog.

def _check_quest_doc(doc):
    if list(doc) != BINDINGS["writes"]:
        raise ValueError(f"quest doc fields drifted from BINDINGS: {list(doc)}")
    for row in doc["quests"]:
        if list(row) != QUEST_DOC_QUEST_FIELDS:
            raise ValueError(f"quest row fields drifted from BINDINGS: {list(row)}")
    return doc


def _proof_header():
    return {"header": {
        "source": ("Notthott.lua dump (--dump) parsed by this module's own Lua "
                   "reader, or Forever armory page (--armory) via armory_parse; "
                   "proof modes cover build_quest_doc (full imports: "
                   "testing/import_stress.py)"),
        "build": SCHEMA,
        "generated_at": CHECKED_AT,
        "content_checked_at": CHECKED_AT,
        "capture_age": "unrecorded-without-a-dump",
        "age_basis": ("a real import timestamps state reports from the block's "
                      "dumpedAt via capture_datetime; --header reads no dump"),
        "bindings": {"reads": {k: v["varies"] for k, v in BINDINGS["reads"].items()},
                     "writes": list(BINDINGS["writes"])},
    }}


def _synthetic_block():
    return {
        "_source": "HermesAddon.lua",
        "completedQuests": [7, "oops", 7, 999999],
        "quests": [
            {"id": 8, "title": "Held Quest", "level": 9, "zone": "Test Zone",
             "complete": False,
             "objectives": [{"text": "Do the thing", "done": False,
                             "have": 0, "need": 1}]},
            {"title": "No usable id"},
        ],
    }


def _synthetic_quest_db():
    return {"7": {"title": "Done Quest", "level": 5, "zone": "Home Zone"}}


def proof_self_test():
    checks = 0
    assert "notthott" in RESERVED_DIRS and "hermes-addon" not in RESERVED_DIRS, \
        f"RESERVED_DIRS does not guard the renamed addon folder: {sorted(RESERVED_DIRS)}"
    checks += 1
    assert slugify("Saint Durgen") == "saint-durgen"
    assert slugify("Douglas Falcon") == "douglas-falcon"
    checks += 2
    doc = _check_quest_doc(build_quest_doc(
        "Douglas-6796", _synthetic_block(), _synthetic_quest_db()))
    # completedQuests [7, "oops", 7, 999999]: usable ids {7, 999999} sorted,
    # "oops" ignored and counted, 7 resolved, 999999 unresolved and named.
    assert (doc["completed_count"], doc["ignored_values"], doc["resolved"],
            doc["unresolved_ids"]) == (2, 1, 1, [999999]), doc
    checks += 1
    assert doc["captured_from"] == "HermesAddon.lua dump", doc
    checks += 1
    assert doc["quests"] == [{"id": 7, "name": "Done Quest", "level": 5,
                              "zone": "Home Zone", "route_note": ""}], doc
    checks += 1
    assert doc["log"] == [{"id": 8, "name": "Held Quest", "level": 9,
                           "zone": "Test Zone", "complete": False,
                           "objectives": [{"text": "Do the thing", "done": False,
                                           "have": 0, "need": 1}]}], doc
    assert doc["log_dropped"] == 1, doc
    checks += 2
    no_source = _synthetic_block()
    del no_source["_source"]
    assert build_quest_doc("Douglas-6796", no_source,
                           _synthetic_quest_db())["captured_from"] == \
        "Notthott.lua dump", "source-less block did not default to Notthott.lua"
    checks += 1
    # Planted defect: retitle the quest in the DB copy. Resolution must move.
    moved_db = _synthetic_quest_db()
    moved_db["7"] = {**moved_db["7"], "title": "WRONG TITLE"}
    moved = build_quest_doc("Douglas-6796", _synthetic_block(), moved_db)
    assert moved["quests"][0]["name"] == "WRONG TITLE", \
        "planted defect did not reach the answer (blinded resolution)"
    checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(quest-db title corruption reached the quest doc)")
    return 0


def proof_replay(path):
    try:
        exp = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"replay: cannot read expectation {path}: {exc}", file=sys.stderr)
        return 2
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    got = _check_quest_doc(build_quest_doc(exp["key"], exp["block"], exp["quest_db"]))
    want = exp["expected_doc"]
    if got != want:
        for key in sorted(set(got) | set(want)):
            if got.get(key) != want.get(key):
                print(f"replay: field {key!r} differs:\n got {got.get(key)!r}\n"
                      f"want {want.get(key)!r}", file=sys.stderr)
        return 1
    print(f"replay: PASS 1 hand-checked quest doc ({want['resolved']} resolved, "
          f"{len(want['unresolved_ids'])} unresolved, captured_from "
          f"{want['captured_from']!r})")
    return 0


def proof_check_bindings():
    block = _synthetic_block()
    db = _synthetic_quest_db()
    base = build_quest_doc("Douglas-6796", block, db)
    # Payload fields per read, never a whole-document echo.
    more_ids = {**block, "completedQuests": [7, 8]}
    moved_block = build_quest_doc("Douglas-6796", more_ids, db)
    assert (base["completed_count"], base["unresolved_ids"]) != \
        (moved_block["completed_count"], moved_block["unresolved_ids"]), \
        "block (source) is bound to a constant"
    retitled = {"7": {**db["7"], "title": "Other Title"}}
    moved_db = build_quest_doc("Douglas-6796", block, retitled)
    assert base["quests"][0]["name"] != moved_db["quests"][0]["name"], \
        "quest_db (source) is bound to a constant"
    moved_key = build_quest_doc("Other-1111", block, db)
    assert moved_key["character"] == "Other-1111" and \
        moved_key["quests"] == base["quests"], \
        "key (request) is bound to a constant"
    print("check-bindings: PASS 3 varying read(s) reach the answer")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dump", help="Notthott.lua dump path")
    ap.add_argument("--armory", help="armory character name, slug, or page URL")
    ap.add_argument("--char", help="limit to one character (slug, key, or name)")
    ap.add_argument("--dry-run", action="store_true", help="plan only, no writes")
    ap.add_argument("--force", action="store_true", help="ignore dump hash cache")
    ap.add_argument("--root", help="state root override (default: the workspace containing this script)")
    ap.add_argument("--no-render", action="store_true",
                    help="skip the per-character router render (sandboxes)")
    ap.add_argument("--roster", action="store_true",
                    help="rebuild wow-sync/router/characters.json from disk and exit (no dump needed)")
    ap.add_argument("--self-test", action="store_true",
                    help="deterministic proof over build_quest_doc; writes nothing")
    ap.add_argument("--replay", metavar="EXPECTED",
                    help="compare build_quest_doc against a hand-checked expectation JSON")
    ap.add_argument("--check-bindings", action="store_true",
                    help="prove the declared BINDINGS reads reach build_quest_doc")
    ap.add_argument("--header", action="store_true",
                    help="print the provenance header as JSON")
    args = ap.parse_args()

    if args.self_test:
        return proof_self_test()
    if args.check_bindings:
        return proof_check_bindings()
    if args.replay:
        return proof_replay(args.replay)
    if args.header:
        print(json.dumps(_proof_header(), sort_keys=True))
        return 0

    global ROOT, CHARACTERS, STATE, ROSTER, RENDER, NO_RENDER
    if args.root:
        # sandbox: relocate everything the importer writes; the quest DB stays
        # the real one (it is reference data, not state)
        ROOT = Path(args.root).expanduser().resolve()
        CHARACTERS = ROOT / "wow-character"
        STATE = ROOT / "wow-sync/state"
        ROSTER = ROOT / "wow-sync/router/characters.json"
        RENDER = CHARACTERS / "router/render-recipe.py"
    NO_RENDER = args.no_render

    if args.roster:
        print(json.dumps(write_roster(), indent=2))
        return 0
    if args.armory:
        return run_armory(args)
    if not args.dump:
        print("ERROR: one of --dump, --armory, or --roster is required", file=sys.stderr)
        return 2

    dump_path = Path(args.dump).expanduser()
    if not dump_path.exists():
        print(f"ERROR: dump not found: {dump_path}", file=sys.stderr)
        return 2

    hash_file = STATE / "hermesaddon-last-hash"

    try:
        db, chars = parse_dump(dump_path)
    except DumpRefusal as exc:
        print(f"ERROR {exc.code}: {exc.detail}", file=sys.stderr)
        return 2
    except (LuaParseError, UnicodeDecodeError, OSError) as exc:
        print(f"ERROR dump_unparseable: {exc}", file=sys.stderr)
        return 2
    # Addon 0.25.0 and later name their installation once. An older dump has no
    # key and is imported exactly as before; the id is never printed.
    install_id = install_id_of(db)
    digest = hashlib.sha256(dump_path.read_bytes()).hexdigest()

    # The client's ItemSparse table names gear ids a cold login cache left
    # blank. It is reference data, like the quest DB: a sandbox --root still
    # reads the real table, and a missing table must not fail an import that
    # can run without it (it falls back to the labelled unresolved line).
    build_hint = next((str(b.get("clientBuild")) for b in chars.values()
                       if isinstance(b, dict) and b.get("clientBuild")), None)
    item_resolver, item_error = client_items.try_default(build=build_hint)

    # Resolve every slug before writing anything. A duplicate slug silently
    # overwrites another character's folder, so it fails the run instead.
    resolved, blocked, owner_of = [], {}, {}
    for key in sorted(chars):
        block = chars[key]
        try:
            if not isinstance(block, dict):
                raise ValueError(f"character block is {type(block).__name__}, not a table")
            slug = slugify(full_name_for(key, block))
            if not slug:
                raise ValueError("character name slugifies to an empty folder name")
            if slug in RESERVED_DIRS:
                raise ValueError(f"resolves to reserved folder {slug!r}")
        except (TypeError, ValueError) as exc:
            blocked[key] = str(exc)
            continue
        owner_of.setdefault(slug, []).append(key)
        resolved.append((key, block, slug))

    for slug, keys in ((s, k) for s, k in owner_of.items() if len(k) > 1):
        for key in keys:
            blocked[key] = "slug collides with " + ", ".join(k for k in keys if k != key)

    if (not args.force and not blocked and hash_file.exists()
            and hash_file.read_text().strip() == f"{digest}  {dump_path.name}"):
        missing = [slug for _, _, slug in resolved if not (CHARACTERS / slug).is_dir()]
        if not missing:
            print(f"unchanged: {dump_path.name} matches last import hash; use --force to re-run")
            return 0
        print(f"note: {dump_path.name} matches the last hash but {len(missing)} "
              f"character folder(s) are missing; re-importing", file=sys.stderr)

    # The quest dump is read from a local install and is not shipped with the
    # repository (ATTRIBUTION.md), so a checkout without it still imports: the
    # ids the dump carries stay unresolved and the page says so, which is the
    # same state an id the database does not know already lands in.
    if QUEST_DB.is_file():
        quest_db = json.loads(QUEST_DB.read_text(encoding="utf-8"))
    else:
        quest_db = {}
        print(f"note: {QUEST_DB} is absent; quest ids stay unresolved "
              "(build it from a local install, see README)", file=sys.stderr)
    entries, all_ok = [], True
    for key, block, slug in resolved:
        if args.char:
            needle = args.char.lower()
            names = {slug, key.lower(), (block.get("character") or {}).get("name", "").lower()}
            if needle not in names:
                continue
        if key in blocked:
            entries.append({"character": key, "slug": slug, "mode": "failed",
                            "error": blocked[key],
                            "checks": [{"label": "character importable", "ok": False}]})
            all_ok = False
            continue
        owner = existing_owner(CHARACTERS / slug)
        if owner and owner != key:
            entries.append({"character": key, "slug": slug, "mode": "failed",
                            "error": f"folder owned by {owner}",
                            "checks": [{"label": "folder not owned by another character",
                                        "ok": False}]})
            all_ok = False
            continue
        try:
            entry, checks = write_character(key, block, quest_db, dump_path, args.dry_run,
                                            item_resolver, install_id)
        except Exception as exc:  # one bad character must not abort the whole dump
            entries.append({"character": key, "slug": slug, "mode": "failed",
                            "error": f"{type(exc).__name__}: {exc}",
                            "checks": [{"label": "character imported without error",
                                        "ok": False}]})
            all_ok = False
            continue
        entries.append(entry)
        all_ok = all_ok and all(ok for _, ok in checks)

    if args.char and not entries:
        print(f"ERROR: --char {args.char!r} matched no character in the dump", file=sys.stderr)
        return 2

    # Characters rejected before the write loop (bad block, empty/reserved slug)
    # never reached `resolved`; surface them instead of dropping them silently.
    resolved_keys = {key for key, _, _ in resolved}
    for key in sorted(blocked):
        if key in resolved_keys:
            continue
        if args.char and args.char.lower() not in key.lower():
            continue
        entries.append({"character": key, "slug": "", "mode": "failed",
                        "error": blocked[key],
                        "checks": [{"label": "character importable", "ok": False}]})
        all_ok = False

    manifest = {
        "dump": str(dump_path),
        "sha256": digest,
        "finished": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "characters": entries,
        "item_table": item_resolver.stats() if item_resolver else {"ok": False, "error": item_error},
        "ok": all_ok,
    }
    # Quest XP reconciliation, written beside the run manifest. The report names
    # every turned-in quest whose awarded XP is more than the threshold away from
    # the DB's base reward -- a finding for a human, never a failure here, and
    # never a licence to rewrite a row. It is written even with nothing flagged:
    # an empty report is the evidence the check ran on this dump.
    xp_chars = [e["quest_xp"] for e in entries if e.get("quest_xp")]
    xp_accepted = sum(len(c.get("accepted_exceptions") or []) for c in xp_chars)
    xp_report = {
        "source": "wow-sync/router/scripts/wow_character_sync.py",
        "dump": str(dump_path),
        "sha256": digest,
        "finished": manifest["finished"],
        "threshold_pct": QUEST_XP_THRESHOLD_PCT,
        "note": ("Awarded xp is the dump's questTurnedIn reward; the reference is "
                 "wow-sync/databases/polestar/data/forever/quests.json. The game pays "
                 "1-3% above the base reward at runtime, so only a wider gap is a "
                 "mismatch; one dump proves one quest, never a bulk rewrite. A delta "
                 "listed in wow-sync/databases/polestar/data/forever/"
                 "quest-xp-exceptions.json is counted under 'accepted', not "
                 "'mismatches', while its recorded award and row value still match."),
        "observations": sum(c["observations"] for c in xp_chars),
        "mismatches": sum(len(c["mismatches"]) for c in xp_chars),
        "accepted": xp_accepted,
        "characters": xp_chars,
    }
    roster_doc, roster_consistent = None, True
    if not args.dry_run:
        STATE.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        xp_path = STATE / f"quest-xp-reconciliation-{stamp}.json"
        write_atomic(xp_path, json.dumps(xp_report, indent=2) + "\n")
        manifest["quest_xp"] = {
            "path": str(xp_path.relative_to(ROOT)),
            "observations": xp_report["observations"],
            "mismatches": xp_report["mismatches"],
            "accepted": xp_report["accepted"],
        }
        if xp_report["mismatches"]:
            print(f"note: quest xp: {xp_report['mismatches']} turned-in quest(s) off by "
                  f"more than {QUEST_XP_THRESHOLD_PCT:g}% against the quest DB; "
                  f"see {xp_path.relative_to(ROOT)}", file=sys.stderr)
        elif xp_report["accepted"]:
            print(f"note: quest xp: {xp_report['accepted']} accepted exception(s) matched "
                  f"and {xp_report['mismatches']} unexplained; "
                  f"see {xp_path.relative_to(ROOT)}", file=sys.stderr)
        roster_doc = write_roster()
        roster_consistent = roster_is_consistent(roster_doc)
        manifest["roster"] = {
            "path": str(ROSTER.relative_to(ROOT)),
            "characters": len(roster_doc["characters"]),
            "ok": roster_consistent,
        }
        all_ok = all_ok and roster_consistent
        manifest["ok"] = all_ok
        write_atomic(STATE / f"wow-character-sync-{stamp}.json",
                     json.dumps(manifest, indent=2) + "\n")
        if not args.char and all_ok:
            # Hash cache only after a clean full-dump import: a failed run must
            # not make the next one skip the characters that never landed.
            write_atomic(hash_file, f"{digest}  {dump_path.name}\n")
    print(json.dumps(manifest, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
