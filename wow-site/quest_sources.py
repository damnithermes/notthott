"""quest_sources.py — for a quest's objectives, where each thing comes from.

The join `quest.py` and `search.py` each own half of. `r_quest_objectives` says
what to collect and `r_quests` says who to hand it to; `item_sources` says where
the item drops, who sells it, or what makes it. No existing page answers "for
this quest, where do I get each objective", which is the only part a player
cannot read off their own quest log.

No new data and not one guessed row. The read model (`wow_read.db`) supplies the
quest, its giver and ender, its zone and its objectives; the KB
(`wow_forever.db`) supplies `item_sources`. A source row is:

  live        the row is in `item_sources` and can locate something: a creature
              with a zone and a measured chance, a vendor, a quest, an object,
              a container, a craft
  unverified  a drop row that cannot locate a camp — the synthesized world-drop
              band (`source_id = 0`, whose rows are counts of anonymous
              creatures), a missing zone, or no measured chance
  void        the item has no `item_sources` row at all. The output says
              "no source recorded" and names the item id; it never omits the
              objective, because a missing row is an answer.

The KB carries no per-table trust marker, so a row that is present is `live`.
The known doubt about Classic-era raid loot (the KB still holds Ragnaros and
AQ rows that Forever does not run) is not inferable from the table and is not
guessed here; the coverage number below is the honest measure of how much of
this capability is real, and the audit of item 20028 is its own card.

The coverage line — "N of M objective items resolve to at least one source" — is
computed over every `kind='item'` objective whose quest is in `r_quests`, on
every run. It is in the human output and the JSON header, so a KB import that
loses loot rows makes the number fall in the same place the gate reads it.

Names are the quest data's own `target_name`. When that is null the row prints
`item <id>`; the tool never borrows a name from another table, because
ItemSparse has no name for Forever-added reagents and a borrowed name libels the
item (the notthott-capability-bindings skill's rule).

Run:
  python3 wow-site/quest_sources.py --quest 8251 [--json]
  python3 wow-site/quest_sources.py --quest "Magic Dust"
  python3 wow-site/quest_sources.py --objective 20028
  python3 wow-site/quest_sources.py --coverage [--json]
  python3 wow-site/quest_sources.py --self-test

Exit 0 rows, 1 none, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

import quest as quest_data
import search

SCHEMA = "quest-objectives-sources/1"

# Drops first because a camp is what the player needs, then the fixed places an
# item can come from. Unknown kinds last, alphabetically, so a new KB kind is
# visible rather than dropped.
KIND_ORDER = {"drop": 0, "vendor": 1, "quest": 2, "object": 3,
              "container": 4, "crafted": 5}
HUMAN_SOURCE_LIMIT = 10


def _meta(conn, table="read_model_meta"):
    """A key/value meta table as a dict; a database without one is empty."""
    try:
        rows = conn.execute(f"SELECT key, value FROM {table}").fetchall()
    except sqlite3.Error:
        return {}
    return {row["key"]: row["value"] for row in rows}


def _level_range(low, high):
    if low in (None, "") and high in (None, ""):
        return ""
    if low == high or high in (None, ""):
        return str(low)
    if low in (None, ""):
        return str(high)
    return f"{low}-{high}"


def _percent(chance):
    if chance in (None, ""):
        return ""
    value = float(chance)
    if value == 0:
        return "0%"
    return f"{value:g}%"


def _source_sort(entry):
    """Drops by chance (known first), then the fixed sources in a fixed order."""
    kind = entry.get("kind") or ""
    chance = entry.get("chance")
    measured = kind == "drop" and chance is not None and float(chance) > 0
    return (
        KIND_ORDER.get(kind, 9),
        0 if measured else (1 if kind == "drop" else 0),
        -float(chance) if measured else 0.0,
        (entry.get("name") or "").casefold(),
        entry.get("source_id") or 0,
    )


def source_row(row):
    """One `item_sources` row as a document, with the status it earns."""
    kind = row.get("kind") or ""
    source_id = row.get("source_id")
    chance = row.get("chance")
    zone = row.get("zone") or ""
    status, note = "live", ""
    if kind == "drop":
        if not source_id:
            status = "unverified"
            note = ("world-drop band: `item_sources` records a count of anonymous "
                    "creatures, not a camp")
        elif chance is None or float(chance) <= 0:
            status = "unverified"
            note = "no measured drop chance recorded"
        elif not zone:
            status = "unverified"
            note = "no zone recorded for this camp"
    name = row.get("name") or (f"source {source_id}" if source_id else "unnamed source")
    return {
        "kind": kind,
        "source_id": source_id,
        "name": name,
        "level_range": _level_range(row.get("min_level"), row.get("max_level")),
        "zone": zone,
        "chance": chance,
        "chance_text": _percent(chance),
        "extra": row.get("extra") or "",
        "status": status,
        "note": note,
    }


def _sources(kb_conn, item_id):
    return [source_row(row) for row in search.item_sources(kb_conn, item_id)]


def _status_of(sources):
    if not sources:
        return "void"
    if any(entry["status"] == "live" for entry in sources):
        return "live"
    return "unverified"


def _resolved_item_ids(kb_conn, item_ids):
    """Which of `item_ids` have at least one `item_sources` row."""
    found = set()
    for start in range(0, len(item_ids), 500):
        chunk = item_ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        found.update(row[0] for row in kb_conn.execute(
            f"SELECT DISTINCT item_id FROM item_sources WHERE item_id IN ({marks})",
            chunk))
    return found


def coverage(read_conn, kb_conn):
    """The honest measure: how many objective items resolve to a source."""
    totals = read_conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT o.quest_id) FROM r_quest_objectives AS o "
        "JOIN r_quests AS q ON q.id = o.quest_id WHERE o.kind = 'item'"
    ).fetchone()
    rows_total, quests_total = int(totals[0]), int(totals[1])
    item_ids = [row[0] for row in read_conn.execute(
        "SELECT DISTINCT o.target_id FROM r_quest_objectives AS o "
        "JOIN r_quests AS q ON q.id = o.quest_id "
        "WHERE o.kind = 'item' AND o.target_id IS NOT NULL")]
    resolved = _resolved_item_ids(kb_conn, item_ids)
    return {
        "objective_items": len(item_ids),
        "resolved_items": len(resolved),
        "ratio": round(len(resolved) / len(item_ids), 4) if item_ids else 0.0,
        "objective_rows": rows_total,
        "quests_with_item_objectives": quests_total,
    }


def _coverage_line(document):
    return (f"{document['resolved_items']} of {document['objective_items']} "
            f"objective items resolve to at least one source "
            f"({document['ratio']:.1%})")


def _header(read_conn, kb_conn, read_db, kb_db, coverage_document):
    read_meta = _meta(read_conn)
    kb_meta = _meta(kb_conn, "meta")
    return {
        "db": str(read_db),
        "kb_db": str(kb_db),
        "build": read_meta.get("build", ""),
        "kb_build": kb_meta.get("build", ""),
        "generated_at": read_meta.get("built_at", ""),
        "content_checked_at": read_meta.get("objectives_checked_at", ""),
        # The KB records no per-table check date. Empty is the honest value;
        # inventing a date would age a table nobody checked.
        "sources_checked_at": "",
        "coverage": coverage_document,
    }


def resolve_quest(read_conn, term):
    """(quest id, None) or (None, a sentence saying why not)."""
    text = str(term).strip()
    if text.isascii() and text.isdigit():
        quest_id = int(text)
        row = read_conn.execute("SELECT id FROM r_quests WHERE id = ?",
                                (quest_id,)).fetchone()
        if row is None:
            return None, f"no quest {quest_id}"
        return quest_id, None
    rows = read_conn.execute(
        "SELECT id, name FROM r_quests WHERE name = ? COLLATE NOCASE "
        "ORDER BY id", (text,)).fetchall()
    if len(rows) == 1:
        return rows[0]["id"], None
    if len(rows) > 1:
        ids = ", ".join(str(row["id"]) for row in rows[:8])
        return None, (f"{len(rows)} quests are named {text!r}: {ids} — pass one id")
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows = read_conn.execute(
        "SELECT id, name FROM r_quests WHERE name LIKE ? ESCAPE '\\' "
        "ORDER BY length(name), name COLLATE NOCASE, id LIMIT 8",
        (escaped + "%",)).fetchall()
    if len(rows) == 1:
        return rows[0]["id"], None
    if not rows:
        return None, f"no quest named {text!r}"
    names = ", ".join(f"{row['name']} ({row['id']})" for row in rows[:8])
    return None, f"{text!r} matches more than one quest: {names} — pass one id"


def objective_document(kb_conn, row):
    """One objective with its sources. Non-item kinds say why they do not join."""
    kind = row.get("kind")
    target_id = row.get("target_id")
    target_name = row.get("target_name") or ""
    text = row.get("text") or ""
    document = {
        "ordinal": row.get("ordinal"),
        "kind": kind,
        "target_id": target_id,
        "target_name": target_name,
        "count": row.get("count"),
        "text": text,
        "display_name": target_name,
        "sources": [],
        "status": "not-applicable",
        "note": "",
    }
    if kind != "item":
        document["display_name"] = target_name or text or (kind or "objective")
        document["note"] = ("only item objectives join to `item_sources`; this "
                            "objective's target is not an item")
        return document
    if target_id is None:
        document["display_name"] = "item unknown"
        document["status"] = "void"
        document["note"] = "no item id recorded for this objective"
        return document
    sources = _sources(kb_conn, target_id)
    document["sources"] = sources
    document["status"] = _status_of(sources)
    # The quest data's name only. A null name is `item <id>`, never a borrowed one.
    document["display_name"] = target_name or f"item {target_id}"
    if not sources:
        document["note"] = f"no source recorded for item {target_id}"
    return document


def quest_document(read_conn, kb_conn, quest_id, coverage_document):
    stub = read_conn.execute(
        "SELECT id, name, quest_level, required_level, faction, zone, start_npc, "
        "end_npc, wowhead FROM r_quests WHERE id = ?", (quest_id,)).fetchone()
    if stub is None:
        return None
    rows = read_conn.execute(
        "SELECT ordinal, kind, target_id, target_name, count, text "
        "FROM r_quest_objectives WHERE quest_id = ? ORDER BY ordinal",
        (quest_id,)).fetchall()
    objectives = [objective_document(kb_conn, dict(row)) for row in rows]
    return {
        "quest": dict(stub),
        "objectives": objectives,
        "coverage": coverage_document,
        "rows": objectives,
    }


def objective_lookup(read_conn, kb_conn, item_id, coverage_document):
    name_row = read_conn.execute(
        "SELECT target_name FROM r_quest_objectives WHERE kind = 'item' "
        "AND target_id = ? AND target_name IS NOT NULL AND target_name <> '' "
        "ORDER BY quest_id, ordinal LIMIT 1", (item_id,)).fetchone()
    sources = _sources(kb_conn, item_id)
    quests = [dict(row) for row in read_conn.execute(
        "SELECT q.id, q.name, q.quest_level, q.zone FROM r_quests AS q "
        "JOIN r_quest_objectives AS o ON o.quest_id = q.id "
        "WHERE o.kind = 'item' AND o.target_id = ? "
        "ORDER BY q.quest_level, q.name COLLATE NOCASE, q.id", (item_id,))]
    if not sources and not quests:
        return None
    name = name_row["target_name"] if name_row else f"item {item_id}"
    return {
        "objective": {
            "target_id": item_id,
            "target_name": name_row["target_name"] if name_row else "",
            "display_name": name,
            "status": _status_of(sources),
            "sources": sources,
            "note": "" if sources else f"no source recorded for item {item_id}",
            "quests": quests,
        },
        "sources": sources,
        "coverage": coverage_document,
        "rows": sources,
    }


def build(mode, read_db, kb_db, value=None):
    """(exit code, document). 0 rows, 1 none, 2 usage."""
    if mode not in ("quest", "objective", "coverage"):
        return 2, {"error": "usage: --quest <name or id>, --objective <item id> "
                            "or --coverage"}
    read_path, kb_path = Path(read_db), Path(kb_db)
    if not read_path.is_file():
        return 1, {"error": f"no read model at {read_path}"}
    if not kb_path.is_file():
        return 1, {"error": f"no source database at {kb_path}"}
    read_conn = search.connect(read_path)
    kb_conn = search.connect(kb_path)
    try:
        coverage_document = coverage(read_conn, kb_conn)
        header = _header(read_conn, kb_conn, read_path, kb_path, coverage_document)
        if mode == "coverage":
            document = {"schema": SCHEMA, "mode": "coverage",
                        "header": header, "coverage": coverage_document,
                        "rows": [coverage_document]}
            return (0 if coverage_document["objective_items"] else 1), document
        if mode == "objective":
            document = objective_lookup(read_conn, kb_conn, int(value),
                                        coverage_document)
            if document is None:
                document = {"schema": SCHEMA, "mode": "objective",
                            "header": header, "coverage": coverage_document,
                            "objective": None, "rows": []}
                return 1, document
            document.update({"schema": SCHEMA, "mode": "objective", "header": header})
            return 0, document
        quest_id, problem = resolve_quest(read_conn, value)
        if problem:
            document = {"schema": SCHEMA, "mode": "quest", "header": header,
                        "coverage": coverage_document, "quest": None, "rows": [],
                        "error": problem}
            return 1, document
        document = quest_document(read_conn, kb_conn, quest_id, coverage_document)
        if document is None:
            return 1, {"error": f"no quest {quest_id}"}
        document.update({"schema": SCHEMA, "mode": "quest", "header": header})
        return 0, document
    finally:
        read_conn.close()
        kb_conn.close()


def _human_source(entry):
    parts = [entry["kind"] or "source", entry["name"]]
    if entry["level_range"]:
        parts.append(entry["level_range"])
    if entry["zone"]:
        parts.append(entry["zone"])
    if entry["chance_text"]:
        parts.append(entry["chance_text"])
    line = " · ".join(parts) + f" · {entry['status']}"
    if entry["note"]:
        line += f" ({entry['note']})"
    return line


def human_lines(document):
    """The terminal answer. Every row the JSON carries is reachable here."""
    lines = []
    coverage_line = "coverage: " + _coverage_line(document["coverage"])
    mode = document.get("mode")
    if document.get("error"):
        return [document["error"]]
    if mode == "coverage":
        lines.append(coverage_line)
        lines.append(f"  {document['coverage']['objective_rows']} item objectives "
                     f"across {document['coverage']['quests_with_item_objectives']} "
                     "quests")
        return lines
    if mode == "objective":
        objective = document["objective"]
        lines.append(f"{objective['display_name']} (item {objective['target_id']}) "
                     f"· {objective['status']}")
        if objective["note"]:
            lines.append(f"  {objective['note']}")
        for entry in objective["sources"][:HUMAN_SOURCE_LIMIT]:
            lines.append("  " + _human_source(entry))
        hidden = len(objective["sources"]) - HUMAN_SOURCE_LIMIT
        if hidden > 0:
            lines.append(f"  +{hidden} more source row(s); --json prints every row")
        if objective["quests"]:
            lines.append("  required by:")
            for quest in objective["quests"]:
                level = f" · level {quest['quest_level']}" if quest.get("quest_level") else ""
                zone = f" · {quest['zone']}" if quest.get("zone") else ""
                lines.append(f"    {quest['name']} (quest {quest['id']}){level}{zone}")
        lines.append(coverage_line)
        return lines
    quest = document["quest"]
    subhead = " · ".join(part for part in (
        f"level {quest['quest_level']}" if quest.get("quest_level") else "",
        f"requires {quest['required_level']}" if quest.get("required_level") else "",
        quest.get("zone") or "",
        quest.get("faction") or "",
    ) if part)
    lines.append(f"{quest['name']} (quest {quest['id']})" + (f" · {subhead}" if subhead else ""))
    lines.append(f"  starts at {quest.get('start_npc') or 'no starting NPC recorded'} "
                 f"· ends at {quest.get('end_npc') or 'no ending NPC recorded'}")
    if not document["objectives"]:
        lines.append("  no objective recorded for this quest")
    for objective in document["objectives"]:
        label = quest_data.OBJECTIVE_LABELS.get(objective["kind"],
                                                 objective["kind"] or "objective")
        count = f" x{objective['count']}" if objective.get("count") else ""
        lines.append(f"  [{label}] {objective['display_name']}{count} "
                     f"· {objective['status']}")
        if objective["note"]:
            lines.append(f"      {objective['note']}")
        for entry in objective["sources"][:HUMAN_SOURCE_LIMIT]:
            lines.append("      " + _human_source(entry))
        hidden = len(objective["sources"]) - HUMAN_SOURCE_LIMIT
        if hidden > 0:
            lines.append(f"      +{hidden} more source row(s); --json prints every row")
    lines.append(coverage_line)
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Quest objectives with their sources, from the read model and the KB.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--quest", help="quest id or exact/unique prefix of its name")
    group.add_argument("--objective", type=int, help="item id")
    group.add_argument("--coverage", action="store_true",
                       help="the resolvable-objective ratio for every item objective")
    parser.add_argument("--read-db", default="", help="default: the live read model")
    parser.add_argument("--kb-db", default="", help="default: the live wow_forever.db")
    parser.add_argument("--json", action="store_true", help="the document as JSON")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv or sys.argv[1:])
    if args.self_test:
        return self_test()
    if args.objective is not None and args.objective <= 0:
        parser.print_usage(sys.stderr)
        return 2
    read_db, kb_db = search.default_paths()
    read_db = args.read_db or read_db
    kb_db = args.kb_db or kb_db
    mode, value = "coverage", None
    if args.quest:
        mode, value = "quest", args.quest
    elif args.objective is not None:
        mode, value = "objective", args.objective
    elif not args.coverage:
        parser.print_usage(sys.stderr)
        return 2
    code, document = build(mode, read_db, kb_db, value)
    if args.json:
        print(json.dumps(document, indent=1, sort_keys=True))
    elif document.get("error"):
        print(document["error"], file=sys.stderr)
    else:
        print("\n".join(human_lines(document)))
    return code


# ---------------------------------------------------------------- self-test

def _fixture(root):
    """Two tiny databases shaped like the live pair."""
    read_path = root / "read.db"
    kb_path = root / "kb.db"
    read = sqlite3.connect(read_path)
    read.executescript("""
        CREATE TABLE r_quests(id INTEGER PRIMARY KEY, name TEXT, quest_level INTEGER,
            required_level INTEGER, faction TEXT, zone TEXT, start_npc TEXT,
            end_npc TEXT, wowhead TEXT);
        CREATE TABLE r_quest_objectives(quest_id INTEGER, ordinal INTEGER, kind TEXT,
            target_id INTEGER, target_name TEXT, count INTEGER, text TEXT);
        CREATE TABLE read_model_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO r_quests VALUES
            (1, 'Live Quest', 20, 18, 'Both', 'Testland', 'Giver', 'Ender', ''),
            (2, 'Vendor Quest', 10, 8, 'Both', 'Town', 'Merchant', 'Merchant', '');
        INSERT INTO r_quest_objectives VALUES
            (1, 0, 'item', 101, 'Live Reagent', 5, 'Live Reagent'),
            (1, 1, 'item', 102, NULL, 2, NULL),
            (1, 2, 'item', 103, NULL, 1, NULL),
            (1, 3, 'kill', 500, 'Test Beast', 3, 'Test Beast'),
            (2, 0, 'item', 104, 'Vendor Reagent', 1, 'Vendor Reagent');
        INSERT INTO read_model_meta VALUES
            ('build', '1.0.0'), ('built_at', '2026-01-01T00:00:00Z'),
            ('objectives_checked_at', '2026-01-02T00:00:00Z');
    """)
    read.commit()
    read.close()
    kb = sqlite3.connect(kb_path)
    kb.executescript("""
        CREATE TABLE item_sources(item_id INTEGER, kind TEXT, source_id INTEGER,
            name TEXT, min_level INTEGER, max_level INTEGER, zone TEXT, extra TEXT,
            chance REAL);
        INSERT INTO item_sources VALUES
            (101, 'drop', 7, 'Test Beast', 18, 20, 'Testland', '', 12.5),
            (101, 'drop', 0, 'World drop', 15, 25, NULL, '99 creatures', 0.01),
            (103, 'drop', 9, 'Cave Lurker', 19, 19, 'Testland', '', NULL),
            (104, 'vendor', 11, 'Merchant', NULL, NULL, 'Town', 'Trade Goods', NULL);
    """)
    kb.commit()
    kb.close()
    return read_path, kb_path


def self_test():
    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"PASS {label}")
        else:
            print(f"FAIL {label}" + (f": {detail}" if detail else ""))
            failures.append(label)

    with tempfile.TemporaryDirectory(prefix="quest-sources-selftest-") as tmp:
        read_db, kb_db = _fixture(Path(tmp))

        code, document = build("coverage", read_db, kb_db)
        count = document["coverage"]
        check("coverage exit 0", code == 0, code)
        check("coverage total counts the joined quests",
              count["objective_items"] == 4 and count["objective_rows"] == 4,
              count)
        check("coverage resolves the items with rows",
              count["resolved_items"] == 3, count)

        code, document = build("quest", read_db, kb_db, "Live Quest")
        check("quest by name exits 0", code == 0, code)
        objectives = document["objectives"]
        check("objectives are in stored order",
              [entry["ordinal"] for entry in objectives] == [0, 1, 2, 3])
        check("a live drop is live", objectives[0]["status"] == "live")
        check("the world-drop band is unverified, not live",
              any(entry["kind"] == "drop" and entry["status"] == "unverified"
                  for entry in objectives[0]["sources"]))
        check("an item with no rows says no source recorded",
              objectives[1]["status"] == "void"
              and objectives[1]["note"] == "no source recorded for item 102",
              objectives[1])
        check("a null target name prints item <id>",
              objectives[2]["display_name"] == "item 103", objectives[2]["display_name"])
        check("a kill objective does not pretend to be an item",
              objectives[3]["status"] == "not-applicable"
              and objectives[3]["sources"] == [])
        check("a drop with no chance is unverified",
              objectives[2]["sources"][0]["status"] == "unverified",
              objectives[2]["sources"])
        check("header carries the four standard fields",
              all(document["header"].get(key) for key in
                  ("db", "build", "generated_at", "content_checked_at")),
              document["header"])
        check("the schema id is in the document",
              document["schema"] == SCHEMA, document["schema"])
        text = "\n".join(human_lines(document))
        check("the human output carries the coverage line",
              "3 of 4 objective items resolve" in text, text)

        code, document = build("quest", read_db, kb_db, "Vendor Quest")
        sources = document["objectives"][0]["sources"]
        check("a vendor-only objective resolves live",
              document["objectives"][0]["status"] == "live"
              and sources[0]["kind"] == "vendor" and sources[0]["zone"] == "Town",
              sources)

        code, document = build("objective", read_db, kb_db, 104)
        check("objective mode answers an item id", code == 0
              and document["objective"]["quests"][0]["name"] == "Vendor Quest")
        code, document = build("objective", read_db, kb_db, 999)
        check("objective mode exits 1 for an unknown item", code == 1, code)

        code, document = build("quest", read_db, kb_db, "No Such Quest")
        check("an unknown quest exits 1", code == 1, code)
        code, document = build("none", read_db, kb_db)
        check("no mode is usage, exit 2", code == 2, code)

        code, document = build("quest", Path(tmp) / "absent.db", kb_db, 1)
        check("a missing read model is a named failure, exit 1",
              code == 1 and "no read model" in document["error"], document)

    if failures:
        print(f"FAIL self-test: {len(failures)} check(s) failed")
        return 1
    print("PASS self-test: the join, the statuses, the name rule and the coverage "
          "line all hold")
    return 0


if __name__ == "__main__":
    sys.exit(main())
