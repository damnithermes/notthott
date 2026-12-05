"""character.py — one character state folder, read through STATE-CONTRACT.md.

`wow-character/<slug>/` is written by the importer in `wow-sync` and this module
only reads it. Every field below is keyed off `wow-character/STATE-CONTRACT.md`,
not off a guess about what the files happen to contain:

* `.lastsynced` is the **import** time; `identity.lastUpdated` is the **capture**
  time. They are different numbers and the page labels them differently: a
  week-old dump imported today has a fresh `.lastsynced` and stale contents.
* `.quests-source` is the only place that says where a quest list came from.
  Its absence means "unknown", not "armory".
* The armory has no quest log. A folder carrying `.quests-source = armory` with
  no quest file is a caveat on the page, never a zero.
* `<SLUG>-STATE-REPORT.md` is human-facing. This module never opens it.

Reputations are read from `<given>-reputations.json`, the dump's own table in the
dump's own record shape (`name`, `standing`, `value`, `ceiling`). Only a dump
writes it, so absence means "this folder carries no table" — never "this
character has no reputations", and the page says so. A `reputation` key on the
armory document is still read when a producer puts one there; the dedicated file
wins when both exist.
A state file that is present but unreadable, or present and not the shape
`shape.py` declares, is a defect in the folder: it is refused by name
(`character:<slug>`, and the file under the key) rather than read as a
half-empty character.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import possession
import search
import shape

# Slug = `first-last`, lowercased ASCII. The importer owns the name; this is the
# only shape a route may ask for, so a request can never walk out of the folder.
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

# Fixed order for the tier column. A group from a newer capture that is not
# here sorts last by its own name, which keeps the page deterministic.
PROFESSION_GROUPS = (
    ("primaries", "Primary"),
    ("secondaries", "Secondary"),
    ("weapon", "Weapon"),
)

# Faction standing, worst to best. Unknown standings sort last, alphabetically.
STANDING_ORDER = (
    "Hated", "Hostile", "Unfriendly", "Neutral",
    "Friendly", "Honored", "Revered", "Exalted",
)

QUEST_SOURCES = ("hermesaddon", "armory")


def default_root():
    """The state folder root for this tree; `NOTTHOTT_HOME` still applies."""
    return search.module_root() / "wow-character"


def valid_slug(slug):
    return bool(slug) and SLUG.fullmatch(slug) is not None


# ---------------------------------------------------------------- file reads

def _text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return None


def _document(path, slug, spec):
    """One committed state document, parsed and held to its shape.

    Absent (or empty) is legitimate state: a folder with no quest file and no
    reputation table is a folder, not a defect. A file that is present and
    unreadable, or present and not the shape `shape.py` declares, is a defect in
    the folder — and it is refused by name (`character:<slug>` and the file it
    came from) instead of being read as a half-empty character.
    """
    path = Path(path)
    text = _text(path)
    if text is None or not text.strip():
        return None
    try:
        value = json.loads(text)
    except ValueError as error:
        raise shape.DocumentShapeError(f"character:{slug}", path.name,
                                       f"is not JSON ({error})")
    shape.check(f"character:{slug}", value, spec, key=path.name)
    return value


def _ids(path):
    text = _text(path) or ""
    values = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            values.append(int(line))
        except ValueError:
            continue
    return values


# ---------------------------------------------------------------- fields

def _skill(rank, max_rank):
    if rank is None:
        return ""
    if max_rank in (None, ""):
        return str(rank)
    return f"{rank} / {max_rank}"


def _tier(group):
    for key, label in PROFESSION_GROUPS:
        if group == key:
            return label
    if not group:
        return "Unrecorded"
    return str(group)


def _group_rank(group):
    for index, (key, _label) in enumerate(PROFESSION_GROUPS):
        if group == key:
            return index
    return len(PROFESSION_GROUPS)


def professions(raw):
    """Professions and skills as rows: name, skill, tier.

    The dump stores a mapping; an armory-derived document may store a list. Both
    are accepted, and anything without a name is dropped rather than rendered
    as a blank row.
    """
    if isinstance(raw, dict):
        entries = []
        for key, value in raw.items():
            if not isinstance(value, dict):
                continue
            entry = dict(value)
            entry.setdefault("name", key)
            entries.append(entry)
    elif isinstance(raw, list):
        entries = [entry for entry in raw if isinstance(entry, dict)]
    else:
        return []
    rows = []
    for entry in entries:
        name = entry.get("name")
        if not name:
            continue
        group = str(entry.get("group") or "")
        rows.append({
            "name": str(name),
            "skill": _skill(entry.get("rank"), entry.get("maxRank")),
            "tier": _tier(group),
            "group": group,
        })
    rows.sort(key=lambda row: (_group_rank(row["group"]),
                               row["name"].casefold(), row["name"]))
    return rows


def _standing_rank(standing):
    try:
        return STANDING_ORDER.index(standing)
    except ValueError:
        return len(STANDING_ORDER)


def _reputation_value(entry):
    value = entry.get("value")
    ceiling = entry.get("ceiling")
    if value is None:
        return ""
    if ceiling in (None, ""):
        return str(value)
    return f"{value} / {ceiling}"


def reputation(armory):
    """Reputations as rows, or a stated absence.

    Fed the dump's table from `<given>-reputations.json` when the folder has one,
    else the armory document. Rows with no faction name are dropped: the page
    cannot render them.
    """
    raw = armory.get("reputation")
    if raw is None:
        raw = armory.get("reputations")
    if isinstance(raw, dict):
        entries = []
        for key, value in raw.items():
            if not isinstance(value, dict):
                continue
            entry = dict(value)
            entry.setdefault("name", key)
            entries.append(entry)
    elif isinstance(raw, list):
        entries = [entry for entry in raw if isinstance(entry, dict)]
    else:
        entries = []
    rows = []
    for entry in entries:
        name = entry.get("name") or entry.get("faction")
        if not name:
            continue
        rows.append({
            "name": str(name),
            "standing": str(entry.get("standing") or "Unknown"),
            "value": _reputation_value(entry),
        })
    rows.sort(key=lambda row: (_standing_rank(row["standing"]),
                               row["name"].casefold(), row["name"]))
    return {"state": "recorded" if rows else "absent", "rows": rows}


def quests(folder, slug, source):
    """The quest log: rows when a dump wrote one, a caveat when it did not."""
    folder = Path(folder)
    quest_path = folder / f"{slug.split('-')[0]}-completed-quests.json"
    document = _document(quest_path, slug, shape.CHARACTER_QUESTS)
    record = {
        "source": source or "unrecorded",
        "file": quest_path.name if document is not None else "",
        "state": "",
        "rows": [],
        "completed": None,
        "resolved": None,
        "unresolved_ids": [],
        "ignored_values": 0,
        "note": "",
    }
    if document is not None:
        raw_rows = document.get("quests")
        rows = []
        for entry in raw_rows if isinstance(raw_rows, list) else []:
            if not isinstance(entry, dict) or entry.get("id") is None:
                continue
            rows.append({
                "id": entry["id"],
                "name": entry.get("name") or "",
                "level": entry.get("level"),
                "zone": entry.get("zone"),
            })
        unresolved = document.get("unresolved_ids")
        if not isinstance(unresolved, list):
            unresolved = _ids(folder / ".unresolved-quests")
        ignored = document.get("ignored_values")
        record.update({
            "state": "recorded",
            "rows": rows,
            "completed": document.get("completed_count"),
            "resolved": document.get("resolved"),
            "unresolved_ids": [value for value in unresolved
                               if isinstance(value, int)],
            "ignored_values": ignored if isinstance(ignored, int) else 0,
        })
        return record
    if source == "armory":
        record["state"] = "armory"
        record["note"] = (
            "The armory has no quest log. This character was imported from the "
            "armory page, so no completed quests are recorded here — which is "
            "not the same as a character who has completed none. A dump import "
            "fills the quest file in."
        )
    elif source == "hermesaddon":
        record["state"] = "missing"
        record["note"] = (
            "This folder says its quest log came from a dump, but no "
            f"{quest_path.name} is present. The quest state is missing, not "
            "empty."
        )
    else:
        record["state"] = "unrecorded"
        if source:
            record["note"] = (
                f"This folder's .quests-source reads {source!r}, which this "
                "reader does not recognise, and no quest file is present. The "
                "quest state is unknown, not empty."
            )
        else:
            record["note"] = (
                "This folder carries neither a quest file nor a .quests-source "
                "marker, so where its quest state came from is unrecorded. That "
                "is not evidence the character has completed no quests."
            )
    return record


# ---------------------------------------------------------------- document

def load(slug, root=None, claim=None):
    """One character document, or None when no such folder exists.

    `claim` is the digest the visitor's browser holds (see `possession.py`), or
    None. The folder's `.install-id` is compared to it here and then dropped:
    the document carries a verdict, never the id or its digest, so no block,
    page or log downstream can print it.
    """
    base = Path(root) if root is not None else default_root()
    if not valid_slug(slug):
        return None
    folder = base / slug
    if not folder.is_dir():
        return None
    # A dump taken by addon 0.25.0 or later names its installation; dumps and
    # armory-only folders without the file are normal state, not a defect.
    install = possession.read_id(_text(folder / possession.INSTALL_FILE) or "")
    yours = possession.matches(install, claim)
    armory = _document(folder / f"wow-armory-{slug}.json", slug,
                       shape.CHARACTER_ARMORY) or {}
    # The dump's own table, when the folder has one. Only `--dump` writes it, so
    # its absence means "no table recorded", never "zero reputations".
    reputations = _document(folder / f"{slug.split('-')[0]}-reputations.json",
                            slug, shape.CHARACTER_REPUTATIONS)
    # `reputation()` takes a document; the persisted file *is* the table.
    reputation_doc = {"reputation": reputations} if reputations is not None else armory
    identity = armory.get("identity")
    if not isinstance(identity, dict):
        identity = {}
    source_text = _text(folder / ".quests-source") or ""
    source = source_text.strip()
    if source and source not in QUEST_SOURCES:
        # A marker this reader does not know is not silently treated as a dump.
        source = "unrecognised: " + source
    return {
        "slug": slug,
        "name": identity.get("name") or slug.replace("-", " ").title(),
        "identity": {
            "level": identity.get("level"),
            "class": identity.get("class"),
            "race": identity.get("race"),
            "faction": identity.get("faction"),
            "guild": identity.get("guild"),
            "region": identity.get("region"),
            "ruleset": identity.get("ruleset"),
            "name_complete": identity.get("nameComplete"),
        },
        "captured_at": identity.get("lastUpdated") or "",
        "captured_at_et": armory.get("captured_at_et") or "",
        "imported_at": (_text(folder / ".lastsynced") or "").strip(),
        "outdated": bool(identity.get("isOutdated")),
        "possession": {"state": "yours" if yours else "public",
                       "recorded": bool(install)},
        "armory_url": armory.get("source") or "",
        "professions": professions(armory.get("professions")),
        "reputation": reputation(reputation_doc),
        "quests": quests(folder, slug, source),
    }
