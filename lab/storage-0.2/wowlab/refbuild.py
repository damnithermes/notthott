"""Build the reference tables from real dumps, and prove the split is lossless.

Everything the client re-emits unchanged (item tooltips, spell icons, talent
node text, the activity list) is captured once per client build from the first
dump that carries it. `verify_against` re-derives those values from every other
dump and reports any disagreement, so a client patch that silently rewrites a
description shows up as a conflict instead of a corruption.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .dumpio import as_list, num, parse_dump, text


def _item_static(item: dict, build: str) -> dict | None:
    item_id = num(item.get("id"))
    if item_id is None:
        return None
    return {
        "client_build": build,
        "item_id": int(item_id),
        "name": text(item.get("name")),
        "type": text(item.get("type")),
        "sub_type": text(item.get("subType")),
        "class_id": num(item.get("classID")),
        "subclass_id": num(item.get("subclassID")),
        "quality": num(item.get("quality")),
        "sell_price": num(item.get("sellPrice")),
        "item_level": num(item.get("itemLevel")),
        "required_level": num(item.get("requiredLevel")),
        "bind_type": num(item.get("bindType")),
        "equip_loc": text(item.get("equipLoc")),
        "stats": json.dumps(item["stats"], sort_keys=True) if isinstance(item.get("stats"), dict) else None,
        "stat_tokens": json.dumps(item["statTokens"], sort_keys=True) if isinstance(item.get("statTokens"), dict) else None,
        "damage_min": num(item.get("damageMin")),
        "damage_max": num(item.get("damageMax")),
        "speed": num(item.get("speed")),
        "dps": num(item.get("dps")),
    }


def _merge_row(base: dict, extra: dict) -> dict:
    """Fill gaps from later dumps; older builds emit fewer fields, never different ones."""
    for key, value in extra.items():
        if value is not None and base.get(key) is None:
            base[key] = value
    return base


def collect(block: dict, build: str) -> dict:
    """Reference rows inside one character block, keyed by table."""
    items: dict[int, dict] = {}
    spells: dict[int, dict] = {}
    talents: dict[int, dict] = {}
    legacy: dict[int, dict] = {}
    activities: dict[int, dict] = {}

    def add_item(item):
        if not isinstance(item, dict):
            return
        row = _item_static(item, build)
        if not row:
            return
        items[row["item_id"]] = _merge_row(items.get(row["item_id"], row), row)

    for item in as_list((block.get("equipment") or {})):
        add_item(item)
    for bag in as_list(block.get("bags") or {}):
        if isinstance(bag, dict):
            for item in as_list(bag.get("items") or {}):
                add_item(item)
    for quest in as_list(block.get("quests") or {}):
        rewards = (quest or {}).get("rewards") or {}
        for item in as_list(rewards.get("choices") or {}):
            add_item(item)
        for item in as_list(rewards.get("items") or {}):
            add_item(item)
    for item in as_list((block.get("loot") or {}).get("items") or {}):
        add_item(item)

    for spell in as_list(block.get("spells") or {}):
        if not isinstance(spell, dict):
            continue
        sid = num(spell.get("id"))
        if sid is None:
            continue
        spells[int(sid)] = {
            "client_build": build, "spell_id": int(sid),
            "name": text(spell.get("name")), "rank": text(spell.get("rank")),
        }

    talents_block = block.get("talents") or {}
    for node in as_list(talents_block.get("nodes") or {}):
        if not isinstance(node, dict):
            continue
        sid = num(node.get("spellID"))
        if sid is None:
            continue
        talents[int(sid)] = {
            "client_build": build, "spell_id": int(sid),
            "tree": text(node.get("tree")), "name": text(node.get("name")),
            "pos_x": num(node.get("posX")), "pos_y": num(node.get("posY")),
            "row": num(node.get("row")), "col": num(node.get("column")),
            "max_rank": num(node.get("maxRank")),
        }

    for config in as_list((block.get("legacy") or {}).get("configs") or {}):
        if not isinstance(config, dict):
            continue
        for node in as_list(config.get("nodes") or {}):
            if not isinstance(node, dict):
                continue
            nid = num(node.get("nodeID"))
            if nid is None:
                continue
            legacy[int(nid)] = {
                "client_build": build, "node_id": int(nid),
                "spell_id": num(node.get("spellID")), "tree": text(node.get("tree")),
                "name": text(node.get("name")),
                "max_rank": num(node.get("maxRank")),
                "requires": json.dumps(node["requires"]) if isinstance(node.get("requires"), list) else None,
                "requires_spent": num(node.get("requiresSpent")),
                "pos_x": num(node.get("posX")), "pos_y": num(node.get("posY")),
                "row": num(node.get("row")), "col": num(node.get("column")),
            }

    for act in as_list((block.get("dungeons") or {}).get("activities") or {}):
        if not isinstance(act, dict):
            continue
        aid = num(act.get("id"))
        if aid is None:
            continue
        activities[int(aid)] = {
            "client_build": build, "activity_id": int(aid),
            "name": text(act.get("name")), "category": text(act.get("category")),
            "category_id": num(act.get("categoryID")), "group_id": num(act.get("groupID")),
            "min_level": num(act.get("minLevel")),
            "min_suggestion": num(act.get("minLevelSuggestion")),
            "max_suggestion": num(act.get("maxLevelSuggestion")),
            "max_players": num(act.get("maxPlayers")),
        }

    return {"items": items, "spells": spells, "talents": talents,
            "legacy": legacy, "activities": activities}


def build(dump_paths: list[Path]) -> tuple[dict, dict]:
    """Merge reference rows across dumps. Returns (tables, per-build metadata)."""
    tables = {k: {} for k in ("items", "spells", "talents", "legacy", "activities")}
    builds: dict[str, int] = defaultdict(int)
    for path in dump_paths:
        _, chars = parse_dump(path)
        for _key, block in chars.items():
            build = text(((block.get("character") or {}).get("clientBuild"))) or "unknown"
            builds[build] += 1
            found = collect(block, build)
            for name, rows in found.items():
                for row_id, row in rows.items():
                    existing = tables[name].get((build, row_id))
                    if existing is None:
                        tables[name][(build, row_id)] = row
                    else:
                        tables[name][(build, row_id)] = _merge_row(existing, row)
    return tables, dict(builds)


def verify_against(tables: dict, dump_paths: list[Path], fields: dict[str, list[str]]) -> dict:
    """Re-derive reference values from each dump and compare with the tables.

    A field the dump does not carry is not a disagreement: older addon builds
    emit fewer item fields. The property being tested is ref superset of dump —
    every value a dump *does* carry must be identical in the reference table.

    An empty string is also not a value. A capture that ran against a cold item
    cache writes `name = ""` for items it could not resolve; the live importer
    treats that as unknown (`id N (name unresolved)`), so the reference check
    counts it as absent rather than as a contradiction.
    """
    mismatches = []
    checked = 0
    absent = 0
    for path in dump_paths:
        _, chars = parse_dump(path)
        for _key, block in chars.items():
            build = text(((block.get("character") or {}).get("clientBuild"))) or "unknown"
            found = collect(block, build)
            for table, rows in found.items():
                for row_id, row in rows.items():
                    ref = tables[table].get((build, row_id))
                    if ref is None:
                        mismatches.append({"dump": path.name, "table": table, "id": row_id,
                                           "field": None, "error": "missing from reference"})
                        continue
                    for field in fields[table]:
                        value = row.get(field)
                        if value is None or (isinstance(value, str) and not value.strip()):
                            absent += 1
                            continue
                        checked += 1
                        if value != ref.get(field):
                            mismatches.append({"dump": path.name, "table": table, "id": row_id,
                                               "field": field, "dump_value": value,
                                               "ref_value": ref.get(field)})
    return {"checked": checked, "absent": absent, "mismatches": mismatches}
