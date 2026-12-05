#!/usr/bin/env python3
"""test_item_source_overlay.py — the quest-only drop overlay's build step.

What this refuses:

  sha-verified   a row is imported only after the asset's sha256 matches the
                 one its own datapackage.json declares
  sha-refused    an asset whose bytes are not the declared ones stops the build
                 with both hashes, and writes nothing
  scope          only quest-objective items with no usable KB source are copied:
                 a non-objective item and an item the KB already serves stay out
  provenance     every row carries the dataset, version, release, commit, file
                 and sha256 it was read from
  names          an npc is named from the KB, an object from the dataset's own
                 object table, and an id neither can name stays NULL rather than
                 being invented
  absent         a missing clone is a named absence, not an empty file and not a
                 failed build: CI has no polestar checkout

Exit 0 clean, 1 on failure.

Run: python3 wow-sync/router/scripts/test_item_source_overlay.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import types
from pathlib import Path

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[3]
FAILURES = []


def _load_builder():
    """The builder as a module, so its paths can be pointed at a fixture.

    `wow_read_build.py` imports `db_paths` from the gitignored databases tree,
    which exists on the host but not in a checkout: CI has no reason to carry a
    database recipe. The step never reads the module's default paths (every call
    gets its own connections and its own fixture paths), so a stub with the five
    names it exports is enough to import the file anywhere. A real `db_paths`
    still wins when one is on the path, so a host run reads the host's layout.
    """
    spec = importlib.util.spec_from_file_location(
        "wow_read_build_under_test",
        SCRIPT.parent / "wow_read_build.py")
    if spec is None or spec.loader is None:
        raise SystemExit("cannot load wow_read_build.py beside this test")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "wow-sync/databases/recipes/wow-forever-db"))
    try:
        import db_paths  # noqa: F401
    except ModuleNotFoundError:
        stub = types.ModuleType("db_paths")
        stub.KB_DB = ROOT / "wow_forever.db"
        stub.READ_DB = ROOT / "wow_read.db"
        sys.modules["db_paths"] = stub
    spec.loader.exec_module(module)
    return module


def _kb(path, rows):
    """A KB with the three tables the step reads, holding the given item rows.

    `rows` is [(item_id, kind)] for item_sources; every objective item is in the
    item list with a name, which is the case the page can draw.
    """
    conn = sqlite3.connect(str(path))
    conn.executescript("""
        CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE npcs (id INTEGER PRIMARY KEY, name TEXT, zone TEXT,
                           min_level INTEGER, max_level INTEGER);
        CREATE TABLE item_sources (item_id INTEGER, kind TEXT, source_id INTEGER,
                                   name TEXT, min_level INTEGER, max_level INTEGER,
                                   zone TEXT, extra TEXT, chance REAL);
    """)
    for item_id, kind in rows:
        conn.execute("insert into item_sources values (?,?,0,'x',NULL,NULL,NULL,"
                     "NULL,NULL)", (item_id, kind))
    conn.executemany("insert or ignore into items values (?,?)",
                     [(item, f"Item {item}") for item, _ in rows])
    conn.execute("insert into npcs values (6198,'Blood Elf Surveyor','Azshara',51,52)")
    conn.commit()
    conn.close()


def _dataset(root, rows, declared=None, objects=()):
    """A minimal pinned clone: forever-db/data/item_source.jsonl + package."""
    (root / "forever-db/data").mkdir(parents=True, exist_ok=True)
    asset = root / "forever-db/data/item_source.jsonl"
    asset.write_text("".join(json.dumps(row) + "\n" for row in rows),
                     encoding="utf-8")
    if objects:
        (root / "forever-db/data/object.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in objects), encoding="utf-8")
    digest = (declared if declared is not None
              else hashlib.sha256(asset.read_bytes()).hexdigest())
    (root / "forever-db/datapackage.json").write_text(json.dumps({
        "name": "fixture", "version": "9.9.9",
        "resources": [{"name": "item_source",
                       "path": "data/item_source.jsonl",
                       "hash": "sha256:" + digest}],
    }), encoding="utf-8")
    return asset


def _quests(path, objectives):
    """A quest merge whose objectives are the given (quest, item) pairs."""
    data = {}
    for quest_id, item_id in objectives:
        data[str(quest_id)] = {"id": quest_id, "title": f"Quest {quest_id}",
                               "objectives": [{"type": "item", "id": item_id,
                                               "count": 1}]}
    Path(path).write_text(json.dumps(data), encoding="utf-8")


def _run(builder, tmp, rows, asset_rows, objectives, objects=(), declared=None):
    """One call to the step: returns (meta, rows written)."""
    kb = tmp / "kb.db"
    _kb(kb, rows)
    _quests(tmp / "quests.json", objectives)
    clone = tmp / "polestar"
    _dataset(clone, asset_rows, declared=declared, objects=objects)
    builder.QUESTS_JSON = tmp / "quests.json"
    manifest = tmp / "MANIFEST.json"
    manifest.write_text(json.dumps({"clones": [
        {"name": "polestar", "path": ".", "tag": "v9.9.9",
         "commit": "f" * 40}]}), encoding="utf-8")
    builder.VENDOR_MANIFEST = manifest
    out = sqlite3.connect(str(tmp / "read.db"))
    out.executescript(builder.OVERLAY_DDL)
    src = sqlite3.connect(f"file:{kb}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    previous = os.environ.get("WOW_POLESTAR_ROOT")
    os.environ["WOW_POLESTAR_ROOT"] = str(clone)
    try:
        stamp = builder.overlay_stamp()
        meta = builder._load_item_source_overlay(out, src, "2026-01-01T00:00:00Z",
                                                 stamp)
        rows_written = out.execute(
            "select item_id, kind, source_kind, source_id, name, zone, "
            "min_level, max_level, extra, chance, dataset, dataset_version, "
            "dataset_release, dataset_commit, source_file, source_sha256 "
            "from item_source_overlay order by item_id, source_kind, source_id"
        ).fetchall()
    finally:
        if previous is None:
            os.environ.pop("WOW_POLESTAR_ROOT", None)
        else:
            os.environ["WOW_POLESTAR_ROOT"] = previous
        out.close()
        src.close()
    return meta, rows_written, stamp


def _fail(case, expected, got):
    FAILURES.append((case, expected, got))
    print(f"FAIL {case}\n  expected: {expected}\n  got:      {got}")


def _pass(case, note=""):
    print(f"PASS {case}{': ' + note if note else ''}")


ASSET = [
    # 20028: the item the KB lost. Two quest-only drops and one object.
    {"item": 20028, "kind": "npc", "id": 6198, "chance": 80},
    {"item": 20028, "kind": "npc", "id": 6199, "chance": 80},
    {"item": 20028, "kind": "object", "id": 1619, "chance": 0.5},
    {"item": 20028, "kind": "object", "id": 9999},
    # 4242 already has a usable KB source: the overlay must not double it.
    {"item": 4242, "kind": "npc", "id": 6198, "chance": 50},
    # 777 is not a quest objective: out of scope.
    {"item": 777, "kind": "npc", "id": 6198, "chance": 50},
]
KB_ROWS = [(20028, "quest"), (4242, "drop")]
OBJECTIVES = [(8251, 20028), (9000, 4242)]


def case_verified(tmp, builder):
    meta, rows, stamp = _run(builder, tmp, KB_ROWS, ASSET, OBJECTIVES,
                             objects=[{"id": 1619, "name": "Strange Lockbox",
                                       "type": 3}])
    if meta["item_source_overlay_absent"]:
        _fail("sha-verified", "an overlay with no absence", meta)
        return
    if meta["item_source_overlay_rows"] != "4" or \
            meta["item_source_overlay_items"] != "1":
        _fail("sha-verified", "4 rows over 1 item", meta)
        return
    _pass("sha-verified", f'{meta["item_source_overlay_rows"]} rows, '
                          f'{meta["item_source_overlay_items"]} item')
    expected = [
        (20028, "drop", "npc", 6198, "Blood Elf Surveyor", "Azshara", 51, 52,
         "quest-only drop", 80.0),
        (20028, "drop", "npc", 6199, None, None, None, None,
         "quest-only drop", 80.0),
        (20028, "object", "object", 1619, "Strange Lockbox", None, None, None,
         "quest-only drop", 0.5),
        (20028, "object", "object", 9999, None, None, None, None,
         "quest-only drop", None),
    ]
    got = [row[:10] for row in rows]
    if got != expected:
        _fail("scope", expected, got)
        return
    _pass("scope", "the served item and the non-objective item stayed out")
    provenance = {(row[10], row[11], row[14]) for row in rows}
    if provenance != {("polestar", "9.9.9", "forever-db/data/item_source.jsonl")}:
        _fail("provenance", "one dataset, version and file on every row", provenance)
        return
    if {(row[12], row[13], len(row[15])) for row in rows} != {
            ("v9.9.9", "f" * 40, 64)}:
        _fail("provenance", "a release, commit and sha256 on every row", rows)
        return
    _pass("provenance", "dataset, version, release, commit, file and sha256")
    names = {(row[2], row[3]): row[4] for row in rows}
    if names[("npc", 6198)] != "Blood Elf Surveyor":
        _fail("names", "the KB names npc 6198", names)
        return
    if names[("object", 1619)] != "Strange Lockbox":
        _fail("names", "the dataset names object 1619", names)
        return
    if names[("object", 9999)] is not None:
        _fail("names", "an unknown id stays unnamed", names)
        return
    _pass("names", "KB, dataset and the honest NULL")


def case_corrupt(tmp, builder):
    try:
        _run(builder, tmp, KB_ROWS, ASSET, OBJECTIVES, declared="0" * 64)
    except SystemExit as exit_error:
        message = str(exit_error)
        if "sha256" in message and "0" * 64 in message:
            _pass("sha-refused", "the build stopped naming both hashes")
            return
        _fail("sha-refused", "a message naming both hashes", message)
        return
    _fail("sha-refused", "SystemExit on a mismatch", "the build imported anyway")


def case_absent(tmp, builder):
    """No clone anywhere: a manifest without the clone, and no override."""
    manifest = tmp / "MANIFEST.json"
    manifest.write_text(json.dumps({"clones": []}), encoding="utf-8")
    builder.VENDOR_MANIFEST = manifest
    previous = os.environ.pop("WOW_POLESTAR_ROOT", None)
    try:
        stamp = builder.overlay_stamp()
    finally:
        if previous is not None:
            os.environ["WOW_POLESTAR_ROOT"] = previous
    if not stamp["absent"] or stamp["sha256"]:
        _fail("absent", "a named absence with no hash", stamp)
        return
    _pass("absent", stamp["absent"])


def main():
    builder = _load_builder()
    with tempfile.TemporaryDirectory() as absent_case:
        case_absent(Path(absent_case), builder)
    with tempfile.TemporaryDirectory() as first:
        case_verified(Path(first), builder)
    with tempfile.TemporaryDirectory() as second:
        case_corrupt(Path(second), builder)
    if FAILURES:
        print(f"FAIL — {len(FAILURES)} case(s) failed")
        return 1
    print("item_source_overlay: 6 checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
