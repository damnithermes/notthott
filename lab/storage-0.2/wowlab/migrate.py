"""Adopt character folders that exist only as files.

saint-durgen was created from an armory page and never had a dump, so the lab
proves the migration path on him: identity from the armory snapshot, no state,
flagged `complete = 0` so nothing pretends he has a quest log.
"""
from __future__ import annotations

import json
from pathlib import Path

from .dumpio import num, text
from .store import _ident, _new_snapshot, now


def migrate_folders(conn, char_root: Path) -> list[dict]:
    results = []
    # A folder whose character already has a dump-backed snapshot would only add
    # a stale duplicate row: the JSON on disk is older than the last import.
    dumped = {r["slug"] for r in conn.execute(
        "SELECT DISTINCT c.slug FROM characters c JOIN snapshots s ON s.character_id = c.id"
        " WHERE s.source = 'hermesaddon'").fetchall()}
    for folder in sorted(p for p in char_root.iterdir() if p.is_dir()):
        if folder.name in ("router",) or folder.name in dumped:
            continue
        armory = next(iter(sorted(folder.glob("wow-armory-*.json"))), None)
        quest_file = next(iter(sorted(folder.glob("*-completed-quests.json"))), None)
        if armory is None and quest_file is None:
            continue
        slug = folder.name
        identity = {}
        captured = None
        if armory is not None:
            doc = json.loads(armory.read_text(encoding="utf-8"))
            identity = doc.get("identity") or {}
            captured = (doc.get("armory") or {}).get("lastUpdated") or doc.get("captured_at_et")
        name = text(identity.get("name")) or slug.replace("-", " ").title()
        realm = text(identity.get("realm")) or "6796"
        surname = name.split(" ", 1)[1] if " " in name else None

        char_id = _ident(conn, slug, realm, name, surname, captured or now(),
                         given=name.split(" ", 1)[0],
                         cls=text(identity.get("class")), race=text(identity.get("race")))
        snap = _new_snapshot(conn, char_id, source="legacy-json", sha=None,
                             name=f"migrated:{folder.name}", addon_version=None,
                             build=None, export_schema=None, captured_at=captured,
                             complete=1 if quest_file is not None else 0)
        conn.execute(
            "INSERT INTO identity (snapshot_id, level, class, race, faction, guild_name)"
            " VALUES (?,?,?,?,?,?)",
            (snap, num(identity.get("level")), text(identity.get("class")),
             text(identity.get("race")), text(identity.get("faction")),
             text(identity.get("guild")))) 
        if quest_file is not None:
            doc = json.loads(quest_file.read_text(encoding="utf-8"))
            ids = [int(q["id"]) for q in doc.get("quests", []) if isinstance(q, dict) and num(q.get("id"))]
            conn.executemany(
                "INSERT OR REPLACE INTO quests_completed (snapshot_id, quest_id) VALUES (?,?)",
                [(snap, q) for q in ids])
        else:
            ids = []
        conn.commit()
        results.append({"slug": slug, "source": "legacy-json", "snapshot": snap,
                        "quests": 0 if quest_file is None else len(ids)})
    return results
