"""Measure what a lean addon export would cost.

Projects a real dump down to state only (the shape addon 0.22 would emit) and
compares it with the dump the client writes today. The comparison is what tells
us whether the addon refactor is worth doing, so it runs on real data rather
than on an estimate.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import codec
from .dumpio import as_list, num, text, wsync


def project(block: dict) -> dict:
    """State-only export projection for one dump block."""
    ch = block.get("character") or {}
    guild = block.get("guild") or {}
    talents = block.get("talents") or {}
    ids, _ = wsync.quest_ids_from_block(block)

    export = {
        "schema": 3,
        "addonVersion": text(ch.get("addonVersion")),
        "clientBuild": text(ch.get("clientBuild")),
        "capturedAt": num(block.get("dumpedAt")),
        "character": {k: ch.get(k) for k in
                      ("name", "nameFull", "level", "class", "classToken", "race", "raceToken",
                       "faction", "zone", "subZone", "mapID", "x", "y", "bindLocation",
                       "moneyCopper", "xp", "xpMax", "restedXp", "maxQuests", "resting")},
        "questsCompleted": codec.encode(ids),
        "questsOpen": [{"id": num(q.get("id")), "complete": bool(q.get("complete")),
                        "objectives": [[num(o.get("have")), num(o.get("need")), bool(o.get("done"))]
                                       for o in as_list(q.get("objectives") or {})]}
                       for q in as_list(block.get("quests") or {}) if isinstance(q, dict)],
        "equipment": [{"slot": text(i.get("slot")), "id": num(i.get("id")),
                       "durability": num(i.get("durability")), "max": num(i.get("durabilityMax"))}
                      for i in as_list(block.get("equipment") or {}) if isinstance(i, dict)],
        "bags": [{"bag": num(b.get("index")), "items": [[num(i.get("slot")), num(i.get("id")),
                                                        num(i.get("count"))]
                                                       for i in as_list(b.get("items") or {})
                                                       if isinstance(i, dict)]}
                 for b in as_list(block.get("bags") or {}) if isinstance(b, dict)],
        "reputation": [{"name": text(r.get("name")), "standing": text(r.get("standing")),
                        "value": num(r.get("value"))} for r in as_list(block.get("reputation") or {})],
        "professions": [{"id": num(p.get("skillID")), "rank": num(p.get("rank"))}
                        for p in as_list(block.get("professions") or {})],
        "talents": {"spent": num(talents.get("spent")), "unspent": num(talents.get("unspent")),
                    "trees": [[text(t.get("name")), num(t.get("points"))]
                              for t in as_list(talents.get("trees") or {})],
                    "nodes": [[num(n.get("spellID")), num(n.get("rank"))]
                              for n in as_list(talents.get("nodes") or {})]},
        "legacy": [{"node": num(n.get("nodeID")), "rank": num(n.get("rank"))}
                   for c in as_list((block.get("legacy") or {}).get("configs") or {})
                   if isinstance(c, dict)
                   for n in as_list(c.get("nodes") or {}) if isinstance(n, dict)],
        "spells": sorted({num(s.get("id")) for s in as_list(block.get("spells") or {})
                          if isinstance(s, dict) and num(s.get("id")) is not None}),
        "actionBars": [[num(b.get("bar")), num(b.get("slot")), text(b.get("kind")), num(b.get("id"))]
                       for b in as_list(block.get("actionBars") or {}) if isinstance(b, dict)],
        "auras": [[num(a.get("id")), num(a.get("stacks")), num(a.get("expiresAt"))]
                  for a in as_list(block.get("auras") or {})],
        "currencies": [[num(c.get("id")), num(c.get("quantity"))]
                       for c in as_list(block.get("currencies") or {})],
        "cooldowns": [[text(c.get("kind")), num(c.get("id")), num(c.get("readyAt"))]
                      for c in as_list(block.get("cooldowns") or {})],
        "stats": block.get("stats") or {},
        "pvp": block.get("pvp") or {},
        "played": block.get("played") or {},
        "events": [[num(e.get("at")), text(e.get("kind"))]
                   for e in as_list((block.get("eventLog") or {}).get("entries") or {})],
    }
    if guild.get("inGuild"):
        export["guild"] = {"name": text(guild.get("name")), "rank": text(guild.get("rank")),
                           "rankIndex": num(guild.get("rankIndex")),
                           "members": [[text(m.get("name")), num(m.get("level")), text(m.get("class")),
                                        num(m.get("rankIndex")), bool(m.get("online"))]
                                       for m in as_list(guild.get("members") or {})]}
    return export


def payload_bytes(obj) -> int:
    """Serialized payload, counting strings by length and numbers by 8 bytes.

    Compares like with like: the client pretty-prints Lua, so file size is
    dominated by whitespace and key repetition, not by what has to travel.
    """
    if isinstance(obj, str):
        return len(obj)
    if isinstance(obj, bool) or isinstance(obj, (int, float)):
        return 8
    if isinstance(obj, list):
        return sum(payload_bytes(x) for x in obj)
    if isinstance(obj, dict):
        return sum(len(str(k)) + 2 + payload_bytes(v) for k, v in obj.items())
    return 0


def measure(path: Path, block: dict) -> dict:
    """Compare the dump on disk with the projection of the same dump."""
    lean = project(block)
    lean_text = json.dumps(lean, separators=(",", ":"))
    quests = lean["questsCompleted"]
    ids, _ = wsync.quest_ids_from_block(block)
    array_text = "{" + ",".join(str(q) for q in ids) + "}"
    dump_payload = payload_bytes(block)
    lean_payload = payload_bytes(lean)
    return {
        "dump": path.name,
        "file_bytes": path.stat().st_size,
        "dump_payload": dump_payload,
        "lean_payload": lean_payload,
        "lean_json_bytes": len(lean_text.encode("utf-8")),
        "quests": len(ids),
        "quests_array_bytes": len(array_text),
        "quests_codec_bytes": len(quests),
        "ratio": round(dump_payload / max(lean_payload, 1), 2),
    }
