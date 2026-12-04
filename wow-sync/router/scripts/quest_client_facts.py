#!/usr/bin/env python3
"""Build the quest client-facts index: prose, flags and provided items.

The read model can name and price a quest from the KB and the campaign merge,
but neither carries the client's own quest text: no description, no completion
log, no flags. Those live in the client quest cache (the Efficient Games export,
`quests.enUS.json`, CC BY 4.0). This index copies exactly those facts into
wow-sync's own data folder, so `wow_read_build.py` stays inside the module the
same way `quest_entities.py` does for giver names:

  description     the quest's flavour text
  completion_text the completion log ("Return the crest to ...")
  flags           the client's quest flags; bit 3 is "sharable"
  start_item      the item the quest hands over when it is taken
  objectives_text the quest log objective, in the client's own wording
  provided        objective items that are also the start item. The client's
                  quest log marks those "(Provided)", and Wowhead prints the
                  same marker; verified against Forever pages for quests 2,
                  3373 (provided) and 5501 (not).

Facts the record does not carry are omitted, never written as an empty string:
a missing key is an absent fact, not a blank one. Every input is hashed and
neither the clock nor an absolute path reaches the output.

Run (the argument is the polestar snapshot's own cache export; it is required so
no module embeds a neighbour's path):

  python3 wow-sync/router/scripts/quest_client_facts.py \\
    --quests <polestar>/data/sources/eg-link/<hash>/wow_classic_beta/<build>/quests.enUS.json \\
    --out wow-sync/databases/polestar/data/forever/quest-facts.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

FORMAT = 1
ATTRIBUTION = "Efficient Games (https://efficient.games), CC BY 4.0"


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


def provided_items(record):
    """Objective items the quest also hands over: the client's "(Provided)".

    The record has no provided flag. An item objective whose id is the quest's
    start item is the one the quest gives you when you take it (The Essence of
    Eranikus, 3373) or the one it hands back for a turn-in (Sharptalon's Claw,
    2); Wowhead marks both "(Provided)". An item objective that is not the
    start item is a drop to collect and carries no marker (Bone Collector,
    5501). Verified on those three Forever pages, 2026-12-04.
    """
    start = _int(record.get("startItemId"))
    if not start:
        return []
    found = []
    for objective in record.get("objectives") or []:
        if objective.get("type") != "item":
            continue
        if _int(objective.get("objectId")) != start:
            continue
        found.append({"id": start, "count": _int(objective.get("amount")) or 1})
    return found


def facts(record):
    entry = {}
    for key, source in (("description", "description"),
                        ("completion_text", "completionText"),
                        ("objectives_text", "objectivesText")):
        value = _text(record.get(source))
        if value:
            entry[key] = value
    flags = _int(record.get("flags"))
    if flags is not None:
        entry["flags"] = flags
    start = _int(record.get("startItemId"))
    if start:
        entry["start_item"] = start
    provided = provided_items(record)
    if provided:
        entry["provided"] = provided
    return entry


def build(quests_path):
    document = json.loads(Path(quests_path).read_text(encoding="utf-8"))
    records = document.get("quests") or {}
    meta = document.get("meta") or {}
    out = {}
    for key in sorted(records, key=lambda k: int(k)):
        entry = facts(records[key])
        if entry:
            out[str(int(key))] = entry
    return {
        "format": FORMAT,
        "sources": {
            "quests": {
                "file": Path(quests_path).name,
                "sha256": sha256(quests_path),
                "build": meta.get("clientBuild") or "",
                "attribution": meta.get("attribution") or ATTRIBUTION,
                "dataset": meta.get("dataset") or "quests",
                "locale": meta.get("locale") or "",
            }
        },
        "counts": {
            "records": len(records),
            "quests": len(out),
            "description": sum(1 for v in out.values() if v.get("description")),
            "completion_text": sum(1 for v in out.values() if v.get("completion_text")),
            "flags": sum(1 for v in out.values() if "flags" in v),
            "provided": sum(1 for v in out.values() if v.get("provided")),
        },
        "quests": out,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the quest client-facts index.")
    parser.add_argument("--quests", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    document = build(args.quests)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(document, sort_keys=True, separators=(",", ":"))
                   + "\n", encoding="utf-8", newline="\n")
    print(f"QUEST_CLIENT_FACTS OK out={out} counts={document['counts']}")


if __name__ == "__main__":
    main()
