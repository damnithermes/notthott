"""(schema_id, document) -> blocks.

This is the second seam in the design: a document's schema id names its shape,
and every shape becomes a list of blocks. A renderer turns blocks into HTML or
terminal text; no document or block knows what a page looks like.

An unmapped schema id raises. Dumping raw JSON onto a page is not a fallback,
it is the bug this module exists to prevent.
"""
from __future__ import annotations

from typing import NoReturn

import search

QUALITY_CLASS = {
    0: "poor", 1: "common", 2: "uncommon", 3: "rare", 4: "epic",
    5: "legendary", 6: "artifact", 7: "heirloom",
}

# Fixed order and headings; a source kind that is not here is not rendered,
# which is why the coverage gate pins this tuple.
SOURCE_SECTIONS = (
    ("drop", "Dropped by", ("Source", "Level", "Zone", "Type", "Chance")),
    ("vendor", "Sold by", ("Vendor", "Zone", "Title")),
    ("quest", "Rewarded by", ("Quest", "Level", "Faction", "Zone")),
    ("object", "Found in objects", ("Object", "Detail")),
    ("container", "Found in containers", ("Container", "Detail")),
    ("crafted", "Crafted by", ("Profession", "Skill", "Detail")),
)

STAT_LABELS = (
    ("agility", "Agility"),
    ("strength", "Strength"),
    ("stamina", "Stamina"),
    ("intellect", "Intellect"),
    ("spirit", "Spirit"),
    ("attack_power", "Attack Power"),
    ("ranged_attack_power", "Ranged Attack Power"),
    ("hit", "Hit"),
    ("crit", "Critical Strike"),
    ("haste", "Haste"),
    ("spell_power", "Spell Power"),
    ("healing", "Healing"),
    ("spell_damage", "Spell Damage"),
    ("mp5", "Mana per 5 sec"),
    ("defense", "Defense"),
    ("dodge", "Dodge"),
    ("parry", "Parry"),
    ("block", "Block"),
    ("block_value", "Block Value"),
    ("bonus_armor", "Bonus Armor"),
    ("fire_res", "Fire Resistance"),
    ("frost_res", "Frost Resistance"),
    ("nature_res", "Nature Resistance"),
    ("shadow_res", "Shadow Resistance"),
    ("arcane_res", "Arcane Resistance"),
)

TOOLTIP_STAT_LIMIT = 8


def quality_name(value, fallback=None):
    if fallback:
        return fallback
    return search.QUALITY_NAMES.get(value, "")


def quality_class(value):
    return QUALITY_CLASS.get(value, "common")


def money(copper):
    """Copper to the game's gold/silver/copper notation; stable spacing."""
    if copper in (None, 0):
        return "0c"
    copper = int(copper)
    if copper < 0:
        return "0c"
    gold, rest = divmod(copper, 10000)
    silver, bronze = divmod(rest, 100)
    parts = []
    if gold:
        parts.append(f"{gold}g")
    if silver:
        parts.append(f"{silver}s")
    if bronze or not parts:
        parts.append(f"{bronze}c")
    return " ".join(parts)


def percent(chance):
    if chance in (None, ""):
        return ""
    value = float(chance)
    if value == 0:
        return "0%"
    return f"{value:g}%"


def level_range(low, high):
    if low in (None, "") and high in (None, ""):
        return ""
    if low == high or high in (None, ""):
        return str(low)
    if low in (None, ""):
        return str(high)
    return f"{low}-{high}"


def _cell(text, href=None, quality=None, item_id=None):
    return {"text": "" if text is None else str(text),
            "href": href, "quality": quality, "item_id": item_id}


def _unknown_schema(schema_id) -> NoReturn:
    raise KeyError(f"unmapped schema id: {schema_id!r}")


def _search_rows(document):
    rows = []
    for entry in document["items"]:
        quality = entry.get("quality")
        detail = " · ".join(
            part for part in (quality_name(quality), entry.get("item_class")) if part
        )
        rows.append([
            _cell(entry["name"], href=f"/item/{entry['id']}", quality=quality,
                  item_id=entry["id"]),
            _cell("Item"),
            _cell(detail),
        ])
    for entry in document["quests"]:
        detail = " · ".join(
            part for part in (
                f"Level {entry['quest_level']}" if entry.get("quest_level") else "",
                entry.get("zone") or "",
            ) if part
        )
        rows.append([_cell(entry["name"]), _cell("Quest"), _cell(detail)])
    for entry in document["npcs"]:
        detail = " · ".join(
            part for part in (entry.get("zone"), entry.get("faction")) if part
        )
        rows.append([_cell(entry["name"]), _cell("NPC"), _cell(detail)])
    return rows


def _footer(document):
    counts = document.get("counts") or {}
    bits = [
        f"{counts[key]:,} {label}" for key, label in
        (("items", "items"), ("quests", "quests"), ("npcs", "NPCs"))
        if isinstance(counts.get(key), int)
    ]
    lines = []
    if bits:
        lines.append("Read model: " + " · ".join(bits))
    if document.get("built_at"):
        lines.append("Built " + document["built_at"])
    lines.append(
        "Data from the WoW Forever database. Not affiliated with Blizzard "
        "Entertainment."
    )
    return {"kind": "footer", "lines": lines}


def _search_block(term):
    return {
        "kind": "search",
        "action": "/search",
        "name": "q",
        "value": term,
        "placeholder": "Search items, quests and NPCs",
        "submit": "Search",
    }


def _source_rows(kind, entries):
    rows = []
    for entry in entries:
        if kind == "drop":
            rows.append([
                _cell(entry.get("name")), _cell(level_range(entry.get("min_level"),
                                                            entry.get("max_level"))),
                _cell(entry.get("zone")), _cell(entry.get("extra")),
                _cell(percent(entry.get("chance"))),
            ])
        elif kind == "vendor":
            rows.append([_cell(entry.get("name")), _cell(entry.get("zone")),
                         _cell(entry.get("extra"))])
        elif kind == "quest":
            rows.append([_cell(entry.get("name")), _cell(entry.get("min_level")),
                         _cell(entry.get("extra")), _cell(entry.get("zone"))])
        elif kind == "crafted":
            rows.append([_cell(entry.get("name")), _cell(entry.get("min_level")),
                         _cell(entry.get("extra"))])
        else:
            rows.append([_cell(entry.get("name")), _cell(entry.get("extra"))])
    return rows


def _stat_lines(item):
    lines = []
    for key, label in STAT_LABELS:
        value = item.get(key)
        if value in (None, 0, ""):
            continue
        lines.append(f"+{value} {label}")
    if item.get("armor"):
        lines.insert(0, f"{item['armor']} Armor")
    other = item.get("other_stats")
    if other:
        lines.append(str(other))
    return lines


def _damage(item):
    if not item.get("min_damage") and not item.get("max_damage"):
        return ""
    low = item.get("min_damage") or 0
    high = item.get("max_damage") or low
    return f"{low} - {high} Damage"


def _item_meta(item):
    meta = []
    first = " · ".join(
        part for part in (quality_name(item.get("quality"), item.get("quality_name")),
                          item.get("bonding")) if part
    )
    if first:
        meta.append(first)
    if item.get("is_unique"):
        meta.append("Unique")
    second = " · ".join(
        part for part in (item.get("slot"), item.get("subclass") or item.get("item_class"))
        if part
    )
    if second:
        meta.append(second)
    third = " · ".join(
        part for part in (
            f"Item Level {item['item_level']}" if item.get("item_level") else "",
            f"Requires Level {item['required_level']}" if item.get("required_level") else "",
        ) if part
    )
    if third:
        meta.append(third)
    return meta


def _item_card(item, compact=False):
    stats = _stat_lines(item)
    if compact:
        stats = stats[:TOOLTIP_STAT_LIMIT]
    dps = item.get("dps")
    if dps:
        dps_line = f"({dps} damage per second"
        dps_line += ", approximate)" if item.get("dps_approx") else ")"
    else:
        dps_line = ""
    effects = "" if compact else (item.get("effects") or "")
    source = item.get("source_summary") or ""
    if compact and len(source) > 160:
        source = source[:157].rstrip() + "..."
    return {
        "kind": "item-tooltip",
        "compact": compact,
        "name": item.get("name") or "",
        "quality": item.get("quality"),
        "quality_name": quality_name(item.get("quality"), item.get("quality_name")),
        "meta": _item_meta(item),
        "damage": _damage(item),
        "speed": f"Speed {item['speed']:.2f}" if item.get("speed") else "",
        "dps": dps_line,
        "stats": stats,
        "effects": effects,
        "source": source,
        "sell": money(item.get("sell_price_copper")),
        "wowhead": item.get("wowhead") or "",
    }


def search_results(document):
    term = document.get("term") or ""
    blocks = [
        {
            "kind": "page",
            "title": f"Search: {term} — Notthott" if term else "Notthott — World of Warcraft Database",
            "heading": "",
            "subhead": "",
        },
        _search_block(term),
    ]
    if document.get("short"):
        blocks.append({
            "kind": "notice",
            "text": f"Type at least {search.MIN_TERM} characters to search.",
        })
    elif not term:
        counts = document.get("counts") or {}
        total = sum(counts.get(key, 0) for key in ("items", "quests", "npcs")
                    if isinstance(counts.get(key), int))
        text = "Search the database"
        if total:
            text = f"Search {total:,} items, quests and NPCs."
        blocks.append({"kind": "notice", "text": text})
    else:
        rows = _search_rows(document)
        total = len(rows)
        title = f'{total} result{"" if total == 1 else "s"} for "{term}"'
        if total:
            blocks.append({
                "kind": "section",
                "title": title,
                "columns": ["Name", "Kind", "Detail"],
                "rows": rows,
            })
        else:
            blocks.append({"kind": "notice",
                           "text": f'No results for "{term}".'})
    blocks.append(_footer(document))
    return blocks


def item_page(document):
    item = document["item"]
    blocks = [
        {
            "kind": "page",
            "title": f"{item['name']} — Notthott",
            "heading": item["name"],
            "quality": item.get("quality"),
            "subhead": " · ".join(
                part for part in (
                    quality_name(item.get("quality"), item.get("quality_name")),
                    item.get("subclass") or item.get("item_class"),
                ) if part
            ),
        },
        _search_block(""),
        _item_card(item, compact=False),
    ]
    sources = document.get("sources") or []
    if item.get("source_summary"):
        blocks.append({"kind": "prose", "title": "Where it comes from",
                       "text": item["source_summary"]})
    known_kinds = {kind for kind, _, _ in SOURCE_SECTIONS}
    unlisted = {}
    for entry in sources:
        kind = entry.get("kind")
        if kind not in known_kinds:
            unlisted[kind] = unlisted.get(kind, 0) + 1
    rendered = False
    for kind, heading, columns in SOURCE_SECTIONS:
        entries = [entry for entry in sources if entry.get("kind") == kind]
        if not entries:
            continue
        blocks.append({
            "kind": "section",
            "title": f"{heading} ({len(entries)})",
            "columns": list(columns),
            "rows": _source_rows(kind, entries),
        })
        rendered = True
    if unlisted:
        # An unlisted kind is a fact about the item, not the absence of one:
        # saying "no source is recorded" here would be false.
        parts = []
        for kind, count in sorted(unlisted.items(), key=lambda pair: str(pair[0])):
            noun = "row" if count == 1 else "rows"
            parts.append(f"{str(kind)!r} ({count} {noun})")
        blocks.append({
            "kind": "notice",
            "text": ("Source kind not displayed on this page: "
                     + ", ".join(parts) + "."),
        })
    elif not rendered:
        blocks.append({"kind": "notice",
                       "text": "No drop, vendor or other source is recorded for this item."})
    blocks.append(_footer(document))
    return blocks


def item_tooltip(document):
    return [_item_card(document["item"], compact=True)]


def _identity_line(identity):
    parts = []
    if identity.get("level"):
        parts.append(f"Level {identity['level']}")
    race_class = " ".join(
        part for part in (identity.get("race"), identity.get("class")) if part
    )
    if race_class:
        parts.append(race_class)
    if identity.get("faction"):
        parts.append(identity["faction"])
    if identity.get("ruleset"):
        parts.append(f"{identity['ruleset']} ruleset")
    if identity.get("guild"):
        parts.append(f"Guild {identity['guild']}")
    return " · ".join(parts)


def _capture_line(document):
    """Two timestamps, two labels. `.lastsynced` is the import, not the age."""
    bits = []
    if document.get("captured_at"):
        bits.append(f"Captured {document['captured_at']}")
        if document.get("captured_at_et"):
            bits.append(f"({document['captured_at_et']})")
    if document.get("imported_at"):
        bits.append(f"imported {document['imported_at']}")
    return " · ".join(bits)


def _character_footer(document):
    slug = document.get("slug") or ""
    lines = [f"Character state: wow-character/{slug}/, read through "
             "STATE-CONTRACT.md. This module never writes it."]
    if document.get("outdated"):
        lines.append("The capture is marked outdated by the armory itself.")
    lines.append(
        "Cached state, not a live view. Age is measured from the capture time "
        "(the armory's lastUpdated), never from when the importer last ran."
    )
    if document.get("armory_url"):
        lines.append("Capture source: " + document["armory_url"])
    lines.append(
        "Data from the WoW Forever armory and the HermesAddon dump. Not "
        "affiliated with Blizzard Entertainment."
    )
    return {"kind": "footer", "lines": lines}


def _profession_rows(document):
    return [
        [_cell(row["name"]), _cell(row["skill"]), _cell(row["tier"])]
        for row in document.get("professions") or []
    ]


def _reputation_rows(document):
    return [
        [_cell(row["name"]), _cell(row["standing"]), _cell(row["value"])]
        for row in (document.get("reputation") or {}).get("rows") or []
    ]


def _quest_rows(document):
    rows = []
    for entry in (document.get("quests") or {}).get("rows") or []:
        rows.append([
            _cell(entry["id"]),
            _cell(entry.get("name") or "(name unresolved)"),
            _cell(entry.get("level")),
            _cell(entry.get("zone")),
        ])
    return rows


def _quest_prose(quests):
    if quests.get("state") != "recorded":
        return None
    bits = []
    if isinstance(quests.get("completed"), int):
        bits.append(f"{quests['completed']:,} completed")
    if isinstance(quests.get("resolved"), int):
        bits.append(f"{quests['resolved']:,} resolved against the quest database")
    unresolved = quests.get("unresolved_ids") or []
    if unresolved:
        noun = "id" if len(unresolved) == 1 else "ids"
        bits.append(f"{len(unresolved):,} unresolved {noun} kept and flagged "
                    "rather than dropped")
    if isinstance(quests.get("ignored_values"), int) and quests["ignored_values"]:
        count = quests["ignored_values"]
        noun = "value" if count == 1 else "values"
        target = "an id" if count == 1 else "ids"
        bits.append(f"{count:,} quest-table {noun} not usable as {target}")
    source = quests.get("source") or "unrecorded"
    if source in ("hermesaddon", "armory"):
        where = {"hermesaddon": "an addon dump", "armory": "the armory page"}[source]
        text = f"Source: {where}."
    else:
        text = ("Source: a quest file; the folder carries no .quests-source "
                "marker, so which import wrote it is unrecorded.")
    if bits:
        text += " " + " · ".join(bits) + "."
    text += (" The state folder records completed quests only; open quests are "
             "not part of it.")
    return {"kind": "prose", "title": "Quest log", "text": text}


REPUTATION_ABSENT = (
    "No reputation table is recorded in this state folder. Reputations arrive "
    "in an addon dump and only a dump import writes them, so there is no table "
    "here to show: an armory-only import, or a dump captured with that section "
    "off. That is missing data, not a character with no reputations."
)


def character_page(document):
    identity = document.get("identity") or {}
    blocks = [
        {
            "kind": "page",
            "title": f"{document['name']} — Notthott",
            "heading": document["name"],
            "subhead": _identity_line(identity),
        },
        _search_block(""),
        {
            "kind": "notice",
            "text": "Cached character state, not a live view. " + _capture_line(document),
        },
        {
            "kind": "prose",
            "title": "When this was captured",
            "text": (
                "The capture time is the armory's lastUpdated: when the game "
                "state was read. The import time is when the importer last ran. "
                "A week-old capture imported today has a fresh import time and "
                "stale contents, so the age belongs to the capture."
            ),
        },
    ]
    professions = _profession_rows(document)
    if professions:
        blocks.append({
            "kind": "section",
            "title": f"Professions and skills ({len(professions)})",
            "columns": ["Profession", "Skill", "Tier"],
            "rows": professions,
        })
    else:
        blocks.append({"kind": "notice",
                       "text": "No profession or skill is recorded in this state folder."})
    reputation = _reputation_rows(document)
    if reputation:
        blocks.append({
            "kind": "section",
            "title": f"Reputations ({len(reputation)})",
            "columns": ["Faction", "Standing", "Value"],
            "rows": reputation,
        })
    else:
        blocks.append({"kind": "notice", "text": REPUTATION_ABSENT})
    quests = document.get("quests") or {}
    prose = _quest_prose(quests)
    if prose:
        blocks.append(prose)
        rows = _quest_rows(document)
        if rows:
            blocks.append({
                "kind": "section",
                "title": f"Completed quests ({len(rows)})",
                "columns": ["ID", "Quest", "Level", "Map id"],
                "rows": rows,
            })
        else:
            blocks.append({
                "kind": "notice",
                "text": ("The quest file records no completed quests. An empty "
                         "log is valid state: a fresh character has none."),
            })
    else:
        blocks.append({"kind": "notice", "text": quests.get("note") or
                       "No quest state is recorded in this folder."})
    blocks.append(_character_footer(document))
    return blocks


DUMP_PREAMBLE = (
    "The upload is read in memory and dropped. This server writes nothing for "
    "a visitor: no character folder, no cache, no copy of the file, and nothing "
    "is kept for a second request. The wow-character state folders belong to "
    "the operator and are written only by the importer, so a visitor's dump "
    "never lands there."
)

DUMP_NOT = (
    "This page is a reading of the file, not an import: it does not check the "
    "quest ids against the quest database, it does not build a leveling plan, "
    "and it keeps no state to build one from later."
)


def _dump_form():
    return {
        "kind": "upload-form",
        "action": "/upload",
        "name": "dump",
        "label": "HermesAddon.lua from your game folder",
        "submit": "Read my dump",
        "accept": ".lua,text/plain",
    }


def _dump_limits(document):
    limits = document.get("limits") or {}
    if not limits:
        return ""
    return (f"Limits: {limits.get('bytes', 0):,} bytes, "
            f"{limits.get('characters', 0)} characters, nesting depth "
            f"{limits.get('depth', 0)}, {limits.get('seconds', 0):g} seconds "
            "of reading time.")


def _dump_rows(document):
    rows = []
    for row in document.get("characters") or []:
        identity = " ".join(part for part in (row.get("race"), row.get("class")) if part)
        completed = row.get("completed")
        quests = "not captured" if completed is None else f"{completed:,}"
        rows.append([
            _cell(row.get("name") or row.get("key")),
            _cell(f"Level {row['level']}" if row.get("level") else "level unrecorded"),
            _cell(identity),
            _cell(row.get("realm")),
            _cell(quests),
            _cell(row.get("captured") or "time unrecorded"),
        ])
    return rows


def _dump_notice(document):
    rows = document.get("characters") or []
    count = len(rows)
    noun = "character" if count == 1 else "characters"
    text = f"Read {count} {noun} from the dump. Nothing was stored."
    levels = [level for level in (document.get("levels") or []) if isinstance(level, int)]
    if len(levels) > 1:
        text += f" Levels {levels[0]} to {levels[-1]}."
    elif levels:
        text += f" Level {levels[0]}."
    return text


def _dump_footer(document):
    lines = [
        "Read in memory, then discarded: no file was written and no character "
        "folder was touched.",
    ]
    limits = _dump_limits(document)
    if limits:
        lines.append(limits)
    lines.append("Data from the Notthott.bot Addon dump. Not affiliated with "
                 "Blizzard Entertainment.")
    return {"kind": "footer", "lines": lines}


def dump_plan(document):
    state = document.get("state") or "empty"
    refused = state == "refusal"
    blocks = [
        {
            "kind": "page",
            "title": "Dump refused — Notthott" if refused else "Your dump — Notthott",
            "heading": "Dump refused" if refused else "Your dump",
            "subhead": "Read as data, thrown away",
        },
        _search_block(""),
        _dump_form(),
    ]
    if refused:
        blocks.append({
            "kind": "refusal",
            "code": document.get("code") or "dump_unparseable",
            "text": document.get("refusal") or "",
            "detail": document.get("detail") or "",
        })
        blocks.append({"kind": "prose", "title": "Nothing was kept",
                       "text": DUMP_PREAMBLE})
        blocks.append(_dump_footer(document))
        return blocks
    if state == "empty":
        blocks.append({"kind": "prose", "title": "What this page does",
                       "text": DUMP_PREAMBLE})
        blocks.append({"kind": "notice", "text": _dump_limits(document)})
        blocks.append(_dump_footer(document))
        return blocks
    blocks.append({"kind": "notice", "text": _dump_notice(document)})
    blocks.append({
        "kind": "section",
        "title": f"Characters ({len(document.get('characters') or [])})",
        "columns": ["Name", "Level", "Race and class", "Realm",
                    "Completed quests", "Captured"],
        "rows": _dump_rows(document),
    })
    blocks.append({"kind": "prose", "title": "What this is not", "text": DUMP_NOT})
    blocks.append(_dump_footer(document))
    return blocks


def not_found(document):
    what = document.get("what") or "page"
    ident = document.get("id")
    which = f"{what} {ident}" if ident is not None else what
    return [
        {
            "kind": "page",
            "title": "Not found — Notthott",
            "heading": "Not found",
            "subhead": "World of Warcraft Database",
        },
        _search_block(""),
        {"kind": "notice", "text": f"No {which} in this database."},
        _footer(document),
    ]


def unavailable(document):
    return [
        {
            "kind": "page",
            "title": "Unavailable — Notthott",
            "heading": "Unavailable",
            "subhead": "World of Warcraft Database",
        },
        _search_block(""),
        {"kind": "notice",
         "text": document.get("notice") or "The read model is unavailable."},
        _footer(document),
    ]


def _num(value, fallback="—"):
    return f"{value:,}" if isinstance(value, int) else (
        f"{value}" if isinstance(value, float) else fallback)


def _leveling_subhead(document):
    bits = []
    if document.get("faction"):
        bits.append(document["faction"])
    if isinstance(document.get("level"), int):
        bits.append(f"level {document['level']}")
    if document.get("character"):
        bits.append(f"quest log: {document['character']}")
    return " · ".join(bits) or "level unknown"


def _route_blocks(document):
    route = document.get("route") or {}
    if route.get("status") != "ok":
        return []
    chain = route.get("chain") or []
    level = document.get("level")
    blocks = [{
        "kind": "section",
        "title": f"Forward route from level {level}",
        "columns": ["Guide", "Arrive", "Exit", "XP through those levels"],
        "rows": [
            [_cell(row["guide"]), _cell(_num(row.get("arrival"))),
             _cell(_num(row.get("exit"))), _cell(_num(row.get("xp_in_levels")))]
            for row in chain
        ],
    }]
    if not chain:
        blocks.append({"kind": "notice",
                       "text": "No guide in the released route model lies ahead of "
                               "this level: the chain is finished."})
    xp = route.get("xp_needed_to_60")
    if isinstance(xp, int):
        text = f"{xp:,} XP to level 60 on the 1.12 ladder (exact)."
        if route.get("hours_reason"):
            text += f" Hours: not available — {route['hours_reason']}"
        blocks.append({"kind": "prose", "title": "XP to 60", "text": text})
    confidence = route.get("confidence") or {}
    if confidence:
        blocks.append({
            "kind": "prose",
            "title": "How exact this is",
            "text": " · ".join(f"{key}: {value}" for key, value in
                               (("pathway", confidence.get("pathway")),
                                ("xp", confidence.get("xp")),
                                ("hours", confidence.get("hours"))) if value),
        })
    return blocks


def _quest_blocks(document):
    quests = document.get("quests") or {}
    if quests.get("status") != "ok":
        return []
    blocks = []
    guides = quests.get("guides") or []
    if not guides:
        blocks.append({"kind": "notice",
                       "text": "No open quest work in the forward chain for this "
                               "character: every startable quest is already done."})
    for guide in guides:
        rows = [
            [_cell(row.get("title")), _cell(row.get("id")),
             _cell(f"Level {row['level']}" if row.get("level") else ""),
             _cell("yes" if row.get("startable") else "no")]
            for row in guide.get("open") or []
        ]
        blocks.append({
            "kind": "section",
            "title": f"{guide['guide']} — {guide.get('done', 0)} of "
                     f"{guide.get('total', 0)} quests done",
            "columns": ["Quest", "Quest id", "Level", "Startable now"],
            "rows": rows,
        })
    cleared = quests.get("cleared") or []
    if cleared:
        blocks.append({"kind": "notice",
                       "text": "Cleared (every quest done, do not route there): "
                               + ", ".join(cleared)})
    missing = quests.get("missing_guides") or []
    if missing:
        blocks.append({"kind": "notice",
                       "text": "No guide file in this checkout for: "
                               + ", ".join(missing)})
    return blocks


def leveling_plan(document):
    """The route by level, and open quest work when a quest log was supplied."""
    title = "Leveling plan — Notthott"
    blocks = [{
        "kind": "page",
        "title": title,
        "heading": "Leveling plan",
        "subhead": _leveling_subhead(document),
    }]
    for refusal in document.get("refusals") or []:
        blocks.append({"kind": "refusal", "code": refusal.get("code"),
                       "text": refusal.get("text"), "detail": refusal.get("detail")})
    blocks.extend(_route_blocks(document))
    blocks.extend(_quest_blocks(document))
    blocks.append({"kind": "footer", "lines": [
        "Route and quest work: wow-leveling's gps/forge_plan.py and "
        "gps/next_open_quests.py, read as JSON. The site runs them; it never "
        "imports them.",
        "The armory has no quest log. Open quests need a completed-quests file "
        "from an addon dump import, and this page never borrows another "
        "character's log to fill the gap.",
        "A reading, not a draft: char_guide.py is not run here, so no guide "
        "folder is written.",
        "Data from the WoW Forever database. Not affiliated with Blizzard "
        "Entertainment.",
    ]})
    return blocks


def _where(endpoint):
    if not endpoint:
        return "—"
    bits = [endpoint.get("name") or "?"]
    zone = endpoint.get("zone")
    point = endpoint.get("point")
    if zone and point:
        bits.append(f"{zone} ({point[0]}, {point[1]})")
    elif zone:
        bits.append(zone)
    return " — ".join(bits)


def quest_endpoints(document):
    """Where each quest is accepted, and where it is actually handed in."""
    blocks = [{
        "kind": "page",
        "title": "Turn-in locations — Notthott",
        "heading": "Turn-in locations",
        "subhead": "where a quest is accepted, and where it is handed in",
    }]
    for refusal in document.get("refusals") or []:
        blocks.append({"kind": "refusal", "code": refusal.get("code"),
                       "text": refusal.get("text"), "detail": refusal.get("detail")})
    rows = [
        [_cell(row.get("title")), _cell(f"Level {row['level']}" if row.get("level") else ""),
         _cell(_where(row.get("accept"))), _cell(_where(row.get("turnin"))),
         _cell("yes" if row.get("zone_differs") else "no")]
        for row in document.get("endpoints") or []
    ]
    if rows:
        blocks.append({
            "kind": "section",
            "title": "Acceptance and hand-in",
            "columns": ["Quest", "Level", "Accepted by", "Handed in to",
                        "Hand-in zone differs"],
            "rows": rows,
        })
    elif not document.get("refusals"):
        blocks.append({"kind": "notice",
                       "text": "No quest id resolved against this host's data pack."})
    for row in document.get("unresolved") or []:
        blocks.append({"kind": "notice",
                       "text": f"Quest {row.get('id')} unresolved: {row.get('error')}"})
    blocks.append({"kind": "footer", "lines": [
        "Hand-in location comes from the quest's end NPC spawns, not from the "
        "quest's own zone: a quest granted in one zone can be handed in in "
        "another.",
        "wow-leveling's quest_endpoints.py, read as JSON. This page keeps no "
        "state.",
        "Data from the WoW Forever polestar data pack. Not affiliated with "
        "Blizzard Entertainment.",
    ]})
    return blocks


SCHEMAS = {
    "search-results": search_results,
    "item-page": item_page,
    "item-tooltip": item_tooltip,
    "character-page": character_page,
    "dump-plan": dump_plan,
    "leveling-plan": leveling_plan,
    "quest-endpoints": quest_endpoints,
    "not-found": not_found,
    "unavailable": unavailable,
}


def blocks(schema_id, document):
    """Map a document to blocks; an unknown schema id is an error, not a dump."""
    handler = SCHEMAS.get(schema_id)
    if handler is None:
        _unknown_schema(schema_id)
    return handler(document)
