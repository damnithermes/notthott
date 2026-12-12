"""search.py — read-model access for Notthott.

The FTS5 tables in ``wow_read.db`` are contentless (``content=''``): a MATCH
returns rowids and every selected column is NULL. Names live in ``r_items``,
``r_quests``, ``r_npcs``, ``r_spells`` and ``r_sets`` and must be joined back on
``rowid``. That join is the reason this module exists; drop it and search
silently returns blanks.

Nothing here knows what a page looks like. Functions return plain dicts and
lists; ``view.py`` turns those documents into blocks.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path

MIN_TERM = 3
SEARCH_LIMIT = 50

# The kinds a visitor can search, in the fixed order a mixed page groups them.
# One name is the whole vocabulary: an unknown `kind` is a refusal, never an
# empty result, and the page lists these names as the next step.
KINDS = ("items", "quests", "npcs", "spells", "sets")


class UnknownKind(ValueError):
    """A `kind` the site cannot search; the message names the ones it can."""

    def __init__(self, raw):
        self.raw = "" if raw is None else str(raw)
        super().__init__(
            f"unknown search kind {self.raw!r}; this site searches "
            + ", ".join(KINDS[:-1]) + " and " + KINDS[-1])


def parse_kind(raw):
    """The kind a query names, or None for every kind.

    Absent and empty both mean every kind: a form that carries no `kind` slot
    and a link that leaves it blank are the same request. Anything else must be
    one of the five, so a typo cannot silently return nothing.
    """
    if raw is None:
        return None
    value = str(raw).strip()
    if not value:
        return None
    if value not in KINDS:
        raise UnknownKind(value)
    return value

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
#
# The column list is split out because a number typed into the box is not text:
# the FTS tables index names, so "19019" is a phrase with no token and finds
# nothing however the name tiers are ordered. An id hit is an exact identity
# match — the row the player named by number — so it is resolved against the
# table directly and sorted first inside its own kind, ahead of every name tier.
# Kinds still rank independently, so an id two kinds share (868 is both an item
# and a quest in the committed read model) tops both lists; neither kind picks
# the other's row.
ITEM_SEARCH_COLUMNS = """r.id AS id, r.name AS name, r.item_class AS item_class,
       r.quality AS quality"""

ITEM_SEARCH_SQL = ("""
SELECT """ + ITEM_SEARCH_COLUMNS + """
  FROM (SELECT rowid AS id FROM items_fts
         WHERE items_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_items AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
""")

ITEM_ID_SQL = ("""
SELECT """ + ITEM_SEARCH_COLUMNS + """
  FROM r_items AS r
 WHERE r.id = :id AND r.name IS NOT NULL AND r.name <> ''
""")

QUEST_SEARCH_COLUMNS = """r.id AS id, r.name AS name, r.quest_level AS quest_level,
       r.required_level AS required_level, r.faction AS faction, r.zone AS zone"""

QUEST_SEARCH_SQL = ("""
SELECT """ + QUEST_SEARCH_COLUMNS + """
  FROM (SELECT rowid AS id FROM quests_fts
         WHERE quests_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_quests AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
""")

QUEST_ID_SQL = ("""
SELECT """ + QUEST_SEARCH_COLUMNS + """
  FROM r_quests AS r
 WHERE r.id = :id AND r.name IS NOT NULL AND r.name <> ''
""")

NPC_SEARCH_COLUMNS = """r.id AS id, r.name AS name, r.zone AS zone, r.faction AS faction"""

NPC_SEARCH_SQL = ("""
SELECT """ + NPC_SEARCH_COLUMNS + """
  FROM (SELECT rowid AS id FROM npcs_fts
         WHERE npcs_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_npcs AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
""")

NPC_ID_SQL = ("""
SELECT """ + NPC_SEARCH_COLUMNS + """
  FROM r_npcs AS r
 WHERE r.id = :id AND r.name IS NOT NULL AND r.name <> ''
""")

SPELL_SEARCH_COLUMNS = """r.id AS id, r.name AS name, r.subtext AS subtext,
       r.category_name AS category_name"""

SPELL_SEARCH_SQL = ("""
SELECT """ + SPELL_SEARCH_COLUMNS + """
  FROM (SELECT rowid AS id FROM spells_fts
         WHERE spells_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_spells AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
""")

SPELL_ID_SQL = ("""
SELECT """ + SPELL_SEARCH_COLUMNS + """
  FROM r_spells AS r
 WHERE r.id = :id AND r.name IS NOT NULL AND r.name <> ''
""")

SET_SEARCH_COLUMNS = """r.id AS id, r.name AS name, r.profession AS profession,
       r.pieces AS pieces"""

SET_SEARCH_SQL = ("""
SELECT """ + SET_SEARCH_COLUMNS + """
  FROM (SELECT rowid AS id FROM sets_fts
         WHERE sets_fts MATCH :match LIMIT :inner_limit) AS hits
  JOIN r_sets AS r ON r.id = hits.id
 WHERE r.name IS NOT NULL AND r.name <> ''
 ORDER BY (lower(r.name) = lower(:term)) DESC,
          (instr(lower(r.name), lower(:term)) = 1) DESC,
          length(r.name), r.name COLLATE NOCASE, r.id
 LIMIT :limit
""")

SET_ID_SQL = ("""
SELECT """ + SET_SEARCH_COLUMNS + """
  FROM r_sets AS r
 WHERE r.id = :id AND r.name IS NOT NULL AND r.name <> ''
""")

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

# Every source row names the dataset it came from. The KB's rows are the
# knowledge base's own; its age is the read model's `built_at`, which the page
# footer prints, so it carries no version of its own.
KB_DATASET = "wow_forever.db"
# The read model's quest-only drop overlay holds rows the KB's upstream builder
# discards (see `wow_read_build.py`). Each one carries the dataset, its version,
# release and the sha256 of the file it was read from, so the page can print
# provenance for every row it draws.
OVERLAY_COLUMNS = (
    "kind", "source_id", "name", "min_level", "max_level", "zone", "extra",
    "chance", "dataset", "dataset_version", "dataset_release",
    "dataset_commit", "source_file", "source_sha256",
)

# The flip index: the Forever dump's own drop and vendor rows, written by
# `loot_vendor_diff.py --export` beside the diff document (card #231). The
# artifact is gitignored and keyed by the dump it was built from, so the site
# is pointed at it by configuration: `NOTTHOTT_FLIP_INDEX` names the
# `index.json` itself or the export directory beside it. Unset, absent or
# malformed, the site draws the knowledge base's rows exactly as it always
# has — absence is a fact, not a failed page.
FLIP_INDEX_ENV = "NOTTHOTT_FLIP_INDEX"
FLIP_INDEX_NAME = "index.json"
FLIP_SCHEMA = "notthott-server-flip/1"
# The dataset a flip row is attributed to. The knowledge base is the page's
# default attribution; a row the dump answers is not the KB's, so it carries
# this dataset and the page labels its section with it.
FLIP_DATASET = "forever dump"
_flip_cache = {}


def module_root():
    """The repository root, or the NOTTHOTT_HOME override."""
    override = os.environ.get("NOTTHOTT_HOME")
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


def flip_index_path():
    """The flip index this site reads, or None when none is configured.

    `NOTTHOTT_FLIP_INDEX` names the `index.json` itself or the export
    directory beside it. An unset variable is the default: the site draws the
    knowledge base's rows, and the export-scheduling card is what decides how
    a production host learns the path.
    """
    override = os.environ.get(FLIP_INDEX_ENV)
    if not override or not str(override).strip():
        return None
    path = Path(str(override).strip())
    if path.is_dir():
        path = path / FLIP_INDEX_NAME
    return path


def load_flip_index():
    """The parsed flip index, or None when there is none to read.

    A configured path that is missing, unreadable, malformed, or carries
    another schema is absence, not a failed page: the readers answer the
    knowledge base's rows, which is what the site drew before the index
    existed. The artifact carries no clock and is keyed by the dump it was
    built from, so a path is read once per file stamp and cached; a rebuild
    under the same path is caught by the stamp, and a rebuild under a new
    path is a new cache key.
    """
    path = flip_index_path()
    if path is None:
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    signature = (stat.st_mtime_ns, stat.st_size)
    key = str(path)
    cached = _flip_cache.get(key)
    if cached is not None and cached[0] == signature:
        return cached[1]
    index = None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(document, dict) and document.get("schema") == FLIP_SCHEMA:
            index = document
    except (OSError, ValueError):
        index = None
    _flip_cache[key] = (signature, index)
    return index


def _flip_stamp(index):
    """The provenance a flip row carries: the dump it was built from."""
    source = index.get("source") or {}
    dump = source.get("dump") or {}
    return {
        "dataset": FLIP_DATASET,
        "dataset_version": source.get("build") or "",
        "source_file": dump.get("file") or "",
        "source_sha256": dump.get("sha256") or "",
    }


def _flip_npc_fields(kb_conn, npc_ids):
    """Name, zone, level and title for the index's NPC ids, from the KB.

    The index rows carry ids only; the page's vocabulary — a creature's name,
    its zone, its level — is the knowledge base's `npcs` row for the same
    creature. An id the KB holds no row for resolves to nothing and the page
    prints its explicit unknown, never a guess. A KB without the table answers
    the same absence: not a failed page, exactly as the overlay reads.
    """
    wanted = sorted({int(npc) for npc in npc_ids if npc is not None})
    fields = {}
    if not wanted or kb_conn is None:
        return fields
    try:
        for start in range(0, len(wanted), 500):
            chunk = wanted[start:start + 500]
            marks = ",".join("?" * len(chunk))
            rows = kb_conn.execute(
                "SELECT id, name, zone, min_level, max_level, title "
                "FROM npcs WHERE id IN (" + marks + ")", chunk).fetchall()
            for row in rows:
                fields[int(row["id"])] = dict(row)
    except sqlite3.Error:
        return {}
    return fields


def _flip_item_fields(kb_conn, item_ids):
    """The item-page join for the index's item ids: the columns
    `NPC_ITEM_COLUMNS` reads from `items`, so both directions of one pair
    resolve the item the same way."""
    wanted = sorted({int(item) for item in item_ids if item is not None})
    fields = {}
    if not wanted or kb_conn is None:
        return fields
    try:
        for start in range(0, len(wanted), 500):
            chunk = wanted[start:start + 500]
            marks = ",".join("?" * len(chunk))
            rows = kb_conn.execute(
                "SELECT id, name, quality, item_level, required_level, slot, "
                "buy_price_copper FROM items WHERE id IN (" + marks + ")",
                chunk).fetchall()
            for row in rows:
                fields[int(row["id"])] = dict(row)
    except sqlite3.Error:
        return {}
    return fields


# The fields a row keeps beyond the page's vocabulary: the quest flag, the
# non-1/1 counts, the upstream comment and the displaced KB percentage ride on
# the drop row; the stock columns ride on the vendor row. The page draws the
# chance and the stale percentage; the rest is recorded here so a later card
# can draw it without re-reading the index.
_FLIP_DROP_EXTRA_KEYS = ("quest_required", "min_count", "max_count",
                         "comment", "stale")
_FLIP_VENDOR_EXTRA_KEYS = ("maxcount", "incrtime", "extended_cost", "type")


def _flip_item_entries(kb_conn, item_id, index):
    """The index's drop and vendor rows for an item, as source entries.

    A drop row keeps the page's own vocabulary — name, zone and level resolved
    from the KB's `npcs` row for the same creature — and carries the facts the
    index adds: the server's chance, the knowledge base's displaced percentage
    in `stale`, and the fields the KB never held. A vendor row's extra is the
    vendor's recorded title. Every row is attributed to the flip dataset: a
    server row drawn as a KB row is a lie about its provenance, the same rule
    the overlay's rows are attributed by.
    """
    if not index:
        return []
    stamp = _flip_stamp(index)
    drop_rows = (index.get("drops") or {}).get("by_item", {}).get(
        str(item_id), ())
    vendor_rows = (index.get("vendor") or {}).get("by_item", {}).get(
        str(item_id), ())
    npc_ids = ([row.get("npc") for row in drop_rows]
               + [row.get("vendor") for row in vendor_rows])
    fields = _flip_npc_fields(kb_conn, npc_ids)
    entries = []
    for row in drop_rows:
        npc = fields.get(row.get("npc")) or {}
        entry = {
            "kind": "drop",
            "source_id": row.get("npc"),
            "name": npc.get("name"),
            "min_level": npc.get("min_level"),
            "max_level": npc.get("max_level"),
            "zone": npc.get("zone"),
            "extra": None,
            "chance": row.get("chance"),
        }
        entry.update(stamp)
        for key in _FLIP_DROP_EXTRA_KEYS:
            if row.get(key) is not None:
                entry[key] = row[key]
        entries.append(entry)
    for row in vendor_rows:
        npc = fields.get(row.get("vendor")) or {}
        entry = {
            "kind": "vendor",
            "source_id": row.get("vendor"),
            "name": npc.get("name"),
            "min_level": npc.get("min_level"),
            "max_level": npc.get("max_level"),
            "zone": npc.get("zone"),
            "extra": npc.get("title"),
            "chance": None,
        }
        entry.update(stamp)
        for key in _FLIP_VENDOR_EXTRA_KEYS:
            if row.get(key) is not None:
                entry[key] = row[key]
        entries.append(entry)
    return entries


# Sentences are not names, and FTS matches a phrase. The corpus
# (lab/chat/question-corpus) measured the cost: "where does cruel barb drop"
# returned 0 rows while "cruel barb" returned 1. So a query is tried as
# written, then with the question scaffolding peeled off, then as the longest
# windows of it — in a fixed order, stopping at the first variant with a hit.
SCAFFOLD_HEAD = (
    "where do i ", "where does ", "where can i ", "where is ", "where are ",
    "where's ", "wheres ", "how do i ", "how do you ", "how much ",
    "what level ", "what is ", "who sells ", "who drops ", "who has ",
    "is there ", "can i ", "could i ", "do i ", "does ", "did ",
    "why is ", "why does ", "tell me ", "i need ", "im looking for ",
    "i'm looking for ", "anyone know ", "quick question ",
)
SCAFFOLD_TAIL = (
    " drop", " drops", " dropped", " spawn", " spawns", " come from",
    " comes from", " sell", " sells", " sold", " located", " please", " pls",
    " thanks", " thank you",
)
# A window made only of these is noise ("find the"), not an entity.
STOPWORDS = frozenset((
    "a", "an", "and", "any", "are", "at", "be", "can", "come", "did", "do",
    "does", "entry", "find", "for", "from", "get", "give", "go", "going",
    "has", "have", "how", "i", "in", "is", "it", "its", "know", "look",
    "looking", "me", "my", "need", "of", "on", "or", "take", "tell", "that",
    "the", "this", "to", "turn", "want", "was", "what", "when", "where", "which",
    "who", "why", "with", "you", "your",
))
MAX_WINDOW = 5
MAX_VARIANTS = 12


def normalise(term):
    return " ".join((term or "").split())


def strip_scaffold(term):
    """Peel question scaffolding off a sentence without guessing an entity.

    Case is preserved: a capitalised token is the cheapest evidence that a word
    is a name ("Sewing Machine"), and the window ranking uses it.
    """
    text = normalise(term).rstrip(" ?.!,")
    changed = True
    while changed and text:
        changed = False
        low = text.lower()
        for head in SCAFFOLD_HEAD:
            head = head.strip()
            if low.startswith(head):
                text = text[len(head):].strip()
                changed = True
                break
        if changed:
            continue
        for tail in SCAFFOLD_TAIL:
            tail = tail.strip()
            if low.endswith(tail):
                text = text[:-len(tail)].strip()
                changed = True
                break
    return normalise(text)


def query_variants(term):
    """Deterministic search order: as written, scaffolding peeled, then windows."""
    term = normalise(term)
    seen, out = set(), []

    def add(value):
        value = normalise(value)
        if value and value not in seen and len(value) >= MIN_TERM:
            seen.add(value)
            out.append(value)

    add(term)
    stripped = strip_scaffold(term)
    if stripped.lower() != term.lower():
        add(stripped)
    words = stripped.split()
    windows = []
    for size in range(min(MAX_WINDOW, len(words)), 0, -1):
        for start in range(0, len(words) - size + 1):
            window = words[start:start + size]
            if all(word.lower().strip(".,:;\'\"?") in STOPWORDS for word in window):
                continue
            # A capitalised token past the sentence's first word is a name.
            caps = sum(1 for index, word in enumerate(window)
                       if word[:1].isupper() and not (start == 0 and index == 0))
            windows.append((-caps, -size, start, " ".join(window)))
    windows.sort()
    for *_rank, text in windows:
        if len(out) >= MAX_VARIANTS:
            break
        add(text)
    return out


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


def identity_id(term):
    """The id a numeric query names, or None.

    Two digits are below MIN_TERM like any other short query, so the box asks
    for a third character instead of opening every row numbered under 100.
    ASCII only: ``int()`` accepts other scripts' digits, and an id is a number
    the game printed, not a codepoint.
    """
    if len(term) >= MIN_TERM and term.isascii() and term.isdigit():
        value = int(term)
        if value > 0:
            return value
    return None


def _identity_rows(conn, sql, value):
    try:
        cursor = conn.execute(sql, {"id": value})
    except sqlite3.OperationalError:
        return []
    return [dict(row) for row in cursor.fetchall()]


def identity(read_conn, term):
    """Rows addressed by id, one list per kind; empty lists for a text query."""
    value = identity_id(term)
    if value is None:
        return {}
    return {
        "items": _identity_rows(read_conn, ITEM_ID_SQL, value),
        "quests": _identity_rows(read_conn, QUEST_ID_SQL, value),
        "npcs": _identity_rows(read_conn, NPC_ID_SQL, value),
        "spells": _identity_rows(read_conn, SPELL_ID_SQL, value),
        "sets": _identity_rows(read_conn, SET_ID_SQL, value),
    }


def _with_identity(address, rows, limit):
    """The id row first, then every name hit that is a different row."""
    if not address:
        return rows[:limit]
    seen = {row["id"] for row in address}
    return (address + [row for row in rows if row["id"] not in seen])[:limit]


def search(read_conn, term, limit=SEARCH_LIMIT, kind=None):
    """Search every kind, or one kind when `kind` names it.

    Returns a document, not a page. Every kind's list is present even when the
    query named another kind, so a narrowed page proves the narrowing by the
    four empty lists rather than by absence. Each kind keeps the one ranking
    rule (exact, prefix, length, name, id); the kinds never share a rank, and a
    mixed page groups them in `KINDS` order. `kind` is validated at the door:
    an unknown name raises `UnknownKind` instead of returning nothing.
    """
    if kind is not None and kind not in KINDS:
        raise UnknownKind(kind)
    term = normalise(term)
    document = {
        "term": term,
        "short": len(term) < MIN_TERM,
        "kind": kind or "",
        "kinds": list(KINDS),
        "items": [],
        "quests": [],
        "npcs": [],
        "spells": [],
        "sets": [],
        "matched": "",
    }
    if document["short"]:
        return document
    address = identity(read_conn, term)
    selected = (kind,) if kind else KINDS
    queries = {
        "items": ITEM_SEARCH_SQL,
        "quests": QUEST_SEARCH_SQL,
        "npcs": NPC_SEARCH_SQL,
        "spells": SPELL_SEARCH_SQL,
        "sets": SET_SEARCH_SQL,
    }
    for variant in query_variants(term):
        found = {
            name: _with_identity(address.get(name),
                                 _rows(read_conn, queries[name], variant, limit),
                                 limit)
            for name in selected
        }
        # A narrowed page stops at the first variant that answers the kind it
        # was asked for: a hit in a kind the visitor excluded is not this
        # page's answer.
        if any(found.values()):
            document.update(found)
            document["matched"] = variant
            break
    document["total"] = sum(len(document[name]) for name in KINDS)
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


def build(read_conn):
    """The knowledge base build the read model was made from, or ""."""
    try:
        row = read_conn.execute(
            "SELECT value FROM read_model_meta WHERE key = 'build'"
        ).fetchone()
    except sqlite3.Error:
        return ""
    return row["value"] if row else ""


def kb_meta(kb_conn):
    """The knowledge base's own meta stamps, or {} when it carries none.

    The `meta` table records which build each index came from and when it was
    generated (`reference_index_build` / `reference_index_generated_at` for
    the reference tables, `recipe_index_*` for the recipes). A page that
    prints a KB stamp reads it here, from the row that exists, rather than
    calling the stamp unrecorded while the database carries it. A KB with no
    `meta` table (the committed fixture) returns {}: the absence is the
    caller's fallback to name, not a stamp invented here.
    """
    try:
        rows = kb_conn.execute("SELECT key, value FROM meta").fetchall()
    except sqlite3.Error:
        return {}
    stamps = {}
    for row in rows:
        key, value = row["key"], row["value"]
        if key and value:
            stamps[key] = value
    return stamps


def item(kb_conn, item_id):
    """One full item row, or None."""
    columns = ", ".join(ITEM_COLUMNS)
    row = kb_conn.execute(
        "SELECT " + columns + " FROM items WHERE id = ?", (item_id,)
    ).fetchone()
    return dict(row) if row else None


# Bare numeric references in effect/description prose (`Use: spell
# 370451`): the row names another spell/item by id and carries no words
# for it. The view substitutes recorded text when this producer joined
# the referenced row, and an explicit not-recorded phrase when it did
# not — the join lives here, with the other KB reads.
_BARE_REF = re.compile(r"\b(spells?|items?)\s+(\d+)\b", re.IGNORECASE)
# `$@spelldesc<id>` asks for that spell's description in place of the
# token (see view._replace_client_tokens): the producer joins the
# target row here, but only a token-free description may join — a
# template-bearing target keeps the view's explicit substitution, and
# a name is never a description's stand-in for this shape.
_SPELLDESC_REF = re.compile(r"\$@spelldesc(\d+)")


def _clean_spelldesc_description(description):
    """A spelldesc target description stripped of colour markup, or None.

    Mirrors the view's `_clean_spelldesc_text` on the raw row: colour
    codes the cleaner strips anyway (`|c<hex>`, `|cn<name>:`, `|r`
    consumed unconditionally) are markup, the words after them prose;
    anything still carrying a `$` template, residual `|` markup, a
    colon/semicolon token fragment, a bare `X`, or a bare
    `spell N`/`item N` reference is template-bearing and does not
    join. Enumerated 2026-12-07 over KB item text: 282 distinct
    spelldesc targets, 15 token-free, 257 template-bearing, 10 with
    no `db2_spells` row.
    """
    if not description:
        return None
    text = re.sub(r"\|c[0-9A-Fa-f]{8}", "", str(description).strip())
    text = re.sub(r"\|cn[A-Za-z0-9_]+:", "", text)
    text = re.sub(r"\|r", "", text)
    if not text.strip() or "$" in text or re.search(r"\|[A-Za-z]", text):
        return None
    if re.search(r":(?:her|him|his|hers);|;s\d+", text):
        return None
    if re.search(r"\b(spells?|items?)\s+\d+\b", text, re.IGNORECASE):
        return None
    if re.search(r"\bX\b", text):
        return None
    return text.strip()


def ref_texts(kb_conn, item):
    """Recorded texts for an item's bare spell/item references, or {}s.

    Returns `(spell_refs, item_refs)`, each id-as-text -> the referenced
    row's recorded description (its name when it carries no description
    — a name is still recorded text, never the bare id). A referenced id
    with no row, or a KB without the spell table, simply does not join:
    the view then prints the explicit not-recorded phrase. Enumerated
    2026-12-07: 191 `spell N` references exist in KB item text and none
    joins a `db2_spells` row in this build, so the unjoined branch is
    the live one; the join stands for the class.

    `$@spelldesc<id>` targets ride the same `spell_refs` dict, under
    stricter terms: only a token-free recorded description joins
    (`_clean_spelldesc_description`; no name fallback — a spell's name
    is not its description), so a template-bearing or missing target
    simply has no entry and the view keeps its explicit substitution.
    Of 282 distinct targets in this build, 15 join.
    """
    spell_refs = {}
    item_refs = {}
    if not item:
        return spell_refs, item_refs
    text = " ".join(str(item.get(field) or "")
                    for field in ("effects", "description"))
    spell_ids = sorted({ident for kind, ident in _BARE_REF.findall(text)
                        if kind.casefold().startswith("spell")})
    item_ids = sorted({int(ident) for kind, ident in _BARE_REF.findall(text)
                       if kind.casefold().startswith("item")})
    if spell_ids:
        try:
            marks = ",".join("?" * len(spell_ids))
            for row in kb_conn.execute(
                    f"SELECT spell_id, name, description FROM db2_spells "
                    f"WHERE spell_id IN ({marks})", spell_ids):
                recorded = (row["description"] or row["name"] or "").strip()
                if recorded:
                    spell_refs[str(row["spell_id"])] = recorded
        except sqlite3.Error:
            spell_refs = {}
    # Spelldesc targets, after the bare-ref join above so a clean
    # description wins when one id is ever named both ways. A KB
    # without the spell table (or without these rows) joins nothing,
    # exactly like the bare branch.
    spelldesc_ids = sorted(set(_SPELLDESC_REF.findall(text)))
    if spelldesc_ids:
        try:
            marks = ",".join("?" * len(spelldesc_ids))
            for row in kb_conn.execute(
                    f"SELECT spell_id, description FROM db2_spells "
                    f"WHERE spell_id IN ({marks})", spelldesc_ids):
                clean = _clean_spelldesc_description(row["description"])
                if clean is not None:
                    spell_refs[str(row["spell_id"])] = clean
        except sqlite3.Error:
            pass
    if item_ids:
        try:
            marks = ",".join("?" * len(item_ids))
            for row in kb_conn.execute(
                    f"SELECT id, name, description FROM items "
                    f"WHERE id IN ({marks})", item_ids):
                recorded = (row["description"] or row["name"] or "").strip()
                if recorded:
                    item_refs[str(row["id"])] = recorded
        except sqlite3.Error:
            item_refs = {}
    return spell_refs, item_refs


# The read model's own columns for one item. It is the narrower row: the read
# model stores what a search result needs, not the stats the full KB row holds.
READ_ITEM_COLUMNS = ("id", "name", "item_class", "quality", "sell_price_copper",
                     "starts_quest", "wowhead")


def read_item(read_conn, item_id):
    """The read model's row for `item_id`, or None.

    This is the page's existence test: `r_items` holds a row for every item the
    build knows, including the 7,500 the client tables never named. The KB row
    is the fuller one and supplies the stats when it is there; a read-model row
    with no KB row still has an id, a class, a tier and a price, which is
    enough to draw a page rather than a 404.
    """
    columns = ", ".join(READ_ITEM_COLUMNS)
    try:
        row = read_conn.execute(
            "SELECT " + columns + " FROM r_items WHERE id = ?", (item_id,)
        ).fetchone()
    except sqlite3.Error:
        return None
    return dict(row) if row else None


def max_durability(read_conn, item_id):
    """The read model's `max_durability` for one item, and whether it exists.

    A model built before the CMaNGOS durability extract joined `r_items`
    (#271) has no column at all: the item page's repair line refuses that
    model by name instead of failing the page, the same way
    `_overlay_sources` answers a missing overlay table. `present` therefore
    rides beside `value`; a present column with a null value is the extract
    having no row for the item.
    """
    try:
        columns = {row[1] for row in
                   read_conn.execute("PRAGMA table_info(r_items)")}
    except sqlite3.Error:
        return {"present": False, "value": None}
    if "max_durability" not in columns:
        return {"present": False, "value": None}
    try:
        row = read_conn.execute(
            "SELECT max_durability FROM r_items WHERE id = ?",
            (item_id,)).fetchone()
    except sqlite3.Error:
        return {"present": False, "value": None}
    return {"present": True, "value": row[0] if row else None}


def item_pages(read_conn, kb_conn, item_ids):
    """The ids in `item_ids` this site answers an item page for: a held row.

    `_item_document` draws a page for a row the read model holds (named or not)
    and for a named row only the knowledge base holds, so those two tables are
    the page's own existence test, batched. A link set computed anywhere else
    would drift from the route it points at: an id absent from both has no page
    and must be drawn as text with its reason, never linked to a 404.
    """
    wanted = sorted({int(item_id) for item_id in item_ids})
    if not wanted:
        return frozenset()
    found = set()
    for conn, table in ((read_conn, "r_items"), (kb_conn, "items")):
        if conn is None:
            continue
        try:
            for start in range(0, len(wanted), 500):
                chunk = wanted[start:start + 500]
                marks = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"SELECT id FROM {table} WHERE id IN (" + marks + ")",
                    chunk).fetchall()
                found.update(int(row["id"]) for row in rows)
        except sqlite3.Error:
            continue
    return frozenset(found)


def _overlay_sources(read_conn, item_id):
    """The read model's own source rows for an item, or [] without the table.

    A read model built before the overlay existed still serves every other row:
    a missing table is an absence, not a failed page.
    """
    try:
        rows = read_conn.execute(
            "SELECT " + ", ".join(OVERLAY_COLUMNS) + " FROM item_source_overlay "
            "WHERE item_id = ?", (item_id,)
        ).fetchall()
    except sqlite3.Error:
        return []
    return [dict(row) for row in rows]


def _source_order(entry):
    """The documented source order as a sort key, for a union of two tables.

    `item_sources` states its order in SQL; a union cannot be ordered by one of
    the two tables, so the same key is written out here: kind, then a known
    chance before an unknown one, then chance descending, then name (NOCASE),
    then source id.
    """
    kind = entry.get("kind")
    chance = entry.get("chance")
    if kind == "drop" and chance is not None:
        rank = (0, -float(chance))
    else:
        rank = (1, 0.0)
    return (
        str(kind),
        rank[0],
        rank[1],
        str(entry.get("name") or "").casefold(),
        int(entry.get("source_id") or 0),
    )


def item_sources(kb_conn, item_id, read_conn=None):
    """Every drop, vendor, quest, object, container and craft for an item.

    The order lives here, not in the view, so every renderer sees the same
    document: drops by chance descending (an unknown chance last), then name
    (NOCASE), then source id; every other kind by name (NOCASE), then source
    id. `item_sources` has no storage order worth keeping.

    With `read_conn`, the read model's overlay is unioned in. Every row says
    which dataset it came from: the KB's rows name `wow_forever.db`, an
    overlay row names its dataset, version, release, file and sha256, and a
    row the flip index answers names the dump. The lists are never merged into
    one unattributed list, because a third-party row drawn as a KB row is a
    lie about its provenance.

    The flip index answers the drop and vendor pairs the dump holds: a
    knowledge-base row whose pair the dump also carries is replaced by the
    server's row, and a pair only the dump carries is drawn. The knowledge
    base's rows stand where the dump holds no pair — those pairs are the
    builder's defects, named as such, and still drawn rather than dropped.
    With no index configured, nothing here changes.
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
    entries = []
    for row in rows:
        entry = dict(row)
        entry["dataset"] = KB_DATASET
        entries.append(entry)
    flip = _flip_item_entries(kb_conn, item_id, load_flip_index())
    covered = set()
    if flip:
        covered = {(entry["kind"], entry["source_id"]) for entry in flip}
        entries = [entry for entry in entries
                   if (entry.get("kind"), entry.get("source_id"))
                   not in covered]
        entries.extend(flip)
    if read_conn is None:
        return sorted(entries, key=_source_order) if flip else entries
    # A quest row's `zone` is the quest's QuestSort, not a place: on 619 live
    # reward rows it is a category ("Seasonal", "Warrior", "Ahn'Qiraj War").
    # The place is the quest's own turn-in column, so the row carries both and
    # the view labels each with its own word.
    places = _quest_places(read_conn, [entry["source_id"] for entry in entries
                                       if entry.get("kind") == "quest"])
    for entry in entries:
        if entry.get("kind") == "quest":
            entry["place"], entry["category"] = places.get(
                entry.get("source_id"), (None, None))
    overlay = _overlay_sources(read_conn, item_id)
    # A pair the dump holds is the dump's answer even where the overlay
    # carries it too: one row per pair, the server's, attributed to the flip.
    if covered:
        overlay = [entry for entry in overlay
                   if (entry.get("kind"), entry.get("source_id"))
                   not in covered]
    if not overlay and not flip:
        return entries
    return sorted(entries + overlay, key=_source_order)


_RECIPE_NAME_PREFIXES = (
    "blueprint:", "recipe:", "manual:", "schematic:", "pattern:", "plans:",
)


def _recipe_name_of(item_name):
    """An item's name with its recipe-book prefix taken off, or the name."""
    text = " ".join(str(item_name or "").split())
    low = text.casefold()
    for prefix in _RECIPE_NAME_PREFIXES:
        if low.startswith(prefix):
            return text[len(prefix):].strip()
    return text


def learned_recipe(kb_conn, item):
    """The recipe a learn-item teaches: its `recipes` row, joined, or None.

    A blueprint's `effects` say what learning it does ("Use: Learning | Learn:
    Craft an Alchemy Laboratory."). That sentence is the taught spell's own
    `db2_spells.description`, so the join is description-to-description first:
    the recipe whose spell carries exactly that description. Only when no
    description joins does the item's stripped name ("Blueprint: Alchemy
    Laboratory" -> "Alchemy Laboratory") vote, and only when exactly one
    recipe row carries that name — an ambiguous name joins nothing rather
    than guessing a tier. The reagents ride along from `recipe_reagents`, in
    slot order. A KB built without the recipe tables answers None, which the
    page prints as an explicit unknown in those fields, never as silence.
    """
    if not item:
        return None
    effects = item.get("effects") or ""
    if "Learn:" not in effects:
        return None
    learn_text = effects.split("Learn:", 1)[1].split(" | ")[0].strip()
    learn_norm = " ".join(learn_text.split()).casefold()
    try:
        rows = [dict(row) for row in kb_conn.execute(
            "SELECT r.spell_id AS spell_id, r.name AS name, "
            "r.profession AS profession, r.skill_tier AS skill_tier, "
            "r.output_item_id AS output_item_id, "
            "r.output_item_name AS output_item_name, "
            "r.output_count AS output_count, r.build AS build, "
            "r.generated_at AS generated_at, s.description AS description "
            "FROM recipes AS r LEFT JOIN db2_spells AS s "
            "ON s.spell_id = CAST(r.spell_id AS TEXT)")]
    except sqlite3.Error:
        return None
    chosen = None
    if learn_norm:
        by_description = [
            row for row in rows
            if " ".join((row.get("description") or "").split()).casefold()
            == learn_norm]
        if len(by_description) == 1:
            chosen = by_description[0]
        elif len(by_description) > 1:
            wanted = _recipe_name_of(item.get("name")).casefold()
            named = [row for row in by_description
                     if (row.get("name") or "").casefold() == wanted]
            if len(named) == 1:
                chosen = named[0]
    if chosen is None:
        wanted = _recipe_name_of(item.get("name")).casefold()
        if wanted:
            by_name = [row for row in rows
                       if (row.get("name") or "").casefold() == wanted]
            if len(by_name) == 1:
                chosen = by_name[0]
    if chosen is None:
        return None
    try:
        reagents = [dict(row) for row in kb_conn.execute(
            "SELECT item_id, item_name, count FROM recipe_reagents "
            "WHERE spell_id = ? ORDER BY slot", (chosen["spell_id"],))]
    except sqlite3.Error:
        reagents = []
    chosen.pop("description", None)
    chosen["reagents"] = reagents
    return chosen


def zones(read_conn):
    """The zone vocabulary: every area name this build's map tables provide.

    A quest's `zone` column is a QuestSort — an area name for most quests and a
    category ("Legendary", "Warlock", "Seasonal") for 983 of 4,243 live rows —
    so a string is a place only when this list says so. None when the model has
    no `r_zones`, or carries it empty: a KB fixture built without the map tables
    names no zones, and the page then keeps the pre-vocabulary reading (the
    column's own word) instead of answering "no place" to every quest.
    """
    try:
        names = {row[0] for row in read_conn.execute("SELECT name FROM r_zones")}
    except sqlite3.Error:
        return None
    return names or None


def place_and_category(zone_value, start_where, end_where, zone_names):
    """(place, category): which word is a where, and which is its own label.

    One rule, two callers (the quest page and the item page's "Rewarded by"
    table), so they cannot drift. `zone_value` is the quest's QuestSort: when it
    is an area of this build it is the place, because the page has always drawn
    it and it is the more specific of the two — 1,056 live quests sit in a
    sub-area ("Northshire Valley") of their turn-in zone ("Elwynn Forest"). When
    it is not an area it is a category, and the place is the KB's own turn-in or
    pickup column, which carries an area and nothing else.
    """
    if zone_names is None:
        # A build with no map tables names no zones, so nothing here can be
        # proved a category. Keep the column's own word where it has always been
        # drawn rather than blank every quest; no Category label appears.
        return (zone_value or None), None
    if zone_value and zone_value in zone_names:
        return zone_value, None
    for candidate in (end_where, start_where):
        if candidate and candidate in zone_names:
            return candidate, (zone_value or None)
    return None, (zone_value or None)


def _quest_places(read_conn, quest_ids):
    """id -> (place, category) for the quests an item page names as sources."""
    wanted = sorted({int(ident) for ident in quest_ids if ident})
    if not wanted:
        return {}
    zone_names = zones(read_conn)
    marks = ",".join("?" * len(wanted))
    found = {}
    for row in read_conn.execute(
            f"SELECT id, zone, start_where, end_where FROM r_quests "
            f"WHERE id IN ({marks})", wanted):
        found[row["id"]] = place_and_category(
            row["zone"], row["start_where"], row["end_where"], zone_names)
    return found


NPC_COLUMNS = (
    "id", "name", "zone", "faction", "source_db", "source_table", "source_id",
    "built_at",
)

NPC_DETAIL_COLUMNS = (
    "id", "name", "title", "min_level", "max_level", "elite", "zone",
    "friendly_to", "faction",
)

NPC_ITEM_COLUMNS = (
    "s.item_id AS item_id", "s.chance AS chance", "s.extra AS extra",
    "i.name AS name", "i.quality AS quality", "i.item_level AS item_level",
    "i.required_level AS required_level", "i.slot AS slot",
    "i.buy_price_copper AS buy_price_copper",
)

QUEST_GIVER_COLUMNS = (
    "id", "name", "quest_level", "required_level", "faction", "zone",
    "start_npc", "end_npc",
)


def npc(read_conn, npc_id):
    """One named NPC from the read model, or None.

    An unnamed row is not a visitor's NPC: the page would have no title, and
    the same rule already keeps nameless items off their page.
    """
    row = read_conn.execute(
        "SELECT " + ", ".join(NPC_COLUMNS) + " FROM r_npcs "
        "WHERE id = ? AND name IS NOT NULL AND name <> ''", (npc_id,)
    ).fetchone()
    return dict(row) if row else None


def npc_detail(kb_conn, npc_id):
    """The KB's own creature row, or None when it holds none.

    The read model carries name, zone and faction; the level band, title,
    elite flag and reaction are the KB's `npcs` table. A missing row is a fact
    the page states, not an error; a KB too old to have the table is the same
    answer, because the read-model row alone still makes a page.
    """
    try:
        row = kb_conn.execute(
            "SELECT " + ", ".join(NPC_DETAIL_COLUMNS) + " FROM npcs WHERE id = ?",
            (npc_id,)
        ).fetchone()
    except sqlite3.Error:
        return None
    return dict(row) if row else None


def npc_items(kb_conn, npc_id, kind):
    """The items one NPC drops or sells — `item_sources` read in reverse.

    The item page reads the table forward (one item, its sources); this is the
    same table and the same order, so the two pages cannot disagree. Drops keep
    the item page's sequence: chance descending with an unknown chance last,
    then item name, then item id. Vendor stock is by item name, then id.

    `source_id = 0` is the synthesized world-drop band, not a creature. It is
    excluded by the id guard as well as by the lookup, so a real NPC can never
    inherit it as loot.

    The flip index answers the same pairs in this direction: a row the dump
    holds for this creature replaces the knowledge base's row for the same
    item, a row only the dump holds is drawn, and the knowledge base's rows
    stand where the dump holds no pair. Every drawn row says which dataset it
    came from, and the page labels the dataset beside the count.
    """
    if kind not in ("drop", "vendor"):
        raise ValueError(f"unknown NPC item kind: {kind!r}")
    order = (
        "CASE WHEN s.chance IS NOT NULL THEN 0 ELSE 1 END, s.chance DESC, "
        "i.name COLLATE NOCASE, s.item_id"
        if kind == "drop" else "i.name COLLATE NOCASE, s.item_id"
    )
    rows = kb_conn.execute(
        "SELECT " + ", ".join(NPC_ITEM_COLUMNS) + " "
        "FROM item_sources AS s LEFT JOIN items AS i ON i.id = s.item_id "
        "WHERE s.kind = ? AND s.source_id = ? AND s.source_id > 0 "
        "ORDER BY " + order, (kind, npc_id)
    ).fetchall()
    entries = [dict(row) for row in rows]
    index = load_flip_index()
    flip_rows = ()
    if index:
        if kind == "drop":
            flip_rows = (index.get("drops") or {}).get("by_npc", {}).get(
                str(npc_id), ())
        else:
            flip_rows = (index.get("vendor") or {}).get("by_vendor", {}).get(
                str(npc_id), ())
    if flip_rows:
        stamp = _flip_stamp(index)
        item_fields = _flip_item_fields(
            kb_conn, [row.get("item") for row in flip_rows])
        covered = {row.get("item") for row in flip_rows}
        entries = [entry for entry in entries
                   if entry.get("item_id") not in covered]
        extra_keys = (_FLIP_DROP_EXTRA_KEYS if kind == "drop"
                      else _FLIP_VENDOR_EXTRA_KEYS)
        for row in flip_rows:
            item = item_fields.get(row.get("item")) or {}
            entry = {
                "item_id": row.get("item"),
                "chance": row.get("chance") if kind == "drop" else None,
                "extra": None,
                "name": item.get("name"),
                "quality": item.get("quality"),
                "item_level": item.get("item_level"),
                "required_level": item.get("required_level"),
                "slot": item.get("slot"),
                "buy_price_copper": item.get("buy_price_copper"),
            }
            entry.update(stamp)
            for key in extra_keys:
                if row.get(key) is not None:
                    entry[key] = row[key]
            entries.append(entry)
        if kind == "drop":
            # The SQL's own order, written out for the union: a known chance
            # before an unknown one, chance descending, then item name
            # (NOCASE), then item id.
            entries.sort(key=lambda entry: (
                0 if entry.get("chance") is not None else 1,
                -float(entry["chance"])
                if entry.get("chance") is not None else 0.0,
                str(entry.get("name") or "").casefold(),
                int(entry.get("item_id") or 0)))
        else:
            entries.sort(key=lambda entry: (
                str(entry.get("name") or "").casefold(),
                int(entry.get("item_id") or 0)))
    return entries


def trainer_services(kb_conn, npc_id):
    """The services one NPC teaches, from a KB trainer table when it has one.

    The knowledge base this build ships carries no trainer-services table, so
    this answers [] and the page prints the explicit unknown. The reader
    exists so a KB that gains the table serves its rows through the same
    document field the view already draws (`trainer_services`) instead of a
    second surface being built beside it. A missing table is an absence, not
    an error: the creature row alone still makes the page.
    """
    try:
        rows = kb_conn.execute(
            "SELECT * FROM trainer_services WHERE npc_id = ?", (npc_id,)
        ).fetchall()
    except sqlite3.Error:
        return []
    return [dict(row) for row in rows]


def _names_include(value, name):
    """True when a merged giver cell names exactly this NPC.

    The campaign merge writes several givers into one cell as "A, B", so a
    substring hit is not enough: `Hogger` must not match `Hogger's Pet`. The
    whole-cell test comes first because an NPC's own name may contain a comma.
    """
    if not value:
        return False
    text = str(value)
    if text.strip() == name:
        return True
    return any(part.strip() == name for part in text.split(","))


def npc_quests(read_conn, name):
    """Quests whose recorded giver or ender is this NPC, and which end.

    The read model records a quest's giver and ender as resolved names
    (`r_quests.start_npc` / `end_npc`), not ids, so the honest join is the
    name. `role` is `start`, `end` or `both`; ordering is level, name, id so
    every renderer sees the same rows.
    """
    rows = read_conn.execute(
        "SELECT " + ", ".join(QUEST_GIVER_COLUMNS) + " FROM r_quests "
        "WHERE start_npc = ? OR end_npc = ? "
        "OR instr(start_npc, ?) > 0 OR instr(end_npc, ?) > 0 "
        "ORDER BY quest_level, name COLLATE NOCASE, id",
        (name, name, name, name),
    ).fetchall()
    found = []
    for row in rows:
        starts = _names_include(row["start_npc"], name)
        ends = _names_include(row["end_npc"], name)
        if not starts and not ends:
            continue
        entry = dict(row)
        entry["role"] = "both" if starts and ends else ("start" if starts else "end")
        found.append(entry)
    return found


def npc_name_count(read_conn, name):
    """How many read-model NPCs carry this name; a name join needs the number."""
    row = read_conn.execute(
        "SELECT COUNT(*) FROM r_npcs WHERE name = ?", (name,)
    ).fetchone()
    return int(row[0]) if row else 0


# ---------------------------------------------------------------- item sets

# `db2_item_sets` stores every id as text, and a text column never equals an
# integer parameter in SQLite, so each lookup binds `str(id)` deliberately.
ITEM_SET_COLUMNS = ("set_id", "name", "required_skill", "required_skill_rank",
                    "item_ids_json")
PIECE_COLUMNS = ("id", "name", "quality", "quality_name", "item_level", "slot")
ITEM_SET_SPELL_COLUMNS = ("t.threshold AS threshold", "t.spell_id AS spell_id",
                          "t.spell_name AS spell_name",
                          "s.name AS spell_row_name")


def _skill_name(kb_conn, skill_id):
    """The profession a set asks for, by the skill line's own name.

    `required_skill = '0'` means the set asks for no profession, which is 541
    of the 545 live rows. A KB without `db2_skill_lines` leaves the name
    unknown; the id is still what the row records, and the page prints it.
    """
    if skill_id in (None, "", "0"):
        return None
    try:
        row = kb_conn.execute(
            "SELECT name FROM db2_skill_lines WHERE skill_line_id = ?",
            (str(skill_id),),
        ).fetchone()
    except sqlite3.Error:
        return None
    return row["name"] if row and row["name"] else None


def item_set(kb_conn, set_id):
    """One item set's own row, or None when no set carries that id.

    A set with no name is not a page — the heading would be empty — and the
    same rule already keeps nameless items and NPCs off their pages. A KB with
    no `db2_item_sets` table raises, which the router answers as `unavailable`:
    an absent table is a database that cannot be read, not an unknown set.
    """
    row = kb_conn.execute(
        "SELECT " + ", ".join(ITEM_SET_COLUMNS) + " FROM db2_item_sets "
        "WHERE set_id = ? AND name IS NOT NULL AND name <> ''",
        (str(set_id),),
    ).fetchone()
    if row is None:
        return None
    detail = dict(row)
    detail["required_skill_name"] = _skill_name(kb_conn, detail.get("required_skill"))
    return detail


def _piece_ids(item_ids_json):
    """The ids one set records, in the set's own order, de-duplicated.

    The column is a JSON array of item ids. `None` and `[]` are both a set with
    no pieces. A value that is not a JSON array is `None`: the set's piece list
    cannot be read, which is different from a set that records none.
    """
    try:
        ids = json.loads(item_ids_json if item_ids_json else "[]")
    except (TypeError, ValueError):
        return None
    if not isinstance(ids, list):
        return None
    ordered = []
    for raw in ids:
        try:
            ident = int(raw)
        except (TypeError, ValueError):
            continue
        if ident not in ordered:
            ordered.append(ident)
    return ordered


def item_set_pieces(kb_conn, item_ids_json):
    """A set's pieces joined to `items`, in the order the set records them.

    Three outcomes, kept apart on purpose: `ok` with rows, `ok` with no rows (a
    set that records no pieces), and `unreadable` (the stored list is not a
    JSON array). Each piece carries `row`, which is False when `items` has no
    row for that id — the page prints the id rather than dropping it, because
    a silent gap reads as a complete set.
    """
    ids = _piece_ids(item_ids_json)
    if ids is None:
        return {"status": "unreadable", "pieces": []}
    if not ids:
        return {"status": "ok", "pieces": []}
    rows = {}
    placeholders = ", ".join("?" for _ in ids)
    for row in kb_conn.execute(
        "SELECT " + ", ".join(PIECE_COLUMNS) + " FROM items "
        "WHERE id IN (" + placeholders + ")", ids
    ):
        rows[row["id"]] = dict(row)
    pieces = []
    for ident in ids:
        piece = rows.get(ident) or {"id": ident, "name": None, "quality": None,
                                    "quality_name": None, "item_level": None,
                                    "slot": None}
        piece = dict(piece)
        piece["row"] = ident in rows
        pieces.append(piece)
    return {"status": "ok", "pieces": pieces}


def _named_piece_count(kb_conn, item_ids_json):
    """(named, total) for one set's piece list, joined to `items`."""
    ids = _piece_ids(item_ids_json)
    if not ids:
        return (0, 0)
    placeholders = ", ".join("?" for _ in ids)
    try:
        named = kb_conn.execute(
            "SELECT COUNT(*) FROM items WHERE id IN (" + placeholders + ") "
            "AND name IS NOT NULL AND name <> ''", ids).fetchone()[0]
    except sqlite3.Error:
        return (0, len(ids))
    return (int(named), len(ids))


def canonical_set(kb_conn, set_name, current_set_id):
    """The named twin of a duplicate set row, or None when there is none.

    Two set rows can carry one name (209 and 2146 are both "Battlegear of
    Might"): one names its pieces, the other's piece ids resolve to rows
    with no name in this build. The canonical surface is the twin whose
    pieces are named — fully named first, then the highest named share, then
    the lowest id — and it is offered only from the row that needs it: a set
    whose own pieces are all named links nowhere. A KB without the set
    tables answers None.
    """
    if not set_name:
        return None
    current = str(current_set_id)
    try:
        own = kb_conn.execute(
            "SELECT item_ids_json FROM db2_item_sets WHERE set_id = ?",
            (current,)).fetchone()
        twins = kb_conn.execute(
            "SELECT set_id, item_ids_json FROM db2_item_sets "
            "WHERE name = ? AND set_id <> ?", (set_name, current)).fetchall()
    except sqlite3.Error:
        return None
    if own is None or not twins:
        return None
    own_named, own_total = _named_piece_count(kb_conn, own["item_ids_json"])
    if own_total and own_named == own_total:
        return None
    best = None
    for twin in twins:
        named, total = _named_piece_count(kb_conn, twin["item_ids_json"])
        if not total:
            continue
        try:
            ident = int(twin["set_id"])
        except (TypeError, ValueError):
            ident = 0
        score = (named == total, named / total, -ident)
        if best is None or score > best[0]:
            best = (score, twin["set_id"], named, total)
    if best is None:
        return None
    _score, set_id, named, total = best
    if named <= own_named:
        return None
    return {"set_id": str(set_id), "name": set_name,
            "named": named, "pieces": total}


def item_set_spells(kb_conn, set_id):
    """One set's `threshold -> spell` rows, ordered by threshold.

    `db2_item_set_spells` carries the threshold and the spell's name itself;
    `db2_spells` is joined only to say whether the bonus has a spell row. That
    third state matters: `spell_row` is True/False when the spell table was
    read, and None when the KB has no `db2_spells` table at all, because "no
    row" and "cannot tell" are not the same answer.

    Ties on a threshold are real (set 121 carries two rows at threshold 3), so
    the order is threshold, then spell id, both numerically.
    """
    order = ("ORDER BY CAST(t.threshold AS INTEGER), "
             "CAST(t.spell_id AS INTEGER), t.spell_id")
    plain_order = ("ORDER BY CAST(threshold AS INTEGER), "
                   "CAST(spell_id AS INTEGER), spell_id")
    try:
        rows = kb_conn.execute(
            "SELECT " + ", ".join(ITEM_SET_SPELL_COLUMNS) + " "
            "FROM db2_item_set_spells AS t "
            "LEFT JOIN db2_spells AS s ON s.spell_id = t.spell_id "
            "WHERE t.set_id = ? " + order, (str(set_id),)
        ).fetchall()
        joined = True
    except sqlite3.Error:
        # No `db2_spells` table: the thresholds are still the set's own rows.
        rows = kb_conn.execute(
            "SELECT threshold, spell_id, spell_name, NULL AS spell_row_name "
            "FROM db2_item_set_spells WHERE set_id = ? " + plain_order,
            (str(set_id),),
        ).fetchall()
        joined = False
    bonuses = []
    for row in rows:
        threshold = row["threshold"]
        try:
            threshold = int(threshold)
        except (TypeError, ValueError):
            pass
        bonuses.append({
            "threshold": threshold,
            "spell_id": row["spell_id"],
            "spell_name": row["spell_name"] or row["spell_row_name"] or None,
            "spell_row": (bool(row["spell_row_name"]) if joined else None),
        })
    return bonuses


SPELL_COLUMNS = ("spell_id", "name", "subtext", "description", "duration_ms",
                 "cooldown_ms", "base_level", "max_level", "category_id",
                 "category_name", "dispel", "mechanic")


def spell(kb_conn, spell_id):
    """One named spell row, or None when no spell carries that id.

    A row with no name is not a page — the heading would be empty — and the
    same rule already keeps nameless items, NPCs and sets off their pages. A KB
    with no `db2_spells` table raises, which the router answers as
    `unavailable`: an absent table is a database that cannot be read, not an
    unknown spell.
    """
    row = kb_conn.execute(
        "SELECT " + ", ".join(SPELL_COLUMNS) + " FROM db2_spells "
        "WHERE spell_id = ? AND name IS NOT NULL AND name <> ''",
        (str(spell_id),),
    ).fetchone()
    return dict(row) if row else None


def _effect_item_id(raw):
    """The item an effect names, or None for the table's `0`/empty marker."""
    try:
        ident = int(raw)
    except (TypeError, ValueError):
        return None
    return ident or None


def spell_effects(kb_conn, spell_id):
    """A spell's effect rows, in effect-index order, with their item resolved.

    The rows are read as the table stores them, so a `radius` column the export
    gains prints without a code change here. `item` is the `items` row an
    effect names, and `item_row` is False when the KB holds none: the page
    prints the id rather than dropping the effect, because a silent gap reads
    as a spell with fewer effects than the table records.

    `db2_spell_effects` names its order ambiguously (one spell has 30 rows), so
    the order is index, then type, then the stored index string — deterministic
    and independent of insertion.
    """
    rows = [dict(row) for row in kb_conn.execute(
        "SELECT * FROM db2_spell_effects WHERE spell_id = ? "
        "ORDER BY CAST(effect_index AS INTEGER), CAST(effect_type AS INTEGER), "
        "effect_index",
        (str(spell_id),),
    )]
    ids = [ident for ident in (_effect_item_id(row.get("effect_item_id"))
                               for row in rows) if ident]
    items = {}
    if ids:
        placeholders = ", ".join("?" for _ in ids)
        for row in kb_conn.execute(
            "SELECT " + ", ".join(PIECE_COLUMNS) + " FROM items "
            "WHERE id IN (" + placeholders + ")", ids
        ):
            items[row["id"]] = dict(row)
    for row in rows:
        ident = _effect_item_id(row.get("effect_item_id"))
        row["item"] = (items.get(ident) or
                       ({"id": ident, "name": None, "quality": None,
                         "quality_name": None, "item_level": None, "slot": None}
                        if ident else None))
        row["item_row"] = bool(ident and ident in items)
    return rows


# A reference to another spell inside a description's template: `$25771d` is
# that spell's duration, `$25771s1` its first effect's base points, and
# `$@spelldesc25771` asks for that spell's description in place of this one.
SPELL_REFERENCE = re.compile(r"\$@spelldesc(\d+)|\$(\d+)([A-Za-z])(\d*)?")


def spell_references(kb_conn, description):
    """The spells a description's template names by id, with the rows it asks for.

    The client's markup can point at a second spell ("Applies Forbearance for
    `$25771d`", or a blank template that is only `$@spelldesc<id>`), and the
    page can answer that from the same two tables it already reads. One entry
    per referenced id: that spell's own `duration_ms` and `description`, and its
    effect rows as `spell_effects` returns them. An id the KB does not hold
    keeps an empty entry, so the view names the gap instead of printing a value
    nobody recorded.
    """
    references = {}
    for match in SPELL_REFERENCE.finditer(description or ""):
        spell_id = match.group(1) or match.group(2)
        if spell_id in references:
            continue
        row = kb_conn.execute(
            "SELECT spell_id, name, description, duration_ms FROM db2_spells "
            "WHERE spell_id = ?", (spell_id,)
        ).fetchone()
        effects = []
        for effect in kb_conn.execute(
                "SELECT effect_index, base_points FROM db2_spell_effects "
                "WHERE spell_id = ? ORDER BY CAST(effect_index AS INTEGER), "
                "effect_index", (spell_id,)):
            effects.append({"effect_index": effect["effect_index"],
                            "base_points": effect["base_points"]})
        references[spell_id] = {"spell": dict(row) if row is not None else None,
                                "effects": effects}
    return references


def spell_grants(kb_conn, spell_id):
    """The item-set bonus rows that name this spell, ordered by threshold.

    `None` when the KB has no `db2_item_set_spells` table at all, because "no
    set names this spell" and "this database cannot tell" are different
    answers. The set's name comes from `db2_item_sets`; a threshold whose set
    row is missing still prints, by id, rather than disappearing.
    """
    try:
        rows = kb_conn.execute(
            "SELECT t.set_id AS set_id, t.threshold AS threshold, "
            "s.name AS set_name FROM db2_item_set_spells AS t "
            "LEFT JOIN db2_item_sets AS s ON s.set_id = t.set_id "
            "WHERE t.spell_id = ? "
            "ORDER BY CAST(t.threshold AS INTEGER), CAST(t.set_id AS INTEGER), "
            "t.set_id",
            (str(spell_id),),
        ).fetchall()
    except sqlite3.Error:
        return None
    return [dict(row) for row in rows]
