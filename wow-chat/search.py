"""search.py — read-model access for Notthott.

The FTS5 tables in ``wow_read.db`` are contentless (``content=''``): a MATCH
returns rowids and every selected column is NULL. Names live in ``r_items``,
``r_quests`` and ``r_npcs`` and must be joined back on ``rowid``. That join is
the reason this module exists; drop it and search silently returns blanks.

Nothing here knows what a page looks like. Functions return plain dicts and
lists; ``view.py`` turns those documents into blocks.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

MIN_TERM = 3
SEARCH_LIMIT = 50

QUALITY_NAMES = {
    0: "Poor",
    1: "Common",
    2: "Uncommon",
    3: "Rare",
    4: "Epic",
    5: "Legendary",
    6: "Artifact",
    7: "Heirloom",
}

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_DIR = Path("wow-sync") / "databases" / "recipes" / "wow-forever-db"

# Each query reads its text from the read model and its rowid from the
# contentless index. The inner SELECT is the only thing FTS can answer.
ITEM_SEARCH_SQL = """
SELECT r.id AS id, r.name AS name, r.item_class AS item_class,
       r.quality AS quality
  FROM (SELECT rowid AS id FROM items_fts
         WHERE items_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_items AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
"""

QUEST_SEARCH_SQL = """
SELECT r.id AS id, r.name AS name, r.quest_level AS quest_level,
       r.required_level AS required_level, r.faction AS faction, r.zone AS zone
  FROM (SELECT rowid AS id FROM quests_fts
         WHERE quests_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_quests AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
"""

NPC_SEARCH_SQL = """
SELECT r.id AS id, r.name AS name, r.zone AS zone, r.faction AS faction
  FROM (SELECT rowid AS id FROM npcs_fts
         WHERE npcs_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_npcs AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
"""

ITEM_COLUMNS = (
    "id", "name", "quality", "quality_name", "item_level", "required_level",
    "item_class", "subclass", "slot", "bonding", "is_unique", "speed",
    "min_damage", "max_damage", "dps", "dps_approx", "armor", "agility",
    "strength", "stamina", "intellect", "spirit", "attack_power",
    "ranged_attack_power", "hit", "crit", "haste", "spell_power", "healing",
    "spell_damage", "mp5", "defense", "dodge", "parry", "block", "block_value",
    "bonus_armor", "fire_res", "frost_res", "nature_res", "shadow_res",
    "arcane_res", "other_stats", "effects", "sell_price_copper",
    "buy_price_copper", "starts_quest", "description", "wowhead",
    "source_types", "source_summary", "level_hint", "estimated",
)

SOURCE_COLUMNS = (
    "kind", "source_id", "name", "min_level", "max_level", "zone", "extra",
    "chance",
)


def module_root():
    """The repository root, or the WOW_FOREVER_HOME override."""
    override = os.environ.get("WOW_FOREVER_HOME")
    return Path(override) if override else REPO_ROOT


def default_paths():
    """(read model, full database) for the live tree."""
    db_dir = module_root() / DB_DIR
    return db_dir / "wow_read.db", db_dir / "wow_forever.db"


def connect(path):
    """Open a database read-only; never create one, never write one."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def normalise(term):
    return " ".join((term or "").split())


def _phrase(term):
    """An FTS5 phrase query; quotes are escaped, never interpreted."""
    return '"' + term.replace('"', '""') + '"'


def _params(term, limit):
    return {
        "match": _phrase(term),
        "term": term,
        "inner_limit": max(limit * 4, limit),
        "limit": limit,
    }


def _rows(conn, sql, term, limit):
    try:
        cursor = conn.execute(sql, _params(term, limit))
    except sqlite3.OperationalError:
        # A search box is user input; a term FTS5 cannot parse is an empty
        # result, not a 500.
        return []
    return [dict(row) for row in cursor.fetchall()]


def search(read_conn, term, limit=SEARCH_LIMIT):
    """Search items, quests and NPCs. Returns a document, not a page."""
    term = normalise(term)
    document = {
        "term": term,
        "short": len(term) < MIN_TERM,
        "items": [],
        "quests": [],
        "npcs": [],
    }
    if document["short"]:
        return document
    document["items"] = _rows(read_conn, ITEM_SEARCH_SQL, term, limit)
    document["quests"] = _rows(read_conn, QUEST_SEARCH_SQL, term, limit)
    document["npcs"] = _rows(read_conn, NPC_SEARCH_SQL, term, limit)
    document["total"] = (
        len(document["items"]) + len(document["quests"]) + len(document["npcs"])
    )
    return document


def counts(read_conn):
    """Counts recorded when the read model was built, not counted live."""
    try:
        row = read_conn.execute(
            "SELECT value FROM read_model_meta WHERE key = 'counts'"
        ).fetchone()
    except sqlite3.Error:
        return {}
    if row is None:
        return {}
    try:
        return json.loads(row["value"])
    except (TypeError, ValueError):
        return {}


def built_at(read_conn):
    try:
        row = read_conn.execute(
            "SELECT value FROM read_model_meta WHERE key = 'built_at'"
        ).fetchone()
    except sqlite3.Error:
        return ""
    return row["value"] if row else ""


def item(kb_conn, item_id):
    """One full item row, or None."""
    columns = ", ".join(ITEM_COLUMNS)
    row = kb_conn.execute(
        "SELECT " + columns + " FROM items WHERE id = ?", (item_id,)
    ).fetchone()
    return dict(row) if row else None


def item_sources(kb_conn, item_id):
    """Every drop, vendor, quest, object, container and craft for an item.

    The order lives here, not in the view, so every renderer sees the same
    document: drops by chance descending (an unknown chance last), then name
    (NOCASE), then source id; every other kind by name (NOCASE), then source
    id. `item_sources` has no storage order worth keeping.
    """
    columns = ", ".join(SOURCE_COLUMNS)
    rows = kb_conn.execute(
        "SELECT " + columns + " FROM item_sources WHERE item_id = ? "
        "ORDER BY kind, "
        "CASE WHEN kind = 'drop' AND chance IS NOT NULL THEN 0 ELSE 1 END, "
        "CASE WHEN kind = 'drop' THEN chance END DESC, "
        "name COLLATE NOCASE, source_id",
        (item_id,),
    ).fetchall()
    return [dict(row) for row in rows]
