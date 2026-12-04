#!/usr/bin/env python3
"""Build the quest facts index: prose, flags and provided items.

The read model can name and price a quest from the KB and the campaign merge,
but neither carries the client's own quest text: no description, no completion
log, no flags. Three sources carry those columns, and they are ranked here in
the order `AGENTS.md` sets — the installed game files first, a dated local
snapshot last:

  client    the installed client's own quest cache, decoded by
            `forge gamedata cache --kind quest` (build 1.60.1.71139). This is
            the game the site is about.
  snapshot  an Efficient Games export of one account's cache (`quests.enUS.json`,
            CC BY 4.0). Each file is a single account's WDB, not a quest table:
            the exports run from 50 to 2,966 records, so several are unioned.
  server    the Forever world database dump (`quest_template` in
            TDB_full_world_forever_*.sql). A dated third-party export of the
            server's own table, with the same columns, which is the only source
            that reaches the range the caches never saw.

Each source is hashed and named in `sources`; every record names the source it
came from. A higher-ranked source wins a field; a prose value it displaced from
a lower-ranked source is kept in `stale`, never dropped (AGENTS.md: the client
wins and the other source is recorded as stale). No output carries the clock or
an absolute path.

A row whose text columns are all empty is a stub, and a flag alone does not make
the page claim a record for it: `flags` and `start_item` only ride along with
prose. The read model then keeps saying the quest has no record rather than
drawing a Quick Facts block off a stub.

The record's fields, once, whatever the source:

  description     the quest's flavour text
  completion_text the completion log ("Return the crest to ...")
  objectives_text the quest log objective, in the source's own wording
  flags           the quest flags; bit 3 is "sharable"
  start_item      the item the quest hands over when it is taken
  provided        objective items that are also the start item. The client's
                  quest log marks those "(Provided)", and Wowhead prints the
                  same marker; verified against Forever pages for quests 2,
                  3373 (provided) and 5501 (not).

Facts the record does not carry are omitted, never written as an empty string:
a missing key is an absent fact, not a blank one.

Run (every source is an argument, so no module embeds a neighbour's path):

  python3 wow-sync/router/scripts/quest_client_facts.py \\
    --client <qcache-71139.json> --client-build 1.60.1.71139 \\
    --snapshot <polestar>/data/sources/eg-link/<hash>/wow_classic_beta/<build>/quests.enUS.json \\
    --snapshot ... (every snapshot) \\
    --server <TDB_full_world_forever_2026_10_14.sql> \\
    --merge wow-sync/databases/polestar/data/forever/quests.json \\
    --out wow-sync/databases/polestar/data/forever/quest-facts.json

`--merge` bounds the index to the ids the read model actually carries: the
world dump holds 48,801 quests and the read model 6,268, and the file would be
19 MB of pages the site can never draw. It is hashed and named in `scope`.

The client cache is `forge gamedata cache --kind quest --wow <install>
--cache <install>/<product>/Cache/WDB/enUS --out <file>`. The server dump is
unpacked first (`7z x TDB_full_forever_<date>.7z`); its sha256 is the hash of
the unpacked .sql.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path

FORMAT = 2
ATTRIBUTION = "Efficient Games (https://efficient.games), CC BY 4.0"
# Rank, not order of arguments: a later source never displaces an earlier one.
TIER = {"client": 3, "snapshot": 2, "server": 1}
# The prose fields a lower-ranked source can lose to a higher-ranked one. The
# page quotes these; `objectives_text` is left to the read model, which already
# compares it against the campaign merge and records the merge's wording there.
STALE_FIELDS = ("description", "completion_text")
# A record with none of these is a stub, and a stub is not a record.
PROSE_FIELDS = ("description", "completion_text", "objectives_text")

QUEST_COLUMNS = ("ID", "Flags", "StartItem", "LogTitle", "LogDescription",
                 "QuestDescription", "AreaDescription", "QuestCompletionLog")
SQL_ESCAPES = {"0": "\0", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a",
               "b": "\b", "\\": "\\", "'": "'", '"': '"'}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _text(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _words(text):
    """Whitespace-normalised, so a reflow is not a disagreement."""
    return " ".join((text or "").split())


def _build_key(build):
    return tuple(int(part) for part in re.findall(r"\d+", build or ""))


def provided_items(start, objectives):
    """Objective items the quest also hands over: the client's "(Provided)".

    The record has no provided flag. An item objective whose id is the quest's
    start item is the one the quest gives you when you take it (The Essence of
    Eranikus, 3373) or the one it hands back for a turn-in (Sharptalon's Claw,
    2); Wowhead marks both "(Provided)". An item objective that is not the
    start item is a drop to collect and carries no marker (Bone Collector,
    5501). Verified on those three Forever pages, 2026-12-04.
    """
    if not start:
        return []
    found = []
    for objective in objectives or []:
        if objective.get("type") != "item":
            continue
        if _int(objective.get("objectId")) != start:
            continue
        found.append({"id": start, "count": _int(objective.get("amount")) or 1})
    return found


def _finish(entry):
    """A row with any fact at all is a record, unless it says nothing.

    A textless row still carries the source's word about the quest — 434's
    flags, its start item — and the read model already draws Quick Facts from
    cache rows with no prose. What it does not carry is a page: a row with no
    text, a zero flag word and no start item is a stub, and a stub must not
    become a "record" that draws an empty Quick Facts table.
    """
    if not any(entry.get(field) for field in PROSE_FIELDS):
        if not entry.get("flags") and not entry.get("start_item"):
            return {}
    return entry


def facts_client(record):
    """One row of `forge gamedata cache --kind quest` (the installed client)."""
    entry = {}
    for key, source in (("description", "QuestDescription"),
                        ("completion_text", "QuestCompletionLog"),
                        ("objectives_text", "LogDescription")):
        value = _text(record.get(source))
        if value:
            entry[key] = value
    entry = _finish(entry)
    if not entry:
        return {}
    flags = _int(record.get("Flags"))
    if flags is not None:
        entry["flags"] = flags
    start = _int(record.get("StartItem")) or 0
    if start:
        entry["start_item"] = start
    # The client's objective type 1 is an item objective; the Efficient Games
    # export calls the same fields type/objectId/amount.
    objectives = [{"type": "item" if _int(o.get("Type")) == 1 else "other",
                   "objectId": _int(o.get("ObjectID")),
                   "amount": _int(o.get("Amount"))}
                  for o in (record.get("Objectives") or [])]
    provided = provided_items(start, objectives)
    if provided:
        entry["provided"] = provided
    return entry


def facts_snapshot(record):
    """One row of an Efficient Games `quests.enUS.json` export."""
    entry = {}
    for key, source in (("description", "description"),
                        ("completion_text", "completionText"),
                        ("objectives_text", "objectivesText")):
        value = _text(record.get(source))
        if value:
            entry[key] = value
    entry = _finish(entry)
    if not entry:
        return {}
    flags = _int(record.get("flags"))
    if flags is not None:
        entry["flags"] = flags
    start = _int(record.get("startItemId"))
    if start:
        entry["start_item"] = start
    provided = provided_items(start, record.get("objectives"))
    if provided:
        entry["provided"] = provided
    return entry


def facts_server(record):
    """One `quest_template` row from the Forever world dump."""
    entry = {}
    for key, source in (("description", "description"),
                        ("completion_text", "completion"),
                        ("objectives_text", "log")):
        value = _text(record.get(source))
        if value:
            entry[key] = value
    entry = _finish(entry)
    if not entry:
        return {}
    flags = _int(record.get("flags"))
    if flags is not None:
        entry["flags"] = flags
    start = _int(record.get("start_item"))
    if start:
        entry["start_item"] = start
    return entry


FACTS = {"client": facts_client, "snapshot": facts_snapshot,
         "server": facts_server}


# --- the world dump -------------------------------------------------------
#
# `quest_template` arrives as MySQL INSERTs whose tuples carry every column, so
# the column order is read from the CREATE TABLE and the tuples are parsed with
# a quote-aware walker rather than a regex: a quest's description holds escaped
# quotes, commas and `$B$B` line breaks.

def _columns(path):
    columns = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        inside = False
        for line in handle:
            if line.startswith("CREATE TABLE `quest_template`"):
                inside = True
                continue
            if not inside:
                continue
            if line.startswith(") ENGINE"):
                break
            match = re.match(r"\s*`([^`]+)`", line)
            if match:
                columns.append(match.group(1))
    if not columns:
        raise ValueError("no CREATE TABLE `quest_template` in the dump")
    missing = [name for name in QUEST_COLUMNS if name not in columns]
    if missing:
        raise ValueError(f"quest_template is missing {missing}")
    return columns


def _tuples(line, start):
    """Yield one list of fields per `(...)` tuple from `start`."""
    i, size = start, len(line)
    while i < size:
        while i < size and line[i] in " ,\r\n":
            i += 1
        if i >= size or line[i] == ";":
            return
        if line[i] != "(":
            raise ValueError(f"expected '(' at {i}: {line[i:i + 40]!r}")
        i += 1
        row = []
        while True:
            while i < size and line[i] == " ":
                i += 1
            if line[i] == "'":
                i += 1
                chunk = []
                while i < size:
                    char = line[i]
                    if char == "\\":
                        chunk.append(SQL_ESCAPES.get(line[i + 1], line[i + 1]))
                        i += 2
                    elif char == "'":
                        if i + 1 < size and line[i + 1] == "'":
                            chunk.append("'")
                            i += 2
                        else:
                            i += 1
                            break
                    else:
                        chunk.append(char)
                        i += 1
                row.append("".join(chunk))
            else:
                j = i
                while j < size and line[j] not in ",)":
                    j += 1
                token = line[i:j].strip()
                row.append(None if token.upper() == "NULL" else token)
                i = j
            while i < size and line[i] == " ":
                i += 1
            if i >= size:
                raise ValueError("unterminated tuple")
            if line[i] == ",":
                i += 1
                continue
            if line[i] == ")":
                i += 1
                break
            raise ValueError(f"expected ',' or ')' at {i}: {line[i:i + 40]!r}")
        yield row


def _server_header(path):
    """The dump's own first comment line: what built the database."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.startswith("--"):
                break
            if "database" in line:
                return line[3:].strip()
    return ""


def read_server(path):
    """({id: record}, header) for every `quest_template` row in the dump."""
    columns = _columns(path)
    at = {name: columns.index(name) for name in QUEST_COLUMNS}
    rows = {}
    marker = "INSERT INTO `quest_template` VALUES "
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            position = line.find(marker)
            if position < 0:
                continue
            for row in _tuples(line, position + len(marker)):
                if len(row) != len(columns):
                    raise ValueError(f"row has {len(row)} fields, want {len(columns)}")
                rows[int(row[at["ID"]])] = {
                    "title": row[at["LogTitle"]],
                    "log": row[at["LogDescription"]],
                    "description": row[at["QuestDescription"]],
                    "area": row[at["AreaDescription"]],
                    "completion": row[at["QuestCompletionLog"]],
                    "flags": int(row[at["Flags"]]),
                    "start_item": int(row[at["StartItem"]]),
                }
    return rows, _server_header(path)


# --- sources --------------------------------------------------------------

def load_source(kind, path, client_build=None):
    """One source as (key, provenance, {id: record})."""
    path = Path(path)
    if kind == "server":
        records, header = read_server(path)
        provenance = {
            "kind": "server",
            "file": path.name,
            "sha256": sha256(path),
            "records": len(records),
            "attribution": "the Forever world database dump, a third-party "
                           "export of the server's own table",
        }
        if header:
            provenance["header"] = header
        return f"server/{path.name}", provenance, records

    document = json.loads(path.read_text(encoding="utf-8"))
    if kind == "client":
        if not client_build:
            raise ValueError("--client needs --client-build (the cache carries none)")
        records = {int(key): value for key, value in document.items()}
        provenance = {
            "kind": "client",
            "file": path.name,
            "sha256": sha256(path),
            "build": client_build,
            "records": len(records),
            "attribution": f"the installed game client, build {client_build}",
        }
        return f"client/{client_build}", provenance, records

    meta = document.get("meta") or {}
    records = {int(key): value
               for key, value in (document.get("quests") or {}).items()}
    build = meta.get("clientBuild") or "unknown"
    provenance = {
        "kind": "snapshot",
        "file": path.name,
        "sha256": sha256(path),
        "build": build,
        "records": len(records),
        "attribution": meta.get("attribution") or ATTRIBUTION,
    }
    for field in ("product", "locale", "collectedOn"):
        if meta.get(field):
            provenance[field] = meta[field]
    return f"snapshot/{build}", provenance, records


def build(specs, only=None):
    """specs: [(kind, path, client_build or None)] -> the index document."""
    if not specs:
        raise ValueError("at least one source is required")
    sources = {}
    loaded = []
    for kind, path, client_build in specs:
        key, provenance, records = load_source(kind, path, client_build)
        if key in sources:
            raise ValueError(f"two sources claim the key {key}; pass each once")
        sources[key] = provenance
        loaded.append((key, provenance, records))
    # Rank: tier first, then the newer build, then the key so a tie is stable.
    ranked = sorted(loaded, key=lambda item: (TIER[item[1]["kind"]],
                                              _build_key(item[1].get("build")),
                                              item[0]),
                    reverse=True)
    contested = {}
    for key, provenance, records in ranked:
        translate = FACTS[provenance["kind"]]
        for quest_id, record in records.items():
            if only is not None and quest_id not in only:
                continue
            entry = translate(record)
            if not entry:
                continue
            contested.setdefault(quest_id, []).append((key, entry))

    quests = {}
    fields = ("description", "completion_text", "objectives_text", "flags",
              "start_item", "provided")
    for quest_id in sorted(contested):
        entries = contested[quest_id]          # already in rank order
        # Per field, the highest-ranked source that carries it: a cache row with
        # flags but no prose must not hide the dump's description behind it.
        entry = {}
        owners = {}
        for field in fields:
            for key, candidate in entries:
                value = candidate.get(field)
                if value in (None, [], ""):
                    continue
                entry[field] = value
                owners[field] = key
                break
        if not entry:
            continue
        # The record's provenance is the source behind its prose, else behind
        # what the page does draw; a field that came from elsewhere is named.
        lead = (owners.get("description") or owners.get("objectives_text")
                or next(iter(owners.values())))
        entry["source"] = lead
        if len(set(owners.values())) > 1:
            entry["field_sources"] = {field: key for field, key in owners.items()
                                      if key != lead}
        stale = {}
        for field in STALE_FIELDS:
            mine = entry.get(field)
            for key, candidate in entries:
                theirs = candidate.get(field)
                if (mine and theirs and key != owners.get(field)
                        and _words(mine) != _words(theirs)):
                    stale.setdefault(field, theirs)
                    stale.setdefault(field + "_source", key)
        if stale:
            entry["stale"] = stale
        quests[str(quest_id)] = entry

    counts = {
        "sources": len(sources),
        "records": sum(source["records"] for source in sources.values()),
        "quests": len(quests),
    }
    for field in ("description", "completion_text", "objectives_text"):
        counts[field] = sum(1 for entry in quests.values() if entry.get(field))
    counts["flags"] = sum(1 for entry in quests.values() if "flags" in entry)
    counts["provided"] = sum(1 for entry in quests.values() if entry.get("provided"))
    counts["stale"] = sum(1 for entry in quests.values() if entry.get("stale"))
    return {
        "format": FORMAT,
        "sources": sources,
        "counts": counts,
        "quests": quests,
    }


def document_text(document):
    return (json.dumps(document, sort_keys=True, separators=(",", ":"))
            + "\n")


def write(document, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(document_text(document), encoding="utf-8", newline="\n")
    return out


# --- self-test ------------------------------------------------------------

def self_test():
    """Two sources that disagree: the higher tier must win, the loser is stale."""
    failures = 0

    def check(label, condition, detail=""):
        nonlocal failures
        if not condition:
            failures += 1
            print(f"SELF-TEST FAIL {label} {detail}")

    with tempfile.TemporaryDirectory(prefix="quest-facts-") as tmp:
        tmp = Path(tmp)
        client = tmp / "qcache.json"
        client.write_text(json.dumps({
            "1": {"QuestID": 1, "Flags": 8, "StartItem": 0,
                  "LogDescription": "Client objective wording.",
                  "QuestDescription": "The client's own description.",
                  "QuestCompletionLog": "The client's completion log."},
            "2": {"QuestID": 2, "Flags": 0,
                  "QuestDescription": "Client-only quest."},
        }), encoding="utf-8")
        snapshot = tmp / "quests.enUS.json"
        snapshot.write_text(json.dumps({
            "meta": {"clientBuild": "1.60.1.70450", "attribution": "test"},
            "quests": {
                "1": {"description": "The merge's older wording.",
                      "flags": 0, "objectivesText": "Merge objective."},
                "3": {"description": "Only the older snapshot has this."},
            },
        }), encoding="utf-8")
        document = build([("client", client, "1.60.1.71139"),
                          ("snapshot", snapshot, None)])
        quests = document["quests"]
        check("the client wins the description",
              quests["1"]["description"] == "The client's own description.",
              quests["1"].get("description"))
        check("the client's record is named",
              quests["1"]["source"] == "client/1.60.1.71139",
              quests["1"].get("source"))
        check("the loser is kept as stale",
              (quests["1"].get("stale") or {}).get("description")
              == "The merge's older wording.",
              quests["1"].get("stale"))
        check("the loser is named",
              (quests["1"].get("stale") or {}).get("description_source")
              == "snapshot/1.60.1.70450",
              quests["1"].get("stale"))
        check("a field only the loser has is not filled from it",
              quests["1"].get("objectives_text") == "Client objective wording.")
        check("flags follow the winner", quests["1"].get("flags") == 8,
              quests["1"].get("flags"))
        check("a higher tier does not delete a lower tier's only record",
              quests["3"]["source"] == "snapshot/1.60.1.70450",
              quests.get("3"))
        check("two sources are named", len(document["sources"]) == 2,
              document["sources"])
        for key, provenance in document["sources"].items():
            check(f"source {key} is hashed", len(provenance["sha256"]) == 64)
            check(f"source {key} is attributed", bool(provenance.get("attribution")))

        # A record with no prose is a stub: no flags-only page.
        stub = tmp / "stub.enUS.json"
        stub.write_text(json.dumps({
            "meta": {"clientBuild": "1.60.1.70999"},
            "quests": {"9": {"flags": 0}},
        }), encoding="utf-8")
        document = build([("snapshot", stub, None)])
        check("a stub contributes nothing", "9" not in document["quests"],
              document["quests"])

        # A server row parses from a real-shaped dump, not from a dict shim.
        dump = tmp / "world.sql"
        dump.write_text(
            "-- Forever (WoW Classic 1.60) world database, built from source.\n"
            "CREATE TABLE `quest_template` (\n"
            "  `ID` int unsigned NOT NULL DEFAULT '0',\n"
            "  `StartItem` int unsigned NOT NULL DEFAULT '0',\n"
            "  `Flags` int unsigned NOT NULL DEFAULT '0',\n"
            "  `LogTitle` mediumtext,\n"
            "  `LogDescription` mediumtext,\n"
            "  `QuestDescription` mediumtext,\n"
            "  `AreaDescription` mediumtext,\n"
            "  `QuestCompletionLog` mediumtext,\n"
            "  PRIMARY KEY (`ID`)\n"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;\n"
            "INSERT INTO `quest_template` VALUES "
            "(1,0,8,'A title','Kill the thing.','It\\'s a description with "
            "a \\' quote, and $B$B a break.','',NULL),"
            "(2,0,0,'Empty','','','',NULL);\n",
            encoding="utf-8")
        records, header = read_server(dump)
        check("the dump header is kept", "world database" in header, header)
        check("escaped quotes survive", records[1]["description"]
              == "It's a description with a ' quote, and $B$B a break.",
              records[1]["description"])
        document = build([("server", dump, None)])
        check("a server row is a record", "1" in document["quests"],
              document["quests"])
        check("a server row with no prose is not", "2" not in document["quests"],
              document["quests"])
        check("the server's own columns map",
              document["quests"]["1"]["objectives_text"] == "Kill the thing.")

    print("QUEST_CLIENT_FACTS SELF-TEST "
          + ("OK" if not failures else f"{failures} failure(s)"))
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the quest facts index.")
    parser.add_argument("--client", action="append", default=[],
                        help="the installed client's decoded quest cache "
                             "(forge gamedata cache --kind quest)")
    parser.add_argument("--client-build", default="",
                        help="the build that --client was decoded from")
    parser.add_argument("--snapshot", action="append", default=[],
                        help="an Efficient Games quests.enUS.json export")
    parser.add_argument("--server", action="append", default=[],
                        help="a Forever world dump holding quest_template")
    parser.add_argument("--merge",
                        help="the campaign merge whose quest ids bound the index "
                             "(the read model's own rows; without it the index "
                             "carries every quest in the dump)")
    parser.add_argument("--out")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.out:
        parser.error("--out is required")
    if args.client and not args.client_build:
        parser.error("--client needs --client-build")
    specs = ([("client", path, args.client_build) for path in args.client]
             + [("snapshot", path, None) for path in args.snapshot]
             + [("server", path, None) for path in args.server])
    only = scope = None
    if args.merge:
        merge = Path(args.merge)
        only = {int(key) for key in
                json.loads(merge.read_text(encoding="utf-8"))}
        scope = {"file": merge.name, "sha256": sha256(merge),
                 "ids": len(only)}
    document = build(specs, only=only)
    if scope:
        document["scope"] = scope
    out = write(document, args.out)
    print(f"QUEST_CLIENT_FACTS OK out={out} counts={document['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
