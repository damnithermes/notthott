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

    client_items.py --id 271669 --id 258882
    client_items.py --id 271669 --document           # one JSON object
    client_items.py --stats
    client_items.py --export --refresh               # needs forge on PATH, or --forge PATH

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

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Repo root: NOTTHOTT_HOME wins, else this file's tree (scripts -> router ->
# wow-sync -> repo). Deliberately the module's own root, not a caller's
# `--root`: client tables are reference data and must stay readable in a
# state-import sandbox.
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parents[3])
TABLES_ROOT = ROOT / "wow-sync/databases/polestar/data/sources/client-tables"
CLIENT = ROOT / "wow-client"

# The label a caller must print when the client has no usable row. Never
# replace it with a name from another source: the table is the evidence.
MISS = "unresolved (client)"

# Confirmed against the 1.60.1.71139 export. ItemSparse carries no class,
# subclass or icon column in this build; those live in Item.csv and are joined
# by id when that file is present.
REQUIRED_COLUMNS = ("ID", "Display_lang", "OverallQualityID", "ItemLevel")
OPTIONAL_COLUMNS = ("InventoryType", "Stackable", "AllowableClass", "SellPrice", "BuyPrice")
ITEM_COLUMNS = ("ID", "ClassID", "SubclassID", "IconFileDataID")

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
    with_table = [d for d in dirs if (d / "ItemSparse.csv").is_file()]
    pool = with_table or dirs
    if not pool:
        raise ItemTableError(f"no client-table directory under {tables_root}")
    return max(pool, key=lambda d: _version_key(d.name))


def forge_binary(forge=None) -> str:
    """`forge` from the argument, FORGE, or PATH. Never a tree-relative path."""
    for candidate in (forge, os.environ.get("FORGE"), shutil.which("forge")):
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise ItemTableError(
        "forge not found: pass --forge PATH, set FORGE, or put forge on PATH "
        "(build it with `cargo build --release -p forge`)")


# The old private name, kept for callers inside this tree that already use it.
_forge_binary = forge_binary


def _header(path: Path) -> list:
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
            for column, key in (("InventoryType", "inventory_type"),
                                ("Stackable", "stackable"),
                                ("AllowableClass", "allowable_class"),
                                ("SellPrice", "sell_price"),
                                ("BuyPrice", "buy_price")):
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


class ItemResolver:
    """One loaded ItemSparse table. Build once, look up many ids."""

    def __init__(self, build_dir: Path, records: dict, skipped: dict,
                 encrypted_notes=(), encrypted_rows: int = 0, icons=None,
                 item_stats=None):
        self.build_dir = Path(build_dir)
        self.build = self.build_dir.name
        self.path = self.build_dir / "ItemSparse.csv"
        self._records = records
        self._icons = dict(icons or {})
        self.skipped = dict(skipped)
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
        if refresh or not sparse.is_file():
            export_table("ItemSparse", build_dir, forge, defs)
        records, skipped = _read_sparse(sparse)
        icon_index, item_stats = {}, {}
        item_csv = build_dir / "Item.csv"
        if item_csv.is_file():
            icon_index, item_stats = _join_item(records, item_csv)
            skipped["joined_item"] = True
        notes, encrypted_rows = _encrypted_notes(build_dir, "ItemSparse")
        return cls(build_dir, records, skipped, notes, encrypted_rows,
                   icons=icon_index, item_stats=item_stats)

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
        return dict(self._icons)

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


def main(argv=None) -> int:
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
    args = ap.parse_args(argv)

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
        resolver = ItemResolver.load(build=args.build, refresh=False,
                                     tables_root=tables_root, forge=args.forge,
                                     defs=args.defs)
    except (ItemTableError, OSError) as exc:
        if args.document:
            # A caller reads this body, not the exit code alone: the refusal is
            # a value. Exit 3 is the shape the other tools in this tree use.
            print(json.dumps({"ok": False,
                              "refused": "client_table_unavailable",
                              "detail": str(exc)}, ensure_ascii=False))
            return 3
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.document:
        appearances = AppearanceIndex.load(resolver.build_dir)
        print(json.dumps({
            "ok": True,
            "build": resolver.build,
            "table": "ItemSparse",
            "rows": len(resolver),
            "items": [resolver.describe(item_id) for item_id in args.id],
            "icons": [resolver.icon(item_id) for item_id in args.id],
            "models": [appearances.same_model(item_id) for item_id in args.id],
        }, ensure_ascii=False))
        return 0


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


if __name__ == "__main__":
    sys.exit(main())
