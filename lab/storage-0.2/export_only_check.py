"""Does the lean export carry everything the full dump does?

Imports one dump twice — once from the full character blocks, once from the
`export` subtree the addon 0.22 writes — into separate databases, then compares
the rows table by table. If the two agree, the full dump can be retired.

    python3 export_only_check.py [dump]
"""
from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))

from wowlab import dumpio, store  # noqa: E402

SLUG = lambda key, block, full: full.lower().replace(" ", "-").replace("'", "")  # noqa: E731

TABLE_KEYS = {
    "identity": ["level", "class", "race", "faction", "zone", "sub_zone", "map_id", "pos_x",
                 "pos_y", "bind_location", "money_copper", "xp", "xp_max", "rested_xp",
                 "max_quests", "guild_name", "guild_rank", "guild_rank_index", "guild_total"],
    "equipment": ["slot", "item_id", "durability", "durability_max"],
    "bag_items": ["bag_index", "slot", "item_id", "count"],
    "talents": ["spell_id", "rank"],
    "talent_trees": ["tree", "points"],
    "reputations": ["faction", "standing", "value"],
    "professions": ["skill_id", "rank", "max_rank"],
}


def snapshot_rows(conn, snapshot_id: int, table: str, columns: list[str]) -> list[tuple]:
    rows = conn.execute(
        f"SELECT {', '.join(columns)} FROM {table} WHERE snapshot_id = ?", (snapshot_id,)).fetchall()
    return sorted(tuple(r) for r in rows)


def main(argv: list[str]) -> int:
    path = Path(argv[0]) if argv else LAB / "fixtures" / "dumps" / "HermesAddon-33.lua"
    tmp = Path(tempfile.mkdtemp(prefix="export-only-", dir=LAB / "out"))
    sha = hashlib.sha256(path.read_bytes()).hexdigest()

    full_conn = store.connect(tmp / "full.db")
    store.apply_schema(full_conn)
    export_conn = store.connect(tmp / "export.db")
    store.apply_schema(export_conn)

    _, chars = dumpio.parse_dump(path)
    db, _ = dumpio.parse_dump(path)
    for key, block in chars.items():
        if isinstance(block, dict):
            name = dumpio.wsync.full_name_for(key, block)
            store.write_block(full_conn, key, block, source_name=path.name, sha=sha,
                              slug=SLUG(key, block, name), full_name=name)
    store.import_export(export_conn, db, source_name=path.name, sha=sha, slug_of=SLUG)

    failures = 0
    full_snaps = {r["character_id"]: r["id"] for r in full_conn.execute(
        "SELECT id, character_id FROM snapshots").fetchall()}
    export_snaps = {r["character_id"]: r["id"] for r in export_conn.execute(
        "SELECT id, character_id FROM snapshots").fetchall()}
    print(f"characters: full {len(full_snaps)}, export {len(export_snaps)}")
    if len(full_snaps) != len(export_snaps):
        print("FAIL  character count differs")
        failures += 1

    for char_id, full_snap in full_snaps.items():
        export_snap = export_snaps.get(char_id)
        if export_snap is None:
            print(f"FAIL  character {char_id} missing from export import")
            failures += 1
            continue
        for table, columns in TABLE_KEYS.items():
            a = snapshot_rows(full_conn, full_snap, table, columns)
            b = snapshot_rows(export_conn, export_snap, table, columns)
            if a != b:
                failures += 1
                print(f"FAIL  {table}: {len(a)} rows from dump vs {len(b)} from export")
                for row_a, row_b in zip(a, b):
                    if row_a != row_b:
                        print(f"        dump={row_a} export={row_b}")
                        break
            else:
                print(f"PASS  {table}: {len(a)} rows identical")
        qa = [r["quest_id"] for r in full_conn.execute(
            "SELECT quest_id FROM quests_completed WHERE snapshot_id = ? ORDER BY quest_id",
            (full_snap,)).fetchall()]
        qb = [r["quest_id"] for r in export_conn.execute(
            "SELECT quest_id FROM quests_completed WHERE snapshot_id = ? ORDER BY quest_id",
            (export_snap,)).fetchall()]
        ok = qa == qb
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  quests_completed: {len(qa)} vs {len(qb)}")
        ga = full_conn.execute("SELECT COUNT(*) AS n FROM guild_members WHERE snapshot_id = ?",
                               (full_snap,)).fetchone()["n"]
        gb = export_conn.execute("SELECT COUNT(*) AS n FROM guild_members WHERE snapshot_id = ?",
                                 (export_snap,)).fetchone()["n"]
        ok = ga == gb
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  guild_members: {ga} vs {gb}")
        ea = full_conn.execute("SELECT COUNT(*) AS n FROM events WHERE snapshot_id = ?",
                               (full_snap,)).fetchone()["n"]
        eb = export_conn.execute("SELECT COUNT(*) AS n FROM events WHERE snapshot_id = ?",
                                 (export_snap,)).fetchone()["n"]
        ok = ea == eb
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  events: {ea} vs {eb}")

    print(f"\n{failures} failure(s)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
