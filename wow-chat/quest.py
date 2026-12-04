"""quest.py — one quest, from the read model only.

The page answers one question: what does this quest ask for, what does it pay,
and where does it start and end. Every fact comes from `wow_read.db`, so the
answer carries its build and the age of the dataset it was read from; nothing
here reads the live databases, and nothing writes.

Two datasets feed the rows: the quest stub and its item rewards come from
`wow_forever.db` (DB2 export), while objectives, required items, the experience
and reputation the quest pays, and the chain come from the pfquest /
questie-forever merge. A quest the KB never
held is itself from that merge and says so (`source_db`), with giver names from
the committed entity index. The document names both datasets per section,
because they are not the same age.

A fact the dataset does not hold is an absence with a name — the money a
turn-in charges, for instance, is not recorded anywhere locally — never a
plausible number.

Run: python3 wow-chat/quest.py --quest 4463 [--json]
Exit 0 rows, 1 no such quest, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import search

OBJECTIVE_LABELS = {
    "item": "Item",
    "kill": "Kill",
    "talk": "Speak to",
    "object": "Object",
    "event": "Event",
}


def connect(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only")
    return conn


def _meta(conn):
    try:
        rows = conn.execute("SELECT key, value FROM read_model_meta").fetchall()
    except sqlite3.Error:
        return {}
    return {row["key"]: row["value"] for row in rows}


def _json(value, fallback):
    if value in (None, ""):
        return fallback
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


def _stub(conn, quest_id):
    row = conn.execute(
        "SELECT id, name, quest_level, required_level, faction, zone, start_npc, "
        "end_npc, wowhead, source_db, source_table FROM r_quests WHERE id = ?",
        (quest_id,)
    ).fetchone()
    return dict(row) if row else None


def _detail(conn, quest_id):
    row = conn.execute(
        "SELECT xp, repeatable, objective_text, required_items, reputation, pre, "
        "next, source FROM r_quest_detail WHERE quest_id = ?", (quest_id,)
    ).fetchone()
    return dict(row) if row else None


def objectives(conn, quest_id):
    """Objectives in stored order. `ordinal` is what the dataset said, not ours."""
    return [dict(row) for row in conn.execute(
        "SELECT kind, target_id, target_name, count, text FROM r_quest_objectives "
        "WHERE quest_id = ? ORDER BY ordinal", (quest_id,)
    )]


def rewards(conn, quest_id):
    return [dict(row) for row in conn.execute(
        "SELECT item_id, name, effect FROM r_quest_rewards "
        "WHERE quest_id = ? ORDER BY name COLLATE NOCASE, item_id", (quest_id,)
    )]


def answer(read_db, quest_id):
    """The quest document, or None when this read model does not have it."""
    path = Path(read_db)
    if not path.is_file():
        raise FileNotFoundError(path)
    conn = connect(path)
    try:
        stub = _stub(conn, int(quest_id))
        if stub is None or not stub.get("name"):
            return None
        detail = _detail(conn, int(quest_id)) or {}
        meta = _meta(conn)
        objectives_rows = objectives(conn, int(quest_id))
        reward_rows = rewards(conn, int(quest_id))
        counts = search.counts(conn)
    finally:
        conn.close()
    required = _json(detail.get("required_items"), [])
    reputation = _json(detail.get("reputation"), [])
    pre = _json(detail.get("pre"), [])
    following = _json(detail.get("next"), [])
    return {
        "quest": stub,
        "objectives": objectives_rows,
        "rewards": reward_rows,
        # What the quest pays, straight from the two columns the campaign merge
        # carries. `reputation` is the gain Questie records for the turn-in, not
        # a standing the player needs: a required standing is a different field
        # (`minRep`) that this read model does not hold.
        "gains": {
            "xp": detail.get("xp"),
            "reputation": reputation,
        },
        "requirements": {
            "items": required,
            # No local dataset holds the money a turn-in charges. Absence is
            # stated with a name rather than filled from a fan wiki.
            "money_recorded": False,
        },
        "chain": {"pre": pre, "next": following},
        "detail": {
            "repeatable": bool(detail.get("repeatable")),
            "objective_text": detail.get("objective_text"),
            "source": _json(detail.get("source"), []),
        },
        "header": {
            "db": str(path),
            "build": meta.get("build", ""),
            "generated_at": meta.get("built_at", ""),
            "content_checked_at": meta.get("objectives_checked_at", ""),
        },
        "counts": counts,
        "built_at": meta.get("built_at", ""),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="One quest, from the read model.")
    parser.add_argument("--quest", type=int, required=True, help="quest id")
    parser.add_argument("--json", action="store_true", help="the document as JSON")
    parser.add_argument("--read-db", default="", help="default: the live read model")
    args = parser.parse_args(argv or sys.argv[1:])
    if args.quest <= 0:
        parser.print_usage(sys.stderr)
        return 2
    read_db = args.read_db or search.default_paths()[0]
    try:
        document = answer(read_db, args.quest)
    except FileNotFoundError as exc:
        print(f"no read model at {exc}", file=sys.stderr)
        return 1
    if document is None:
        if args.json:
            print(json.dumps({"quest": None, "rows": []}, indent=1))
        else:
            print(f"no quest {args.quest} in {read_db}")
        return 1
    if args.json:
        payload = dict(document)
        payload["rows"] = document["objectives"]
        payload["links"] = {"self": f"/quest/{args.quest}"}
        print(json.dumps(payload, indent=1, sort_keys=True))
        return 0
    quest = document["quest"]
    print(f"{quest['name']} (quest {quest['id']}) · level {quest['quest_level']} · "
          f"{quest['zone'] or 'no zone'}"
          + (" · repeatable" if document["detail"]["repeatable"] else ""))
    for row in document["objectives"]:
        label = OBJECTIVE_LABELS.get(row["kind"], row["kind"] or "objective")
        count = f"x{row['count']}" if row["count"] else ""
        print(f"  [{label}] {row['text']} {count}".rstrip())
    for row in document["rewards"]:
        print(f"  reward: {row['name']} — {row.get('effect') or 'no effect recorded'}")
    gains = document["gains"]
    xp = gains.get("xp")
    if isinstance(xp, int) and xp > 0:
        print(f"  gains: {xp:,} experience")
    for entry in gains.get("reputation") or []:
        value = entry.get("value")
        amount = f"{value:+,}" if isinstance(value, int) else "reputation"
        print(f"  gains: {amount} reputation with {entry.get('faction')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
