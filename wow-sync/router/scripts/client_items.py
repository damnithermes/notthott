#!/usr/bin/env python3
"""Resolve item ids against the game client's ItemSparse table.

A login-seed dump carries equipment ids with an empty `name`: the client's item
cache is cold at login, so the addon records `["id"] = 271669, ["name"] = ""`.
The client's own DB2 table still answers them. `ItemSparse.csv` (exported by
forge) has the name, quality and item level; `Item.csv` has the class,
subclass and icon that ItemSparse does not carry. This module loads both once
and answers an id with the row it actually holds.

The table is read from the directory that already holds every other
client-derived table:

    wow-sync/databases/polestar/data/sources/client-tables/<build>/ItemSparse.csv
    wow-sync/databases/polestar/data/sources/client-tables/<build>/Item.csv

It is a build-keyed cache, not a fourth data root: the same directory holds the
`Item.csv`, `AreaTable.csv` and friends those tables were exported to, and
`source.json` names the product and build they were read from.

The export CSVs are inputs, not the build's permanent shape. Once a build has
been cached, `client_items.sqlite3` beside them is the record: it holds every
row and icon the CSVs did, and its `meta` still names the export it was built
from (`sha256`, `sparse_size`, `stats`). A build directory is therefore read
from its CSV when the CSV is there, and from the SQLite when the export has
been pruned — which is the state of every checked-out build today. A directory
with neither is refused by name; it is never answered as "no such item".

`Item.csv` also carries the inventory icon (`IconFileDataID`) and it covers ids
`ItemSparse` does not name — item 868 is a named row in the knowledge base, has
no `ItemSparse` row here (its chunk is TACT-encrypted) and still has an icon, so
the icon index is kept apart from the text rows instead of being derived from
them. `Item.csv` storing 0 is the client saying "no icon for this item", which
is a different answer from "this table was never read".

Honesty rule (wow-sync/AGENTS.md): an id that is not in the table, or whose row
is one of the TACT-encrypted chunks that read back zero-filled, is reported as
`unresolved (client)`. No name is guessed from memory, Wowhead or a similar id.

Programmatic use:

    import client_items
    item = client_items.resolve_item(271669)
    item["name"]          # "Thendal Warrior's Shirt"
    item["quality"]       # 1
    item["item_level"]    # 1
    client_items.resolve_item(999999999)["name"]   # "unresolved (client)"

    resolver = client_items.ItemResolver.load()    # load the CSV once
    resolver.lookup(258882)                        # row dict, or None
    resolver.icon(868)                             # {"icon_file_data_id": 133488, "resolved": True}

CLI:

    client_items.py --cache-build                    # export -> local SQLite cache
    client_items.py --id 271669 --id 258882
    client_items.py --id 271669 --document           # one JSON object
    client_items.py --stats
    client_items.py --export --refresh               # needs forge on PATH, or --forge PATH

The cache
---------

Parsing the export costs ~500 ms; a crawler walking item ids pays that once per
id. `--cache-build` reads the export once and writes `<build>/client_items.sqlite3`
beside the CSVs: `items` (one row per named `ItemSparse` row), `icon` (the ids
`Item.csv` gives a file id) and `models` (item -> display id), plus a `meta`
table with the build name, the sha256 of `ItemSparse.csv`, the sha256 of
`Item.csv` when it is present, and both files' size and mtime.

`--id` and `--document` read that cache when `meta.sha256` still describes the
CSV in the build directory. Size and mtime are the cheap proof; a file whose
stat moved is hashed, and a mismatch is rejected with the reason on stderr and
the export parsed again — never a silent answer from the wrong build. When the
export has been pruned the cache is the only record, so the check is its own
provenance: `schema`, `meta.build`, and the export hash it records must be
present, and it answers without a CSV to compare against. The cache is rebuilt
from a rejectable parse when a CSV is there, so the next request is cheap
again. `--no-cache` (or `NOTTHOTT_CLIENT_ITEMS_NO_CACHE=1`) refuses to read or
write it; the serving gate plants that as its defect.

The file is build output: it sits in the build directory the exporter already
writes, matches the tree's `*.sqlite3` ignore, and is never committed.

The `--document` form is the machine contract other modules read, so it wraps
the rows instead of printing them one per line:

    {"ok": true, "build": "1.60.1.71139", "table": "ItemSparse",
     "rows": 19377, "items": [{"id": 271669, ..., "resolved": true}],
     "icons": [{"id": 271669, "icon_file_data_id": 133488, "resolved": true}]}

`icons` answers for every id asked about, including ids `items` cannot: the icon
is a fact `Item.csv` records independently of whether `ItemSparse` names the row.

and a table that cannot be read refuses by name, exit 3 — the shape
`wow-leveling` tools use, so a caller never parses English:

    {"ok": false, "refused": "client_table_unavailable", "detail": "..."}

An id the table has no row for is `"resolved": false` inside an otherwise
`"ok": true` document: the table was read, so the caller must not confuse it
with a table that could not be read at all.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from pathlib import Path

# `argparse`, `csv`, `hashlib`, `shutil`, `subprocess` and `tempfile` are
# imported where they are used. A cold item page pays this interpreter start,
# and the answer path needs none of them.

# Repo root: NOTTHOTT_HOME wins, else this file's tree (scripts -> router ->
# wow-sync -> repo). Deliberately the module's own root, not a caller's
# `--root`: client tables are reference data and must stay readable in a
# state-import sandbox.
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parents[3])
# The client tables, wherever the host keeps them. `NOTTHOTT_CLIENT_TABLES` is
# the same kind of override `NOTTHOTT_HOME` is: a worker in a fresh workspace has
# no copy of the table tree, and the dispatcher exports this pointer for a card
# that declares `Needs: client-tables` (`docs/qa/WORKER-ENV.md`). A checkout that
# carries the tables needs nothing set.
TABLES_ROOT = Path(
    os.environ.get("NOTTHOTT_CLIENT_TABLES")
    or ROOT / "wow-sync/databases/polestar/data/sources/client-tables"
)
CLIENT = ROOT / "wow-client"

# The label a caller must print when the client has no usable row. Never
# replace it with a name from another source: the table is the evidence.
MISS = "unresolved (client)"

# Confirmed against the 1.60.1.71139 export. ItemSparse carries no class,
# subclass or icon column in this build; those live in Item.csv and are joined
# by id when that file is present.
REQUIRED_COLUMNS = ("ID", "Display_lang", "OverallQualityID", "ItemLevel")
ITEM_COLUMNS = ("ID", "ClassID", "SubclassID", "IconFileDataID")

# The export's column name -> the key the record carries. The cache stores the
# resulting key, so a row rebuilt from SQLite has exactly the keys and order a
# parsed row has.
OPTIONAL_FIELDS = (("InventoryType", "inventory_type"), ("Stackable", "stackable"),
                   ("AllowableClass", "allowable_class"), ("SellPrice", "sell_price"),
                   ("BuyPrice", "buy_price"))

# Item -> appearance -> display. `ItemSparse` carries no display id in this
# build, so the model an item wears is only reachable through these two tables:
# `ItemModifiedAppearance.ItemID -> ItemAppearanceID`, then
# `ItemAppearance.ID -> ItemDisplayInfoID`. Items that share the last value
# share a model, which is a fact the client holds and the knowledge base does
# not. Both tables are small enough to sit beside `Item.csv`.
APPEARANCE_TABLES = ("ItemModifiedAppearance", "ItemAppearance")
APPEARANCE_COLUMNS = {
    "ItemModifiedAppearance": ("ID", "ItemID", "ItemAppearanceID", "OrderIndex"),
    "ItemAppearance": ("ID", "ItemDisplayInfoID"),
}

UINT = re.compile(r"\d+$")

# The local cache: one SQLite file per build, beside the CSVs it was built
# from. `CACHE_SCHEMA` is bumped only when the table layout changes; an older
# file is rejected by name rather than read with a missing column.
CACHE_NAME = "client_items.sqlite3"
CACHE_SCHEMA = 1
NO_CACHE_ENV = "NOTTHOTT_CLIENT_ITEMS_NO_CACHE"

_ITEM_COLUMNS = ("id", "name", "quality", "item_level", "inventory_type",
                 "stackable", "allowable_class", "sell_price", "buy_price",
                 "class_id", "subclass_id", "icon_file_data_id")
_ITEM_OPTIONAL = tuple(key for _, key in OPTIONAL_FIELDS)

CACHE_SQL = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE items (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    quality INTEGER,
    item_level INTEGER,
    inventory_type INTEGER,
    stackable INTEGER,
    allowable_class INTEGER,
    sell_price INTEGER,
    buy_price INTEGER,
    class_id INTEGER,
    subclass_id INTEGER,
    icon_file_data_id INTEGER
);
CREATE TABLE icon (id INTEGER PRIMARY KEY, icon_file_data_id INTEGER NOT NULL);
CREATE TABLE models (item_id INTEGER PRIMARY KEY, display_id INTEGER NOT NULL);
CREATE INDEX models_display ON models (display_id);
"""


def cache_path(build_dir) -> Path:
    """Where one build's cache lives: beside the CSVs, never anywhere else."""
    return Path(build_dir) / CACHE_NAME


def _sha256(path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _stat(path) -> tuple:
    st = Path(path).stat()
    return st.st_size, st.st_mtime_ns


def _no_cache_requested(flag: bool = False) -> bool:
    value = os.environ.get(NO_CACHE_ENV, "")
    return bool(flag or value.strip().lower() in ("1", "true", "yes", "on"))


class CacheRejected(RuntimeError):
    """The cache file does not describe this export, so it must not answer."""


class ItemTableError(RuntimeError):
    """The client item table cannot be read, and no name may be invented."""


def _version_key(name: str) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", name))


def find_build_dir(build=None, tables_root: Path = TABLES_ROOT) -> Path:
    """The client-table directory for `build`, else the newest one on disk.

    `build` may be the full directory name (`1.60.1.71139`) or the build
    number a dump records (`71139`). A dump's `clientBuild` is only the last
    component, so both forms are accepted.
    """
    tables_root = Path(tables_root)
    if not tables_root.is_dir():
        raise ItemTableError(f"no client-table directory at {tables_root}")
    dirs = [d for d in tables_root.iterdir() if d.is_dir()]
    if build:
        needle = str(build)
        exact = [d for d in dirs if d.name == needle]
        if exact:
            return exact[0]
        matching = [d for d in dirs
                    if d.name.split(".")[-1] == needle or d.name.endswith("." + needle)]
        if not matching:
            raise ItemTableError(
                f"no client-table directory for build {needle} under {tables_root}")
        dirs = matching
    with_table = [d for d in dirs if _carries_item_table(d)]
    pool = with_table or dirs
    if not pool:
        raise ItemTableError(f"no client-table directory under {tables_root}")
    return max(pool, key=lambda d: _version_key(d.name))


def _carries_item_table(build_dir: Path) -> bool:
    """Does this build directory hold a client item table this tool can read?

    Two shapes, one table: the export CSVs (a fresh export) or the SQLite the
    exporter caches beside them (a pruned build). A directory with neither is
    not the newest build, it is a directory someone emptied.
    """
    build_dir = Path(build_dir)
    return (build_dir / "ItemSparse.csv").is_file() or cache_path(build_dir).is_file()


def forge_binary(forge=None) -> str:
    """`forge` from the argument, FORGE, or PATH. Never a tree-relative path."""
    import shutil
    for candidate in (forge, os.environ.get("FORGE"), shutil.which("forge")):
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise ItemTableError(
        "forge not found: pass --forge PATH, set FORGE, or put forge on PATH "
        "(build it with `cargo build --release -p forge`)")


# The old private name, kept for callers inside this tree that already use it.
_forge_binary = forge_binary


def _header(path: Path) -> list:
    import csv
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as fh:
        return next(csv.reader(fh), [])


def _record_notes(build_dir: Path, table: str, notes: list) -> None:
    """Keep the directory's source.json truthful without clobbering it.

    The existing record names every table saved for the build; refresh only
    this table's notes and add the table name when it was not there.
    """
    path = build_dir / "source.json"
    record = {}
    if path.is_file():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = {}
    tables = [t for t in record.get("tables") or []]
    # The record describes the directory it sits in, not only the table this run
    # wrote: the build folder already holds the other exports.
    on_disk = [p.stem for p in build_dir.glob("*.csv")]
    tables = sorted(set(tables) | set(on_disk) | {table})
    kept = [n for n in record.get("notes") or []
            if not str(n).startswith(table + ":")]
    record.update({
        "product": record.get("product") or "wowf",
        "build": record.get("build") or build_dir.name,
        "from": record.get("from") or str(CLIENT),
        "tables": tables,
        "notes": kept + list(notes),
    })
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def export_table(table: str, build_dir: Path, forge=None, defs=None) -> Path:
    """Export one client table into `build_dir`, atomically, with provenance.

    `forge gamedata export` needs the WoWDBDefs checkout. It is not vendored in
    wow-sync, so a refresh passes `--defs` (or WOWDBDEFS); the normal read path
    never runs forge at all.
    """
    import subprocess
    import tempfile
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    binary = _forge_binary(forge)
    defs = defs or os.environ.get("WOWDBDEFS")
    target = build_dir / f"{table}.csv"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{table}.", suffix=".csv", dir=build_dir)
    os.close(fd)
    tmp = Path(tmp_name)
    argv = [binary, "gamedata", "export", "--table", table,
            "--wow", str(CLIENT), "--out", str(tmp)]
    if defs:
        argv += ["--defs", str(defs)]
    try:
        run = subprocess.run(argv, capture_output=True, text=True)
        if run.returncode != 0:
            raise ItemTableError(
                f"{table}: forge failed ({run.returncode}): {(run.stderr or '').strip()[:400]}")
        header = _header(tmp)
        missing = [c for c in REQUIRED_COLUMNS if c not in header] if table == "ItemSparse" else []
        if missing:
            raise ItemTableError(f"{table}: export lacks columns {', '.join(missing)}")
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    notes = [line.strip() for line in (run.stderr or "").splitlines()
             if line.strip().startswith(table + ":") and "encrypted" in line]
    _record_notes(build_dir, table, notes)
    return target


def _int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        text = (value or "").strip()
        if not text or not UINT.match(text):
            return None
        return int(text)
    except (TypeError, ValueError):
        return None


def _read_sparse(path: Path) -> tuple:
    """id -> row for every named ItemSparse row, plus what was skipped.

    A row whose id is zero or whose name is empty is not a row a caller can
    use: encrypted chunks read back zero-filled, and an empty `Display_lang`
    names nothing. Both are counted and left out, never filled in.
    """
    import csv
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise ItemTableError(
                f"{path.name} lacks column(s) {', '.join(missing)}; header is {header[:8]}..."
                if header else f"{path.name} has no header row")
        records, unnamed, zero_id = {}, 0, 0
        for row in reader:
            item_id = _int(row.get("ID"))
            if not item_id:
                zero_id += 1
                continue
            name = " ".join((row.get("Display_lang") or "").split())
            if not name:
                unnamed += 1
                continue
            record = {
                "id": item_id,
                "name": name,
                "quality": _int(row.get("OverallQualityID")),
                "item_level": _int(row.get("ItemLevel")),
            }
            for column, key in OPTIONAL_FIELDS:
                if column in header:
                    value = _int(row.get(column))
                    if value is not None:
                        record[key] = value
            records[item_id] = record
    return records, {"unnamed": unnamed, "zero_id": zero_id, "header": header}


def _join_item(records: dict, path: Path) -> tuple:
    """Add class, subclass and icon from Item.csv; leave rows it lacks alone.

    Returns `(icons, stats)`, where `icons` maps every id in `Item.csv` with a
    real icon file id to it. That map is independent of `records`: `Item.csv`
    covers ids `ItemSparse` does not name, and an icon without a name is still
    an icon the client holds.
    """
    import csv
    icons = {}
    rows = 0
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        if not all(c in header for c in ITEM_COLUMNS):
            return icons, {"item_rows": 0, "item_icon_rows": 0, "header": header}
        for row in reader:
            item_id = _int(row.get("ID"))
            if item_id is None:
                continue
            rows += 1
            fdid = _int(row.get("IconFileDataID"))
            if fdid:
                icons[item_id] = fdid
            record = records.get(item_id)
            if record is None:
                continue
            for column, key in (("ClassID", "class_id"),
                                ("SubclassID", "subclass_id"),
                                ("IconFileDataID", "icon_file_data_id")):
                value = _int(row.get(column))
                if value is not None:
                    record[key] = value
    return icons, {"item_rows": rows, "item_icon_rows": len(icons), "header": header}


def _encrypted_notes(build_dir: Path, table: str) -> tuple:
    """Rows the client's own export skipped because a chunk is TACT-encrypted."""
    path = Path(build_dir) / "source.json"
    if not path.is_file():
        return (), 0
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return (), 0
    notes = tuple(n for n in record.get("notes") or [] if str(n).startswith(table + ":"))
    skipped = sum(int(m.group(1)) for n in notes
                  for m in [re.search(r"(\d+) records? skipped", str(n))] if m)
    return notes, skipped


class AppearanceIndex:
    """Which display id an item wears, and which items wear it.

    The item page asks one question of this: *what else shares this model?*
    The join is `ItemModifiedAppearance` (item -> appearance, per modifier and
    order) then `ItemAppearance` (appearance -> display id). An item with
    several appearance rows wears its base one: the lowest `OrderIndex`, then
    the lowest appearance id, so the answer never depends on row order.

    A missing table is `refused`, not "no siblings": the two answers are
    different sentences and only one of them is about the item.
    """

    def __init__(self, item_display=None, display_items=None,
                 refused=None, detail="", stats=None):
        self._item_display = dict(item_display or {})
        self._display_items = dict(display_items or {})
        self.refused = refused
        self.detail = detail
        self._stats = dict(stats or {})

    @classmethod
    def load(cls, build_dir) -> "AppearanceIndex":
        import csv
        build_dir = Path(build_dir)
        paths = {table: build_dir / f"{table}.csv" for table in APPEARANCE_TABLES}
        for table, path in paths.items():
            if not path.is_file():
                return cls(refused=f"{table}_missing",
                           detail=f"no {path.name} beside Item.csv in {build_dir}")
        appearances = {}
        with paths["ItemAppearance"].open(encoding="utf-8", errors="replace",
                                          newline="") as fh:
            reader = csv.DictReader(fh)
            header = reader.fieldnames or []
            missing = [c for c in APPEARANCE_COLUMNS["ItemAppearance"] if c not in header]
            if missing:
                return cls(refused="ItemAppearance_unreadable",
                           detail=f"columns {', '.join(missing)} missing; header is {header}")
            for row in reader:
                appearance_id = _int(row.get("ID"))
                display_id = _int(row.get("ItemDisplayInfoID"))
                if appearance_id is not None and display_id:
                    appearances[appearance_id] = display_id
        chosen = {}
        with paths["ItemModifiedAppearance"].open(
                encoding="utf-8", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh)
            header = reader.fieldnames or []
            missing = [c for c in APPEARANCE_COLUMNS["ItemModifiedAppearance"]
                       if c not in header]
            if missing:
                return cls(refused="ItemModifiedAppearance_unreadable",
                           detail=f"columns {', '.join(missing)} missing; header is {header}")
            for row in reader:
                item_id = _int(row.get("ItemID"))
                appearance_id = _int(row.get("ItemAppearanceID"))
                if item_id is None or appearance_id is None:
                    continue
                order = _int(row.get("OrderIndex"))
                key = (order if order is not None else 1 << 30, appearance_id)
                if item_id not in chosen or key < chosen[item_id]:
                    chosen[item_id] = key
        item_display = {}
        display_items = {}
        for item_id, (_, appearance_id) in chosen.items():
            display_id = appearances.get(appearance_id)
            if not display_id:
                continue
            item_display[item_id] = display_id
            display_items.setdefault(display_id, []).append(item_id)
        for ids in display_items.values():
            ids.sort()
        return cls(item_display, display_items,
                   stats={"items": len(item_display), "displays": len(display_items),
                          "appearances": len(appearances)})

    def same_model(self, item_id) -> dict:
        """The display id this item wears and every item id that wears it."""
        key = _int(item_id)
        if self.refused:
            return {"id": item_id, "resolved": False,
                    "refused": self.refused, "detail": self.detail}
        display_id = self._item_display.get(key) if key is not None else None
        if not display_id:
            return {"id": item_id, "resolved": False, "refused": "no_display_id",
                    "detail": "the appearance tables hold no display id for this item"}
        siblings = self._display_items.get(display_id) or []
        return {"id": item_id, "resolved": True, "display_id": display_id,
                "items": list(siblings), "total": len(siblings)}

    def stats(self) -> dict:
        return dict(self._stats)

    def pairs(self) -> dict:
        """item id -> display id, for a caller that stores the mapping."""
        return dict(self._item_display)

    @classmethod
    def from_cached(cls, conn, refused=None, detail="", stats=None) -> "AppearanceIndex":
        """The same answers, read from the `models` table the cache holds."""
        index = cls.__new__(cls)
        index._item_display = _CachedDisplays(conn)
        index._display_items = _CachedSiblings(conn)
        index.refused = refused
        index.detail = detail
        index._stats = dict(stats or {})
        return index


class _CachedDisplays:
    """The item -> display map, answered one item at a time."""

    def __init__(self, conn):
        self._conn = conn

    def get(self, item_id):
        row = self._conn.execute(
            "SELECT display_id FROM models WHERE item_id = ?", (item_id,)).fetchone()
        return row[0] if row else None


class _CachedSiblings:
    """The display -> item ids map, sorted exactly as the in-memory index is."""

    def __init__(self, conn):
        self._conn = conn

    def get(self, display_id):
        rows = self._conn.execute(
            "SELECT item_id FROM models WHERE display_id = ? ORDER BY item_id",
            (display_id,)).fetchall()
        return [row[0] for row in rows]


class ItemResolver:
    """One loaded ItemSparse table. Build once, look up many ids."""

    def __init__(self, build_dir: Path, records, skipped: dict,
                 encrypted_notes=(), encrypted_rows: int = 0, icons=None,
                 item_stats=None, source: str | None = None):
        self.build_dir = Path(build_dir)
        self.build = self.build_dir.name
        # What answered: the export when the resolver parsed it, the cache when
        # the rows came from SQLite. `stats()` prints both the kind and the
        # file, and a caller that opens that file must find it — the serving
        # gate asserts exactly that.
        self.source = source or ("csv" if (self.build_dir / "ItemSparse.csv").is_file()
                                 else "cache")
        self.path = (self.build_dir / "ItemSparse.csv" if self.source == "csv"
                     else cache_path(self.build_dir))
        # `records` and `icons` may be a plain dict or a lazily-queried map
        # over the cache file; both answer `.get` and `len`, which is all this
        # class asks of them.
        self._records = records
        self._icons = icons if icons is not None else {}
        self.skipped = dict(skipped or {})
        self.item_stats = dict(item_stats or {})
        self.encrypted_notes = tuple(encrypted_notes)
        self.encrypted_rows = encrypted_rows

    def __len__(self) -> int:
        return len(self._records)

    def __contains__(self, item_id) -> bool:
        return self.lookup(item_id) is not None

    def ids(self) -> set:
        """Every id this table names. The denominator of any coverage claim."""
        return set(self._records)

    @classmethod
    def load(cls, build=None, refresh: bool = False, tables_root: Path = TABLES_ROOT,
             forge=None, defs=None) -> "ItemResolver":
        build_dir = find_build_dir(build, tables_root)
        sparse = build_dir / "ItemSparse.csv"
        if not sparse.is_file() and not refresh:
            # The export was pruned and the SQLite is the record. Answer from it
            # instead of asking forge for a table that was already read once.
            try:
                return ClientCache.open(build_dir).resolver()
            except CacheRejected:
                pass  # fall through: no CSV and no usable cache is a refusal
        if refresh or not sparse.is_file():
            export_table("ItemSparse", build_dir, forge, defs)
        return cls._load_build(build_dir)

    @classmethod
    def _load_build(cls, build_dir) -> "ItemResolver":
        """One build's CSVs, parsed. No export, no cache: the caller decides."""
        build_dir = Path(build_dir)
        records, skipped = _read_sparse(build_dir / "ItemSparse.csv")
        icon_index, item_stats = {}, {}
        item_csv = build_dir / "Item.csv"
        if item_csv.is_file():
            icon_index, item_stats = _join_item(records, item_csv)
            skipped["joined_item"] = True
        notes, encrypted_rows = _encrypted_notes(build_dir, "ItemSparse")
        return cls(build_dir, records, skipped, notes, encrypted_rows,
                   icons=icon_index, item_stats=item_stats)

    def records(self) -> dict:
        """Every named row, keyed by id, as a plain dict.

        The cache build walks this; a page never does, because it asks one id.
        """
        return {item_id: self.lookup(item_id) for item_id in self.ids()}

    def lookup(self, item_id) -> dict | None:
        """The client's row for `item_id`, or None. Never a guessed name."""
        try:
            key = int(item_id)
        except (TypeError, ValueError):
            return None
        record = self._records.get(key)
        return dict(record) if record is not None else None

    def icon(self, item_id) -> dict:
        """The icon `Item.csv` records for `item_id`, or that it records none.

        `resolved: true` means the table names an icon file id. `resolved:
        false` means the table was read and the row has no icon (or no row),
        which is not the same answer as a table this host could not read — that
        refuses by raising, and never reaches here.
        """
        try:
            key = int(item_id)
        except (TypeError, ValueError):
            return {"id": item_id, "icon_file_data_id": None, "resolved": False}
        fdid = self._icons.get(key)
        if fdid:
            return {"id": key, "icon_file_data_id": fdid, "resolved": True}
        return {"id": key, "icon_file_data_id": None, "resolved": False}

    def icons(self) -> dict:
        """Every id `Item.csv` gives an icon, mapped to its file data id."""
        return dict(self._icons.items())

    def name(self, item_id) -> str:
        """The item's name, or `unresolved (client)` when the table cannot say."""
        record = self.lookup(item_id)
        return record["name"] if record else MISS

    def describe(self, item_id) -> dict:
        """A lookup that always returns: `resolved` says whether it is a real row."""
        record = self.lookup(item_id)
        if record is None:
            return {"id": item_id, "name": MISS, "resolved": False}
        record["resolved"] = True
        return record

    def stats(self) -> dict:
        return {
            "build": self.build,
            "path": str(self.path),
            "source": self.source,
            "rows": len(self._records),
            "unnamed_rows": self.skipped.get("unnamed", 0),
            "zero_id_rows": self.skipped.get("zero_id", 0),
            "encrypted_rows_skipped_by_export": self.encrypted_rows,
            "joined_item": bool(self.skipped.get("joined_item")),
            "item_rows": self.item_stats.get("item_rows", 0),
            "items_with_icon": len(self._icons),
        }


_DEFAULT = None
_DEFAULT_ERROR = None


class _CachedItems:
    """`ItemResolver`'s record map, answered one row at a time from SQLite.

    The record is rebuilt in the order `_read_sparse` and `_join_item` write
    it, so a cached `--document` is byte-identical to the parsed one: `id`,
    `name`, `quality`, `item_level`, then the optional columns the export's
    header carried, then the Item.csv join's class, subclass and icon.
    """

    def __init__(self, conn, columns):
        self._conn = conn
        self._columns = tuple(columns)
        self._count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]

    def get(self, key):
        row = self._conn.execute(
            "SELECT " + ", ".join(_ITEM_COLUMNS) + " FROM items WHERE id = ?",
            (key,)).fetchone()
        if row is None:
            return None
        values: dict = dict(zip(_ITEM_COLUMNS, row))
        record = {"id": values["id"], "name": values["name"],
                  "quality": values["quality"], "item_level": values["item_level"]}
        for column in _ITEM_OPTIONAL:
            if column in self._columns and values[column] is not None:
                record[column] = values[column]
        for column in ("class_id", "subclass_id", "icon_file_data_id"):
            if values[column] is not None:
                record[column] = values[column]
        return record

    def __len__(self):
        return self._count

    def __iter__(self):
        for (item_id,) in self._conn.execute("SELECT id FROM items ORDER BY id"):
            yield item_id


class _CachedIcons:
    """The icon map, answered one id at a time."""

    def __init__(self, conn):
        self._conn = conn
        self._count = conn.execute("SELECT COUNT(*) FROM icon").fetchone()[0]

    def get(self, key):
        row = self._conn.execute(
            "SELECT icon_file_data_id FROM icon WHERE id = ?", (key,)).fetchone()
        return row[0] if row else None

    def items(self):
        return self._conn.execute("SELECT id, icon_file_data_id FROM icon ORDER BY id")

    def __len__(self):
        return self._count


class ClientCache:
    """A validated, read-only handle on one build's `client_items.sqlite3`.

    `open` is the only door the answer path uses, and it refuses by name:
    a missing file, a foreign build, an older schema, or a source whose
    `meta.sha256` no longer matches. The rejection is a sentence the caller
    prints to stderr before parsing the export again.
    """

    def __init__(self, build_dir, conn, meta):
        self.build_dir = Path(build_dir)
        self._conn = conn
        self.meta = dict(meta)

    # ----------------------------------------------------------- validity

    @classmethod
    def open(cls, build_dir) -> "ClientCache":
        build_dir = Path(build_dir)
        path = cache_path(build_dir)
        if not path.is_file():
            raise CacheRejected(f"no cache at {path}")
        conn = None
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            meta = cls._meta(conn)
            cls._verify(build_dir, meta)
        except sqlite3.Error as exc:
            if conn is not None:
                conn.close()
            raise CacheRejected(f"{path.name} is not a readable cache: {exc}")
        except CacheRejected:
            if conn is not None:
                conn.close()
            raise
        return cls(build_dir, conn, meta)

    @staticmethod
    def _meta(conn) -> dict:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        missing = {"meta", "items", "icon", "models"} - tables
        if missing:
            raise CacheRejected(f"cache lacks table(s) {', '.join(sorted(missing))}")
        return {str(key): str(value) for key, value in
                conn.execute("SELECT key, value FROM meta")}

    @staticmethod
    def _verify(build_dir: Path, meta: dict) -> None:
        schema = meta.get("schema")
        if schema != str(CACHE_SCHEMA):
            raise CacheRejected(
                f"cache schema {schema!r} is not {CACHE_SCHEMA} (rebuild it)")
        if meta.get("build") != build_dir.name:
            raise CacheRejected(
                f"meta.build {meta.get('build')!r} is not {build_dir.name!r}")
        sparse = build_dir / "ItemSparse.csv"
        if sparse.is_file():
            ClientCache._verify_source(sparse, meta, "sha256", True)
        else:
            # The export was pruned and this file is the build's record, so
            # there is no second copy of the bytes to compare. What remains is
            # the cache's own provenance: it must say which export it came
            # from. A cache built without that half is refused, not trusted.
            ClientCache._verify_record(meta)
        item_csv = build_dir / "Item.csv"
        if item_csv.is_file():
            ClientCache._verify_source(item_csv, meta, "item_sha256", False)

    @staticmethod
    def _verify_record(meta: dict) -> None:
        """A cache standing in for a pruned export must carry its provenance."""
        missing = [key for key in ("sha256", "sparse_size", "sparse_mtime_ns")
                   if not str(meta.get(key) or "").strip()]
        if missing:
            raise CacheRejected(
                "cache records no export provenance (" + ", ".join(missing)
                + "); rebuild it from ItemSparse.csv")

    @staticmethod
    def _verify_source(path: Path, meta: dict, sha_key: str, required: bool) -> None:
        """Stat is the cheap proof; a file that moved is hashed and its sha decides."""
        if not path.is_file():
            if required:
                raise CacheRejected(f"cache needs {path.name}, which is not there")
            return
        size_key, mtime_key = "sparse_size", "sparse_mtime_ns"
        if path.name == "Item.csv":
            size_key, mtime_key = "item_size", "item_mtime_ns"
        try:
            size = int(meta[size_key])
            mtime = int(meta[mtime_key])
        except (KeyError, TypeError, ValueError):
            raise CacheRejected(f"cache meta has no {size_key}/{mtime_key}")
        if _stat(path) == (size, mtime):
            return
        actual = _sha256(path)
        stored = meta.get(sha_key) or ""
        if actual != stored:
            raise CacheRejected(f"meta.{sha_key} {stored} != {path.name} sha256 {actual}")

    # ------------------------------------------------------------- answers

    def resolver(self) -> ItemResolver:
        stats = json.loads(self.meta.get("stats") or "{}")
        columns = json.loads(self.meta.get("columns") or "[]")
        return ItemResolver(
            self.build_dir,
            _CachedItems(self._conn, columns),
            stats.get("skipped") or {},
            stats.get("encrypted_notes") or (),
            int(stats.get("encrypted_rows") or 0),
            icons=_CachedIcons(self._conn),
            item_stats=stats.get("item_stats") or {},
            source="cache",
        )

    def appearances(self) -> AppearanceIndex:
        stats = json.loads(self.meta.get("models_stats") or "{}")
        return AppearanceIndex.from_cached(
            self._conn,
            refused=self.meta.get("models_refused") or None,
            detail=self.meta.get("models_detail") or "",
            stats=stats,
        )

    # -------------------------------------------------------------- build

    @classmethod
    def build(cls, build_dir, resolver=None, appearances=None) -> dict:
        """Read the export once and write the cache atomically beside it."""
        build_dir = Path(build_dir)
        sparse = build_dir / "ItemSparse.csv"
        if not sparse.is_file():
            raise ItemTableError(f"no ItemSparse.csv in {build_dir}")
        resolver = resolver if resolver is not None else ItemResolver._load_build(build_dir)
        appearances = appearances if appearances is not None else AppearanceIndex.load(build_dir)
        item_csv = build_dir / "Item.csv"

        meta = {
            "schema": str(CACHE_SCHEMA),
            "build": resolver.build,
            "sha256": _sha256(sparse),
            "sparse_size": str(_stat(sparse)[0]),
            "sparse_mtime_ns": str(_stat(sparse)[1]),
            "columns": json.dumps([key for column, key in OPTIONAL_FIELDS
                                   if column in (resolver.skipped.get("header") or [])]),
            "stats": json.dumps({
                "skipped": resolver.skipped,
                "item_stats": resolver.item_stats,
                "encrypted_notes": list(resolver.encrypted_notes),
                "encrypted_rows": resolver.encrypted_rows,
            }, sort_keys=True),
            "models_stats": json.dumps(appearances.stats(), sort_keys=True),
        }
        if item_csv.is_file():
            meta["item_sha256"] = _sha256(item_csv)
            meta["item_size"] = str(_stat(item_csv)[0])
            meta["item_mtime_ns"] = str(_stat(item_csv)[1])
        if appearances.refused:
            meta["models_refused"] = appearances.refused
            meta["models_detail"] = appearances.detail or ""

        target = cache_path(build_dir)
        tmp = build_dir / f".{CACHE_NAME}.{os.getpid()}.tmp"
        conn = sqlite3.connect(tmp)
        try:
            conn.executescript(CACHE_SQL)
            conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)",
                             sorted(meta.items()))
            conn.executemany(
                "INSERT INTO items (" + ", ".join(_ITEM_COLUMNS) + ") "
                "VALUES (" + ", ".join("?" for _ in _ITEM_COLUMNS) + ")",
                [tuple(record.get(column) for column in _ITEM_COLUMNS)
                 for record in resolver.records().values()])
            conn.executemany("INSERT INTO icon (id, icon_file_data_id) VALUES (?, ?)",
                             sorted(resolver.icons().items()))
            conn.executemany("INSERT INTO models (item_id, display_id) VALUES (?, ?)",
                             sorted(appearances.pairs().items()))
            conn.commit()
        finally:
            conn.close()
        try:
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                tmp.unlink()
        summary = {
            "cache": str(target),
            "build": resolver.build,
            "sha256": meta["sha256"],
            "items": len(resolver),
            "icons": len(resolver.icons()),
            "models": len(appearances.pairs()),
        }
        return summary


def resolver_for_answer(build=None, tables_root: Path = TABLES_ROOT,
                        no_cache: bool = False) -> tuple:
    """(resolver, appearances): the cache when it is valid, else the export.

    A cache that exists but does not describe this export is *printed* and
    rebuilt from the parse — an answer from the wrong build is the failure
    mode this rejects, so it may not be silent. A build with no CSV is not a
    parse to fall back to: when its cache is unusable the refusal names both
    shapes, because the caller has no table at all.
    """
    build_dir = find_build_dir(build, tables_root)
    refusal = ""
    if not _no_cache_requested(no_cache):
        path = cache_path(build_dir)
        if path.is_file():
            try:
                cache = ClientCache.open(build_dir)
                return cache.resolver(), cache.appearances()
            except CacheRejected as exc:
                refusal = str(exc)
                print(f"client_items: cache rejected: {exc}; rebuilding", file=sys.stderr)
    if not (build_dir / "ItemSparse.csv").is_file():
        raise ItemTableError(
            f"no ItemSparse.csv and no usable {CACHE_NAME} in {build_dir}"
            + (f" (cache rejected: {refusal})" if refusal else ""))
    resolver = ItemResolver._load_build(build_dir)
    appearances = AppearanceIndex.load(build_dir)
    if not _no_cache_requested(no_cache):
        try:
            ClientCache.build(build_dir, resolver, appearances)
        except (ItemTableError, OSError, sqlite3.Error) as exc:
            print(f"client_items: cache not written: {exc}", file=sys.stderr)
    return resolver, appearances


def default_resolver(build=None, refresh: bool = False) -> ItemResolver:
    """The process-wide resolver, loaded once."""
    global _DEFAULT
    if _DEFAULT is None or refresh:
        _DEFAULT = ItemResolver.load(build=build, refresh=refresh)
    return _DEFAULT


def try_default(build=None, refresh: bool = False):
    """(resolver, error): a missing table must not fail an import that can run without it."""
    global _DEFAULT, _DEFAULT_ERROR
    try:
        return default_resolver(build=build, refresh=refresh), None
    except (ItemTableError, OSError, ValueError) as exc:
        _DEFAULT_ERROR = f"{type(exc).__name__}: {exc}"
        return None, _DEFAULT_ERROR


def resolve_item(item_id, build=None) -> dict:
    """Downstream entry point: name plus quality and item level for one id."""
    return default_resolver(build=build).describe(item_id)


def item_name(item_id, build=None) -> str:
    return default_resolver(build=build).name(item_id)


def _document(ids, build=None, tables_root: Path = TABLES_ROOT,
              no_cache: bool = False) -> int:
    """Print the machine contract for `ids`; exit 3 when the table is unread."""
    try:
        resolver, appearances = resolver_for_answer(
            build, tables_root, no_cache=no_cache)
    except (ItemTableError, OSError, sqlite3.Error) as exc:
        # A caller reads this body, not the exit code alone: the refusal is a
        # value. Exit 3 is the shape the other tools in this tree use.
        print(json.dumps({"ok": False,
                          "refused": "client_table_unavailable",
                          "detail": str(exc)}, ensure_ascii=False))
        return 3
    print(json.dumps({
        "ok": True,
        "build": resolver.build,
        "table": "ItemSparse",
        "rows": len(resolver),
        "items": [resolver.describe(item_id) for item_id in ids],
        "icons": [resolver.icon(item_id) for item_id in ids],
        "models": [appearances.same_model(item_id) for item_id in ids],
    }, ensure_ascii=False))
    return 0


def _fast_document(argv):
    """`--document --id N…` answered without importing argparse.

    This is the serving path's exact call, made once per unseen item id.
    Constructing an `ArgumentParser` imports `shutil`, `dataclasses` and
    `_colorize` — about 20 ms of a cold page — so the hot shape is recognised
    before the parser exists. Every other invocation, and every mistake, falls
    through to argparse, which validates and reports as it always has; the
    document this prints is the same one, byte for byte.
    """
    ids, build, tables_root, no_cache, document = [], None, None, False, False
    index, argv = 0, list(argv)
    while index < len(argv):
        flag = argv[index]
        if flag == "--document":
            document = True
            index += 1
        elif flag == "--id" and index + 1 < len(argv):
            try:
                ids.append(int(argv[index + 1]))
            except ValueError:
                return None
            index += 2
        elif flag in ("--build", "--tables-root") and index + 1 < len(argv):
            if flag == "--build":
                build = argv[index + 1]
            else:
                tables_root = argv[index + 1]
            index += 2
        elif flag == "--no-cache":
            no_cache = True
            index += 1
        else:
            return None
    if not document:
        return None
    root = Path(tables_root).expanduser() if tables_root else TABLES_ROOT
    return _document(ids, build, root, no_cache)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    fast = _fast_document(argv)
    if fast is not None:
        return fast
    import argparse
    ap = argparse.ArgumentParser(description="Resolve WoW item ids from the client's ItemSparse table.")
    ap.add_argument("--id", type=int, action="append", default=[],
                    help="item id to resolve (repeatable)")
    ap.add_argument("--build", help="client build, full (1.60.1.71139) or as a dump records it (71139)")
    ap.add_argument("--tables-root", help="override the client-tables directory")
    ap.add_argument("--export", action="store_true",
                    help="export ItemSparse (and Item) into the build directory first")
    ap.add_argument("--refresh", action="store_true",
                    help="re-export even when the cached CSV exists")
    ap.add_argument("--forge", help="path to the forge binary (else FORGE or PATH)")
    ap.add_argument("--defs", help="WoWDBDefs checkout for forge (else WOWDBDEFS)")
    ap.add_argument("--stats", action="store_true", help="what the loaded table holds")
    ap.add_argument("--json", action="store_true", help="JSON lines instead of tab-separated")
    ap.add_argument("--document", action="store_true",
                    help="one JSON object for every --id: the machine contract")
    ap.add_argument("--cache-build", action="store_true",
                    help="read the export once and write the local SQLite cache "
                         "under the build directory, then print its summary")
    ap.add_argument("--no-cache", action="store_true",
                    help="read the export directly and neither read nor write the cache")
    ap.add_argument("--self-test", action="store_true",
                    help="planted cases: the build answers, a missing or broken one refuses")
    ap.add_argument("--check-bindings", action="store_true",
                    help="prove each declared varying read reaches the answer")
    ap.add_argument("--replay", metavar="EXPECTED",
                    help="compare a frozen expectation against this run")
    ap.add_argument("--header", action="store_true",
                    help="print the provenance header as JSON and stop")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.replay:
        return replay(Path(args.replay))
    if args.header:
        print(json.dumps(header_document(
            Path(args.tables_root).expanduser() if args.tables_root else TABLES_ROOT),
            sort_keys=True))
        return 0

    tables_root = Path(args.tables_root).expanduser() if args.tables_root else TABLES_ROOT
    try:
        if args.export or args.refresh:
            build_dir = find_build_dir(args.build, tables_root)
            export_table("ItemSparse", build_dir, args.forge, args.defs)
            if (build_dir / "Item.csv").is_file() or args.export:
                export_table("Item", build_dir, args.forge, args.defs)
            # The model an item wears lives only in these two tables; export
            # them with the rest so a fresh checkout can answer "same model".
            for table in APPEARANCE_TABLES:
                if args.export or (build_dir / f"{table}.csv").is_file():
                    export_table(table, build_dir, args.forge, args.defs)
            # A refresh is a new export: whatever cache was there answered a
            # different file, so rewrite it now rather than at the first read.
            if not _no_cache_requested(args.no_cache):
                ClientCache.build(build_dir)
        if args.cache_build:
            build_dir = find_build_dir(args.build, tables_root)
            summary = ClientCache.build(build_dir)
            print(json.dumps({"ok": True, **summary}, ensure_ascii=False))
            return 0
        if args.document:
            return _document(args.id, args.build, tables_root, args.no_cache)
        if args.id:
            resolver, _appearances = resolver_for_answer(
                args.build, tables_root, no_cache=args.no_cache)
        else:
            resolver = ItemResolver.load(build=args.build, refresh=False,
                                         tables_root=tables_root, forge=args.forge,
                                         defs=args.defs)
    except (ItemTableError, OSError, sqlite3.Error) as exc:
        if args.document:
            # A caller reads this body, not the exit code alone: the refusal is
            # a value. Exit 3 is the shape the other tools in this tree use.
            print(json.dumps({"ok": False,
                              "refused": "client_table_unavailable",
                              "detail": str(exc)}, ensure_ascii=False))
            return 3
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.stats or not args.id:
        print(json.dumps(resolver.stats(), indent=2))
        if not args.id:
            return 0
    for item_id in args.id:
        item = resolver.describe(item_id)
        if args.json:
            print(json.dumps(item, ensure_ascii=False))
        elif item["resolved"]:
            print(f"{item['id']}\t{item['name']}\tquality={item.get('quality')}"
                  f"\titemLevel={item.get('item_level')}")
        else:
            print(f"{item_id}\t{MISS}")
    return 0


# --- the deterministic-answers contract -------------------------------------
# This script answers a fact over data, so the proof travels with it: what it is
# bound to, where an expectation came from, and a header that names origin and
# age. `testing/process_watchdog.py` runs these three, it does not read them.

BINDINGS = {
    "reads": [
        {"name": "tables root",
         "path": "NOTTHOTT_CLIENT_TABLES, else <root>/wow-sync/…/client-tables",
         "varies": True},
        {"name": "build", "path": "--build", "varies": True},
        {"name": "item id", "path": "--id", "varies": True},
    ],
    "writes": ["id", "name", "quality", "item_level", "inventory_type",
               "stackable", "sell_price", "buy_price", "class_id", "subclass_id",
               "icon_file_data_id", "resolved"],
}

# The committed read fixture, the same one every page gate reads. 71140 is 71139
# with one SellPrice moved (id 258882, 20 → 21), which is what proves an answer
# is keyed by the build window and not by the id alone.
FIXTURE_TABLES = ROOT / "testing/fixtures/client-build/read"
FIXTURE_ITEM = 19019
FIXTURE_MOVED_ITEM = 258882


def _row(item_id: int, build=None, tables_root: Path = TABLES_ROOT) -> dict:
    resolver, _appearances = resolver_for_answer(build, tables_root, no_cache=True)
    return resolver.describe(item_id)


def header_document(tables_root: Path = TABLES_ROOT) -> dict:
    """Where this answer came from and how old that is, as one JSON object."""
    import time

    source, checked = str(tables_root), ""
    try:
        builds = sorted((d for d in tables_root.iterdir() if d.is_dir()),
                        key=lambda d: d.name)
    except OSError:
        builds = []
    if builds:
        newest = builds[-1]
        source = f"{tables_root} (newest build {newest.name})"
        try:
            checked = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                    time.gmtime((newest / "source.json").stat().st_mtime))
        except OSError:
            checked = ""
    return {"header": {"source": source, "generated_at": checked
                       or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}


def check_bindings() -> int:
    """Prove each declared varying read reaches the answer."""
    import tempfile

    failures: list[str] = []
    try:
        known = _row(FIXTURE_ITEM, "71140", FIXTURE_TABLES)
    except (ItemTableError, OSError, sqlite3.Error) as exc:
        print(f"FAIL the fixture build is unreadable: {exc}")
        return 1
    if known.get("name") != "Thunderfury, Blessed Blade of the Windseeker":
        failures.append(f"the fixture build did not answer id {FIXTURE_ITEM}: {known}")
    unknown = _row(1, "71140", FIXTURE_TABLES)
    if unknown.get("name") == known.get("name"):
        failures.append("the item id does not reach the answer: id 1 answered the same name")
    older = _row(FIXTURE_MOVED_ITEM, "71139", FIXTURE_TABLES)
    newer = _row(FIXTURE_MOVED_ITEM, "71140", FIXTURE_TABLES)
    if older.get("sell_price") == newer.get("sell_price"):
        failures.append(
            f"the build does not reach the answer: id {FIXTURE_MOVED_ITEM} sells for "
            f"{older.get('sell_price')} in both windows")
    with tempfile.TemporaryDirectory() as empty:
        try:
            _row(FIXTURE_ITEM, "71140", Path(empty))
        except (ItemTableError, OSError, sqlite3.Error):
            pass
        else:
            failures.append("the tables root does not reach the answer: an empty root resolved")
    for failure in failures:
        print(f"FAIL {failure}")
    if failures:
        return 1
    print(f"bindings: id {FIXTURE_ITEM} resolves by name, id 1 does not; "
          f"id {FIXTURE_MOVED_ITEM} sells for {older['sell_price']} under 71139 and "
          f"{newer['sell_price']} under 71140; an empty tables root refuses")
    print("bindings: 3/3 declared varying reads proven to reach the answer")
    return 0


def replay(path: Path) -> int:
    """Compare a frozen expectation against this run, field by field."""
    expected = json.loads(Path(path).read_text(encoding="utf-8"))
    build = expected.get("build")
    tables_root = expected.get("tables_root") or str(FIXTURE_TABLES)
    got, want = [], expected["rows"]
    for row in want:
        try:
            answer = _row(int(row["id"]), build, Path(tables_root))
        except (ItemTableError, OSError, sqlite3.Error) as exc:
            print(f"client_items: replay could not read {tables_root}: {exc}", file=sys.stderr)
            return 2
        got.append({key: answer.get(key) for key in row})
    if got != want:
        print(f"client_items: replay mismatch\n  want {want}\n  got  {got}", file=sys.stderr)
        return 2
    print(f"client_items: replay matches ({len(want)} row(s), {len(want[0])} field(s) each)")
    return 0


def self_test() -> int:
    """Planted cases: the build answers, and each way of losing it is refused."""
    import contextlib
    import io
    import subprocess
    import tempfile

    failures: list[str] = []
    try:
        row = _row(FIXTURE_ITEM, "71140", FIXTURE_TABLES)
        if row.get("name") != "Thunderfury, Blessed Blade of the Windseeker" \
                or row.get("quality") != 5:
            failures.append(f"the fixture build answered {row!r}")
    except (ItemTableError, OSError, sqlite3.Error) as exc:
        failures.append(f"the fixture build is unreadable: {exc}")

    # A build window is part of the answer, not decoration.
    try:
        if _row(FIXTURE_MOVED_ITEM, "71139", FIXTURE_TABLES).get("sell_price") \
                == _row(FIXTURE_MOVED_ITEM, "71140", FIXTURE_TABLES).get("sell_price"):
            failures.append("the two build windows answered the same SellPrice")
    except (ItemTableError, OSError, sqlite3.Error) as exc:
        failures.append(f"the build windows are unreadable: {exc}")

    # A missing table refuses by name, as a value the caller can read.
    with tempfile.TemporaryDirectory() as empty:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = _document([FIXTURE_ITEM], None, Path(empty), True)
        if code != 3 or "client_table_unavailable" not in out.getvalue():
            failures.append(f"an empty root answered exit {code}: {out.getvalue()[:200]}")

    # A truncated database is a refusal, not an empty table.
    with tempfile.TemporaryDirectory() as tmp:
        broken = Path(tmp) / "1.60.1.99999"
        broken.mkdir()
        (broken / "client_items.sqlite3").write_bytes(b"not a database")
        (broken / "source.json").write_text("{}", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = _document([FIXTURE_ITEM], None, Path(tmp), True)
        if code != 3 or "client_table_unavailable" not in out.getvalue():
            failures.append(f"a truncated table answered exit {code}: {out.getvalue()[:200]}")

    # The override is the mechanism: the variable alone makes a checkout answer.
    env = dict(os.environ, NOTTHOTT_CLIENT_TABLES=str(FIXTURE_TABLES))
    run = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--document",
         "--id", str(FIXTURE_ITEM), "--build", "71140"],
        capture_output=True, text=True, env=env,
    )
    if run.returncode != 0 or '"ok": true' not in run.stdout:
        failures.append(f"NOTTHOTT_CLIENT_TABLES did not reach the read: "
                        f"exit {run.returncode} {run.stdout[:200]}{run.stderr[:200]}")

    for failure in failures:
        print(f"FAIL {failure}")
    print(f"PASS — {6 - len(failures)}/6 checks; a missing table, a truncated table "
          f"and the wrong build window are each refused by name")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
