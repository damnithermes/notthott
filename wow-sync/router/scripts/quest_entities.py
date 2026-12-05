#!/usr/bin/env python3
"""Build the quest entity index: names and start/end links for quest rows.

The read model can name a quest from `quests.json` alone, but not the NPC,
object or item behind a giver id: the KB is a strict subset of the merge and
the custom-band ids (228956, 256222, 264770) are absent from it and from the
client export. It can also not know a giver the merge left empty (96335).

This index carries exactly those two facts, copied from the polestar snapshot
and the Forever addon DB, so `wow_read_build.py` stays inside wow-sync:

  names  id -> name per kind, for every id a quest start/end block references
  links  quest -> [(kind, id), ...] start/end, for every quest the addon DB has

Every input is hashed into the output. There is no clock and no absolute path:
the same snapshot always produces the same file, and a different one is visible
as a different hash rather than an unexplained diff.

Run (the paths are the polestar checkout and its forever-db; arguments are
required so no module embeds a neighbour's path):

  python3 wow-sync/router/scripts/quest_entities.py \\
    --quests   <polestar>/data/forever/quests.json \\
    --npcs     <polestar>/data/forever/npcs.json \\
    --objects  <polestar>/data/forever/objects.json \\
    --items    <polestar>/data/forever/items.json \\
    --starts   <polestar>/forever-db/data/quest_start.jsonl \\
    --ends     <polestar>/forever-db/data/quest_end.jsonl \\
    --out      wow-sync/databases/polestar/data/forever/quest-entities.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

FORMAT = 1


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def build(quests_path, npcs_path, objects_path, items_path, starts_path,
          ends_path):
    quests = _load_json(quests_path)
    npcs = _load_json(npcs_path)
    objects = _load_json(objects_path)
    items = _load_json(items_path)

    referenced = {"npc": set(), "object": set(), "item": set()}
    for row in quests.values():
        for field in ("start", "end"):
            block = row.get(field) or {}
            for kind in referenced:
                referenced[kind].update(int(i) for i in block.get(kind) or [])

    links = {}
    for path, field in ((starts_path, "start"), (ends_path, "end")):
        for row in _jsonl(path):
            quest_id = str(int(row["quest"]))
            if quest_id not in quests:
                continue
            entry = links.setdefault(quest_id, {})
            entry.setdefault(field, set()).add((row["kind"], int(row["id"])))
    for entry in links.values():
        for field in entry:
            for kind, target in entry[field]:
                referenced.setdefault(kind, set()).add(target)
            entry[field] = [list(pair) for pair in sorted(entry[field])]

    catalogue = {"npc": npcs, "object": objects, "item": items}
    names = {}
    missing = {}
    for kind, wanted in referenced.items():
        found = {}
        absent = []
        for ident in sorted(wanted):
            row = catalogue[kind].get(str(ident)) or {}
            if row.get("name"):
                found[str(ident)] = row["name"]
            else:
                absent.append(ident)
        names[kind] = found
        if absent:
            missing[kind] = absent

    sources = {}
    for name, path in (("quests", quests_path), ("npcs", npcs_path),
                       ("objects", objects_path), ("items", items_path),
                       ("starts", starts_path), ("ends", ends_path)):
        path = Path(path)
        sources[name] = {"file": path.name, "sha256": sha256(path)}
    return {
        "format": FORMAT,
        "sources": sources,
        "counts": {
            "quests": len(quests),
            "names": {kind: len(found) for kind, found in names.items()},
            "links": len(links),
            "missing": {kind: len(absent) for kind, absent in missing.items()},
        },
        "missing": missing,
        "names": names,
        "links": links,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the quest entity index.")
    for flag in ("--quests", "--npcs", "--objects", "--items", "--starts",
                 "--ends", "--out"):
        parser.add_argument(flag, required=True)
    args = parser.parse_args(argv)
    document = build(args.quests, args.npcs, args.objects, args.items,
                     args.starts, args.ends)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(document, sort_keys=True, separators=(",", ":"))
                   + "\n", encoding="utf-8", newline="\n")
    print(f"QUEST_ENTITIES OK out={out} counts={document['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
