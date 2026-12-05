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

Run: python3 wow-site/quest.py --quest 4463 [--json]
Exit 0 rows, 1 no such quest, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import absence
import search

import absence

OBJECTIVE_LABELS = {
    "item": "Item",
    "kill": "Kill",
    "talk": "Speak to",
    "object": "Object",
    "event": "Event",
}

# The client's quest flags carry "sharable" in bit 3. Verified against Wowhead
# Forever's Quick Facts for quest 2 (flags 0, "Not sharable"), 3373 (32, "Not
# sharable") and 5501 (8, "Sharable"), 2026-12-04.
SHARABLE_FLAG = 0x8

# The client's green range: how many levels below the player a quest can be and
# still con green. Derived from the Forever pages measured on 2026-12-04 — quest
# 23 (gray at 31), 25 (33), 30 (38), 39 (48) and 55 (66) — and it grows with the
# player's level, so the band is a function of it, not a constant.
def _green_range(player_level):
    return 4 + player_level // 10


def difficulty_bands(level, required_level=None):
    """The levels at which a quest turns red, orange, yellow, green and gray.

    Wowhead prints this row in its Quick Facts from the quest level alone; the
    colour names are WoWWiki's template (`Difficulty`): red is the earliest
    level the quest can be taken (its required level), then it turns orange at
    level-4, yellow at level-2 and green at level+3, and finally gray once the
    quest is more than the client's green range below the player. Bands below
    the required level are dropped, which is why a quest requiring 20 and
    levelling at 23 shows no orange: 19 is unreachable.
    """
    if not isinstance(level, int) or level <= 0:
        return []
    red = required_level if isinstance(required_level, int) and required_level > 0 \
        else max(1, level - 5)
    bands = [("red", red)]
    orange = level - 4
    if orange >= red:
        bands.append(("orange", orange))
    yellow = level - 2
    if yellow >= red and yellow > (bands[-1][1] if bands else 0):
        bands.append(("yellow", yellow))
    green = level + 3
    bands.append(("green", green))
    gray = green
    while level >= gray - _green_range(gray):
        gray += 1
    bands.append(("gray", gray))
    return [{"band": name, "at": at} for name, at in bands]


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
        "end_npc, wowhead, source_db, source_table, start_where, end_where "
        "FROM r_quests WHERE id = ?",
        (quest_id,)
    ).fetchone()
    return dict(row) if row else None


def _detail(conn, quest_id):
    row = conn.execute(
        "SELECT xp, repeatable, objective_text, required_items, reputation, pre, "
        "next, source, description, completion_text, flags, provided_items, "
        "client_build, stale, facts_source FROM r_quest_detail WHERE quest_id = ?", (quest_id,)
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


def item_names(conn, ids):
    """id -> name for the read model's own item rows; a miss stays nameless."""
    wanted = [ident for ident in ids if isinstance(ident, int)]
    if not wanted:
        return {}
    marks = ",".join("?" * len(wanted))
    return {row["id"]: row["name"] for row in conn.execute(
        f"SELECT id, name FROM r_items WHERE id IN ({marks})", wanted) if row["name"]}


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
        # `zone` is the quest's QuestSort: the area it happens in, or a category
        # ("Legendary", "Warlock", "Seasonal") that only looks like one. The
        # map tables' own list says which, so the page draws a place under the
        # word Zone and a category under its own label — never a sort word as a
        # where. Both come from `place_and_category`, which the item page's
        # "Rewarded by" table calls too.
        stub["place"], stub["category"] = search.place_and_category(
            stub.get("zone"), stub.get("start_where"), stub.get("end_where"),
            search.zones(conn))
        detail = _detail(conn, int(quest_id)) or {}
        meta = _meta(conn)
        objectives_rows = objectives(conn, int(quest_id))
        reward_rows = rewards(conn, int(quest_id))
        provided = _json(detail.get("provided_items"), [])
        provided_names = item_names(conn, [row.get("id") for row in provided])
        counts = search.counts(conn)
    finally:
        conn.close()
    for row in provided:
        row["name"] = provided_names.get(row.get("id")) or ""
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
        # The client's own quest record. `flags` is the integer the client
        # stores, `sharable` its bit 3, and `provided_items` the objective items
        # the quest also hands over — the client's "(Provided)" marker, which
        # neither the KB nor the merge carries. Every one of them is null or
        # empty when the client cache has no record for this quest.
        "facts": {
            "description": detail.get("description"),
            "completion_text": detail.get("completion_text"),
            "flags": detail.get("flags"),
            "sharable": (None if detail.get("flags") is None
                         else bool(detail["flags"] & SHARABLE_FLAG)),
            "provided_items": provided,
            "client_build": detail.get("client_build"),
            "source": detail.get("facts_source"),
            "stale": _json(detail.get("stale"), {}),
            "difficulty": difficulty_bands(stub.get("quest_level"),
                                           stub.get("required_level")),
        },
        "detail": {
            "repeatable": bool(detail.get("repeatable")),
            "objective_text": detail.get("objective_text"),
            "source": _json(detail.get("source"), []),
        },
        "header": {
            "db": str(path),
            "build": meta.get("build", ""),
            "client_build": meta.get("client_build", ""),
            "client_attribution": meta.get("client_attribution", ""),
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
    line = (f"{quest['name']} (quest {quest['id']}) · level {quest['quest_level']} · "
            f"{quest['place'] or 'no zone recorded'}")
    if quest.get("category"):
        line += f" · category {quest['category']}"
    if document["detail"]["repeatable"]:
        line += " · repeatable"
    print(line)
    for row in document["objectives"]:
        label = OBJECTIVE_LABELS.get(row["kind"], row["kind"] or "objective")
        count = f"x{row['count']}" if row["count"] else ""
        print(f"  [{label}] {row['text']} {count}".rstrip())
    for row in document["rewards"]:
        # One phrase, two callers: the page's reward table prints the same
        # value (absence.EFFECT_UNRECORDED), so the CLI cannot drift.
        print(f"  reward: {row['name']} — "
              f"{absence.named(row.get('effect'), absence.EFFECT_UNRECORDED)}")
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
