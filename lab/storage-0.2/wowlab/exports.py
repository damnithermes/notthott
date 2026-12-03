"""Render the file exports the existing consumers still read.

The database is the source of truth; these files are a view of it. Every export
here is produced from SQL, so the day the consumers move to queries the files
can be dropped without touching the import path.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import codec


def quest_doc(conn, slug: str) -> dict:
    row = conn.execute(
        "SELECT c.name, l.snapshot_id, s.source_name, s.addon_version, s.captured_at,"
        "       (SELECT COUNT(*) FROM quests_completed q WHERE q.snapshot_id = l.snapshot_id) AS total"
        "  FROM characters c JOIN v_latest l ON l.character_id = c.id"
        "  JOIN snapshots s ON s.id = l.snapshot_id WHERE c.slug = ?", (slug,)).fetchone()
    if row is None:
        raise KeyError(slug)
    quests = []
    unresolved = []
    for q in conn.execute(
            "SELECT quest_id, title, level, zone FROM v_current_quests"
            " WHERE slug = ? ORDER BY quest_id", (slug,)).fetchall():
        if q["title"] is None:
            unresolved.append(q["quest_id"])
            continue
        quests.append({"id": q["quest_id"], "name": q["title"] or "", "level": q["level"],
                       "zone": q["zone"], "route_note": ""})
    return {
        "character": slug,
        "captured_from": "HermesAddon.lua dump",
        "completed_count": row["total"],
        "ignored_values": 0,
        "resolved": len(quests),
        "unresolved_ids": unresolved,
        "quests": quests,
    }


def roster(conn) -> dict:
    rows = conn.execute(
        "SELECT c.slug, c.realm, c.name, c.surname, i.class, i.race, i.level, i.faction,"
        "       i.guild_name, s.captured_at,"
        "       (SELECT COUNT(*) FROM quests_completed q WHERE q.snapshot_id = l.snapshot_id) AS completed"
        "  FROM characters c JOIN v_latest_any l ON l.character_id = c.id"
        "  JOIN snapshots s ON s.id = l.snapshot_id"
        "  JOIN identity i ON i.snapshot_id = l.snapshot_id ORDER BY c.slug").fetchall()
    characters = []
    for r in rows:
        unresolved = conn.execute(
            "SELECT COUNT(*) AS n FROM quests_completed q LEFT JOIN ref_quests rq ON rq.quest_id = q.quest_id"
            " WHERE q.snapshot_id = (SELECT snapshot_id FROM v_latest WHERE slug = ?) AND rq.quest_id IS NULL",
            (r["slug"],)).fetchone()["n"]
        characters.append({
            "slug": r["slug"], "character": f"{r['name'].split(' ')[0]}-{r['realm']}",
            "realm": r["realm"], "name": r["name"], "surname": r["surname"],
            "name_complete": bool(r["surname"]), "class": r["class"], "race": r["race"],
            "level": r["level"], "faction": r["faction"], "guild": r["guild_name"],
            "region": "us", "ruleset": "Normal", "quests_source": "hermesaddon",
            "completed": r["completed"], "resolved": r["completed"] - unresolved,
            "unresolved": unresolved, "folder": f"wow-character/{r['slug']}",
            "lastsynced": r["captured_at"],
        })
    return {"generated": "from characters.db", "source": "wow-sync/router/scripts/wow_character_sync.py",
            "note": "Rendered from characters.db. Do not hand-edit.", "count": len(characters),
            "characters": characters}


def state_report(conn, slug: str) -> str:
    ident = conn.execute("SELECT * FROM v_current_identity WHERE slug = ?", (slug,)).fetchone()
    if ident is None:
        raise KeyError(slug)
    totals = conn.execute(
        "SELECT t.spent, t.unspent FROM talent_totals t JOIN v_latest l ON l.snapshot_id = t.snapshot_id"
        " WHERE l.slug = ?", (slug,)).fetchone()
    qres = conn.execute("SELECT completed, unresolved FROM v_quest_resolution WHERE slug = ?",
                        (slug,)).fetchone()
    completed = qres["completed"] if qres else 0
    unresolved = qres["unresolved"] if qres else 0
    counts = {}
    for table in ("equipment", "bag_items", "reputations", "professions", "talents", "auras"):
        counts[table] = conn.execute(
            f"SELECT COUNT(*) AS n FROM {table} t JOIN v_latest l ON l.snapshot_id = t.snapshot_id"
            " WHERE l.slug = ?", (slug,)).fetchone()["n"]
    lines = [
        f"# {ident['name']} - character state",
        "",
        f"Snapshot {ident['snapshot_id']}, captured {ident['captured_at']} from "
        f"`{ident['source_name']}` (addon {ident['addon_version']}, client build {ident['client_build']}).",
        f"sha256 `{ident['source_sha256']}`.",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Level / class / race | {ident['level']} {ident['class']} / {ident['race']} |",
        f"| Faction / guild | {ident['faction']} / {ident['guild_name'] or 'none'} |",
        f"| Zone | {ident['zone']} ({ident['sub_zone']}), map {ident['map_id']} |",
        f"| Money | {ident['money_copper']} copper |",
        f"| XP | {ident['xp']}/{ident['xp_max']}, rested {ident['rested_xp']} |",
        f"| Played | {ident['played_total_s']} s total, {ident['played_level_s']} s this level |",
        f"| Quests | {completed} completed, {unresolved} unresolved |",
        f"| Talents | spent {totals['spent'] if totals else '?'}, unspent {totals['unspent'] if totals else '?'} |",
        f"| Equipment / bag items | {counts['equipment']} slots / {counts['bag_items']} items |",
        f"| Reputations / professions | {counts['reputations']} / {counts['professions']} |",
        "",
        "Rendered from `characters.db`. Reference text (item tooltips, talent node "
        "descriptions) lives in the `ref_*` tables and is joined on demand.",
        "",
    ]
    return "\n".join(lines)


def write_all(conn, out_root: Path) -> dict:
    written = {}
    root = out_root / "wow-character"
    for row in conn.execute(
            "SELECT c.slug FROM characters c JOIN v_latest l ON l.character_id = c.id"
            " ORDER BY c.slug").fetchall():
        slug = row["slug"]
        folder = root / slug
        folder.mkdir(parents=True, exist_ok=True)
        doc = quest_doc(conn, slug)
        quest_path = folder / f"{slug.split('-')[0]}-completed-quests.json"
        quest_path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        report = folder / f"{slug.upper()}-STATE-REPORT.md"
        report.write_text(state_report(conn, slug), encoding="utf-8")
        written[slug] = {"quest_doc": str(quest_path), "report": str(report),
                         "completed": doc["completed_count"], "resolved": doc["resolved"]}
    roster_path = out_root / "wow-sync" / "router" / "characters.json"
    roster_path.parent.mkdir(parents=True, exist_ok=True)
    doc = roster(conn)
    roster_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    written["_roster"] = {"path": str(roster_path), "count": doc["count"]}
    return written


def lean_export(conn, slug: str) -> dict:
    """What the addon 0.22 export would carry: state only, no reference text."""
    ident = conn.execute("SELECT * FROM v_current_identity WHERE slug = ?", (slug,)).fetchone()
    quest_ids = [r["quest_id"] for r in conn.execute(
        "SELECT q.quest_id FROM quests_completed q JOIN v_latest l ON l.snapshot_id = q.snapshot_id"
        " WHERE l.slug = ?", (slug,)).fetchall()]
    return {
        "schema": 3,
        "character": {k: ident[k] for k in ("level", "class", "race", "faction", "zone", "sub_zone",
                                            "money_copper", "xp", "xp_max", "rested_xp")},
        "quests_completed": codec.encode(quest_ids),
        "quests_open": [dict(r) for r in conn.execute(
            "SELECT o.quest_id, o.complete, o.money, o.xp FROM quests_open o"
            " JOIN v_latest l ON l.snapshot_id = o.snapshot_id WHERE l.slug = ?", (slug,)).fetchall()],
        "equipment": [dict(r) for r in conn.execute(
            "SELECT e.slot, e.item_id, e.durability, e.durability_max FROM equipment e"
            " JOIN v_latest l ON l.snapshot_id = e.snapshot_id WHERE l.slug = ?", (slug,)).fetchall()],
        "bags": [dict(r) for r in conn.execute(
            "SELECT b.bag_index, b.slot, b.item_id, b.count FROM bag_items b"
            " JOIN v_latest l ON l.snapshot_id = b.snapshot_id WHERE l.slug = ?", (slug,)).fetchall()],
    }
