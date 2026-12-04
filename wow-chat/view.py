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

import quest as quest_data

# The AGPL source offer lives in every footer, so it cannot drift from the
# licence: §13 wants a visitor to be able to reach the Corresponding Source.
SOURCE_URL = "https://github.com/damnithermes/notthott"
SOURCE_TEXT = "Source, issues and suggestions: github.com/damnithermes/notthott"


def _source_line():
    return {"text": SOURCE_TEXT, "href": SOURCE_URL}


def _footer_block(lines):
    return {"kind": "footer", "lines": list(lines) + [_source_line()]}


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
    return _footer_block(lines)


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


def _quest_cell(entry, href_kind):
    """A linked cell when the row names an id, a plain one when it cannot."""
    name = entry.get("name") or "(name unresolved)"
    ident = entry.get("id")
    if not ident:
        return _cell(name)
    if href_kind == "item":
        return _cell(name, href=f"/item/{ident}", item_id=ident)
    return _cell(name, href=f"/quest/{ident}")


def quest_page(document):
    """One quest: what it asks for, what it pays, and where it starts.

    Each section names the dataset behind it, because they are not the same
    age: the stub and its rewards are the client export, objectives and the
    chain are the campaign merge. A requirement neither dataset holds — a
    turn-in fee in money — is stated as unrecorded, never filled in.
    """
    core = document["quest"]
    detail = document.get("detail") or {}
    subhead = " · ".join(part for part in (
        f"Level {core['quest_level']}" if core.get("quest_level") else "",
        f"requires {core['required_level']}" if core.get("required_level") else "",
        core.get("zone") or "",
        core.get("faction") or "",
        "Repeatable" if detail.get("repeatable") else "",
    ) if part)
    blocks = [
        {
            "kind": "page",
            "title": f"{core['name']} — Notthott",
            "heading": core["name"],
            "subhead": subhead,
        },
        _search_block(""),
        {
            "kind": "prose",
            "title": "Starts and ends",
            "text": (
                f"Starts at {core.get('start_npc') or 'no starting NPC recorded'}. "
                f"Ends at {core.get('end_npc') or 'no ending NPC recorded'}."
            ),
        },
    ]
    if detail.get("objective_text"):
        blocks.append({"kind": "prose", "title": "The objective",
                       "text": detail["objective_text"]})
    objectives = document.get("objectives") or []
    if objectives:
        rows = []
        for entry in objectives:
            kind = entry.get("kind")
            label = quest_data.OBJECTIVE_LABELS.get(kind, kind or "objective")
            count = f"x{entry['count']}" if entry.get("count") else ""
            cell = (_cell(entry.get("target_name") or entry.get("text") or "",
                          href=f"/item/{entry['target_id']}", item_id=entry["target_id"])
                    if kind == "item" and entry.get("target_id") else
                    _cell(entry.get("target_name") or entry.get("text") or ""))
            rows.append([cell, _cell(label), _cell(count)])
        blocks.append({
            "kind": "section",
            "title": f"Objectives ({len(rows)})",
            "columns": ["Objective", "Type", "Count"],
            "rows": rows,
        })
    elif not detail.get("objective_text"):
        # Only say the objectives are absent when nothing at all is recorded;
        # a quest with a written objective but no counted rows already has one.
        blocks.append({"kind": "notice", "text": (
            "No objective is recorded for this quest. The campaign merge does "
            "not cover it, and an objective is not guessed from Classic.")})
    rewards = document.get("rewards") or []
    if rewards:
        blocks.append({
            "kind": "section",
            "title": f"Rewards ({len(rewards)})",
            "columns": ["Reward", "Effect"],
            "rows": [[_cell(row.get("name") or "", href=f"/item/{row['item_id']}",
                            item_id=row["item_id"]),
                      _cell(row.get("effect") or "")] for row in rewards],
        })
    requirements = document.get("requirements") or {}
    requirement_rows = []
    for entry in requirements.get("items") or []:
        requirement_rows.append([_cell("Item"), _quest_cell(entry, "item")])
    for entry in requirements.get("reputation") or []:
        value = entry.get("value")
        amount = f"{value:+,} reputation" if isinstance(value, int) else "reputation"
        requirement_rows.append([_cell("Reputation"),
                                 _cell(f"{amount} with {entry.get('faction')}")])
    if requirement_rows:
        blocks.append({
            "kind": "section",
            "title": f"Requirements ({len(requirement_rows)})",
            "columns": ["Requirement", "Detail"],
            "rows": requirement_rows,
        })
    chain = document.get("chain") or {}
    chain_rows = []
    for entry in chain.get("pre") or []:
        chain_rows.append([_cell("After"), _quest_cell(entry, "quest")])
    for entry in chain.get("next") or []:
        chain_rows.append([_cell("Leads to"), _quest_cell(entry, "quest")])
    if chain_rows:
        blocks.append({
            "kind": "section",
            "title": "Chain",
            "columns": ["Relation", "Quest"],
            "rows": chain_rows,
        })
    blocks.append(_quest_footer(document))
    return blocks


def _quest_footer(document):
    header = document.get("header") or {}
    lines = []
    if header.get("build"):
        lines.append(f"Client export build {header['build']}: the quest stub and "
                     "its rewards.")
    if header.get("content_checked_at"):
        lines.append("Campaign merge content checked "
                     + header["content_checked_at"] + ": objectives, required "
                     "items, reputation and the chain.")
    lines.append("A turn-in fee in money is not recorded in either dataset, so "
                 "this page states no price.")
    if header.get("generated_at"):
        lines.append("Read model built " + header["generated_at"] + ".")
    lines.append("Data from the WoW Forever database. Not affiliated with "
                 "Blizzard Entertainment.")
    return _footer_block(lines)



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
    return _footer_block(lines)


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
    return _footer_block(lines)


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


AUCTION_CAVEAT = (
    "One market, one book: this figure is one auction house's snapshot priced "
    "against one character's known recipes. It is not a cross-market or "
    "cross-character number — another house is another book, and another "
    "character is another recipe set. It is a snapshot, not a live auction: the "
    "age above is the age of the prices, not when the page was drawn."
)

EMPTY_REASONS = {
    "no_known_recipe_is_priced": "none of the character's known recipes in scope "
                                 "has a priced output",
    "no_candidate_fits_budget_and_depth": "no craft fits the purse and the "
                                          "reagent depth the book shows",
    "no_candidate_is_profitable": "no craft clears the auction cut at the "
                                  "snapshot's prices",
}


def _auction_money(copper):
    """Copper as gold/silver/copper; a negative total keeps its sign."""
    if copper is None:
        return ""
    copper = int(copper)
    if copper < 0:
        return "-" + money(-copper)
    return money(copper)


def _age_text(seconds):
    if seconds is None:
        return ""
    seconds = int(seconds)
    if seconds < 90:
        return f"{seconds} seconds"
    minutes = seconds / 60
    if minutes < 90:
        return f"{minutes:.0f} minutes"
    return f"{minutes / 60:.1f} hours"


def _auction_market_line(scope):
    market = scope.get("market") or {}
    ruleset = market.get("ruleset_name") or (
        f"ruleset {market['ruleset']}" if market.get("ruleset") else "")
    bits = [market.get("faction") or "", ruleset,
            f"house {market['house']}" if market.get("house") else "",
            market.get("region") or "", market.get("realm") or ""]
    line = " · ".join(bit for bit in bits if bit)
    cut = scope.get("cut")
    if isinstance(cut, (int, float)):
        line += f" · {round(cut * 100)}% auction cut"
    return line


def _auction_player_line(scope):
    player = scope.get("player") or {}
    bits = [player.get("character") or "", player.get("race") or "",
            ", ".join(player.get("professions") or [])]
    return " · ".join(bit for bit in bits if bit)


def _auction_age_notice(freshness):
    """Age comes from the snapshot, never from the request or the clock."""
    retrieved = freshness.get("retrieved_at") or "an unrecorded time"
    text = f"Auction snapshot {retrieved}"
    age = _age_text(freshness.get("age_seconds"))
    if age:
        text += f" — {age} old"
    bound = freshness.get("max_age_seconds")
    if isinstance(bound, (int, float)):
        text += f" (the engine refuses a snapshot past {_age_text(bound)})"
    if freshness.get("now"):
        text += f", read at {freshness['now']}"
    if freshness.get("oldest_source"):
        text += f". Oldest source: {freshness['oldest_source']}"
    return text + "."


def _auction_refusal(document, heading="Plan refused",
                     subhead="The auction plan engine would not answer this request"):
    code = document.get("refused") or "refused"
    detail = document.get("detail") or ""
    return [
        {
            "kind": "page",
            "title": f"{heading} — Notthott",
            "heading": heading,
            "subhead": subhead,
        },
        _search_block(""),
        {
            "kind": "refusal",
            "code": code,
            "text": f"Refused: {code}." + (f" {detail}" if detail else ""),
            "detail": "",
        },
        {
            "kind": "prose",
            "title": "Nothing was priced",
            "text": ("A refusal is the engine's own answer, with the code from "
                     "wow-auction/AH-CONTRACT.md. The page shows no plan rather "
                     "than a guess, a stale figure, or a stack trace."),
        },
        _auction_footer(document),
    ]


def _auction_footer(document, verb="Priced by", book="one character's known recipes"):
    lines = []
    if document.get("schema"):
        lines.append(f"{verb} wow-auction ({document['schema']}) over one "
                     "house's snapshot. The site dispatches the engine; it holds "
                     "no market logic of its own.")
    lines.append(f"One market, one book: one house's snapshot, {book}.")
    lines.append("Data from the WoW Forever auction house. Not affiliated with "
                 "Blizzard Entertainment.")
    return _footer_block(lines)


def _share_text(line, sales):
    block = sales.get(str(line.get("output_item_id"))) or {}
    planned, units = block.get("planned_units"), block.get("units")
    if isinstance(planned, int) and isinstance(units, int) and units:
        return f"{planned} of {units} units ({round(planned * 100 / units)}%)"
    return "not priced in this book"


def _plan_row(line, sales):
    return [
        _cell(line.get("recipe")),
        _cell(f"{line.get('crafts')}x"),
        _cell(line.get("output_item_name")),
        _cell(line.get("units")),
        _cell(_auction_money(line.get("spent_copper"))),
        _cell(_auction_money(line.get("revenue_copper"))),
        _cell(_auction_money(line.get("profit_copper"))),
        _cell(_share_text(line, sales)),
    ]


def _plan_totals_prose(document):
    totals = document.get("totals") or {}
    budget = document.get("budget") or {}
    bits = [
        f"Spend {_auction_money(totals.get('spent_copper'))} of the "
        f"{_auction_money(budget.get('copper'))} purse",
        f"revenue {_auction_money(totals.get('revenue_copper'))}",
        f"profit {_auction_money(totals.get('profit_copper'))}",
    ]
    roi = totals.get("roi")
    if isinstance(roi, (int, float)):
        bits.append(f"{round(roi * 100)}% on spend")
    left = budget.get("left_copper")
    if isinstance(left, int):
        bits.append(f"{_auction_money(left)} left")
    text = " · ".join(bits) + "."
    crafts = totals.get("crafts")
    if crafts:
        text += (f" {crafts} crafts across {totals.get('distinct_recipes')} "
                 f"recipe{'' if totals.get('distinct_recipes') == 1 else 's'}.")
    return text


def _plan_empty_text(document):
    reason = document.get("empty_reason") or "no candidate"
    text = "No plan: " + EMPTY_REASONS.get(reason, reason) + "."
    skipped = document.get("skipped") or {}
    if skipped:
        parts = [f"{count} {name}" for name, count in sorted(skipped.items())]
        text += " Skipped: " + ", ".join(parts) + "."
    return text


def _plan_index_prose(document):
    index = document.get("recipe_index") or {}
    character = ((document.get("scope") or {}).get("player") or {}).get("character")
    bits = [f"{index.get('scoped_recipes', 0):,} recipes in scope"]
    if isinstance(index.get("unknown_recipes"), int):
        bits.append(f"{index['unknown_recipes']:,} not known to "
                    f"{character or 'this character'}")
    if index.get("unresolved_recipe_rows"):
        bits.append(f"{index['unresolved_recipe_rows']:,} with an unresolved "
                    "reagent")
    if index.get("no_output_item"):
        bits.append(f"{index['no_output_item']:,} with no output item")
    text = " · ".join(bits) + "."
    if index.get("build"):
        text += f" Recipe index build {index['build']}."
    return text


def _depth_rows(document):
    rows = []
    for key in sorted((document.get("depth") or {}), key=lambda item: int(item)):
        block = document["depth"][key]
        bought = block.get("bought_units")
        if not bought:
            continue
        rows.append([
            _cell(block.get("name")),
            _cell(bought),
            _cell(block.get("available_units")),
            _cell(_auction_money(block.get("spent_copper"))),
        ])
    return rows


def auction_plan_page(document):
    if document.get("ok") is False:
        return _auction_refusal(document)
    scope = document.get("scope") or {}
    snapshot = document.get("snapshot") or {}
    crafts = document.get("crafts") or []
    blocks = [
        {
            "kind": "page",
            "title": "Purse plan — Notthott",
            "heading": "Purse plan",
            "subhead": _auction_player_line(scope),
        },
        _search_block(""),
        {"kind": "notice", "text": _auction_age_notice(snapshot.get("freshness") or {})},
        {"kind": "notice", "text": _auction_market_line(scope) or "Market unrecorded"},
        {"kind": "prose", "title": "One market, one book", "text": AUCTION_CAVEAT},
    ]
    if crafts:
        blocks.append({
            "kind": "section",
            "title": f"The plan ({len(crafts)} recipe"
                     f"{'' if len(crafts) == 1 else 's'})",
            "columns": ["Recipe", "Crafts", "Output", "Units", "Spend",
                        "Revenue", "Profit", "Book share"],
            "rows": [_plan_row(line, document.get("sales") or {}) for line in crafts],
        })
        blocks.append({"kind": "prose", "title": "Totals",
                       "text": _plan_totals_prose(document)})
    else:
        blocks.append({"kind": "notice", "text": _plan_empty_text(document)})
    depth = _depth_rows(document)
    if depth:
        blocks.append({
            "kind": "section",
            "title": "What the plan buys",
            "columns": ["Reagent", "Bought", "Listed units", "Spend"],
            "rows": depth,
        })
    blocks.append({"kind": "prose", "title": "The recipes screened",
                   "text": _plan_index_prose(document)})
    blocks.append(_auction_footer(document))
    return blocks


def _report_verdict_text(headline):
    if headline.get("verdict") == "craft":
        return (f"There is a plan: {headline.get('crafts')} crafts across "
                f"{headline.get('distinct_recipes')} recipes, "
                f"{_auction_money(headline.get('profit_copper'))} profit on "
                f"{_auction_money(headline.get('spend_copper'))} spent.")
    reason = headline.get("empty_reason") or "no candidate"
    return ("No plan clears the purse, the reagent depth and the sale band "
            f"({reason}).")


def auction_report_page(document):
    if document.get("ok") is False:
        return _auction_refusal(document)
    headline = document.get("headline") or {}
    scope = document.get("scope") or {}
    roi = headline.get("roi")
    return_value = f"{round(roi * 100)}% on spend" if isinstance(roi, (int, float)) else ""
    return [
        {
            "kind": "page",
            "title": "Plan report — Notthott",
            "heading": "Plan report",
            "subhead": _auction_player_line(scope),
        },
        _search_block(""),
        {"kind": "prose", "title": "Verdict", "text": _report_verdict_text(headline)},
        # The report's own `as_of`, not the plan's snapshot block: a reader
        # asking for the report gets the age the report stands behind.
        {"kind": "notice", "text": _auction_age_notice(document.get("as_of") or {})},
        {
            "kind": "section",
            "title": "Headline numbers",
            "columns": ["Crafts", "Recipes", "Spend", "Revenue", "Profit", "Return"],
            "rows": [[
                _cell(headline.get("crafts")),
                _cell(headline.get("distinct_recipes")),
                _cell(_auction_money(headline.get("spend_copper"))),
                _cell(_auction_money(headline.get("revenue_copper"))),
                _cell(_auction_money(headline.get("profit_copper"))),
                _cell(return_value),
            ]],
        },
        {"kind": "notice", "text": _auction_market_line(scope) or "Market unrecorded"},
        {"kind": "prose", "title": "One market, one book", "text": AUCTION_CAVEAT},
        _auction_footer(document),
    ]


BOOK_CAVEAT = (
    "One market, one book: this figure is one auction house's snapshot of "
    "listings. Another house is another book, and a number that spans two is "
    "not this one. It is a snapshot, not a live auction: the age above is the "
    "age of the prices, not when the page was drawn."
)

FLIP_ROW_LIMIT = 40

FLIP_HOW = (
    "Net is the listed price after the auction cut, minus the reagent cost at "
    "the cheapest listings. Three caps sit beside it and they are not the same "
    "number: crafts the purse allows, crafts the reagent book can fill, and the "
    "units the output book is holding. Minimum and median are listing prices, "
    "not sale prices."
)

FLIP_SCAN_HOW = (
    "A candidate needs at least {listings} live listings, a cheapest listing at "
    "no more than {ratio}% of the median, and at least {net} left after the "
    "auction cut. Ratio is the cheapest listing over the median: lower is a "
    "wider dislocation. This screen reads one house's snapshot and one cut; it "
    "is not a cross-market comparison."
)

VENDOR_HOW = (
    "A vendor flip needs at least {net} net per flip after the auction cut and a "
    "listing at least {ratio}x the vendor price. The watch refuses a book older "
    "than {age} minutes rather than reporting a stale flip, and vendor stock is "
    "finite: confirm the vendor still sells it before buying."
)


def _flip_setting_scope(document):
    """The flips report carries its scope under `settings`, not `snapshot`."""
    settings = document.get("settings") or {}
    return {"market": settings.get("market") or {},
            "player": settings.get("player") or {},
            "cut": document.get("cut")}


def _flip_rows(document):
    rows = []
    for line in (document.get("rows") or [])[:FLIP_ROW_LIMIT]:
        rows.append([
            _cell(line.get("profession")),
            _cell(line.get("name")),
            _cell(line.get("output")),
            _cell(_auction_money(line.get("cost"))),
            _cell(_auction_money(line.get("ah_min"))),
            _cell(_auction_money(line.get("ah_median"))),
            _cell(_auction_money(line.get("net_min"))),
            _cell(_auction_money(line.get("net_median"))),
            _cell(line.get("max_crafts")),
            _cell(line.get("depth_crafts")),
            _cell(line.get("book_units")),
            _cell("known" if line.get("known") else "learn needed"),
        ])
    return rows


def _flip_stats_prose(document):
    stats = document.get("stats") or {}
    if not stats:
        return "No profession was screened."
    parts = []
    for name in sorted(stats):
        block = stats[name] or {}
        parts.append(
            f"{name}: {block.get('total', 0)} indexed, {block.get('priced', 0)} "
            f"priced, {block.get('known', 0)} known, {block.get('unknown', 0)} "
            f"learn-needed, {block.get('cooldown', 0)} on cooldown, "
            f"{block.get('over_budget', 0)} over the purse, "
            f"{block.get('no_price', 0)} without a price")
    return "Screened — " + "; ".join(parts) + "."


def _flip_known_prose(document):
    known = document.get("known_source") or {}
    bits = []
    if isinstance(known.get("known_recipes"), int):
        bits.append(f"{known['known_recipes']:,} known recipes")
    if known.get("character"):
        bits.append(f"for {known['character']}")
    if known.get("retrieved_at"):
        bits.append(f"from the profession cache at {known['retrieved_at']}")
    learn = document.get("learn_count")
    if isinstance(learn, int):
        bits.append(f"{learn:,} learn-source records on file")
    return "; ".join(bits) + "." if bits else ""


def _flip_index_prose(document):
    index = document.get("recipe_index") or {}
    bits = []
    if index.get("build"):
        bits.append(f"recipe index build {index['build']}")
    if index.get("generated_at"):
        bits.append(f"generated {index['generated_at']}")
    return "The screen stands on " + " · ".join(bits) + "." if bits else ""


def auction_flips_page(document):
    if document.get("ok") is False:
        return _auction_refusal(document, "Margins refused",
                                "The margin engine would not price this request")
    scope = _flip_setting_scope(document)
    blocks = [
        {
            "kind": "page",
            "title": "Per-craft margins — Notthott",
            "heading": "Per-craft margins",
            "subhead": _auction_player_line(scope),
        },
        _search_block(""),
        {"kind": "notice",
         "text": _auction_age_notice((document.get("snapshot") or {}).get("freshness") or {})},
        {"kind": "notice", "text": _auction_market_line(scope) or "Market unrecorded"},
        {"kind": "prose", "title": "What a margin is", "text": FLIP_HOW},
        {"kind": "prose", "title": "One market, one book", "text": AUCTION_CAVEAT},
    ]
    rows = _flip_rows(document)
    if rows:
        total = len(document.get("rows") or [])
        blocks.append({
            "kind": "section",
            "title": f"The screen ({len(rows)} of {total} priced recipes)",
            "columns": ["Profession", "Recipe", "Output", "Reagent cost", "AH min",
                        "AH median", "Net at min", "Net at median", "Crafts by purse",
                        "Crafts by reagents", "Units listed", "Known"],
            "rows": rows,
        })
    else:
        blocks.append({"kind": "notice",
                       "text": "No scoped recipe is priced at this snapshot: none of "
                               "the character's known recipes in this book has both "
                               "priced reagents and a priced output."})
    blocks.append({"kind": "prose", "title": "The professions screened",
                   "text": _flip_stats_prose(document)})
    known = _flip_known_prose(document)
    if known:
        blocks.append({"kind": "prose", "title": "Known recipes", "text": known})
    index = _flip_index_prose(document)
    if index:
        blocks.append({"kind": "prose", "title": "The recipe index", "text": index})
    blocks.append(_auction_footer(document))
    return blocks


def _flip_scan_how(floor):
    return FLIP_SCAN_HOW.format(
        listings=floor.get("min_listings", 5),
        ratio=round(float(floor.get("max_ratio") or 0) * 100),
        net=_auction_money(floor.get("min_net_copper")) or "1g")


def auction_flip_scan_page(document):
    if document.get("ok") is False:
        return _auction_refusal(document, "Flip scan refused",
                                "The flip scanner would not read this book")
    scope = document.get("scope") or {}
    floor = document.get("floor") or {}
    blocks = [
        {
            "kind": "page",
            "title": "Flip scan — Notthott",
            "heading": "Flip scan",
            "subhead": _auction_market_line(scope) or "Market unrecorded",
        },
        _search_block(""),
        {"kind": "notice", "text": _auction_age_notice(document.get("freshness") or {})},
        {"kind": "prose", "title": "What the scan calls a flip",
         "text": _flip_scan_how(floor)},
        {"kind": "prose", "title": "One market, one book", "text": BOOK_CAVEAT},
    ]
    matches = document.get("matches") or []
    names = document.get("names") or {}
    if matches:
        rows = []
        for match in matches:
            item = match.get("itemID")
            rows.append([
                _cell(item),
                _cell(names.get(str(item)) or "(name unresolved)"),
                _cell(match.get("source")),
                _cell(_auction_money(match.get("low"))),
                _cell(_auction_money(match.get("median"))),
                _cell(f"{float(match.get('ratio') or 0):.2f}x"),
                _cell(match.get("listings")),
                _cell(_auction_money(match.get("net_after_cut"))),
            ])
        blocks.append({
            "kind": "section",
            "title": f"Underpriced listings ({len(matches)})",
            "columns": ["Item", "Name", "Book", "Cheapest", "Median", "Ratio",
                        "Listings", "Net after cut"],
            "rows": rows,
        })
    else:
        blocks.append({"kind": "notice",
                       "text": "No item clears that floor in this snapshot. That is "
                               "the filter's answer, not a claim that the book holds "
                               "no mispricing."})
    blocks.append(_auction_footer(document, verb="Screened by",
                                  book="screened listings"))
    return blocks


def _vendor_how(limits):
    age = limits.get("max_age_minutes")
    return VENDOR_HOW.format(
        net=_auction_money(limits.get("min_net")) or "5g",
        ratio=f"{float(limits.get('min_ratio') or 0):g}",
        age=f"{float(age):g}" if isinstance(age, (int, float)) else "25")


def auction_vendor_watch_page(document):
    if document.get("ok") is False:
        return _auction_refusal(document, "Vendor watch refused",
                                "The vendor watch would not read its prices")
    scope = document.get("scope") or {}
    vendor = document.get("vendor") or {}
    limits = document.get("limits") or {}
    vendor_line = "Vendor prices: " + str(vendor.get("source") or "unrecorded")
    if vendor.get("observed_at"):
        vendor_line += f", observed {vendor['observed_at']}"
    if vendor.get("age"):
        vendor_line += f" ({vendor['age']} old)"
    blocks = [
        {
            "kind": "page",
            "title": "Vendor watch — Notthott",
            "heading": "Vendor watch",
            "subhead": _auction_market_line(scope) or "Market unrecorded",
        },
        _search_block(""),
        {"kind": "notice", "text": _auction_age_notice(document.get("freshness") or {})},
        {"kind": "notice", "text": vendor_line},
        {"kind": "prose", "title": "What the watch calls a flip",
         "text": _vendor_how(limits)},
        {"kind": "prose", "title": "One market, one book", "text": BOOK_CAVEAT},
    ]
    rows = []
    for row in document.get("rows") or []:
        where = ", ".join(part for part in (row.get("vendor_name"), row.get("zone"))
                          if part)
        rows.append([
            _cell(row.get("itemID")),
            _cell(row.get("name")),
            _cell(_auction_money(row.get("vendor"))),
            _cell(_auction_money(row.get("ah_min"))),
            _cell(_auction_money(row.get("ah_median"))),
            _cell(_auction_money(row.get("net"))),
            _cell(f"{float(row.get('ratio') or 0):g}x"),
            _cell(row.get("listings")),
            _cell(where),
        ])
    if rows:
        blocks.append({
            "kind": "section",
            "title": f"Vendor flips ({len(rows)})",
            "columns": ["Item", "Name", "Vendor", "AH min", "AH median",
                        "Net after cut", "Over vendor", "Listings", "Sold by"],
            "rows": rows,
        })
    else:
        blocks.append({"kind": "notice",
                       "text": "No vendor item clears that floor in this snapshot. "
                               "Vendor stock is finite: a flip on file yesterday is "
                               "not a flip now."})
    blocks.append(_auction_footer(document, verb="Read by",
                                  book="vendor prices against one book"))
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
    blocks.append(_footer_block([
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
    ]))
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
    blocks.append(_footer_block([
        "Hand-in location comes from the quest's end NPC spawns, not from the "
        "quest's own zone: a quest granted in one zone can be handed in in "
        "another.",
        "wow-leveling's quest_endpoints.py, read as JSON. This page keeps no "
        "state.",
        "Data from the WoW Forever polestar data pack. Not affiliated with "
        "Blizzard Entertainment.",
    ]))
    return blocks


def drafted_guide(document):
    """The guide a batch draft produced, read from the folder it wrote."""
    slug = document.get("character") or "character"
    summary = document.get("summary") or {}
    who = " ".join(str(part) for part in
                   (f"level {summary['level']}" if summary.get("level") else None,
                    summary.get("race"), summary.get("class"),
                    f"({summary['faction']})" if summary.get("faction") else None)
                   if part)
    blocks = [{
        "kind": "page",
        "title": f"Drafted leveling guide — {slug} — Notthott",
        "heading": "Drafted leveling guide",
        "subhead": (f"{slug}" + (f" — {who}" if who else "")
                    + " · drafted ahead of time by wow-leveling's drafter, "
                      "served read-only"),
    }]
    for refusal in document.get("refusals") or []:
        blocks.append({"kind": "refusal", "code": refusal.get("code"),
                       "text": refusal.get("text"), "detail": refusal.get("detail")})
    if document.get("status") != "ok":
        blocks.append({"kind": "notice", "text":
                       "No guide is written for a visitor. A draft is a batch "
                       "job an operator runs; this page only reads the folder "
                       "it leaves behind."})
        return blocks + [_drafted_footer()]
    blocks.append(_drafted_summary(summary))
    playtest = summary.get("playtest") or {}
    if playtest.get("fails"):
        blocks.append({"kind": "notice", "text":
                       f"playtest --honest reports {playtest['fails']} playable "
                       "defect(s) in this draft. They are the drafter's output, "
                       "not a reading error; review every step in game."})
        for line in playtest.get("lines") or []:
            blocks.append({"kind": "notice", "text": line})
    for warning in summary.get("warnings") or []:
        blocks.append({"kind": "notice", "text": warning})
    guides = document.get("guides") or []
    if guides:
        blocks.append({
            "kind": "section",
            "title": "Guides in this draft",
            "columns": ["Guide", "Zone", "Levels", "Quests", "Steps"],
            "rows": [
                [_cell(guide.get("id")), _cell(guide.get("zone") or "—"),
                 _cell(guide.get("levels") or "—"),
                 _cell(_num(guide.get("quests"))), _cell(_num(guide.get("steps")))]
                for guide in guides
            ],
        })
        for guide in guides:
            blocks.append({
                "kind": "guide",
                "title": f"{guide.get('id')} — {guide.get('zone') or guide.get('title')}",
                "text": "\n".join(guide.get("lines") or []),
            })
            if guide.get("truncated"):
                blocks.append({"kind": "notice", "text":
                               f"{guide.get('id')} is truncated on this page; the "
                               "file holds more than the page reads."})
    return blocks + [_drafted_footer()]


def _drafted_summary(summary):
    """The drafter's own verdict, as fields a visitor can check."""
    rows = []

    def add(label, value):
        if value not in (None, "", []):
            rows.append([_cell(label), _cell(str(value))])

    add("Generated", summary.get("generated"))
    add("State captured", summary.get("captured"))
    add("State imported", summary.get("lastsynced"))
    age = summary.get("age_days")
    if isinstance(age, (int, float)):
        add("State age at generation",
            f"{age:g} d, aged from {summary.get('age_source') or 'an unrecorded source'}")
    add("Quest source", summary.get("quests_source"))
    completed, known = summary.get("completed"), summary.get("known")
    if completed is not None:
        text = f"{completed} completed id(s), {known} known"
        if summary.get("unknown"):
            text += f", {summary['unknown']} unknown and dropped"
        add("Quest gate", text)
    add("Drafted", f"{summary.get('distinct_quests')} quests in "
                   f"{summary.get('steps')} steps")
    playtest = summary.get("playtest") or {}
    if playtest.get("fails") is not None:
        verdict = "pass" if playtest.get("ok") else f"{playtest['fails']} fail(s)"
        add("playtest --honest", f"{verdict} across {playtest.get('guides')} guide(s)")
    add("Guide hash", summary.get("guide_sha256"))
    return {"kind": "section", "title": "What this draft is",
            "columns": ["Field", "Value"], "rows": rows}


def _drafted_footer():
    return {"kind": "footer", "lines": [
        "Drafted by wow-leveling's char_guide.py, which runs Node and the "
        "vendored polestar checkout; the site never runs it and never writes a "
        "guide folder.",
        "The folder is read-only here: evidence.json and the .guide files, "
        "bounded and unmodified. plan.md is not served because it repeats these "
        "numbers and carries the operator's host paths.",
        "Data from the WoW Forever database and polestar data pack. Not "
        "affiliated with Blizzard Entertainment.",
    ]}


SCHEMAS = {
    "search-results": search_results,
    "item-page": item_page,
    "item-tooltip": item_tooltip,
    "quest-page": quest_page,
    "character-page": character_page,
    "dump-plan": dump_plan,
    "leveling-plan": leveling_plan,
    "quest-endpoints": quest_endpoints,
    "drafted-guide": drafted_guide,
    "wow-auction-plan/1": auction_plan_page,
    "wow-auction-report/1": auction_report_page,
    "wow-auction-flips/1": auction_flips_page,
    "wow-auction-flip-scan/1": auction_flip_scan_page,
    "wow-auction-vendor-watch/1": auction_vendor_watch_page,
    "not-found": not_found,
    "unavailable": unavailable,
}


def blocks(schema_id, document):
    """Map a document to blocks; an unknown schema id is an error, not a dump."""
    handler = SCHEMAS.get(schema_id)
    if handler is None:
        _unknown_schema(schema_id)
    return handler(document)
