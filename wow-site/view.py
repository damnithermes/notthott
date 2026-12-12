"""(schema_id, document) -> blocks.

This is the second seam in the design: a document's schema id names its shape,
and every shape becomes a list of blocks. A renderer turns blocks into HTML or
terminal text; no document or block knows what a page looks like.

An unmapped schema id raises. Dumping raw JSON onto a page is not a fallback,
it is the bug this module exists to prevent.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import NoReturn

import json
import re
import tomllib
from urllib.parse import quote

import absence
import ask
import character as character_state
import credits
import clientdata
import receipts
import release
import renders
import repair
import search

import absence
import quest as quest_data

# The AGPL source offer lives in every footer, the front door's included, so it
# cannot drift from the licence: §13 wants a visitor to be able to reach the
# Corresponding Source from the page they arrive on. It is a licence
# obligation, not a build receipt, so t_d613c743 moves the receipt to the proof
# pages and leaves this line where it was.
# One constant, one owner: the repository moved to ianweedlun/notthott on
# 2026-12-08, and every footer link follows this pair rather than repeating it.
SOURCE_URL = "https://github.com/ianweedlun/notthott"
SOURCE_TEXT = "Source, issues and suggestions: github.com/ianweedlun/notthott"
# The provenance layer: every block names the tier its numbers came from, the
# availability chip names where an item can be got, and every footer carries the
# receipt `receipts.py` projects from CAPABILITIES.md and docs/design-system.md.
PRECEDENCE_DOC = "docs/data-precedence.md"
PRECEDENCE_URL = f"{SOURCE_URL}/blob/main/{PRECEDENCE_DOC}"
# The credits route is a URL path, not a file. It stays a literal in the block
# it goes into rather than a module constant: `testing/no_model_gate.py` reads a
# leading-slash constant as an absolute path outside the checkout, and it is
# right to — from the source alone it cannot tell a route from a file.

# The phrase for an item fact the row does not carry lives in `absence.py`, so
# the drop Type cell, the quest Effect and this item's type slot cannot drift.

# The page's word for each searchable kind, in the fixed order a mixed result
# groups them. `search.KINDS` is the machine name; this is what the visitor
# reads and what a `?kind=` link spells.
SEARCH_KIND_LABELS = (
    ("items", "Items", "Item"),
    ("quests", "Quests", "Quest"),
    ("npcs", "NPCs", "NPC"),
    ("spells", "Spells", "Spell"),
    ("sets", "Sets", "Set"),
)

# The page each kind's entity is opened on. `SEARCH_KIND_LABELS` is the
# visitor's word for a kind; this is the route the search box has to follow,
# and the two are written beside each other so a kind cannot gain one and lose
# the other without `search-suggest` going red.
SEARCH_KIND_PATHS = {
    "items": "item",
    "quests": "quest",
    "npcs": "npc",
    "spells": "spell",
    "sets": "set",
}

# What the search box offers while a visitor types: one row per kind, so a term
# that names an item and a quest shows both rather than eight items. Eight is
# the cap because that is the list the design system draws; five kinds fit.
SUGGEST_LIMIT = 8

# The refusal page's closing lines, one set per state: what the page did not do
# is different in each, and a shared footer would flatten that back together.
ASK_FOOTER = {
    "matched": (
        "The route is not filled from a guess: the field the question did not "
        "carry is asked for by name, and the form hands the turn forward.",
        "No model, no clock, no network: the same line draws the same blocks.",
        "Data from the WoW Forever database. Not affiliated with Blizzard "
        "Entertainment.",
    ),
    "ambiguous": (
        "Both are real pages; which one is meant is the visitor's call, not the "
        "page's. A name becomes an id through search, never through a guess.",
        "No model, no clock, no network: the same line draws the same blocks.",
        "Data from the WoW Forever database. Not affiliated with Blizzard "
        "Entertainment.",
    ),
    "menu": (
        "One intent per shipped capability in CAPABILITIES.md. A line that "
        "matches none of them is this menu, never a guess.",
        "No model, no clock, no network: the same line draws the same blocks.",
        "Data from the WoW Forever database. Not affiliated with Blizzard "
        "Entertainment.",
    ),
}


def _source_line():
    return {"text": SOURCE_TEXT, "href": SOURCE_URL}


def _footer_block(lines):
    return {"kind": "footer", "lines": list(lines) + [_source_line()]}


# ------------------------------------------------------------ provenance
#
# A fact on a page says where it came from and how old it is. The view builders
# tag a block whose numbers come from a tier other than the page's default
# (`tier`: client / server / read-model / static; `dataset`: the pinned dataset's
# label), and `_annotate` attaches one descriptor per block plus the footer
# receipt. Nothing here reads the clock: a stamp is a value the document already
# carried, and a page with no stamp says exactly that.

# Block kinds that are not a fact about the game: the page title, the footer
# (which carries the receipt instead), a chat turn (its own nested blocks carry
# their own chips), the conversation column, and the two navigation widgets
# (the search box and the kind filter), which show no number to source.
_CHIPLESS_KINDS = frozenset({"page", "footer", "turn", "chat", "search", "kinds",
                             "refusal", "stats-proof"})

_RECEIPTS = None
_RELEASE = None


def _receipts_projection():
    """The committed receipt projection, read once per process.

    The request path opens no markdown table: `receipts.py` wrote this file from
    CAPABILITIES.md and docs/design-system.md, and its `--check` is what keeps
    the two in step.
    """
    global _RECEIPTS
    if _RECEIPTS is None:
        _RECEIPTS = receipts.load()
    return _RECEIPTS


def _release_projection():
    """The committed release projection, read once per process.

    `release.py` wrote this file from VERSION and RELEASES/NAMES.md; its
    `--check` is what keeps a version bump from leaving a stale footer.
    """
    global _RELEASE
    if _RELEASE is None:
        _RELEASE = release.load()
    return _RELEASE


def _descriptor(label, detail):
    return {"label": label, "detail": detail, "credits": "/thanks",
            "precedence": PRECEDENCE_URL}


def _github(path):
    return f"{SOURCE_URL}/blob/main/{path}"


def _stamp_parts(document):
    """(read-model stamp, knowledge-base build, client build) the document carries."""
    header = document.get("header") or {}
    built = str(document.get("built_at") or header.get("generated_at") or "").strip()
    build = str(document.get("build") or header.get("build") or "").strip()
    client_build = str(header.get("client_build") or "").strip()
    return built, build, client_build


def _kb_detail(document):
    built, build, _client_build = _stamp_parts(document)
    parts = []
    if build:
        parts.append(f"knowledge base build {build}")
    if built:
        parts.append(f"read model built {built}")
    return " · ".join(parts) or "no build or read-model stamp carried"


def _client_detail(build):
    return f"game client build {build}" if build else "game client (build unrecorded)"


def _auction_freshness(document):
    """The snapshot's freshness block, wherever the schema carries it.

    Four auction schemas carry the same block in three different places: an
    `as_of` map (the report), `snapshot.freshness` (the plan and the flips
    screen), and a top-level `freshness` (flip-scan and professions). Two
    readers used to reach for it separately, so the footer printed "snapshot
    time unrecorded" on a page whose own body quoted the stamp. One reader, so a
    page cannot disagree with the page beside it.
    """
    for candidate in (document.get("as_of"),
                      (document.get("snapshot") or {}).get("freshness"),
                      document.get("freshness")):
        if isinstance(candidate, dict) and candidate.get("retrieved_at"):
            return candidate
    return {}


def _auction_detail(document):
    freshness = _auction_freshness(document)
    retrieved = freshness.get("retrieved_at") or ""
    parts = [f"auction snapshot {retrieved}" if retrieved
             else "auction snapshot time unrecorded"]
    age = _age_text(freshness.get("age_seconds"))
    if age:
        parts.append(f"{age} old when read")
    if freshness.get("oldest_source"):
        parts.append(f"oldest source: {freshness['oldest_source']}")
    return " · ".join(parts)


def _timeline_detail(document):
    builds = document.get("builds") or []
    parts = []
    if builds:
        latest = builds[-1]
        build = latest.get("build_id") or ""
        stamp = latest.get("stamp") or ""
        if build:
            parts.append(f"client export build {build}")
        if stamp:
            parts.append(f"export fetched {stamp}")
    server = document.get("server") or {}
    if server.get("source_line"):
        parts.append(str(server["source_line"]))
    return " · ".join(parts) or "export build and fetch stamp unrecorded"


def _source_context(schema_id, document):
    """The descriptors this page's blocks may name, by tier.

    A schema with no data behind it (about, the addon page, a 404) returns no
    default, and its blocks carry no chip — a source line over prose with no
    source would be decoration.
    """
    built, _build, client_build = _stamp_parts(document)
    if schema_id == "search-results":
        return {"default": _descriptor(
            "Read model",
            f"read model built {built}" if built
            else "read-model build stamp unrecorded")}
    if schema_id == "stats-dashboard/1":
        return {"default": _descriptor(
            "Read model",
            f"read model built {built}" if built
            else "read-model build stamp unrecorded")}
    if schema_id in ("item-page", "item-tooltip"):
        client = document.get("client") or {}
        datasets = {}
        for entry in document.get("sources") or []:
            label = _dataset_label(entry)
            if label and label not in datasets:
                datasets[label] = _descriptor(
                    label,
                    "pinned dataset · read model built "
                    + (built or "unrecorded"))
        return {
            "default": _descriptor("Knowledge base", _kb_detail(document)),
            "client": _descriptor(
                "Game client", _client_detail(str(client.get("build") or ""))),
            "datasets": datasets,
        }
    if schema_id == "quest-page":
        return {
            "default": _descriptor("Read model", _kb_detail(document)),
            "client": _descriptor(
                "Game client quest cache",
                _client_detail(client_build)
                + " · difficulty bands are computed from the quest's client level"),
        }
    if schema_id == "npc-page":
        default = _descriptor("Read model + knowledge base", _kb_detail(document))
        return {
            "default": default,
            "read-model": default,
            "server": _descriptor(
                "Server loot table",
                "the drop and vendor rows are the server's table, copied into "
                "the knowledge base · read model built " + (built or "unrecorded")),
        }
    if schema_id == "npc-map-page":
        # The chart's numbers are the pinned dump's spawn rows; the zone label
        # is the read model's. The cache is display material, so the chip names
        # the dump and the build, never the cache directory.
        pins = document.get("pins") or {}
        meta = pins.get("meta") or {}
        dump = meta.get("dump") or "the pinned world dump"
        digest = (meta.get("dump_sha256") or "")[:16]
        build = meta.get("client_build") or "an unrecorded build"
        return {"default": _descriptor(
            "Pinned world dump and client tables",
            f"spawn rows from {dump} (sha256 {digest}…)"
            if digest else f"spawn rows from {dump}",
        ), "server": _descriptor(
            "Offline chart cache",
            f"the chart is drawn by wow-site/map_render.py from {dump} and "
            f"the client tables of build {build}; read model built "
            + (built or "unrecorded"))}
    if schema_id in ("set-page", "spell-page"):
        return {"default": _descriptor("Knowledge base", _kb_detail(document))}
    if schema_id in ("leveling-plan", "quest-endpoints"):
        return {"default": _descriptor(
            "wow-leveling route model",
            "read as JSON from the module's own tool; no data stamp is carried "
            "by this page")}
    if schema_id == "drafted-guide":
        return {"default": _descriptor(
            "Drafted guide folder",
            "written by wow-leveling's drafter and served read-only; the "
            "folder's evidence.json is the record")}
    if schema_id.startswith("wow-auction-"):
        return {"default": _descriptor("Auction snapshot", _auction_detail(document))}
    if schema_id == "timeline-page":
        return {"default": _descriptor(
            "Client exports and the server dump", _timeline_detail(document))}
    if schema_id == "roadmap-page":
        # The page shows no date and no count, so the chip carries neither: the
        # snapshot's stamp is its own business, and a rendered date is the one
        # thing this page's contract refuses.
        return {"default": _descriptor(
            "Roadmap document and snapshot",
            "themes, order and Not doing from docs/roadmap.md; each item's state "
            "from the committed snapshot of the capability matrix and the board")}
    if schema_id == "character-page":
        parts = []
        if document.get("captured_at"):
            parts.append(f"captured {document['captured_at']}")
            if document.get("captured_at_et"):
                parts.append(f"({document['captured_at_et']})")
        if document.get("imported_at"):
            parts.append(f"imported {document['imported_at']}")
        return {"default": _descriptor(
            "Character state folder",
            " · ".join(parts) or "capture and import stamps unrecorded")}
    if schema_id == "about-page":
        return {"default": _descriptor(
            "Written page",
            "prose from wow-site/content/about.toml; the portrait is the cached "
            "armory render, and no game data is behind the words")}
    if schema_id == "thanks-page":
        return {"default": _descriptor(
            "Credit ledger",
            "projected from ATTRIBUTION.md at build time; no game data")}
    if schema_id == "addon-install":
        return {"default": _descriptor(
            "Written page",
            "install steps copied from the addon README; no game data")}
    if schema_id == "ask-menu":
        # The menu is navigation, not a fact about the game: its rows are
        # `ask.INTENTS`, and an answer worth a chip is drawn by the schema it
        # dispatches to, which carries its own. A source line over a menu would
        # name a table the menu's rows do not come from.
        return {}
    if schema_id == "dump-plan":
        return {"default": _descriptor(
            "Your upload",
            "the file you uploaded, read in memory and dropped; no age is "
            "recorded because nothing is kept")}
    return {}


def _provenance_for(block, context):
    tier = block.get("tier")
    if tier == "dataset":
        return context.get("datasets", {}).get(block.get("dataset"))
    if tier and tier in context:
        return context[tier]
    # A notice is a statement about the query or the data's absence, not a row
    # of numbers: it carries a source only when its builder tagged one. An
    # untagged notice ("nothing here reads that", "no drops recorded") would
    # otherwise borrow the page default and read as if the refusal had a table
    # behind it.
    if block.get("kind") == "notice" and not tier:
        return None
    return context.get("default")


def _attach_receipt(schema_id, document, blocks, context):
    """Put the page's receipt in its footer, straight from the projection.

    A quiet front-door footer carries no receipt: its lines are the count,
    the disclaimer and the source offer, and the build and gate names live on
    `/how` and `/prove`. `_footer(front_door=True)` marks it; every other
    footer is annotated exactly as before.
    """
    page = _receipts_projection()["pages"].get(schema_id)
    footer = next((block for block in blocks if block.get("kind") == "footer"), None)
    if page is None or footer is None or footer.get("quiet"):
        return
    data = context.get("default")
    footer["receipt"] = {
        "scripts": [{"path": path, "href": _github(path)}
                    for path in page["entry_points"]],
        "gates": [{"path": path, "href": _github(path)}
                  for path in page["gates"]],
        "data": ({"text": data["detail"], "href": PRECEDENCE_URL}
                 if data else None),
        "truncated": page.get("entry_points_truncated") or 0,
    }


def _attach_release(blocks):
    """Put the tree's release identity in its footer, from the projection.

    One pass for every schema, so no page builder has to remember the promise
    in AGENTS.md §Releases. The renderer draws the sentence it is given; the
    projection owns the words.
    """
    footer = next((block for block in blocks if block.get("kind") == "footer"), None)
    if footer is None or footer.get("quiet"):
        return
    footer["release"] = {"line": release.footer_line(_release_projection())}


def _annotate(schema_id, document, blocks):
    context = _source_context(schema_id, document)
    if schema_id != "item-tooltip":
        for block in blocks:
            if block.get("kind") in _CHIPLESS_KINDS:
                continue
            provenance = _provenance_for(block, context)
            if provenance is not None:
                block["provenance"] = provenance
    _attach_receipt(schema_id, document, blocks, context)
    _attach_release(blocks)
    return blocks


# Every source kind the availability chip can name, in the order it names one.
# A row with `source_id = 0` is the KB's synthesized world-drop aggregate, not a
# creature or a vendor, so it is counted separately and never as one source.
_AVAILABILITY_KINDS = ("vendor", "drop", "quest", "crafted", "object", "container")


def _plural(count, one, many):
    return f"{count} {one if count == 1 else many}"


def _availability(sources):
    """The one chip an item card carries: how this item can be got.

    Counts are distinct `source_id`s per kind, never rows: a drop table repeats
    an NPC once per difficulty in some builds, and "4 sources" must not become
    "12 sources" because of it. The drop rate is the highest chance the server's
    table records, worded "up to" because it is that table's number, not a
    measured sample. A missing row is never "unobtainable": the chip names the
    source and says it is not recorded in the build, from the one absence
    vocabulary, and the page's notice says which index was checked.
    """
    seen, counts = set(), {}
    best_chance = None
    aggregate = False
    for entry in sources or []:
        kind = entry.get("kind")
        if kind not in _AVAILABILITY_KINDS:
            continue
        source_id = entry.get("source_id")
        if source_id == 0:
            aggregate = True
            continue
        key = (kind, source_id)
        if key in seen:
            continue
        seen.add(key)
        counts[kind] = counts.get(kind, 0) + 1
        chance = entry.get("chance")
        if kind == "drop" and isinstance(chance, (int, float)):
            best_chance = chance if best_chance is None else max(best_chance, chance)
    parts = []
    if counts.get("vendor"):
        parts.append("vendor · " + _plural(counts["vendor"], "seller", "sellers"))
    if counts.get("drop"):
        count = counts["drop"]
        rate = percent(best_chance) if best_chance is not None else ""
        parts.append(
            f"drops · up to {rate} from " + _plural(count, "NPC", "NPCs")
            if rate else "drops · " + _plural(count, "NPC", "NPCs"))
    if counts.get("quest"):
        if counts.get("vendor") or counts.get("drop"):
            parts.append("quest reward")
        else:
            parts.append("quest only")
    if counts.get("crafted"):
        parts.append("crafted")
    if counts.get("object"):
        parts.append("found in " + _plural(counts["object"], "object", "objects"))
    if counts.get("container"):
        parts.append("found in " + _plural(counts["container"], "container",
                                           "containers"))
    if not parts and aggregate:
        parts.append("world drop · aggregate only, no per-source row")
    text = " · ".join(parts) or absence.SOURCE_UNRECORDED
    if counts.get("drop") or counts.get("vendor"):
        source = "server loot table"
    elif parts:
        source = "knowledge base"
    else:
        source = "the knowledge base's item_sources index"
    return {"text": text, "source": source,
            "chance": bool(counts.get("drop"))}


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
    """The client's word for a tier, or "" when it recorded none.

    `fallback` is a name another column already holds (the KB's own
    `quality_name`), which is a recorded fact and wins. A bool is not a tier:
    `True == 1` in Python, so without the guard an export that carried a
    boolean in this column would be worded "Common".
    """
    if isinstance(value, bool):
        return fallback or ""
    if fallback:
        return fallback
    return search.QUALITY_NAMES.get(value, "")


def quality_class(value):
    """The tier's class name, or "" when the client recorded no tier.

    The nine states are not nine tiers. 0-7 are the client's own quality
    values; anything else — `None` from a row that never carried the column, or
    a value past the client's range — is "not recorded", and it answers with an
    empty class. Painting it as `common` said the client had called the item
    common, which is the same false claim as painting legendary epic
    (t_fca78319, t_a24dd080).
    """
    if isinstance(value, bool):
        return ""
    return QUALITY_CLASS.get(value, "")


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


def _vendor_price(copper):
    """A vendor price in copper, or None when the client records no transaction.

    `ItemSparse` stores 0 for "a vendor will not take this" and for "no vendor
    sells it". That 0 is the client saying there is no vendor price, not a price
    of nothing, so it is never rendered as `0c`; the auction module reads the
    same column exactly this way (`wow-auction/AH-CONTRACT.md`, "0 means no
    price"). A caller that gets None shows no vendor line at all.
    """
    if isinstance(copper, bool) or copper in (None, ""):
        return None
    try:
        value = int(copper)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _vendor_text(copper):
    """A vendor price for a sentence; a zero is named, never quoted as `0c`.

    A stored zero is the client saying no vendor transaction exists, so the
    phrase is `not_applicable`, not "the price is missing": the question has no
    answer, which is a different claim from an answer this build never got.
    """
    value = _vendor_price(copper)
    return money(value) if value else absence.phrase("not_applicable")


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


def _absent_cell(entry):
    """A fact cell that names its absence instead of drawing a blank.

    The wrapper travels in the block's document so the HTML renderer can look
    the reason up. A cell that says "not recorded in this build" is a fact
    about the export; an empty <td> reads as a value nobody typed.
    """
    return {"text": "", "absent": entry, "href": None, "quality": None,
            "item_id": None}


def _value_cell(value):
    """A datum as a cell, or the named absence the builder's wrapper carries.

    A bare ``None`` a builder let through is still an absence, never a blank
    cell: the renderer is the last place a hole can stop looking like a value.
    """
    if absence.is_missing(value):
        return _absent_cell(value)
    if value is None:
        return _absent_cell(absence.unnamed())
    return _cell(value)


def _flag_cell(value, true_text="yes", false_text="no"):
    """A boolean cell with a third answer: the named absence.

    A missing flag is not "no". A builder that coerced None to False (the old
    `bool(q.get("startable"))`) made an absence read as a claim about the game;
    this lookup prints a side only when the document recorded one.
    """
    if absence.is_missing(value):
        return _absent_cell(value)
    if value is None:
        return _absent_cell(absence.unnamed())
    return _cell(true_text if value else false_text)


def _unknown_schema(schema_id) -> NoReturn:
    raise KeyError(f"unmapped schema id: {schema_id!r}")


def _search_rows(document):
    rows = []
    for entry in document.get("items") or []:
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
    for entry in document.get("quests") or []:
        detail = " · ".join(
            part for part in (
                f"Level {entry['quest_level']}" if entry.get("quest_level") else "",
                entry.get("zone") or "",
            ) if part
        )
        rows.append([_cell(entry["name"], href=f"/quest/{entry['id']}"),
                     _cell("Quest"), _cell(detail)])
    for entry in document.get("npcs") or []:
        detail = " · ".join(
            part for part in (entry.get("zone"), entry.get("faction")) if part
        )
        rows.append([_cell(entry["name"], href=f"/npc/{entry['id']}"),
                     _cell("NPC"), _cell(detail)])
    for entry in document.get("spells") or []:
        detail = " · ".join(
            part for part in (entry.get("subtext"), entry.get("category_name")) if part
        )
        rows.append([_cell(entry["name"], href=f"/spell/{entry['id']}"),
                     _cell("Spell"), _cell(detail)])
    for entry in document.get("sets") or []:
        detail = " · ".join(
            part for part in (
                entry.get("profession"),
                (f"{entry['pieces']} pieces"
                 if isinstance(entry.get("pieces"), int) else ""),
            ) if part
        )
        rows.append([_cell(entry["name"], href=f"/set/{entry['id']}"),
                     _cell("Set"), _cell(detail)])
    return rows


def _kind_links(document):
    """The `?kind=` links: every kind, and "every kind" once one is active.

    The term is carried into each link, because a filter is a narrower view of
    the same question. The links are the page's next step when a `kind` was
    mistyped, so every kind the site can search is named here, not only the
    ones that happened to match.
    """
    term = document.get("term") or ""
    active = document.get("kind") or ""
    query = quote(term, safe="")
    links = [{"text": "Every kind", "href": f"/search?q={query}",
              "active": not active}]
    for kind, label, _one in SEARCH_KIND_LABELS:
        links.append({"text": label,
                      "href": f"/search?q={query}&kind={kind}",
                      "active": kind == active})
    return links


def _footer(document, front_door=False):
    """The count, the disclaimer and the source offer; the front door carries those.

    The build and gate receipt belongs on the pages that prove how the site is
    made (`/how` and `/prove`), which already render it. A first-time visitor's
    last impression is the one line they can check, the disclaimer and the
    licence's source offer, not our file layout. `front_door` asks for a quiet
    footer: no projected receipt and no release identity, and no `Built` stamp.
    Every other page keeps the stamp and the receipt as before.
    """
    counts = document.get("counts") or {}
    bits = [
        f"{counts[key]:,} {label}" for key, label in
        (("items", "items"), ("quests", "quests"), ("npcs", "NPCs"))
        if isinstance(counts.get(key), int)
    ]
    lines = []
    if bits:
        lines.append("Read model: " + " · ".join(bits))
    if not front_door and document.get("built_at"):
        lines.append("Built " + document["built_at"])
    lines.append(
        "Data from the WoW Forever database. Not affiliated with Blizzard "
        "Entertainment."
    )
    if front_door:
        # `quiet` is the one decision the footer carries about itself: the
        # annotator and the renderer both skip their projected fields for it.
        # The source offer stays: AGPL §13 wants the Corresponding Source
        # reachable from the page a visitor arrives on, and that is not a
        # build receipt we get to move to /how.
        return {"kind": "footer", "lines": lines + [_source_line()], "quiet": True}
    return _footer_block(lines)


def _search_block(term, kind=""):
    block = {
        "kind": "search",
        "action": "/search",
        "name": "q",
        "value": term,
        "placeholder": "Search items, quests, NPCs, spells and sets",
        "submit": "Search",
    }
    # A narrowed page keeps its kind across the next submit: without the hidden
    # field, typing a second word would silently widen the search again.
    if kind:
        block["hidden"] = [{"name": "kind", "value": kind}]
    return block


def _suggest_tier(term, name):
    """The search's own tiers as a number: exact name, then prefix, then rest.

    The box only offers rows `/search` would also draw, and this is the first
    half of that promise: `search` ranks each kind exact, prefix, length, name,
    id, and the third tier is whatever the full-text index matched — a contains
    match for a token query. The term is the variant that matched, not the
    sentence typed, so `where does thunderfury drop` ranks `Thunderfury` first.
    """
    folded = str(name or "").casefold()
    wanted = str(term or "").casefold()
    if folded == wanted:
        return 0
    if folded.startswith(wanted):
        return 1
    return 2


def suggestions(read_conn, term):
    """The search box's rows: one per kind, ranked, straight from the read model.

    `search.search` answers this — the same document `/search` renders — rather
    than a second query, because a suggestion the search page would not draw is
    a suggestion the box must not make and a second ranking is free to drift
    from the page it suggests. Each kind contributes the row `search` already
    picked as its best; across kinds the order is the tier, then the kind's
    place in `SEARCH_KIND_LABELS`, then the name, so no tie depends on
    iteration order. One row per kind, at most `SUGGEST_LIMIT`.

    A short term, or one nothing matched, is an empty list: the box then submits
    the plain `/search` it always did, which is the page's answer to "no match".
    """
    document = search.search(read_conn, term, limit=search.SEARCH_LIMIT)
    matched = document.get("matched") or ""
    if document.get("short") or not matched:
        return []
    ranked = []
    for position, (kind, _label, one) in enumerate(SEARCH_KIND_LABELS):
        rows = document.get(kind) or []
        if not rows:
            continue
        best = rows[0]
        entity_id = int(best["id"])
        ranked.append((
            _suggest_tier(matched, best.get("name")), position,
            str(best.get("name") or "").casefold(),
            {
                "kind": kind,
                "label": one,
                "id": entity_id,
                "name": best["name"],
                "href": f"/{SEARCH_KIND_PATHS[kind]}/{entity_id}",
                # The tier's class name from quality_class, or "" when the
                # client recorded no tier. Computed here so the box's script
                # only wears it under the `q-` convention the sheets spell,
                # and never invents a tier of its own. A kind that carries
                # no quality, or a row whose quality is absent, answers ""
                # and stays unpainted — the honest absence, never a borrowed
                # tier (the unrecorded-quality rule, at the box).
                "class": quality_class(best.get("quality")),
            },
        ))
    ranked.sort(key=lambda entry: entry[:3])
    return [entry[3] for entry in ranked[:SUGGEST_LIMIT]]


def _dataset_label(entry):
    """The dataset a source row came from, with its version; "" for the KB.

    The knowledge base is the page's default attribution (its footer names it),
    so only a second dataset needs a label.
    """
    dataset = entry.get("dataset")
    if not dataset or dataset == search.KB_DATASET:
        return ""
    version = entry.get("dataset_version") or ""
    return f"{dataset} {version}".strip()


def _provenance_note(label, entry):
    """One line naming what a labelled section is and where its rows came from.

    Every labelled row carries this, so the text is read off the row rather
    than looked up: a row whose provenance could not be printed would not be
    in the table at all. The flip index's rows name the dump they were indexed
    from; an overlay row names the dataset's own file.
    """
    file = entry.get("source_file") or "an unnamed file"
    revision = ""
    release = entry.get("dataset_release") or ""
    commit = entry.get("dataset_commit") or ""
    if release and commit:
        revision = f" at {release} ({commit[:12]})"
    elif release or commit:
        revision = f" at {release or commit[:12]}"
    digest = entry.get("source_sha256") or ""
    hash_line = f", file sha256 {digest}" if digest else ""
    if entry.get("dataset") == search.FLIP_DATASET:
        return (f"The rows marked {label} are not knowledge-base rows. They "
                f"come from {file} — the pinned Forever world dump — through "
                f"the flip index, which indexes the dump's own loot and vendor "
                f"tables{hash_line}. Their chances and flags are the server's "
                f"own; the knowledge base's rows stand only where the dump "
                f"holds no pair.")
    return (f"The rows marked {label} are not knowledge-base rows. They come "
            f"from {file} in the pinned dataset{revision}{hash_line}. The "
            f"builder that produces the knowledge base's item sources discards "
            f"every quest-only loot row, so these rows exist only in that "
            f"dataset and are read from it on each rebuild.")


def _stale_chance_note(entries):
    """The knowledge base's displaced chances a flip section keeps as stale.

    Where the dump also holds a pair the knowledge base recorded with a
    different chance, the flip index draws the server's chance and keeps the
    knowledge base's figure in the row's `stale`, the way the quest facts keep
    a displaced description. The page quotes the loser beside the count instead
    of dropping it: a percentage that was recorded and is not drawn is named as
    stale, never shown as if it stood.
    """
    pairs = []
    for entry in entries:
        stale = entry.get("stale") or {}
        chance = stale.get("chance")
        if chance in (None, ""):
            continue
        pairs.append(
            f"{entry.get('name') or '(name unresolved)'} {percent(chance)}")
    if not pairs:
        return None
    return {"kind": "notice", "text": (
        f"The server's rows displace the knowledge base's recorded chance for "
        f"{len(pairs)} of these drops; the knowledge base's figures are kept "
        "as stale rather than drawn: " + "; ".join(pairs) + ".")}


def _has_quest_category(entries):
    """True when a "Rewarded by" group has a sort word that is not a place.

    The Category column appears only where it carries something: a section whose
    reward rows all sit in real areas keeps the four columns it always had.
    """
    return any(entry.get("category") for entry in entries)


def _source_rows(kind, entries):
    rows = []
    for entry in entries:
        if kind == "drop":
            rows.append([
                _cell(entry.get("name") or "(name unresolved)"),
                _cell(level_range(entry.get("min_level"),
                                  entry.get("max_level"))),
                _cell(entry.get("zone")),
                # Type is a fact about the drop row, so an unrecorded one is
                # named. The vendor's title and the container's detail below are
                # extra detail and keep their blank cells instead.
                _cell(absence.named(entry.get("extra"), absence.TYPE_UNRECORDED)),
                _cell(percent(entry.get("chance"))),
            ])
        elif kind == "vendor":
            rows.append([_cell(entry.get("name")), _cell(entry.get("zone")),
                         _cell(entry.get("extra"))])
        elif kind == "quest":
            # `zone` on a reward row is the quest's QuestSort, and on 619 live
            # rows that is a category ("Seasonal", "Warrior"), not a where. The
            # row's `place` is the quest's own turn-in area, so the word under
            # "Zone" is always a zone of this build; a row whose sort is a
            # category carries it in the section's own Category column.
            row = [_cell(entry.get("name")), _cell(entry.get("min_level")),
                   _cell(entry.get("extra")), _cell(entry.get("place"))]
            if _has_quest_category(entries):
                row.append(_cell(entry.get("category")))
            rows.append(row)
        elif kind == "crafted":
            rows.append([_cell(entry.get("name")), _cell(entry.get("min_level")),
                         _cell(entry.get("extra"))])
        else:
            rows.append([_cell(entry.get("name") or "(name unresolved)"),
                         _cell(entry.get("extra"))])
    return rows


def _source_sentence(kind, entry):
    """One source row stated as a sentence, where a one-row table would lie.

    A table earns its header when it compares rows: a heading, five columns
    and a single body row is one fact dressed as a dataset. The sentence names
    the fields the row carries and nothing else, except a drop's Type and its
    Chance, which the table would have named as absent and so the sentence
    names them the same way. Two or more rows still earn the table.
    """
    name = entry.get("name") or "(name unresolved)"
    bits = []
    if kind == "drop":
        bits.append(f"{name} drops it")
        level = level_range(entry.get("min_level"), entry.get("max_level"))
        if level:
            bits.append(f"at level {level}")
        if entry.get("zone"):
            bits.append(f"in {entry['zone']}")
        bits.append(absence.labelled("type", entry.get("extra")))
        chance = percent(entry.get("chance"))
        bits.append(f"at up to {chance} of kills" if chance
                    else "drop chance " + absence.phrase("not_recorded"))
    elif kind == "vendor":
        bits.append(f"{name} sells it")
        if entry.get("zone"):
            bits.append(f"in {entry['zone']}")
        if entry.get("extra"):
            bits.append(str(entry["extra"]))
    elif kind == "quest":
        bits.append(f"{name} rewards it")
        if entry.get("min_level") not in (None, ""):
            bits.append(f"at level {entry['min_level']}")
        if entry.get("extra"):
            bits.append(str(entry["extra"]))
        if entry.get("place"):
            bits.append(f"in {entry['place']}")
        if entry.get("category"):
            bits.append(str(entry["category"]))
    elif kind in ("object", "container"):
        bits.append(f"Found in {name}")
        if entry.get("extra"):
            bits.append(str(entry["extra"]))
    elif kind == "crafted":
        bits.append(f"{name} crafts it")
        if entry.get("min_level") not in (None, ""):
            bits.append(f"at skill {entry['min_level']}")
        if entry.get("extra"):
            bits.append(str(entry["extra"]))
    else:
        bits.append(name)
    return ", ".join(bits) + "."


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
    """The card's damage line: a range only when both ends were recorded.

    The client writes 0 for a minimum it never recorded, so `min_damage or 0`
    printed "0 - 1 Damage" on 49 items — a claim about a low end the row does
    not carry (t_c25d54d4). One recorded end is one value, not a range.
    """
    low = item.get("min_damage")
    high = item.get("max_damage")
    if not low and not high:
        return ""
    if not high:
        return absence.DAMAGE_MAX_UNRECORDED
    if not low:
        return f"{high} Damage"
    return f"{low} - {high} Damage"


# Damage ranges this site has checked against a second source and found
# divergent, kept here so the card prints both values with their sources
# instead of silently picking one. Item 19019: the knowledge base carries
# 82 - 153; Wowhead Forever printed 44 - 115 in the 2026-12-07 comparison
# ledger (docs/qa/2026-12-07-wowhead-comparison-defects.md, register D8).
_DAMAGE_DIVERGENCE = {
    19019: {"other": "44 - 115",
            "other_source": "Wowhead Forever (2026-12-07 ledger)"},
}

# The pinned world dump's loot tables, searched 2026-12-07 for item
# 273112 (Blueprint: Alchemy Laboratory): sha256-verified dump
# `TDB_full_world_forever_2026_10_14.sql`
# (3357f62451dcdef27123243c83c76a1a2e3251cf730aea01abf2f7f3d776d341, the
# pin `wow-site/map_render.py` names). `creature_loot_template`
# (230,893 rows) holds six rows for Entry 10508 (Ras Frostwhisper) and
# `reference_loot_template` (9,976 rows) holds that NPC's one reference
# group (30293, 12 rows) — no row in either table, nor in any other
# `*_loot_template` table in the dump, carries Item 273112. The KB was
# searched the same day across every table and column: the only hit is
# `items.id` itself. So the drop unknown names the absence as measured,
# never a drop the pinned sources do not carry.
#
# Row counts for every one of the twelve loot tables, re-derived
# 2026-12-07 from that sha-pinned dump (INSERT-row counts per table;
# the string `273112` occurs nowhere in any loot INSERT line, and the
# `Item` field — the third column — is 273112 in zero rows across all
# twelve). The page names all twelve with these counts rather than a
# wildcard: an absence claim is only as wide as the tables it names.
_DUMP_SHA256 = ("3357f62451dcdef27123243c83c76a1a2e3251cf730aea01abf2f7f3d776d341")
_DUMP_NAME = "TDB_full_world_forever_2026_10_14.sql"
_LOOT_ABSENT_ITEM = 273112
_LOOT_TABLE_COUNTS = (
    ("creature_loot_template", 230893),
    ("reference_loot_template", 9976),
    ("disenchant_loot_template", 180),
    ("fishing_loot_template", 2491),
    ("gameobject_loot_template", 13944),
    ("item_loot_template", 2662),
    ("mail_loot_template", 124),
    ("milling_loot_template", 51),
    ("pickpocketing_loot_template", 6901),
    ("prospecting_loot_template", 48),
    ("skinning_loot_template", 3140),
    ("spell_loot_template", 443),
)
_LOOT_TABLE_TOTAL = sum(count for _name, count in _LOOT_TABLE_COUNTS)


def _loot_table_counts_text():
    """Every loot table in the pinned dump, named with its row count."""
    return ", ".join(f"{name} ({count:,} rows)"
                     for name, count in _LOOT_TABLE_COUNTS)

# Creature npcflag evidence from the same pinned dump (queried
# 2026-12-07): `creature_template.entry = 1287` (Marda Weller) carries
# npcflag 4224 = 0x1080. Decoded against the UNIT_NPC_FLAG bitmask
# (TrinityCore UnitDefines / creature_template wiki): 0x0080 =
# UNIT_NPC_FLAG_VENDOR, 0x1000 = UNIT_NPC_FLAG_REPAIR. The KB's `npcs`
# row and `db2_creatures` carry no npcflag column (columns named in
# `_can_repair_notice`), so this recorded dump row is the only repair
# evidence any page can print in this build.
_NPC_FLAG_BITS = (
    (0x00000001, "UNIT_NPC_FLAG_GOSSIP", "gossip"),
    (0x00000002, "UNIT_NPC_FLAG_QUESTGIVER", "quest giver"),
    (0x00000010, "UNIT_NPC_FLAG_TRAINER", "trainer"),
    (0x00000020, "UNIT_NPC_FLAG_CLASS_TRAINER", "class trainer"),
    (0x00000040, "UNIT_NPC_FLAG_PROFESSION_TRAINER", "profession trainer"),
    (0x00000080, "UNIT_NPC_FLAG_VENDOR", "vendor"),
    (0x00000100, "UNIT_NPC_FLAG_VENDOR_AMMO", "vendor (ammo)"),
    (0x00000200, "UNIT_NPC_FLAG_VENDOR_FOOD", "vendor (food)"),
    (0x00000400, "UNIT_NPC_FLAG_VENDOR_POISON", "vendor (poison)"),
    (0x00000800, "UNIT_NPC_FLAG_VENDOR_REAGENT", "vendor (reagents)"),
    (0x00001000, "UNIT_NPC_FLAG_REPAIR", "repairer"),
)
_NPC_FLAG_EVIDENCE = {
    1287: 4224,
}
_NPC_FLAG_REPAIR_BIT = 0x00001000


def _can_repair_notice(document, npc_id):
    """The vendor's repair answer, from the pinned dump's npcflag row.

    Evidence first: a recorded `creature_template.npcflag` for this
    creature prints the decode (value, hex, and the named bits —
    repairer 0x1000 among them) with the dump's name and sha256, so the
    claim carries its provenance on the page. No evidence: an explicit
    unknown naming the searched columns and tables exactly — the KB
    `npcs` row's columns, the KB `db2_creatures` columns, and the dump
    table this evidence came from — never a claim in either direction.
    """
    stamp = _kb_stamp(document)
    try:
        ident = int(npc_id)
    except (TypeError, ValueError):
        ident = None
    npcflag = _NPC_FLAG_EVIDENCE.get(ident) if ident is not None else None
    if npcflag is not None:
        named = ", ".join(
            f"{name} ({bit:#x})" for bit, name, _label in _NPC_FLAG_BITS
            if npcflag & bit)
        set_bits = ", ".join(
            f"{bit:#x}" for bit, _name, _label in _NPC_FLAG_BITS
            if npcflag & bit)
        verdict = ("yes — the flag carries UNIT_NPC_FLAG_REPAIR (0x1000)"
                   if npcflag & _NPC_FLAG_REPAIR_BIT else
                   "no — the flag does not carry UNIT_NPC_FLAG_REPAIR "
                   "(0x1000)")
        return ("Can repair: " + verdict + " — the pinned world dump's "
                f"creature_template.npcflag for this creature is "
                f"{npcflag} (0x{npcflag:04x}: {set_bits}); "
                f"named bits: {named}. "
                f"Source: {_DUMP_NAME} (sha256 {_DUMP_SHA256[:12]}…"
                f"{_DUMP_SHA256[-6:]}, queried 2026-12-07); the knowledge "
                f"base's creature row carries no npcflag column ({stamp}).")
    return ("Can repair: unknown — no repair flag is recorded for this "
            "creature in the searched sources: the knowledge base's "
            "npcs row (columns id, name, title, min_level, max_level, "
            f"elite, zone, friendly_to, faction — no npcflag column; "
            f"{stamp}), the knowledge base's db2_creatures table "
            "(columns creature_id, name, classification, creature_type, "
            "source, build, generated_at — no npcflag column), or the "
            "pinned world dump evidence recorded 2026-12-07 "
            f"({_DUMP_NAME}, creature_template.npcflag; recorded for "
            "NPC 1287 only). Whether this creature can repair is not "
            "claimed.")


def _is_weapon(item):
    """True when the item's own row says it deals damage: class or damage."""
    if (item.get("item_class") or "").casefold() == "weapon":
        return True
    return any(item.get(key) not in (None, 0, "")
               for key in ("min_damage", "max_damage"))


def _damage_note(item):
    """The unverified note that travels beside every damage line.

    The pinned client export carries no damage column — verified again
    2026-12-07 against `client_items.sqlite3` (build 1.60.1.71139): its
    `items` columns are id, name, quality, item_level, inventory_type,
    stackable, allowable_class, sell_price, buy_price, class_id, subclass_id,
    icon_file_data_id — and `docs/data-precedence.md` records the same
    absence for `item.damage`. So a KB range is never client-proven, in
    either client mode, and the note sits on the damage line itself rather
    than in a client section a reader may never reach. Where a checked
    second source disagrees (`_DAMAGE_DIVERGENCE`), both ranges print.
    """
    damage = _damage(item)
    if not damage:
        return ""
    try:
        ident = int(item.get("id"))
    except (TypeError, ValueError):
        ident = None
    entry = _DAMAGE_DIVERGENCE.get(ident) if ident is not None else None
    if entry:
        return (f"Damage unverified: ours {damage} (knowledge base) vs "
                f"{entry['other']} ({entry['other_source']}); the pinned "
                "client build carries no damage column, so neither range "
                "is client-verified here.")
    return ("Damage unverified against the client: this range is the "
            "knowledge base's; the pinned client build carries no damage "
            "column (verified against build 1.60.1.71139, 2026-12-07).")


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
        # The type slot: the slot a reader understands as the item's kind. A
        # blank subclass is a missing type, not a licence to print the class
        # (which is a different field, and stays one).
        part for part in (item.get("slot"),
                          item.get("subclass") or absence.TYPE_UNRECORDED)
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


# Substitution phrases the cleaner itself prints for an unresolved token.
# A spelldesc target carrying one has already been through the cleaner
# and came back with a hole in it, so it is template-bearing however the
# `$` that caused it was consumed — never a clean join.
_NOT_RECORDED_MARKERS = (
    "(value not recorded in this build)",
    "(spell description not recorded in this build)",
    "(spell not recorded in this build)",
    "(item not recorded in this build)",
)


def _clean_spelldesc_text(recorded):
    """A spelldesc target's text when it may be joined verbatim, else None.

    The target joins only when, after the colour markup the cleaner
    strips anyway (`|c<hex>`, `|cn<name>:`, and the `|r` reset —
    consumed unconditionally, see `_item_effects_text`), it is
    token-free: no `$` template construct, no residual `|` markup
    code, no colon/semicolon token fragment (`:her;`, `;s1`), no bare
    `X`, no bare `spell N`/`item N` reference, and none of the
    cleaner's own not-recorded substitution phrases. Anything else is
    a template this page cannot stand behind whole, and the token
    keeps its explicit not-recorded substitution instead.
    """
    if not isinstance(recorded, str):
        return None
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", recorded.strip())
    text = re.sub(r"\|c[0-9A-Fa-f]{8}", "", text)
    text = re.sub(r"\|cn[A-Za-z0-9_]+:", "", text)
    text = re.sub(r"\|r", "", text)
    if not text.strip():
        return None
    if "$" in text or re.search(r"\|[A-Za-z]", text):
        return None
    if re.search(r":(?:her|him|his|hers);|;s\d+", text):
        return None
    if re.search(r"\b(spells?|items?)\s+\d+\b", text, re.IGNORECASE):
        return None
    if re.search(r"\bX\b", text):
        return None
    if any(marker in text for marker in _NOT_RECORDED_MARKERS):
        return None
    return text.strip()


def _replace_client_tokens(text, spell_refs=None):
    """Client template markup in effect text, replaced by named absences.

    `$@spelldesc<id>` asks for another spell's description: when the
    producer joined that spell's recorded description and it is
    token-free (`_clean_spelldesc_text` — 15 such targets in this
    build, e.g. spell 1308117 "Fill the crate with any bundle from the
    following list:" on item 248682), the description itself is drawn
    in place of the token; a missing or template-bearing target keeps
    "(spell description not recorded in this build)". The
    `|cnIQ<k>:` colour suffix glued to the token on the recipe-book
    rows (`$@spelldesc1308117|cnIQ1: - 20 Peacebloom …`) is part of
    the same token, not prose after it, and is consumed either way.
    Every other `$`
    construct — `$s1`, `$25771d`, `$?a…[then][else]` chains, `${…}`
    arithmetic, the pronoun forms `$ghis:her;` / `$ghim:her;`, the
    divisor forms `$/10;s1`, and the bare unit/count forms `$u`, `$z`,
    `$2818u`, `$proccooldown` — is consumed as one bracket-aware run and
    becomes "(value not recorded in this build)": the row does not carry
    the figure, and a half-read conditional is not a sentence. Consuming
    the *whole* token matters: a scanner that stops at `:` leaves
    `:her;` standing in the sentence, and one that stops at `;` leaves
    `;s1` behind. A money figure (`$5` with no letter behind the digits)
    is prose and is kept.
    """
    def spelldesc(match):
        recorded = (spell_refs or {}).get(match.group(1))
        clean = _clean_spelldesc_text(recorded)
        if clean is not None:
            return clean
        return "(spell description not recorded in this build)"

    text = re.sub(r"\$@spelldesc(\d+)(?:\|cnIQ\d+:)?", spelldesc, text)
    out = []
    index = 0
    while index < len(text):
        char = text[index]
        if char != "$":
            out.append(char)
            index += 1
            continue
        cursor = index + 1
        digits_end = cursor
        while digits_end < len(text) and text[digits_end].isdigit():
            digits_end += 1
        starts_token = (
            cursor < len(text) and (text[cursor].isalpha() or text[cursor] in "@?{/")
            or (digits_end > cursor and digits_end < len(text)
                and text[digits_end].isalpha()))
        if not starts_token:
            out.append(char)
            index += 1
            continue
        depth = 0
        while cursor < len(text):
            current = text[cursor]
            if current in "[{":
                depth += 1
            elif current in "]}":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and not (current.isalnum()
                                     or current in "_@?$><=!+-*/:;|"):
                break
            cursor += 1
        out.append("(value not recorded in this build)")
        index = cursor
    return "".join(out)


# A following word that takes an amount rather than a count, and the mass
# nouns a trailing "s" must not turn into a count on its own. Together they
# decide whether a bare placeholder X reads "an unknown amount of …" or
# "an unknown number of …".
_EFFECT_AMOUNT_NOUNS = frozenset({
    "health", "mana", "damage", "healing", "energy", "rage", "hit", "points"})
_EFFECT_MASS_NOUNS = frozenset({
    "health", "mana", "damage", "healing", "energy", "rage", "status"})
# Vowel-initial words that still take "a": the article rule is about the
# sound, and these spellings are the standing exceptions.
_ARTICLE_A_EXCEPTIONS = frozenset({
    "one", "once", "unique", "united", "university", "unicorn", "uniform",
    "user", "users", "european", "ubiquitous"})


def _article_agreement(text):
    """`a`/`an` made to agree with the word that now follows it.

    Substituting "unknown" for a placeholder can strand the article the
    placeholder carried ("has a X% chance" -> "has a unknown chance"), so
    the article is re-agreed with its following word: `an` before a vowel
    sound, `a` before a consonant sound, the exceptions above kept.
    """
    def agree(match):
        article, word = match.group(1), match.group(2)
        vowel = (word[:1].casefold() in "aeiou"
                 and word.casefold() not in _ARTICLE_A_EXCEPTIONS)
        wanted = "an" if vowel else "a"
        if article[:1].isupper():
            wanted = wanted.capitalize()
        return f"{wanted} {word}"

    return re.sub(r"\b(a|an|A|An)\s+([A-Za-z]+)", agree, text)


def _item_effects_text(item):
    """The item's effect text with every unresolved placeholder made explicit.

    The knowledge base writes figures it does not carry as placeholders: a
    literal `X% chance` (item 11815), `Restores X health` on 209 food and
    drink rows, `$@spelldesc<id>` pointers, bare `X` for an amount or a
    count ("absorbs X Frost damage", "X balls of lightning"), and bare
    numeric references — `Use: spell 370451` on item 191280 and 190 kin,
    where the row names a spell by id and carries no words for it.
    Publishing any of them verbatim ships markup in a headline effect
    line, so each class becomes words that say the figure is not
    recorded — never a number the row does not carry, and never the
    placeholder itself. The one exception is a `$@spelldesc<id>` whose
    target spell's recorded description is token-free: the producer
    joins it (`spell_ref_texts`, see `_clean_spelldesc_text`) and the
    description is drawn in place of the token. The article before a
    substituted word is re-agreed ("a X% chance" becomes "an unknown chance", not
    "a unknown chance"), and the whitespace a substitution strands
    before punctuation is folded back onto it ("damage ." never ships):
    a control character the KB embeds (`damage\\x02.`) must not leave a
    space behind when it is stripped.

    A bare numeric reference resolves when the producer joined the
    referenced row (`spell_ref_texts` / `item_ref_texts` on the item
    dict, id-as-text -> already-cleaned recorded text); unjoined, it
    becomes an explicit not-recorded phrase naming the kind. Enumerated
    2026-12-07 over every KB item's `effects`+`description`: `spell N`
    (191, none joining a `db2_spells` row in this build) and no `item N`,
    `quest N`, `achievement N`, `creature N` or `npc N` shapes at all —
    the item branch stands for the class, not for a live instance.
    """
    if isinstance(item, dict):
        text = item.get("effects") or ""
        spell_refs = item.get("spell_ref_texts") or {}
        item_refs = item.get("item_ref_texts") or {}
    else:
        text = str(item or "")
        spell_refs = {}
        item_refs = {}
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)
    # WoW colour markup the KB carries verbatim (`|cFFffffffRequires …|r`,
    # and the named-colour form `|cnEPIC_PURPLE_COLOR:Feralheart Fists …`
    # on set-piece descriptions): the colour code is markup, the words
    # after it are prose. The `|cnIQ<k>:` suffix glued to a
    # `$@spelldesc` token is consumed with that token in
    # `_replace_client_tokens`.
    text = re.sub(r"\|c[0-9A-Fa-f]{8}", "", text)
    text = re.sub(r"\|cn[A-Za-z0-9_]+:", "", text)
    # The reset is consumed unconditionally: a lookahead requiring a
    # non-letter next (the round-3 form) lets `|rFoo` — reset glued to
    # the word it resets to — survive verbatim whenever prose follows
    # the code with no separator. `|r` is markup wherever it stands;
    # the word after it is prose and stays.
    text = re.sub(r"\|r", "", text)
    text = _replace_client_tokens(text, spell_refs)

    def bare_ref(match):
        kind, ident = match.group(1).casefold(), match.group(2)
        refs = spell_refs if kind.startswith("spell") else item_refs
        recorded = refs.get(ident)
        if recorded:
            return recorded
        noun = "spell" if kind.startswith("spell") else "item"
        return f"({noun} not recorded in this build)"

    text = re.sub(r"\b(spells?|items?)\s+(\d+)\b", bare_ref, text,
                  flags=re.IGNORECASE)
    def restore_amount(match):
        return f"{match.group(1)} an unknown amount of {match.group(2)}"

    text = re.sub(r"\b(restore[sd]?|restoring)\s+X\s+(health|mana)\b",
                  restore_amount, text, flags=re.IGNORECASE)
    text = re.sub(r"\bX% chance\b", "unknown chance", text)
    text = re.sub(r"\bX%", "an unknown percentage", text)

    def bare_x(match):
        first = (match.group(1) or "").casefold()
        second = (match.group(2) or "").casefold()
        if first in _EFFECT_AMOUNT_NOUNS or second in _EFFECT_AMOUNT_NOUNS:
            replacement = "an unknown amount of"
        elif first.endswith("s") and first not in _EFFECT_MASS_NOUNS:
            replacement = "an unknown number of"
        else:
            replacement = "an unknown amount"
        start = match.start()
        before = text[:start].rstrip()
        if start == 0 or before.endswith("."):
            replacement = replacement[:1].upper() + replacement[1:]
        return replacement

    text = re.sub(r"\bX\b(?=(?:\s+([A-Za-z]+))?(?:\s+([A-Za-z]+))?)",
                  bare_x, text)
    # Fold the whitespace substitutions strand: runs collapse to one
    # space, and no space stands before closing punctuation ("damage .",
    # "damage\x02." after the control character became a space). This is
    # the 967 class: the artefact is the substitution's, so the cleanup
    # rides the same function rather than each caller.
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r" ([.,;:!?\)\]])", r"\1", text)
    return _article_agreement(text.strip())


def _item_card(item, compact=False, icon=None, availability=None):
    stats = _stat_lines(item)
    if compact:
        stats = stats[:TOOLTIP_STAT_LIMIT]
    sell = _vendor_price(item.get("sell_price_copper"))
    dps = item.get("dps")
    if dps:
        dps_line = f"({dps} damage per second"
        dps_line += ", approximate)" if item.get("dps_approx") else ")"
    else:
        dps_line = ""
    effects = "" if compact else _item_effects_text(item)
    source = item.get("source_summary") or ""
    if compact and len(source) > 160:
        source = source[:157].rstrip() + "..."
    card = {
        "kind": "item-tooltip",
        "compact": compact,
        "name": item.get("name") or "",
        "quality": item.get("quality"),
        "quality_name": quality_name(item.get("quality"), item.get("quality_name")),
        "meta": _item_meta(item),
        "damage": _damage(item),
        "damage_note": _damage_note(item),
        "speed": f"Speed {item['speed']:.2f}" if item.get("speed") else "",
        "dps": dps_line,
        "stats": stats,
        "effects": effects,
        "source": source,
        "sell": money(sell) if sell else "",
        "wowhead": item.get("wowhead") or "",
    }
    # The picture is drawn only where the caller has an answer about it: the
    # hover tooltip is built from the knowledge base's document and carries no
    # client lookup, so it must not add an icon element at all.
    if icon is not None:
        card["icon"] = icon
    # The availability chip is the item card's, not the page's: the question it
    # answers ("where can I get this?") is asked of the card wherever it is
    # drawn. It is computed from the source rows by the caller, so a card with
    # no source list carries no chip rather than an invented "unknown".
    if availability is not None:
        card["availability"] = availability
    return card


def search_results(document):
    term = document.get("term") or ""
    kind = document.get("kind") or ""
    refused = document.get("refused") or ""
    blocks = [
        {
            "kind": "page",
            "title": (f"Search refused: {kind} — Notthott" if refused else
                      f"Search: {term} — Notthott" if term else
                      "Notthott — World of Warcraft: Forever Database"),
            "heading": "",
            "subhead": "",
            "front_door": not term and not kind and not refused,
            # The box's suggestions are the one thing on this page a browser
            # draws: the script asks `/suggest` and renders rows the server
            # already ranked. Without it the form submits as it always did.
            "scripts": ["/static/suggest.js"],
        },
        _search_block(term, "" if refused else kind),
    ]
    if refused:
        blocks.append({
            "kind": "refusal", "code": refused,
            "text": f"\u201c{kind}\u201d is not a kind this site searches.",
            "detail": "The site searches " +
                      ", ".join(one for _kind, _label, one in
                                SEARCH_KIND_LABELS[:-1]) +
                      " and " + SEARCH_KIND_LABELS[-1][2] + ".",
        })
        blocks.append({"kind": "kinds", "label": "Search a kind",
                       "links": _kind_links(document)})
        blocks.append(_footer(document))
        return blocks
    if blocks[0]["front_door"]:
        # The blank front door hides the nav and the how-it-works reveal,
        # not the footer: the read-model line is the number numbers_gate
        # pins on this page, and it is the one honest line a first visitor
        # can check for themselves. Its footer is quiet — the count and
        # the disclaimer, nothing else — while the receipt stays on the
        # pages that prove how the site is made.
        blocks.append(_footer(document, front_door=True))
        return blocks
    if document.get("short"):
        blocks.append({
            "kind": "notice",
            "text": f"Type at least {search.MIN_TERM} characters to search.",
        })
    elif not term:
        counts = document.get("counts") or {}
        total = sum(counts.get(key, 0) for key in search.KINDS
                    if isinstance(counts.get(key), int))
        text = "Search the database"
        if total:
            text = (f"Search {total:,} items, quests, NPCs, spells and sets.")
        blocks.append({"kind": "notice", "text": text})
    else:
        blocks.append({"kind": "kinds", "label": "Kinds",
                       "links": _kind_links(document)})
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


def _client_conflicts(item, row):
    """Where the client's row and the knowledge base's row do not agree."""
    parts = []
    client_name = " ".join(str(row.get("name") or "").split())
    kb_name = " ".join(str(item.get("name") or "").split())
    if client_name and kb_name and client_name != kb_name:
        parts.append(f"name ({client_name!r} vs {kb_name!r})")
    if "quality" in row and item.get("quality") is not None \
            and row.get("quality") != item.get("quality"):
        client_quality = quality_name(row.get("quality")) or str(row.get("quality"))
        kb_quality = quality_name(item.get("quality"), item.get("quality_name")) \
            or str(item.get("quality"))
        parts.append(f"quality ({client_quality} vs {kb_quality})")
    if "item_level" in row and item.get("item_level") is not None \
            and row.get("item_level") != item.get("item_level"):
        parts.append(f"item level ({row.get('item_level')} vs {item.get('item_level')})")
    client_sell = _vendor_price(row.get("sell_price"))
    kb_sell = _vendor_price(item.get("sell_price_copper"))
    if "sell_price" in row and client_sell != kb_sell:
        parts.append(f"vendor price ({_vendor_text(client_sell)} vs "
                     f"{_vendor_text(kb_sell)})")
    return parts


# The client export's column -> the noun the cell's reader sees. The sentence
# says the build does not carry that fact; it never names the export's internal
# key.
_CLIENT_FIELD = {"name": "name", "quality": "quality", "item_level": "item level",
                 "damage": "damage"}


def _client_value(row, key, render):
    """One client cell: the fact it holds, or that the export did not carry it.

    A key present with a null value is the export saying it carries the column
    and not that row's value — an absence, not the text "None". The wrapper
    carries the reason and the export's name, so the renderer prints the
    surface's sentence and keeps the source as evidence.
    """
    if key not in row or row.get(key) is None:
        return _absent_cell(absence.missing(
            "not_recorded", "the game client's ItemSparse export",
            text=absence.client_fact(_CLIENT_FIELD.get(key, key.replace("_", " ")))))
    return _cell(render(row.get(key)))


def _client_price(row, key):
    """One vendor price cell, or None when there is no price to show.

    A column the export never carried is still worth naming — that is a fact
    about the export. A zero column is the client saying a vendor will not take
    the item (or no vendor sells it), so the row is dropped rather than quoted
    as `0c`.
    """
    if key not in row:
        return _cell(absence.phrase("not_recorded"))
    value = _vendor_price(row.get(key))
    return _cell(money(value)) if value else None


def _item_icon(client):
    """The icon the item card draws, or the reason it draws a placeholder.

    `None` means there is no icon answer to draw and therefore no element: the
    hover tooltip, built from the knowledge base's document, and a client table
    this page could not read. A dict with `fdid` is a real icon; `{"none":
    "recorded"}` is the client saying it records no icon, which is a fact about
    the item and gets the named placeholder.
    """
    if client is None:
        return None
    icon = client.get("icon")
    if isinstance(icon, dict) and icon.get("resolved") and icon.get("icon_file_data_id"):
        return {"fdid": int(icon["icon_file_data_id"])}
    if not isinstance(icon, dict) or client.get("status") == clientdata.UNAVAILABLE:
        return None
    return {"none": "recorded"}


def _icon_cell(client):
    """The client's icon fact for the section table, or that it has none."""
    icon = client.get("icon") or {}
    if icon.get("resolved") and icon.get("icon_file_data_id"):
        return _cell(f"file id {icon['icon_file_data_id']}, drawn on the card above")
    return _cell(absence.phrase("not_recorded"))


def _client_blocks(item, client):
    """The game client's answer for this item: its rows, or why it has none.

    An `unknown` answer and an `unavailable` one are worded differently on
    purpose. "The client has no row for this id" and "this tree cannot read the
    client's table" are not the same fact, and only one of them is about the
    item.
    """
    status = client.get("status")
    build = client.get("build") or ""
    if status == clientdata.RESOLVED:
        row = client.get("item") or {}
        rows = [
            [_cell("Name"), _client_value(row, "name", str)],
            [_cell("Quality"), _client_value(
                row, "quality", lambda value: quality_name(value) or str(value))],
            [_cell("Item level"), _client_value(row, "item_level", str)],
        ]
        # The pinned client export carries no damage range (there is no
        # ItemDamage table in build 1.60.1.71139 — see
        # docs/data-precedence.md, `item.damage`), so the card's range is
        # the knowledge base's alone. The row has to say that in the
        # client's own section: printing the KB range beside client
        # numbers for name and price would read as client-proven. The row
        # exists only where damage is a fact about the item — a non-weapon
        # has no damage to be missing, and a Damage row there would claim
        # one.
        if _is_weapon(item):
            rows.append(
                [_cell("Damage"), _client_value(row, "damage", str)])
        # One rule for a zero, shared with `ah_contract.vendor_block`: the
        # client storing 0 means "no vendor transaction", so the line is
        # dropped instead of quoted as `0c` (AH-CONTRACT.md, "0 means no price").
        for label, key in (("Vendor pays", "sell_price"),
                           ("Vendor charges", "buy_price")):
            cell = _client_price(row, key)
            if cell is not None:
                rows.append([_cell(label), cell])
        rows.append([_cell("Icon"), _icon_cell(client)])
        blocks = [{
            "kind": "section",
            "title": f"From the game client ({build})",
            "columns": ["Fact", "Client"],
            "rows": rows,
        }]
        conflicts = _client_conflicts(item, row)
        if conflicts:
            blocks.append({
                "kind": "notice",
                "text": ("The client and the knowledge base disagree here "
                         "(client first): " + ", ".join(conflicts) + ". Both "
                         "answers are on this page; it picks neither."),
            })
        return blocks
    if status == clientdata.UNKNOWN:
        head = (f"The game client's item table has no row for this id in build "
                f"{build or '(unknown build)'}. ")
        tail = (" A row can be missing because its chunk is TACT-encrypted in "
                "this export, so this is not proof the item is absent from the "
                "game.")
        icon = client.get("icon") or {}
        if icon.get("resolved") and icon.get("icon_file_data_id"):
            # Item.csv covers ids ItemSparse does not name, so the icon can be
            # known while everything else about the row is not.
            body = ("The client cannot prove its quality, item level or vendor "
                    "price, so none of them are shown for it, and every number "
                    "above is the knowledge base's alone. Its Item table still "
                    f"records icon file id {icon['icon_file_data_id']}, which "
                    "the card above draws.")
        else:
            body = ("The client cannot prove its quality, item level, vendor "
                    "price or icon, so none of them are shown for it, and every "
                    "number above is the knowledge base's alone.")
        return [{"kind": "notice", "text": head + body + tail}]
    # A client table this page could not read is not a fact about the item, and
    # the exception and the machine's paths belong in the server log, never on
    # a public page. So the page names the block that is missing and says what
    # it does show: the knowledge base's numbers, which are above it.
    return [{
        "kind": "notice",
        "text": ("The game client's item table is unavailable here, so this "
                 "page cannot show the client's own quality, item level, "
                 "vendor price or icon for this item. Every number above is "
                 "the knowledge base's."),
    }]


# Mirrors `server.SAME_MODEL_LIMIT`: the server decides how many rows to send
# (it owns the knowledge-base lookup), and the view never draws more than it
# was handed. Kept as a constant so a future caller with a bigger document
# still cannot turn the block into a dump.
SAME_MODEL_SHOWN = 12


def _same_model_blocks(models):
    """What else wears this item's model — client appearance data, KB links.

    The display id is the client's own join (`ItemModifiedAppearance` ->
    `ItemAppearance`); the knowledge base supplies the names and links. Both
    counts are said out loud: how many the client reports, and how many of
    those this site can show.
    """
    if not isinstance(models, dict):
        return []
    status = models.get("status")
    if status == "unavailable":
        # Same rule as the item table's notice: name the block, never the
        # exception behind it.
        return [{"kind": "notice",
                 "text": ("The game client's appearance tables are unavailable "
                          "here, so this page cannot say what else shares this "
                          "item's model.")}]
    if status != "resolved":
        return []
    total = models.get("total") or 0
    known = models.get("known") or 0
    shown = list(models.get("shown") or [])[:SAME_MODEL_SHOWN]
    if not total:
        return []
    if not shown:
        return [{"kind": "notice",
                 "text": (f"No other item sharing this model is in the "
                          f"knowledge base: the client names {total} "
                          f"item{'s' if total != 1 else ''} with it and none "
                          "has a page here.")}]
    rows = []
    for row in shown:
        level = row.get("item_level")
        rows.append([
            _cell(row.get("name"), href=f"/item/{row['id']}",
                  quality=row.get("quality"), item_id=row["id"]),
            _cell(quality_name(row.get("quality")) or ""),
            _cell(f"Item level {level}" if level else ""),
        ])
    blocks = [{
        "kind": "section",
        "title": f"Same model as ({total})",
        "columns": ["Item", "Quality", "Item level"],
        "rows": rows,
    }]
    if len(shown) < known or known < total:
        blocks.append({
            "kind": "notice",
            "text": (f"Showing {len(shown)} of the {known} items with this "
                     f"model the knowledge base holds; the client names {total}."),
        })
    return blocks


def _item_provenance(document):
    """The two build stamps the zero-row notice names, or a name for the gap.

    The notice is about what was checked, so a missing stamp is reported as
    unrecorded rather than dropped: silence would read as older than it is.
    """
    built_at = (document.get("built_at") or "").strip()
    build = (document.get("build") or "").strip()
    if built_at and build:
        return f"read model built {built_at} from knowledge base build {build}"
    if built_at:
        return f"read model built {built_at}, knowledge base build unrecorded"
    if build:
        return f"knowledge base build {build}, read model built_at unrecorded"
    return "both build stamps are unrecorded"


def _kb_stamp(document):
    """The KB meta stamp a notice prints, from the meta rows that exist.

    The producer hands the document the KB's `meta` table (`kb_meta`); the
    reference index's build and generation time are the stamp for rows read
    from the reference tables. A stamp that exists in that table is printed
    — never reported unrecorded — and only a document whose sources carry
    no stamp at all falls back to `_item_provenance`'s read-model stamps.
    """
    meta = (document or {}).get("kb_meta") or {}
    build = meta.get("reference_index_build") or meta.get("build")
    generated = (meta.get("reference_index_generated_at")
                 or meta.get("recipe_index_generated_at"))
    if build and generated:
        return (f"knowledge base build {build}, "
                f"reference index generated {generated}")
    if build:
        return f"knowledge base build {build}"
    if generated:
        return f"reference index generated {generated}"
    return _item_provenance(document)


def _kb_source_summary(item, sources):
    """The KB's source prose, minus a quest segment a structured row replaces.

    `items.source_summary` composes a quest's QuestSort word into its `Quest:`
    segment (#106): "Legendary" is a category, not a place, and the structured
    quest rows already carry the real place and category in their own fields.
    The page draws the summary in two places — the item card's source line and
    the "Where it comes from" prose — so both read it through here. Summaries
    of other source kinds, and quest summaries with no structured row (the
    quest is only known as prose), are kept as the KB wrote them.
    """
    summary = item.get("source_summary") or ""
    if summary.startswith("Quest:") and any(
            entry.get("kind") == "quest" and entry.get("source_id") != 0
            for entry in sources):
        return ""
    return summary


def _learned_recipe_parts(document):
    """(Requirement, Reagents) sentences from the joined recipe row, or None.

    The producer joins a learn-item to its `recipes` row (`learned_recipe`):
    the profession and skill tier are the requirement, and the reagent rows
    are the reagents. When the join exists both fields are facts with their
    source named; when it does not, this answers None and the caller prints
    the explicit unknowns — the two states are never blended.
    """
    recipe = (document or {}).get("learned_recipe")
    if not recipe:
        return None
    spell_id = recipe.get("spell_id")
    profession = recipe.get("profession") or "its profession"
    tier = recipe.get("skill_tier")
    if tier not in (None, "", 0):
        requirement = f"Requirement: {profession} ({tier})"
    else:
        requirement = f"Requirement: {profession} (tier not recorded)"
    requirement += f" — learned recipe spell {spell_id}."
    reagents = recipe.get("reagents") or []
    if reagents:
        named = []
        for reagent in reagents:
            if isinstance(reagent, dict):
                label = (reagent.get("item_name")
                         or f"item {reagent.get('item_id')}")
                count = reagent.get("count")
                named.append(f"{label} x{count}"
                             if count not in (None, 1) else str(label))
            else:
                named.append(str(reagent))
        reagents_text = (f"Reagents: {', '.join(named)} "
                         f"(recipe spell {spell_id}).")
    else:
        reagents_text = ("Reagents: unknown — the joined recipe row records "
                         "no reagents in this build.")
    return requirement, reagents_text


def _zero_source_fields(item, document):
    """The four fields a zero-source item page still owes its reader, named.

    The unverified-source notice above says the index holds no row; it does
    not say what that leaves unanswered. Acquisition, requirement, reagents
    and drop are separate facts, so each gets its own sentence here — a value
    where the item's own row or the joined recipe carries one (a required
    level, a skill, the recipe's profession, tier and reagents), and an
    explicit unknown where it does not, naming the sources searched.
    Silence on any one of them reads as "none", which is a claim the index
    never made.
    """
    provenance = _item_provenance(document)
    # The searched-sources list names the tables, not the old conflation
    # ("pinned client dump carries no loot table" — the pinned *world*
    # dump does carry loot tables; they were searched). All twelve
    # `*_loot_template` tables are named with their row counts
    # (`_LOOT_TABLE_COUNTS`, re-derived from the sha-pinned dump), never
    # a wildcard. For the one item whose absence was measured
    # table-by-table (`_LOOT_ABSENT_ITEM`), the measured result rides
    # along with its dump pin; every other zero-source item names the
    # same twelve tables and counts without claiming a per-item dump
    # search this page did not run. Acquisition and Drop share one
    # scope phrase (`searched_scope`), and Drop's points at the
    # Acquisition paragraph that carries the counts, so the two fields
    # cannot drift to different scopes.
    try:
        ident = int(item.get("id"))
    except (TypeError, ValueError):
        ident = None
    record = absence.search_record(ident)
    if record is not None:
        dump_evidence = " " + absence.search_sentence(ident, record)
        searched_scope = "the pinned searches recorded below"
    else:
        dump_evidence = (
            " The pinned world dump's twelve *_loot_template tables "
            "are named here with their row counts as the server-side "
            f"sources ({_loot_table_counts_text()}; "
            f"{_LOOT_TABLE_TOTAL:,} rows in all): they are not joined "
            "into this page's source rows, and no per-item search of "
            "them is claimed for this item. " + absence.search_sentence(ident, None))
        searched_scope = (
            "that index; the pinned world dump's twelve "
            "*_loot_template tables are named with their row counts "
            "in the dump paragraph appended to this Acquisition field "
            "(the server-side sources this page does not join)")
    acquisition = (
        "Acquisition: unknown — no source row is recorded for this item in "
        f"the knowledge base's item_sources index ({provenance}); searched "
        f"sources: {searched_scope}. No "
        "acquisition can be confirmed from the sources this page joins." +
        dump_evidence)
    recipe_parts = _learned_recipe_parts(document)
    if recipe_parts is not None:
        requirement, requirement_reagents = recipe_parts
    else:
        required_level = item.get("required_level")
        required_skill = (item.get("required_skill_name")
                          or item.get("required_skill")
                          or item.get("required_profession"))
        if required_level:
            requirement = (f"Requirement: Requires Level {required_level} "
                           "(this item's row).")
        elif required_skill:
            requirement = f"Requirement: {required_skill} (this item's row)."
        else:
            requirement = (
                "Requirement: unknown — no level, skill or reputation "
                "requirement is recorded for this item in this build.")
        reagents = item.get("reagents") or item.get("reagent_items") or []
        if reagents:
            named = []
            for reagent in reagents:
                if isinstance(reagent, dict):
                    label = (reagent.get("name")
                             or f"item {reagent.get('item_id')}")
                    count = reagent.get("count")
                    named.append(f"{label} x{count}"
                                 if count not in (None, 1) else str(label))
                else:
                    named.append(str(reagent))
            requirement_reagents = "Reagents: " + ", ".join(named) + "."
        else:
            requirement_reagents = (
                "Reagents: unknown — no reagent list is recorded for this "
                "item in this build.")
    drop = (
        "Drop: unknown — no drop row for this item in the knowledge base's "
        f"item_sources index ({provenance}); searched sources: "
        f"{searched_scope}, so no dropping creature or chance "
        "can be named from the sources this page joins.")
    return " ".join((acquisition, requirement, requirement_reagents, drop))


def _repair_multiplier_text(multiplier):
    """A quality multiplier as the page reads it: `3`, `2.5`, never a fraction."""
    try:
        value = float(multiplier)
    except (TypeError, ValueError):
        return str(multiplier)
    return str(int(value)) if value == int(value) else f"{value:g}"


def _repair_block(document, item, client):
    """The item page's repair line, or None when no producer joined durability.

    The server's item document always carries `durability` (the read model's
    join state); a document built without one — a test fixture, a caller
    that never read the model — draws no line rather than a refusal about a
    snapshot nobody queried. When the key is present the line is always
    drawn: the computed bill at full durability with its sources and build
    stamps, or the named refusal for the input that is missing. Never a
    zero bill, never an omission.
    """
    if "durability" not in document:
        return None
    answer = repair.answer(
        item.get("id"),
        durability=document.get("durability"),
        client_status=(client or {}).get("status"),
        client_row=(client or {}).get("item"),
        kb_item=item,
        built_at=document.get("built_at") or "",
        client_build=(client or {}).get("build") or "")
    if not answer.get("priced"):
        return {"kind": "notice", "text": answer["text"]}
    built_at = document.get("built_at") or "unrecorded"
    tables_build = answer.get("tables_build") or "unrecorded"
    text = (
        f"Repair cost at full durability: {money(answer['bill_copper'])} "
        f"({answer['bill_copper']:,} copper; durability "
        f"{answer['max_durability']}/{answer['max_durability']}) — "
        f"floor({answer['cost']} x {answer['max_durability']} x "
        f"{_repair_multiplier_text(answer['quality_multiplier'])}) from "
        f"the game client build {tables_build}'s durability tables "
        f"({answer['cost_field']} at item level "
        f"{answer['item_level']}, quality {answer['quality']}) and the "
        f"read model's max durability (read model built_at {built_at}).")
    return {"kind": "notice", "text": text}


# The attribution the `client` origin class requires on every served render.
# The same ledger row the spike's committed manifest names, because it is the
# same art: the game's own model files, read from a local install.
MODEL_CREDIT = "WoW: Forever client files (DB2 tables, DBCache, WDB caches)"


def _model_block(render, subject, page):
    """One drawn model and its attribution, or the sentence that names the hole.

    `render` is the server's document (`model_renders.answer`): the cached
    WebP and the manifest's provenance fields, or the availability engine's
    wrapper for a cache that cannot serve the page. The caption carries the
    ledger row, the build the render was drawn from and the model's file data
    id — attribution is a deliverable, not a footer. A page whose hand-built
    document carries no render at all draws nothing; the server always sets it.
    """
    if not isinstance(render, dict):
        return None
    if render.get("status") != "rendered":
        text = str(render.get("text") or "").strip()
        return {"kind": "notice", "text": text} if text else None
    bits = [MODEL_CREDIT]
    build = str(render.get("build") or "").strip()
    if build:
        bits.append(f"build {build}")
    fdid = render.get("m2_fdid")
    if isinstance(fdid, int) and not isinstance(fdid, bool) and fdid > 0:
        bits.append(f"file data id {fdid}")
    return {
        "kind": "figure",
        "src": f"/{page}/model",
        "alt": f"{subject}, drawn from the game client's own model files",
        "width": render.get("width") or 256,
        "height": render.get("height") or 256,
        "caption": " · ".join(bit for bit in bits if bit),
        "tier": "client",
    }


def item_page(document):
    item = document["item"]
    client = document.get("client")
    sources = document.get("sources") or []
    # One suppression for every view of the page, card included: the card's
    # source line drew the KB prose verbatim, so the malformed quest summary
    # moved from the prose block to the tooltip when only the block was fixed.
    item = {**item, "source_summary": _kb_source_summary(item, sources)}
    blocks = [
        {
            "kind": "page",
            "title": f"{item['name']} — Notthott",
            "heading": item["name"],
            "quality": item.get("quality"),
            "subhead": " · ".join(
                part for part in (
                    quality_name(item.get("quality"), item.get("quality_name")),
                    # The same type slot as the card's, so it names the same
                    # absence rather than lending the subhead the class.
                    item.get("subclass") or absence.TYPE_UNRECORDED,
                ) if part
            ),
        },
        _search_block(""),
        _item_card(item, compact=False, icon=_item_icon(client),
                   availability=_availability(sources)),
    ]
    # KB effect text is labelled where it is read, in every client mode:
    # the pinned client export carries no effect-text column at all (its
    # items columns are id, name, quality, item_level, inventory_type,
    # stackable, allowable_class, sell_price, buy_price, class_id,
    # subclass_id, icon_file_data_id — verified 2026-12-07), so the
    # client confirms none of the card's effect prose whether its table
    # resolved the row, holds no row, or could not be read. The label
    # sits beside the card, not in a client section below, so the claim
    # and its caveat cannot be separated by a scrape.
    if (item.get("effects") or "").strip():
        status = (client or {}).get("status")
        build = (client or {}).get("build") or "this build"
        if status == clientdata.UNKNOWN:
            reason = (f"the game client's item table has no row for this "
                      f"id in build {build}, so the client does not "
                      "confirm it")
        elif status == clientdata.RESOLVED:
            reason = (f"the game client's item table for build {build} "
                      "carries no effect-text column in this export, so "
                      "the client does not confirm it")
        elif status == clientdata.UNAVAILABLE:
            reason = ("the game client's item table is unavailable here, "
                      "so the client does not confirm it")
        else:
            reason = ("no client check was run for this page, so the "
                      "client does not confirm it")
        blocks.append({"kind": "notice", "text": (
            "Effects unverified against the client: the effect text above "
            f"is the knowledge base's; {reason}.")})
    # The item's own description. `items.description` is populated on 4,875
    # live rows — 232454's "Proof of assisting the Shadowtooth Emissary" is the
    # one that noticed — and the item branch drew none of it while the spell and
    # quest pages have always drawn theirs. A row without one keeps no block:
    # most items never had a description, so an absent one is not a missing
    # fact and a page-sized placeholder would be noise.
    description = _item_effects_text(
        {"effects": (item.get("description") or "").strip(),
         "spell_ref_texts": item.get("spell_ref_texts") or {},
         "item_ref_texts": item.get("item_ref_texts") or {}})
    if description:
        blocks.append({"kind": "prose", "title": "Description",
                       "text": description})
    if client is not None:
        for block in _client_blocks(item, client):
            block["tier"] = "client"
            blocks.append(block)
    # The item's own model, drawn offline from the client's files. It sits with
    # the client facts because it is one: the same appearance row the icon and
    # the "same model as" list come from.
    model_block = _model_block(document.get("render"), item["name"], f"item/{item['id']}")
    if model_block is not None:
        blocks.append(model_block)
    repair_block = _repair_block(document, item, client)
    if repair_block is not None:
        blocks.append(repair_block)
    # The summary is already suppressed at the top of the page, so the KB
    # prose here is the kept kind: another source, or a quest with no
    # structured row.
    if item.get("source_summary"):
        blocks.append({"kind": "prose", "title": "Where it comes from",
                       "text": item["source_summary"]})
    known_kinds = {kind for kind, _, _ in SOURCE_SECTIONS}
    unlisted = {}
    aggregates = {}
    for entry in sources:
        kind = entry.get("kind")
        # `source_id = 0` is the knowledge base's marker for a synthesized row:
        # one aggregate standing in for sources nobody recorded one by one
        # ("World drop: 191 creatures, lvl 39-47, up to 0.0012% each"). It has
        # no source to name, so it is never a row: a one-row "Dropped by" table
        # reads like a single creature that was actually seen, and this row is
        # a summary of creatures that were not.
        if kind in known_kinds and entry.get("source_id") == 0:
            aggregates[kind] = aggregates.get(kind, 0) + 1
            continue
        if kind not in known_kinds:
            unlisted[kind] = unlisted.get(kind, 0) + 1
    rendered = False
    provenance = {}
    for kind, heading, columns in SOURCE_SECTIONS:
        entries = [entry for entry in sources
                   if entry.get("kind") == kind and entry.get("source_id") != 0]
        if not entries:
            continue
        # One section per dataset. The knowledge base's rows keep the heading
        # they have always had; a row from a pinned dataset is its own section,
        # labelled with the dataset and its version, so a visitor can tell a
        # third-party fact from the KB's own without reading the note below it.
        groups = {}
        for entry in entries:
            groups.setdefault(_dataset_label(entry), []).append(entry)
        for label in [""] + [key for key in groups if key]:
            group = groups.get(label)
            if not group:
                continue
            columns = list(columns)
            # A "Rewarded by" row's zone is the quest's QuestSort. Where any of
            # them is a category rather than a place, the section carries it in
            # its own column instead of under the word Zone.
            if kind == "quest" and _has_quest_category(group):
                columns.append("Category")
            if len(group) == 1:
                # One row is one fact, not a set: the columns compare rows, and
                # a header over a single row dresses that row as a table of
                # several. State it instead. Zero rows keep their own notices
                # below, and two or more still earn the table.
                blocks.append({
                    "kind": "prose",
                    "title": heading if not label else f"{heading} · {label}",
                    "text": _source_sentence(kind, group[0]),
                    # Same attribution the table would have carried: a pinned
                    # dataset row is its own source, the KB's is the page
                    # default.
                    "tier": "dataset" if label else None,
                    "dataset": label,
                })
            else:
                blocks.append({
                    "kind": "section",
                    "title": (f"{heading} ({len(group)})" if not label
                              else f"{heading} ({len(group)}) · {label}"),
                    "columns": columns,
                    "rows": _source_rows(kind, group),
                    # A pinned-dataset group is its own source; the KB's rows
                    # keep the page default. The label is the section title's
                    # own suffix.
                    "tier": "dataset" if label else None,
                    "dataset": label,
                })
            rendered = True
            # A drop section whose rows the flip index answered quotes the
            # knowledge base's displaced percentages beside the count, the way
            # the quest facts keep a displaced description.
            if kind == "drop":
                stale_note = _stale_chance_note(group)
                if stale_note is not None:
                    blocks.append(stale_note)
            if label:
                provenance.setdefault(label, group[0])
    if aggregates:
        parts = []
        for kind, count in sorted(aggregates.items(), key=lambda pair: str(pair[0])):
            noun = "row" if count == 1 else "rows"
            parts.append(f"{str(kind)!r} ({count} {noun})")
        blocks.append({
            "kind": "notice",
            "text": ("No per-source record is held for this item: "
                     + ", ".join(parts) + " in the knowledge base is one "
                     "synthesized aggregate, not a list of the creatures or "
                     "vendors behind it, so it is not drawn as a table. The "
                     "summary above is all of it."),
        })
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
    elif not rendered and not aggregates:
        # Zero rows in `item_sources` is a fact about this index, not about the
        # game. The builder discards every quest-only loot row, so 1,035 of
        # 2,837 quest-objective items (t_bcbc8fbd) have a source in a dataset
        # we pin while this table holds none for them. Say what was checked and
        # that the answer is unverified; never say the item has no source. Where
        # the flip index was read, it was checked too, and the notice says so:
        # what was checked is part of the answer.
        checked = ("the knowledge base's item_sources index holds no "
                   "row for it, and the Forever dump's flip index the site "
                   "reads holds none either"
                   if search.load_flip_index() is not None else
                   "the knowledge base's item_sources index holds no "
                   "row for it")
        blocks.append({"kind": "notice",
                       "text": ("Source is unverified for this item: " + checked
                                + f" ({_item_provenance(document)}). An "
                                "absent row in a sampled index is a coverage "
                                "gap, not evidence about the item.")})
        blocks.append({"kind": "notice",
                       "text": _zero_source_fields(item, document)})
    # A sourced learn-item still owes its requirement and reagents: the
    # joined recipe row carries both as facts. The zero-source branch above
    # already prints them inside its four fields, so this draws only where
    # sources (or an aggregate) were rendered instead.
    recipe_parts = _learned_recipe_parts(document)
    if recipe_parts is not None and (rendered or aggregates):
        blocks.append({"kind": "notice",
                       "text": " ".join(recipe_parts)})
    for label, entry in provenance.items():
        blocks.append({"kind": "notice", "text": _provenance_note(label, entry)})
    for block in _same_model_blocks(document.get("models")):
        block["tier"] = "client"
        blocks.append(block)
    blocks.append(_footer(document))
    return blocks


def item_tooltip(document):
    # The hover card is the item's own fields and makes no claim about
    # sources, so the page's zero-row "unverified" notice has no counterpart
    # here: a one-line hover card cannot carry the build stamps it names. It
    # still carries the availability chip, because where an item can be got is
    # the item's own fact and the document already holds the rows.
    return [_item_card(document["item"], compact=True,
                       availability=_availability(document.get("sources")))]


def _quest_cell(entry, href_kind):
    """A linked cell when the row names an id, a plain one when it cannot."""
    name = entry.get("name") or "(name unresolved)"
    ident = entry.get("id")
    if not ident:
        return _cell(name)
    if href_kind == "item":
        return _cell(name, href=f"/item/{ident}", item_id=ident)
    return _cell(name, href=f"/quest/{ident}")


def _signed(value):
    """A reputation gain with its sign, and thousands separated like the rest.

    The column is Questie's turn-in reward, so the sign is meaningful: a
    negative gain is a faction the turn-in costs standing with.
    """
    if not isinstance(value, int):
        return "reputation"
    return f"+{value:,}" if value >= 0 else f"{value:,}"


def _quest_gains(document):
    """What the quest pays: experience and reputation, from the merge's columns.

    Both facts are already in `r_quest_detail` and neither was drawn. An absent
    gain is named rather than rendered as a zero: the merge records no XP for
    1,526 quests and no reputation change for all but 174, and "0 experience"
    would read as a claim the data does not make.
    """
    gains = document.get("gains") or {}
    xp = gains.get("xp")
    reputation = gains.get("reputation") or []
    rows = []
    if isinstance(xp, int) and xp > 0:
        rows.append([_cell("Experience"), _cell(_num(xp))])
    for entry in reputation:
        faction = entry.get("faction") or "an unnamed faction"
        rows.append([_cell("Reputation"),
                     _cell(f"{_signed(entry.get('value'))} with {faction}")])
    blocks = []
    if rows:
        blocks.append({
            "kind": "section",
            "title": "Gains",
            "columns": ["Gain", "Amount"],
            "rows": rows,
        })
    absent = []
    if not (isinstance(xp, int) and xp > 0):
        absent.append("no experience")
    if not reputation:
        absent.append("no reputation change")
    if absent:
        blocks.append({"kind": "notice",
                       "text": "This quest records " + " and ".join(absent) + "."})
    return blocks


# The client's own markup inside quest prose. A token is `$` and one letter,
# sometimes followed by an argument that ends at `;`:
#
#   $B                   a line break; the page is one paragraph, so a space
#   $n $c $r             the reader's name, class and race; the page says "you",
#                        "your class" and "your race" rather than a guess
#   $g male:female;      the client's own pair for the reader's gender. The site
#                        knows no gender, so both of the client's words are
#                        drawn ("his/her") — never one of them, never a fragment
#   $Tpayload;           a texture reference in the quest record with no text of
#                        its own, so the whole construct goes: quest 1's
#                        `$Tpunk;` was drawn as "punk;", the client's markup
#                        presented as content
#
# A token with no handler is left verbatim, argument and all: the page then
# shows the gap instead of a neighbouring token's meaning. `mapping_gate.py`
# makes that state red before it ships.
CLIENT_TOKENS = {"b": " ", "n": "you", "c": "your class", "r": "your race",
                 "g": "you", "t": ""}

# An argument-bearing token matches its argument, and only its argument: a bare
# token has none, so `$BThe trolls turned their backs to us;` stays a line
# break and its sentence instead of one swallowed "argument".
_GENDER_TOKEN = re.compile(r"\$[gG]\s*([^:;$]{1,30}):([^:;$]{1,30});")
_TAGGED_TOKEN = re.compile(r"\$[tT]([^;$]{1,40});")
_TOKEN = re.compile(r"\$([A-Za-z]);?")


def _gender(male, female):
    """`his:her` as the client's own pair: "his/her", both words kept.

    One word is picked only when the client offers the same word twice; a
    missing half is an absence, not a reason to print `his:`.
    """
    male, female = male.strip(), female.strip()
    if not male or not female:
        return male or female
    if male.lower() == female.lower():
        return male
    return f"{male}/{female}"


def _quest_text(text):
    """Quest prose as one paragraph, with the client's own markup resolved."""
    text = text or ""
    text = _GENDER_TOKEN.sub(lambda match: _gender(match.group(1), match.group(2)),
                             text)
    text = _TAGGED_TOKEN.sub("", text)

    def _sub(match):
        letter = match.group(1).lower()
        return CLIENT_TOKENS.get(letter, match.group(0))

    return " ".join(_TOKEN.sub(_sub, text).split())


def _quest_facts(document):
    """Quick Facts: the client's sharable flag and the level's difficulty bands.

    Both facts are the client's, not the merge's: `flags` is its recorded quest
    flags (bit 3 is sharable) and the bands are the quest level's, computed the
    way Wowhead's Quick Facts prints them. A quest the client cache does not
    cover draws the bands only — the sharable row is the flag, so it is absent
    rather than guessed. The bands are this site's arithmetic over the quest
    level, so a client record whose level is absent says they were not computed
    instead of drawing nothing.
    """
    facts = document.get("facts") or {}
    rows = []
    sharable = facts.get("sharable")
    if sharable is not None:
        rows.append([_cell("Sharable"),
                     _cell("Sharable" if sharable else "Not sharable")])
    elif facts.get("flags") is not None:
        # The client row carries flags but the decode did not produce the bit:
        # that is a fact about the unread bit, not a quest the game refuses to
        # share. "Not sharable" would be a claim about the game derived from a
        # missing column.
        rows.append([_cell("Sharable"), _absent_cell(absence.missing(
            "not_computed", "the client quest flag decode",
            text=absence.QUEST_SHARABLE_UNREAD))])
    bands = facts.get("difficulty") or []
    if bands:
        rows.append([_cell("Difficulty"),
                     _cell(", ".join(f"{entry['band']} at {entry['at']}"
                                     for entry in bands))])
    elif facts.get("flags") is not None:
        rows.append([_cell("Difficulty"), _cell(absence.phrase("not_computed"))])
    if not rows:
        return []
    return [{
        "kind": "section",
        "title": "Quick Facts",
        "columns": ["Fact", "Value"],
        "rows": rows,
    }]


def _quest_client_prose(document):
    """The client's own quest text: the description and the completion log.

    Most quests have a description and almost none have a completion log, so a
    missing one is drawn as nothing rather than as a page-sized absence; the
    footer says which build the client record came from. A quest the client
    cache does not cover gets neither block.
    """
    facts = document.get("facts") or {}
    blocks = []
    if facts.get("description"):
        blocks.append({"kind": "prose", "title": "Description",
                       "text": _quest_text(facts["description"])})
    if facts.get("completion_text"):
        blocks.append({"kind": "prose", "title": "Completion",
                       "text": _quest_text(facts["completion_text"])})
    return blocks


def _quest_items(document):
    """The client's "(Provided)" items: objectives the quest also hands over."""
    facts = document.get("facts") or {}
    provided = facts.get("provided_items") or []
    if not provided:
        return []
    rows = []
    for entry in provided:
        ident = entry.get("id")
        name = entry.get("name") or ""
        cell = (_cell(name or f"item {ident}", href=f"/item/{ident}", item_id=ident)
                if ident else _cell(name))
        count = f"x{entry['count']}" if entry.get("count") else ""
        rows.append([cell, _cell("(Provided)"), _cell(count)])
    return [{
        "kind": "section",
        "title": f"Quest items ({len(rows)})",
        "columns": ["Item", "Marker", "Count"],
        "rows": rows,
    }]


def quest_page(document):
    """One quest: what it asks for, what it pays, and where it starts.

    Each section names the dataset behind it, because they are not the same
    age: a KB-row stub and its rewards are the client export, objectives and the
    chain are the campaign merge. A stub the KB never held comes from that merge
    (`source_db` on the row says so). A requirement neither dataset holds — a
    turn-in fee in money — is stated as unrecorded, never filled in.
    """
    core = document["quest"]
    detail = document.get("detail") or {}
    subhead = " · ".join(part for part in (
        f"Level {core['quest_level']}" if core.get("quest_level") else "",
        f"requires {core['required_level']}" if core.get("required_level") else "",
        # The place, not the QuestSort word that sat here: `zone` holds a
        # category ("Legendary", "Warlock") on 983 live quests, and a category
        # read as a where is the defect this line used to be. `place` comes from
        # the map tables' own list; the category keeps its own label.
        core.get("place") or "",
        f"Category: {core['category']}" if core.get("category") else "",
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
    for block in _quest_facts(document):
        block["tier"] = "client"
        blocks.append(block)
    if detail.get("objective_text"):
        blocks.append({"kind": "prose", "title": "The objective",
                       "text": detail["objective_text"]})
    facts = document.get("facts") or {}
    stale = facts.get("stale") or {}
    if stale.get("objective_text"):
        blocks.append({"kind": "notice", "text": (
            "The campaign merge words this objective differently. The client's "
            "wording is shown, and the merge's is recorded as stale rather than "
            "kept: \u201c" + _quest_text(stale["objective_text"]) + "\u201d")})
    if stale.get("description") and str(facts.get("source") or "").startswith(
            ("client/", "snapshot/")):
        blocks.append({"kind": "notice", "text": (
            "A lower-ranking source words this description differently. It is "
            "not drawn, because the client's cache outranks it: \u201c"
            + _quest_text(stale["description"]) + "\u201d")})
    for block in _quest_client_prose(document):
        block["tier"] = "client"
        blocks.append(block)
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
    for block in _quest_items(document):
        block["tier"] = "client"
        blocks.append(block)
    rewards = document.get("rewards") or []
    if rewards:
        blocks.append({
            "kind": "section",
            "title": f"Rewards ({len(rewards)})",
            "columns": ["Reward", "Effect"],
            "rows": [[_cell(row.get("name") or "", href=f"/item/{row['item_id']}",
                            item_id=row["item_id"]),
                      # The CLI prints the same value (quest.py), and one
                      # phrase serves both callers.
                      _cell(absence.named(row.get("effect"),
                                          absence.EFFECT_UNRECORDED))] for row in rewards],
        })
    blocks.extend(_quest_gains(document))
    requirements = document.get("requirements") or {}
    requirement_rows = []
    for entry in requirements.get("items") or []:
        requirement_rows.append([_cell("Quest item"), _quest_cell(entry, "item")])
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
    core = document.get("quest") or {}
    lines = []
    if core.get("source_db") and core["source_db"] != "wow_forever.db":
        lines.append(f"Quest stub from {core['source_db']}: the campaign merge, "
                     "not the client export.")
    elif header.get("build"):
        lines.append(f"Client export build {header['build']}: the quest stub and "
                     "its rewards.")
    if header.get("content_checked_at"):
        lines.append("Campaign merge content checked "
                     + header["content_checked_at"] + ": objectives, required "
                     "items, the experience and reputation the quest pays, and "
                     "the chain.")
    lines.append("A turn-in fee in money is " + absence.phrase("not_recorded")
                 + ", so this page states no price.")
    facts = document.get("facts") or {}
    source = facts.get("source") or ""
    if source.startswith("client/"):
        lines.append(
            "Quest text, quest flags and the provided items come from the "
            f"installed client's own quest cache, build "
            f"{facts.get('client_build')}. The client outranks the campaign "
            "merge; a merge objective wording it displaced is recorded as "
            "stale on the row, and the page quotes it in a notice.")
    elif source.startswith("snapshot/"):
        # Every snapshot in the index is an Efficient Games export; the header's
        # attribution describes the installed client and would be a wrong credit.
        lines.append(
            "Quest text, quest flags and the provided items come from a client "
            f"quest-cache snapshot, build {facts.get('client_build')} "
            "(Efficient Games, CC BY 4.0). It outranks the campaign merge; a "
            "merge wording "
            "it displaced is recorded as stale on the row and quoted in a "
            "notice.")
    elif source.startswith("server/"):
        dump = source.split("/", 1)[1]
        lines.append(
            f"Quest text, quest flags and the provided items come from the "
            f"Forever world database dump ({dump}), a third-party export of "
            "the server's own table. It ranks below the client's cache, so "
            "where they disagreed the client's text is drawn and the dump's "
            "is recorded as stale.")
    else:
        lines.append("The client quest cache has no record for this quest, so "
                     "this page draws no description, completion text, quest "
                     "flags or provided items, and no sharable fact.")
    if source:
        lines.append("A quest item the client marks as provided is an objective "
                     "item the quest also hands over; a quest's difficulty "
                     "bands follow the client's own level thresholds.")
    if (document.get("requirements") or {}).get("items"):
        lines.append("A quest item is what the campaign merge records as "
                     "required to turn in.")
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
        "Data from the WoW Forever armory and the Notthott dump. Not "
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

# Possession, not ownership. The claim is proof the browser holds a dump from
# the installation that wrote the folder; a copied dump carries the same claim,
# so the copy says "possession" and never "verified owner".
POSSESSION_YOURS = (
    "Your character. This browser holds a claim from the installation that "
    "wrote this state folder, so the page is shown as yours. That is possession "
    "of a dump from that installation — you hold the file — not that the "
    "character or the account is yours; a dump copied from someone else carries "
    "the same claim."
)
POSSESSION_PUBLIC_RECORDED = (
    "Public profile. This folder records the installation that wrote it, and "
    "your browser holds no matching claim. Prove possession: upload one of your "
    "own Notthott.lua files at /upload and the folders it wrote are shown as "
    "yours."
)
POSSESSION_PUBLIC_UNRECORDED = (
    "Public profile. This folder records no installation (an armory-only "
    "import, or a dump older than the addon's install key), so no claim can "
    "match it yet. Prove possession with a dump from your own game folder at "
    "/upload."
)


def _possession_block(document):
    """The line that says whose page this is — never from a repeat visit."""
    possession = document.get("possession") or {}
    if possession.get("state") == "yours":
        return {"kind": "notice", "text": POSSESSION_YOURS}
    if possession.get("recorded"):
        return {"kind": "notice", "text": POSSESSION_PUBLIC_RECORDED}
    return {"kind": "notice", "text": POSSESSION_PUBLIC_UNRECORDED}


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
        _possession_block(document),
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


# ----------------------------------------------------- the owner's words
#
# Four short pieces of prose that are the owner's, not the module's: why a
# refusal is an answer, what happens to an uploaded dump, why the addon is
# read-only, and why the market book is thin. They live in TOML files a human
# edits, beside about.toml and thanks.toml, and the pages show them verbatim.
# Nothing here is generated and nothing here reads the clock.
CONTENT_DIR = Path(__file__).resolve().parent / "content"


def _voice_content(name, required, path=None):
    """One TOML file, every prose key checked non-empty before it ships."""
    source = Path(path) if path is not None else CONTENT_DIR / f"{name}.toml"
    content = tomllib.loads(source.read_text(encoding="utf-8"))
    for key in required:
        if not str(content.get(key) or "").strip():
            raise KeyError(f"{name} content has no {key!r}: {source}")
    return content


def refusals_content(path=None):
    """The refusal pages' words: why a page is an answer here."""
    return _voice_content("refusals", ("title", "text"), path)


def upload_content(path=None):
    """The /upload page's words: what is read, what is kept, what it is not."""
    return _voice_content("upload", ("title", "text", "not_import"), path)


def addon_content(path=None):
    """The /addon page's words: what the addon is, and why read-only matters."""
    return _voice_content("addon", ("what", "why_title", "why"), path)


def market_content(path=None):
    """The market screens' words: the one-book caveat and the thin-book note."""
    return _voice_content("market", ("caveat", "thin_title", "thin"), path)


def refusal_block():
    """The owner's paragraph under the ask menu's no-single-answer states."""
    content = refusals_content()
    return {"kind": "prose", "title": content["title"],
            "text": _paragraph(content["text"])}


def market_caveat():
    return _paragraph(market_content()["caveat"])


def market_thin_block():
    """Why the auction book is thin, and the three things the page does about it."""
    content = market_content()
    return {"kind": "prose", "title": content["thin_title"],
            "text": _paragraph(content["thin"])}


def _dump_form():
    return {
        "kind": "upload-form",
        "action": "/upload",
        "name": "dump",
        "label": "Notthott.lua from your game folder",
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
        quests = (absence.phrase("not_recorded") if completed is None
                  else f"{completed:,}")
        # A dump row's display name is the name it recorded. The old
        # `row.get("name") or row.get("key")` passed the slug off as the name;
        # when only the key is known, it is quoted as a key, never as a person.
        name = row.get("name")
        key = row.get("key")
        if name:
            name_cell = _cell(name)
        elif key:
            name_cell = _cell(f"key {key}: " + absence.DUMP_NAME_UNRECORDED)
        else:
            name_cell = _absent_cell(absence.missing(
                "not_recorded", "the addon dump",
                text=absence.DUMP_NAME_UNRECORDED))
        rows.append([
            name_cell,
            _cell(f"Level {row['level']}" if row.get("level")
                  else absence.phrase("not_recorded")),
            _cell(identity),
            _cell(row.get("realm")),
            _cell(quests),
            _cell(row.get("captured") or absence.phrase("not_recorded")),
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
    if document.get("claimed"):
        text += (" The dump names its installation, so this browser now holds a "
                 "claim for it — a hash of that id, kept in a cookie — and the "
                 "folders that installation wrote show as your character. The "
                 "id itself is not shown, logged or kept on this server.")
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
    upload = upload_content()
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
                       "text": _paragraph(upload["text"])})
        blocks.append(_dump_footer(document))
        return blocks
    if state == "empty":
        blocks.append({"kind": "prose", "title": upload["title"],
                       "text": _paragraph(upload["text"])})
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
    blocks.append({"kind": "prose", "title": "What this is not",
                   "text": _paragraph(upload["not_import"])})
    blocks.append(_dump_footer(document))
    return blocks


AUCTION_CAVEAT_HEADING = "One market, one book"

EMPTY_REASONS = {
    "no_known_recipe_is_priced": "none of the character's known recipes in scope "
                                 "has a priced output",
    "no_candidate_fits_budget_and_depth": "no craft fits the purse and the "
                                          "reagent depth the book shows",
    "no_candidate_is_profitable": "no craft clears the auction cut at the "
                                  "snapshot's prices",
}

# The phrases the engine's absence codes are rendered as. The codes are a
# closed set owned by `wow-auction/router/scripts/absent.py`; this table is the
# one place a page turns one into words, and `site_gates`' `absence-phrases`
# case fails when the two tables disagree. A missing figure is never a zero:
# "0 recipes" is a measurement, and a page that has none must not print one.
ABSENT_TEXT = {
    "not_computed": "not computed for this document",
    "no_data": "not recorded in this build",
    "not_applicable": "not applicable to this request",
}


def _absent(block, name):
    """The phrase the field's reason code owns — never a number, never a blank.

    A document that leaves a watched field null names why in the block's own
    `nulls` map. A field that is null with no reason at all (or missing) is a
    document that never computed it, and the page says that instead of choosing
    a plausible value.
    """
    reason = (block.get("nulls") or {}).get(name)
    return ABSENT_TEXT.get(reason, ABSENT_TEXT["not_computed"])


def _count_or_absent(block, name):
    """A count as written, or the phrase its reason code owns."""
    value = block.get(name)
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value:,}"
    return _absent(block, name)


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


def _auction_section_refusal(document, route):
    """A refusal that belongs to one section of a composed page.

    The engine's own code, in the census's sentence (`Refused: <code>. <detail>`):
    the section heading above already says which engine refused, and an inlined
    label made `testing/refusal_census.py` read the page as a tagged refusal
    with no detail. `section` is the route this refusal answers, so a monitor
    reading `/vendor-watch` is not handed the flip section's sentence.
    """
    code = document.get("refused") or "refused"
    detail = document.get("detail") or ""
    return [
        {
            "kind": "refusal",
            "code": code,
            "section": route,
            "text": f"Refused: {code}." + (f" {detail}" if detail else ""),
            "detail": "",
        },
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
    elif "roi" in totals:
        bits.append(f"return on spend {_absent(totals, 'roi')}")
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
    count = index.get("scoped_recipes")
    if isinstance(count, int) and not isinstance(count, bool):
        bits = [f"{count:,} recipes in scope"]
    else:
        bits = [f"recipes in scope: {_absent(index, 'scoped_recipes')}"]
    if isinstance(index.get("unknown_recipes"), int):
        bits.append(f"{index['unknown_recipes']:,} not known to "
                    f"{character or 'this character'}")
    elif "unknown_recipes" in index:
        bits.append(f"not known to {character or 'this character'}: "
                    f"{_absent(index, 'unknown_recipes')}")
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
        {"kind": "notice", "text": _auction_age_notice(_auction_freshness(document))},
        {"kind": "notice", "text": _auction_market_line(scope) or "Market unrecorded"},
        {"kind": "prose", "title": AUCTION_CAVEAT_HEADING,
         "text": market_caveat()},
        market_thin_block(),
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


def _return_cell(headline):
    """The report's return on spend: a percentage, or why there is none.

    A return is a ratio over a spend. With nothing spent the ratio has no
    meaning (`not_applicable`); with a spend and no ratio the report's producer
    never computed it (`not_computed`). Neither is a blank cell, which would
    read as zero.
    """
    roi = headline.get("roi")
    if isinstance(roi, (int, float)):
        return _cell(f"{round(roi * 100)}% on spend")
    if headline.get("spend_copper"):
        return _cell(absence.phrase("not_computed"))
    return _cell(absence.phrase("not_applicable"))


def auction_report_page(document):
    if document.get("ok") is False:
        return _auction_refusal(document)
    headline = document.get("headline") or {}
    scope = document.get("scope") or {}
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
        {"kind": "notice", "text": _auction_age_notice(_auction_freshness(document))},
        {
            "kind": "section",
            "title": "Headline numbers",
            "columns": ["Crafts", "Recipes", "Spend", "Revenue", "Profit", "Return"],
            "rows": [[
                _cell(headline.get("crafts")),
                _cell(headline.get("distinct_recipes")),
                _cell(_auction_money(headline.get("spend_copper"))),
                _cell(_auction_money(headline.get("revenue_copper"))),
                _cell(headline.get("profit_copper")),
                _return_cell(headline),
            ]],
        },
        {"kind": "notice", "text": _auction_market_line(scope) or "Market unrecorded"},
        {"kind": "prose", "title": AUCTION_CAVEAT_HEADING,
         "text": market_caveat()},
        market_thin_block(),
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

# What the page says when the document does not carry the floor it applied:
# a screen whose threshold is missing is not a screen a reader can judge. The
# missing bound is named field by field, each with the phrase its reason code
# owns, instead of being poured into a numeric sentence it does not fit.
FLIP_SCAN_UNRECORDED = (
    "This document does not record the whole floor the scan applied, so a match "
    "below is unqualified: {missing}. The floor is a live-listing count, a "
    "cheapest listing at most a share of the median (lower is a wider "
    "dislocation), and a net amount after the auction cut. This screen reads "
    "one house's snapshot and one cut; it is not a cross-market comparison."
)

VENDOR_HOW = (
    "A vendor flip is ranked at the book's depth price, not its cheapest ask: "
    "the qty-weighted price of the cheapest 15% of units, less the auction cut "
    "and the vendor price. A row needs at least {net} of that, a depth price at "
    "least {ratio}x the vendor price, and at least {floor} units on the book. A "
    "row under the depth floor, or one whose vendor this market's faction cannot "
    "reach, is demoted to the leads below with its reason rather than deleted or "
    "counted as a flip. The watch refuses a book older than {age} minutes. "
    "Vendor stock is finite: confirm the vendor still sells it before buying."
)

VENDOR_UNRECORDED = (
    "This document does not record the whole floor the watch applied, so a row "
    "below is unqualified: {missing}. The floor is a net amount per flip at the "
    "depth price, a depth price at least a multiple of the vendor price, a "
    "minimum number of units on the book, and a book-age bound in minutes. "
    "Vendor stock is finite: confirm the vendor still sells it before buying."
)

VENDOR_UNRECORDED_LINE = (
    "Not recorded anywhere in this page's sources, and not guessed: who is "
    "selling each listing, which listings actually sold, and how old a listing "
    "is. The book shows asks, not sales."
)


def _flip_setting_scope(document):
    """The flips report carries its scope under `settings`, not `snapshot`."""
    settings = document.get("settings") or {}
    return {"market": settings.get("market") or {},
            "player": settings.get("player") or {},
            "cut": document.get("cut")}


def _known_cell(line):
    """The known column: a measured flag, or the phrase its absence earns."""
    known = line.get("known")
    if isinstance(known, bool):
        return "known" if known else "learn needed"
    return _absent(line, "known")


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
            _cell(_count_or_absent(line, "max_crafts")),
            _cell(_count_or_absent(line, "depth_crafts")),
            _cell(line.get("book_units")),
            _cell(_known_cell(line)),
        ])
    return rows


def _flip_stats_prose(document):
    stats = document.get("stats") or {}
    if not stats:
        return "No profession was screened."
    parts = []
    for name in sorted(stats):
        block = stats[name] or {}
        line = (f"{name}: {_count_or_absent(block, 'total')} indexed, "
                f"{_count_or_absent(block, 'priced')} priced")
        known = block.get("known")
        if isinstance(known, int) and not isinstance(known, bool):
            line += (f", {known:,} known, {block.get('unknown', 0):,} "
                     f"learn-needed")
        else:
            line += f", known state {_absent(block, 'known')}"
        line += (f", {block.get('cooldown', 0)} on cooldown, "
                 f"{block.get('over_budget', 0)} over the purse, "
                 f"{block.get('no_price', 0)} without a price")
        parts.append(line)
    return "Screened — " + "; ".join(parts) + "."


def _flip_known_prose(document):
    known = document.get("known_source") or {}
    bits = []
    if isinstance(known.get("known_recipes"), int):
        bits.append(f"{known['known_recipes']:,} known recipes")
    elif "known_recipes" in known:
        bits.append(f"known recipes: {_absent(known, 'known_recipes')}")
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
         "text": _auction_age_notice(_auction_freshness(document))},
        {"kind": "notice", "text": _auction_market_line(scope) or "Market unrecorded"},
        {"kind": "prose", "title": "What a margin is", "text": FLIP_HOW},
        {"kind": "prose", "title": AUCTION_CAVEAT_HEADING,
         "text": market_caveat()},
        market_thin_block(),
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


def _named_absent(block, fields):
    """`the a is <phrase>, the b is <phrase> and the c is <phrase>` for the
    fields with no value, in the order given. The phrase is the one the reason
    code owns, so the page never invents a bound it was not handed."""
    parts = [f"the {label} is {_absent(block, name)}"
             for name, label in fields
             if not isinstance(block.get(name), (int, float))
             or isinstance(block.get(name), bool)]
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else ""


def _flip_scan_how(floor):
    listings = floor.get("min_listings")
    ratio = floor.get("max_ratio")
    net = floor.get("min_net_copper")
    if (isinstance(listings, int) and isinstance(ratio, (int, float))
            and isinstance(net, int)):
        return FLIP_SCAN_HOW.format(listings=listings,
                                    ratio=round(float(ratio) * 100),
                                    net=_auction_money(net))
    return FLIP_SCAN_UNRECORDED.format(missing=_named_absent(floor, (
        ("min_listings", "live-listing floor"),
        ("max_ratio", "cheapest-listing ceiling"),
        ("min_net_copper", "net floor"))))


def _flip_scan_body(document):
    """The flip scan's own blocks: the floor it applied and the rows it found.

    No page block, no search box and no footer — a composed market page owns
    those once — and a refusal is drawn here, in this section's words, rather
    than as a whole-page one.
    """
    if document.get("ok") is False:
        return _auction_section_refusal(document, "/flip-scan")
    floor = document.get("floor") or {}
    blocks = [{"kind": "prose", "title": "What the scan calls a flip",
               "text": _flip_scan_how(floor)}]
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
    return blocks


def auction_flip_scan_page(document):
    """The flip scan drawn on its own: the section under one page and footer."""
    scope = document.get("scope") or {}
    blocks = [
        {
            "kind": "page",
            "title": "Flip scan — Notthott",
            "heading": "Flip scan",
            "subhead": _auction_market_line(scope) or "Market unrecorded",
        },
        _search_block(""),
        {"kind": "notice", "text": _auction_age_notice(_auction_freshness(document))},
        {"kind": "prose", "title": "One market, one book", "text": BOOK_CAVEAT},
    ]
    blocks.extend(_flip_scan_body(document))
    blocks.append(_auction_footer(document, verb="Screened by",
                                  book="screened listings"))
    return blocks


def _vendor_how(limits):
    net = limits.get("min_net")
    ratio = limits.get("min_ratio")
    age = limits.get("max_age_minutes")
    floor = limits.get("depth_floor")
    if (isinstance(net, int) and isinstance(ratio, (int, float))
            and isinstance(age, (int, float)) and isinstance(floor, int)):
        return VENDOR_HOW.format(net=_auction_money(net),
                                 ratio=f"{float(ratio):g}",
                                 age=f"{float(age):g}",
                                 floor=floor)
    return VENDOR_UNRECORDED.format(missing=_named_absent(limits, (
        ("min_net", "net floor"),
        ("min_ratio", "vendor-price multiple"),
        ("max_age_minutes", "book-age bound"),
        ("depth_floor", "depth floor in units"))))


def _vendor_where(row):
    """The vendor cell: name and zone, or the literal marker, never a blank."""
    if row.get("vendor_unlocated") or not row.get("vendor_name"):
        return "vendor unlocated"
    name = str(row.get("vendor_name"))
    zone = str(row.get("vendor_zone") or "")
    return f"{name}, {zone}" if zone else name


def _vendor_stock(row):
    """The stock cell: recorded pair, or where the vendor could not be located."""
    if row.get("stock_state") == "unlocated" or row.get("stock") is None:
        return "vendor unlocated"
    stock = row.get("stock") or {}
    maxcount = stock.get("maxcount") or 0
    incrtime = stock.get("incrtime") or 0
    if maxcount <= 0 and incrtime <= 0:
        return "stock not recorded"
    return f"{maxcount or 'no cap'} · restock {incrtime}s"


def _vendor_watch_body(document):
    """The vendor watch's own blocks: its sources, its floor and its rows.

    No page block, no search box and no footer: the composed market page owns
    those once. A refusal is drawn here, in this section's words.
    """
    if document.get("ok") is False:
        return _auction_section_refusal(document, "/vendor-watch")
    vendor = document.get("vendor") or {}
    limits = document.get("limits") or {}
    stock = document.get("stock") or {}
    sections = document.get("sections") or [{}]
    section = sections[0]
    rows_in = section.get("rows") or []
    demoted_in = section.get("demoted") or []
    vendor_line = "Vendor prices: " + str(vendor.get("source") or "unrecorded")
    if vendor.get("observed_at"):
        vendor_line += f", observed {vendor['observed_at']}"
    if vendor.get("age"):
        vendor_line += f" ({vendor['age']} old)"
    stock_line = "Vendor stock: " + str(stock.get("source") or "unrecorded")
    if stock.get("pairs") is not None:
        stock_line += f" · {stock['pairs']:,} (vendor, item) pairs recorded"
    blocks = [
        {"kind": "notice", "text": vendor_line},
        {"kind": "notice", "text": stock_line},
        {"kind": "prose", "title": "What the watch calls a flip",
         "text": _vendor_how(limits)},
        {"kind": "prose", "title": "Not recorded here",
         "text": VENDOR_UNRECORDED_LINE},
    ]
    rows = []
    for row in rows_in:
        rows.append([
            _cell(row.get("rank")),
            _cell(row.get("itemID")),
            _cell(row.get("name")),
            _cell(_auction_money(row.get("vendor"))),
            _cell(_vendor_where(row)),
            _cell(row.get("book_source")),
            _cell(_auction_money(row.get("cheapest_ask"))),
            _cell(row.get("units_at_cheapest")),
            _cell(_auction_money(row.get("ah_median"))),
            _cell(row.get("total_listings")),
            _cell(row.get("total_units")),
            _cell(_auction_money(row.get("market_unit"))),
            _cell(_auction_money(row.get("net_at_market"))),
            _cell(f"{float(row.get('ratio_at_market') or 0):g}x"),
            _cell(_vendor_stock(row)),
        ])
    if rows:
        blocks.append({
            "kind": "prose", "title": "How the ranking recomputes",
            "text": ("Ranked on Net at market: the depth price (the qty-weighted "
                     "price of the cheapest 15% of units) less the cut and the "
                     "vendor price, so int(Depth price x (1 - cut)) - Vendor "
                     "price = Net at market for every row. No total is summed "
                     "here, on purpose: a margin per unit does not add up across "
                     "books of different depth."),
        })
        blocks.append({
            "kind": "section",
            "title": f"Vendor flips ({len(rows)})",
            "columns": ["#", "Item", "Name", "Vendor price", "Sold by", "Book",
                        "Cheapest ask", "Units at ask", "Median", "Listings",
                        "Units", "Depth price", "Net at market", "Over vendor",
                        "Stock"],
            "rows": rows,
        })
    else:
        blocks.append({"kind": "notice",
                       "text": "No vendor item clears that floor in this snapshot. "
                               "Vendor stock is finite: a flip on file yesterday is "
                               "not a flip now."})
    leads = []
    for row in demoted_in:
        leads.append([
            _cell(row.get("itemID")),
            _cell(row.get("name")),
            _cell(_auction_money(row.get("vendor"))),
            _cell(_vendor_where(row)),
            _cell(_auction_money(row.get("net_at_market"))),
            _cell(row.get("reason_text") or ", ".join(row.get("reasons") or [])),
        ])
    counts = section.get("demote_counts") or {}
    if leads:
        floor = section.get("depth_floor")
        tally = " · ".join(f"{name} {count}" for name, count in
                           sorted(counts.items()) if count)
        blocks.append({
            "kind": "prose", "title": "Leads are demoted, never deleted",
            "text": (f"Depth floor: {floor} units. These clear the money floor "
                     f"but not a ranked row's bar such as depth or reachability "
                     f"({tally}). Verify the vendor and the book before buying."),
        })
        blocks.append({
            "kind": "section",
            "title": f"Leads - verify before buying ({len(leads)})",
            "columns": ["Item", "Name", "Vendor price", "Sold by",
                        "Net at market", "Why it is a lead"],
            "rows": leads,
        })
    return blocks


def auction_vendor_watch_page(document):
    """The vendor watch drawn on its own: the section under one page and footer."""
    scope = document.get("scope") or {}
    blocks = [
        {
            "kind": "page",
            "title": "Vendor watch — Notthott",
            "heading": "Vendor watch",
            "subhead": _auction_market_line(scope) or "Market unrecorded",
        },
        _search_block(""),
        {"kind": "notice", "text": _auction_age_notice(_auction_freshness(document))},
        {"kind": "prose", "title": "One market, one book", "text": BOOK_CAVEAT},
    ]
    blocks.extend(_vendor_watch_body(document))
    blocks.append(_auction_footer(document, verb="Read by",
                                  book="vendor prices against one book"))
    return blocks


# ------------------------------------------------------- one market page
#
# `/flip-scan` answers the book twice: mispricing inside it and its prices
# against vendors. The two documents keep their own floors, columns and
# refusals; only the page around them is shared, so one refused engine leaves
# the other section drawn.

MARKET_SCHEMAS = ("wow-auction-flip-scan/1", "wow-auction-vendor-watch/1")

MARKET_SECTION_INTROS = (
    ("Flip scan",
     "Mispricing inside this book: listings priced well under this house's own "
     "median, screened by the floor stated below."),
    ("Vendor watch",
     "The book against vendor prices: what this house's listings are worth at "
     "the depth price, less the cut and what a vendor charges for the same item."),
)

# The kinds the composed page draws once, above both sections. A section's own
# `blocks` list carries them because it is also a page when drawn alone.
_PAGE_LEVEL_KINDS = frozenset({"page", "search", "footer"})
_MARKET_CAVEAT_TITLE = "One market, one book"


def _section_body(drawn):
    """A drawn page minus the page-level pieces the composed page owns."""
    return [block for block in drawn
            if block.get("kind") not in _PAGE_LEVEL_KINDS
            and block.get("title") != _MARKET_CAVEAT_TITLE]


def _market_snapshot_line(flip_document, vendor_document):
    """The one line that says which snapshot this page is drawn from.

    Both engines read the same database, so one stamp is the page's own claim.
    Two stamps mean a sync landed between the two dispatches; the page says so
    instead of presenting two books as one.
    """
    flip = _auction_freshness(flip_document) if isinstance(flip_document, dict) else {}
    vendor = (_auction_freshness(vendor_document)
              if isinstance(vendor_document, dict) else {})
    flip_stamp = flip.get("retrieved_at") or ""
    vendor_stamp = vendor.get("retrieved_at") or ""
    if flip_stamp and vendor_stamp and flip_stamp != vendor_stamp:
        return (f"Two snapshots on this page: the flip scan read {flip_stamp} "
                f"and the vendor watch read {vendor_stamp}. Nothing here claims "
                "one book across the two sections.")
    base = flip or vendor
    if not base:
        return ("Auction snapshot: no section recorded the snapshot it read. "
                "Nothing here claims a book.")
    retrieved = base.get("retrieved_at") or "an unrecorded time"
    text = f"One snapshot for this page: auction snapshot {retrieved}"
    age = _age_text(base.get("age_seconds"))
    if age:
        text += f" — {age} old"
    if base.get("now"):
        text += f", read at {base['now']}"
    if base.get("oldest_source"):
        text += f". Oldest source: {base['oldest_source']}"
    return text + "."


def _market_receipt(documents):
    """The proof a composed page owes: both engines' scripts and gates.

    One footer carries what the two page footers would have carried, so the
    page's receipt names both producers instead of whichever section happened
    to be built last.
    """
    pages = _receipts_projection()["pages"]
    scripts, gates = [], []
    truncated = 0
    for document in documents:
        schema_id = (document or {}).get("schema")
        page = pages.get(schema_id) if schema_id else None
        if not page:
            continue
        for path in page["entry_points"]:
            if path not in scripts:
                scripts.append(path)
        for path in page["gates"]:
            if path not in gates:
                gates.append(path)
        truncated += page.get("entry_points_truncated") or 0
    if not scripts and not gates:
        return None
    data = _source_context(MARKET_SCHEMAS[0], documents[0] or {}).get("default")
    return {
        "scripts": [{"path": path, "href": _github(path)} for path in scripts],
        "gates": [{"path": path, "href": _github(path)} for path in gates],
        "data": ({"text": data["detail"], "href": PRECEDENCE_URL}
                 if data else None),
        "truncated": truncated,
    }


def auction_market_page(flip_document, vendor_document,
                        flip_unavailable=None, vendor_unavailable=None):
    """One market page: the flip scan above, the vendor watch below.

    Each section is drawn from its own document through `blocks`, so the schema
    a section renders stays exactly the one the capability matrix binds to a
    route. A document of None means that engine could not answer; the section
    then draws the sentence it was handed and the other section still stands.
    """
    drawn = {}
    for schema_id, document in zip(MARKET_SCHEMAS,
                                   (flip_document, vendor_document)):
        drawn[schema_id] = (blocks(schema_id, document)
                            if document is not None else None)
    scope = {}
    for document in (flip_document, vendor_document):
        candidate = (document or {}).get("scope") or {}
        if candidate:
            scope = candidate
            break
    composed = [
        {
            "kind": "page",
            "title": "Market — Notthott",
            "heading": "Market",
            "subhead": _auction_market_line(scope) or "Market unrecorded",
        },
        _search_block(""),
        {"kind": "notice",
         "text": _market_snapshot_line(flip_document, vendor_document)},
        {"kind": "prose", "title": _MARKET_CAVEAT_TITLE, "text": BOOK_CAVEAT},
    ]
    for schema_id, (label, intro), unavailable in zip(
            MARKET_SCHEMAS, MARKET_SECTION_INTROS,
            (flip_unavailable, vendor_unavailable)):
        composed.append({"kind": "prose", "title": label, "text": intro})
        section = drawn[schema_id]
        if section is None:
            composed.append({"kind": "notice", "text": str(unavailable)})
            continue
        composed.extend(_section_body(section))
    footer = _auction_footer(
        flip_document or vendor_document or {},
        verb="Screened and read by",
        book="screened listings and vendor prices against one book")
    receipt = _market_receipt((flip_document, vendor_document))
    if receipt is not None:
        footer["receipt"] = receipt
    composed.append(footer)
    return composed


# ------------------------------------------------------- profession economics
#
# "What professions should I take" splits in two. The gold half is measurable
# here: every indexed recipe priced against one house's book. The power half is
# not in any dataset — no tier, no weighting, no levelling speed — so the page
# says what it will not answer, above the table, instead of dressing a gold
# margin up as a recommendation.

PROFESSIONS_REFUSAL = (
    "This is not a tier list, and the page cannot tell you which profession is "
    "most powerful. Power is levelling speed, raid utility and PvP value; no "
    "dataset here holds any of it, so a ranking built from gold margins would "
    "be a guess wearing a table. What the table does measure is gold: for each "
    "profession, its best craft on this one house's book, priced at the "
    "cheapest listing after the auction cut and against depth-priced reagents. "
    "Read it as what this book pays today, not as what to play. A profession "
    "that makes no gold here may still be the right pick; this page cannot "
    "know that, and will not pretend to."
)

PROFESSIONS_HOW = (
    "A profession is ranked only when its best craft clears a positive margin "
    "and the output book holds at least {crafts} crafts' worth of units: one "
    "listing can absorb a craft, so the floor counts units, not listings. A "
    "profession that clears on a thinner book is a lead, not a ranking — the "
    "margin is real, the market is not. Each recipe is priced by the same "
    "engine as /flips (cheapest output listing after the cut, reagents filled "
    "from the cheapest listings), so a noisy snapshot produces leads rather "
    "than an invented recommendation."
)


def auction_professions_page(document):
    if document.get("ok") is False:
        return _auction_refusal(document, "Professions refused",
                                "The screen would not read this book")
    scope = document.get("scope") or {}
    floor = document.get("floor") or {}
    blocks: list[dict] = [
        {
            "kind": "page",
            "title": "Which professions pay — Notthott",
            "heading": "Which professions pay",
            "subhead": _auction_market_line(scope) or "Market unrecorded",
        },
        _search_block(""),
        {"kind": "notice", "text": _auction_age_notice(_auction_freshness(document))},
        {"kind": "prose", "title": "What this page refuses to rank",
         "text": PROFESSIONS_REFUSAL},
        {"kind": "prose", "title": "What the ranking measures",
         "text": PROFESSIONS_HOW.format(crafts=floor.get("min_crafts", 2))},
        {"kind": "prose", "title": "One market, one book", "text": BOOK_CAVEAT},
    ]
    ranking = document.get("ranking") or []
    if ranking:
        rows = []
        for row in ranking:
            rows.append([
                _cell(row.get("profession")),
                _cell(row.get("best_recipe")),
                _cell(f"{row.get('clearing')} of {row.get('priced')}"),
                _cell(_auction_money(row.get("best_net_copper"))),
                _cell(_auction_money(row.get("best_median_copper"))),
                _cell(row.get("book_units")),
                _cell(row.get("depth_crafts")),
            ])
        blocks.append({
            "kind": "section",
            "title": f"Professions that clear this book ({len(ranking)})",
            "columns": ["Profession", "Best craft", "Clear gold",
                        "Net at cheapest", "Net at median", "Units listed",
                        "Crafts reagents fill"],
            "rows": rows,
        })
    else:
        blocks.append({"kind": "notice",
                       "text": "No profession clears that floor in this "
                               "snapshot. That is the book's answer, not a "
                               "claim that no profession is worth taking."})
    leads = document.get("leads") or []
    if leads:
        rows = []
        for row in leads:
            rows.append([
                _cell(row.get("profession")),
                _cell(row.get("best_recipe")),
                _cell(_auction_money(row.get("best_net_copper"))),
                _cell(row.get("book_units")),
                _cell(f"{row.get('need_units')} units"),
            ])
        blocks.append({
            "kind": "section",
            "title": f"Leads, not a market ({len(leads)})",
            "columns": ["Profession", "Best craft", "Net at cheapest",
                        "Units listed", "Book must hold"],
            "rows": rows,
        })
        blocks.append({"kind": "notice",
                       "text": "These clear a margin but their output book is "
                               "thinner than the floor: the margin is real, the "
                               "market is not. They are leads to watch, not "
                               "recommendations."})
    quiet = document.get("quiet") or []
    unpriced = document.get("unpriced") or []
    if quiet or unpriced:
        names = [row.get("profession") for row in quiet + unpriced]
        blocks.append({"kind": "notice",
                       "text": "Priced and clearing nothing on this book: "
                               + ", ".join(str(name) for name in names)
                               + ". That is the snapshot's answer for one "
                                 "house, not a verdict on the profession."})
    blocks.append(_auction_footer(document, verb="Screened by",
                                  book="every recipe the index carries"))
    return blocks


# ------------------------------------------------------------ addon install
#
# "How do I install the addon" is the one question the site owes a visitor that
# is not about the game: it is support for our own tool. The procedure is the
# The install procedure is the addon's README's, and this module may not read
# another module's `router/` at request time, so the steps are copied here.
# `testing/site_gates.py` holds the copy to the README's own facts — the folder
# name, the AddOns path, the command — so a README change turns that gate red
# instead of aging this page. Every step below is one the README also makes;
# nothing is added. The prose around the steps is `content/addon.toml`.

ADDON_STEPS = (
    {
        "text": "Close the game.",
        "detail": "The client reads the addon's TOC file at startup only, so "
                  "/reload after a fresh copy is not enough.",
    },
    {
        "text": "Copy the Notthott folder into this path:",
        "code": "World of Warcraft/_forever_/Interface/AddOns/Notthott",
        "detail": "The folder you copy is the one that holds Notthott.toc, and "
                  "the folder name has to match it: a folder whose name and "
                  "TOC differ is not loaded at all.",
    },
    {
        "text": "Start the game and enable Notthott.bot Addon in the addon "
                "list at character select.",
    },
    {
        "text": "In game, on each character you want captured, run:",
        "code": "/notthott",
        "detail": "That takes a dump; it reaches the disk on your next /reload "
                  "or logout. /notthott reload does both in one step, and it "
                  "is the usual one. Log in to each alt once and run it there "
                  "too — the file holds every character you have captured, "
                  "not just the last one.",
    },
    {
        "text": "Then take this file from your game folder:",
        "code": "World of Warcraft/_forever_/WTF/Account/<YOUR ACCOUNT>/"
                "SavedVariables/Notthott.lua",
        "detail": "One account-wide file, keyed by character. Each dump also "
                  "writes a lean NotthottDB.export beside it.",
    },
)

ADDON_SOURCE = (
    "There is no download page yet: the archive is built from the project's "
    "checkout. From the repository root, run the release gate:"
)

ADDON_SOURCE_RESULT = (
    "It writes dist/Notthott.bot-Addon-<version>.zip and refuses to write it "
    "until the addon's file list, attribution and archive layout all check "
    "out. The archive holds the Notthott folder plus NOTICE, LICENSE, "
    "README.md and DUMP-FORMAT.md; unzip it and the folder to copy is "
    "Notthott."
)

ADDON_FAILURES = (
    ("The game was still running",
     "The client reads the addon's TOC at startup only. A folder copied while "
     "the game is open is not loaded, and /reload does not pick it up: close "
     "the game, copy, then start it again."),
    ("The folder ended up nested",
     "If the path reads .../Interface/AddOns/Notthott/Notthott, the client "
     "does not see the addon. The folder holding Notthott.toc has to sit "
     "directly in Interface/AddOns and be named Notthott — a folder name that "
     "does not match the TOC stem is not loaded."),
)

ADDON_FOOTER = (
    "Read-only: the addon writes one Lua file to SavedVariables and sends "
    "nothing to a server. The upload reads the file as data and keeps nothing.",
    "Data from the Notthott.bot Addon. Not affiliated with Blizzard "
    "Entertainment.",
)


# ------------------------------------------------------------ about

# The page's words are the owner's, not this module's: they live in a TOML file a
# human edits, and the page shows them verbatim. The nameplate is the one thing
# derived here — its level, race and class come from the armory snapshot the
# render is kept in sync with, so the plate cannot disagree with the portrait.
ABOUT_CONTENT = Path(__file__).resolve().parent / "content" / "about.toml"

ABOUT_FOOTER = (
    "The render is Blizzard's armory art, fetched for display only and never "
    "committed.",
    "Data from the Armory and the Notthott.bot Addon. Not affiliated with "
    "Blizzard Entertainment.",
)


def about_content(path=None):
    """Read the one editable source for the page's words."""
    source = Path(path) if path is not None else ABOUT_CONTENT
    content = tomllib.loads(source.read_text(encoding="utf-8"))
    for key in ("character", "kicker", "headline", "paragraphs", "signature",
                "sync"):
        if key not in content:
            raise KeyError(f"about content is missing {key!r}: {source}")
    if not isinstance(content["paragraphs"], list) or not content["paragraphs"]:
        raise ValueError(f"about content needs a non-empty paragraphs list: {source}")
    return content


def _about_nameplate(content):
    """(name, detail) from the armory snapshot, with the copy as the fallback."""
    name = str(content.get("nameplate") or "Douglas Falcon")
    label = str(content.get("realm_label") or "")
    slug = content.get("character") or ""
    document = (character_state.load(slug)
                if character_state.valid_slug(slug) else None)
    if document is None:
        return name, " · ".join(part for part in (label,) if part)
    identity = document.get("identity") or {}
    name = identity.get("name") or name
    parts = []
    if identity.get("level"):
        parts.append(f"Level {identity['level']}")
    if identity.get("race"):
        parts.append(str(identity["race"]))
    if identity.get("class"):
        parts.append(str(identity["class"]))
    if label:
        parts.append(label)
    return name, " · ".join(parts)


# What the page says about a render whose sidecar carries no parsible stamp: a
# cache copied here by hand, or a sidecar older than the stamp. It is an
# absence, not an age, and the page says which.
ABOUT_FETCH_UNKNOWN = absence.phrase("not_recorded")


def render_fetched(meta):
    """The cached render's own fetch time, ready to print — or None.

    `character_render.refresh` writes `fetched_at` on every refresh, so the
    sidecar is the only thing on this host that knows when the portrait was
    taken. The page repeats that stamp instead of a cadence: no job refreshes
    this picture on a schedule, and a sentence claiming one would be the page
    inventing a fact about itself. The stamp is read, never measured against a
    clock, so the same cache draws the same page.
    """
    stamp = (meta or {}).get("fetched_at")
    if not isinstance(stamp, str):
        return None
    try:
        moment = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def about_page(document):
    """Who runs this and why: the render on the left, the owner's words on the right.

    No database, no clock and no request input. The prose is the content file
    verbatim; the only reading is the cached render, so a host whose armory sync
    has not run says the portrait is missing instead of showing a broken frame
    or someone else's stock photo.

    The line under the portrait is a template in the content file: `{fetched}`
    becomes the cache's own stamp, or `ABOUT_FETCH_UNKNOWN` when the sidecar has
    none. That token is the whole point — the page cannot state an age it did
    not read, and a content edit that drops it leaves the gate, not Python, to
    say so.
    """
    content = about_content()
    name, detail = _about_nameplate(content)
    slug = content.get("character") or ""
    cached = renders.png(slug)
    portrait = None
    sync_line = None
    if cached is not None:
        meta = renders.meta(slug) or {}
        fetched = render_fetched(meta)
        sync_line = str(content["sync"]).replace(
            "{fetched}",
            f"fetched {fetched}" if fetched else "fetch time " + ABOUT_FETCH_UNKNOWN)
        portrait = {
            "src": "/about/portrait.png",
            "alt": name,
            "width": meta.get("width"),
            "height": meta.get("height"),
        }
    blocks: list[dict] = [
        {"kind": "page", "title": "About — Notthott"},
        {
            "kind": "about",
            "kicker": content["kicker"],
            "headline": content["headline"],
            "paragraphs": [str(text) for text in content["paragraphs"]],
            "signature": content["signature"],
            "links": [{"text": str(link["text"]), "href": str(link["href"])}
                      for link in content.get("links") or []],
            "portrait": portrait,
            "nameplate": name,
            "nameplate_detail": detail,
            "sync": sync_line,
            "render_note": None if portrait else (
                "The armory render is not cached on this host; importing the "
                "character from the armory fills it."),
        },
        _footer_block(ABOUT_FOOTER),
    ]
    return blocks


# ------------------------------------------------------------ thanks

# The page's prose is the owner's, in a TOML beside the about page's; the names, links
# and what we owe each one come from the credit ledger's committed projection.
# Nothing here knows a credit by name — add a row to ATTRIBUTION.md, rebuild the
# projection, and the page carries it.

THANKS_CONTENT = Path(__file__).resolve().parent / "content" / "thanks.toml"

THANKS_FOOTER = (
    "Rendered from ATTRIBUTION.md at build time: there is no second copy of "
    "this list to fall behind.",
    "No tracking and no third-party script on this page; every link opens the "
    "work it credits.",
)


def thanks_content(path=None):
    """The one editable source for the page's prose, checked against the ledger."""
    source = Path(path) if path is not None else THANKS_CONTENT
    content = tomllib.loads(source.read_text(encoding="utf-8"))
    for key in ("title", "subhead", "intro_title", "intro", "closing_title",
                "closing", "sections"):
        if key not in content:
            raise KeyError(f"thanks content is missing {key!r}: {source}")
    sections = content["sections"]
    if not isinstance(sections, list) or not sections:
        raise ValueError(f"thanks content needs a non-empty sections list: {source}")
    named = tuple(str(section.get("id") or "") for section in sections)
    if named != credits.SECTIONS:
        raise ValueError(
            f"thanks content sections are {named}; the ledger's page sections "
            f"are {credits.SECTIONS} — the page draws the ledger's, in its order")
    for section in sections:
        for key in ("title", "intro"):
            if not section.get(key):
                raise KeyError(
                    f"thanks content section {section.get('id')!r} has no {key}: "
                    f"{source}")
    return content


def _paragraph(text):
    """A TOML paragraph as one line: the file wraps, the page does not."""
    return " ".join(str(text).split())


def thanks_page(document):
    """`/thanks`: the credit ledger, in three sections, with prose around it.

    The document is the committed projection this module renders at build time;
    the view adds no row, drops none and reorders none. A section the ledger has
    no rows for is an error, not an empty heading: a credit list that quietly
    lost a section would look exactly like a section nobody owed.
    """
    content = thanks_content()
    prose = {str(section["id"]): section for section in content["sections"]}
    sections = document.get("sections") or {}
    if tuple(sections) != credits.SECTIONS:
        raise ValueError(
            f"credits projection sections are {tuple(sections)}; expected "
            f"{credits.SECTIONS}")
    blocks: list[dict] = [
        {
            "kind": "page",
            "title": f"{content['title']} — Notthott",
            "heading": content["title"],
            "subhead": content["subhead"],
        },
        {"kind": "prose", "title": content["intro_title"],
         "text": _paragraph(content["intro"])},
    ]
    for section_id in credits.SECTIONS:
        rows = sections.get(section_id) or []
        if not rows:
            raise ValueError(f"credits projection has no rows for {section_id!r}")
        blocks.append({
            "kind": "credits",
            "title": prose[section_id]["title"],
            "intro": _paragraph(prose[section_id]["intro"]),
            "rows": [{"name": row["name"], "href": row["href"],
                      "note": row["note"], "where": row["where"]}
                     for row in rows],
        })
    blocks.append({"kind": "prose", "title": content["closing_title"],
                   "text": _paragraph(content["closing"])})
    blocks.append(_footer_block(THANKS_FOOTER))
    return blocks


# ------------------------------------------------------------ how
#
# The method page: how an answer is made, in the owner's words in a TOML file
# beside the others. Nothing here reads a database — the page is a statement
# about the code, not a fact about the game — and the one enforcement is in
# `testing/site_gates.py`: every repository path the prose names has to be in
# the checkout, so a claim cannot outlive the file it points at.

HOW_CONTENT = Path(__file__).resolve().parent / "content" / "how.toml"

HOW_FOOTER = (
    "Every claim on this page names the file or the gate beside it; "
    "testing/site_gates.py fails the page when one of them is gone.",
    "The site is deterministic: one read of the committed data and one render, "
    "with no model in the loop.",
)


def how_content(path=None):
    """Read and check the one editable source for the method page's words."""
    source = Path(path) if path is not None else HOW_CONTENT
    content = tomllib.loads(source.read_text(encoding="utf-8"))
    for key in ("title", "heading", "subhead", "sections"):
        if key not in content:
            raise KeyError(f"how content is missing {key!r}: {source}")
    sections = content["sections"]
    if not isinstance(sections, list) or not sections:
        raise ValueError(f"how content needs a non-empty sections list: {source}")
    for section in sections:
        for key in ("id", "title", "paragraphs"):
            if not section.get(key):
                raise KeyError(f"how content section {section.get('id')!r} has no "
                               f"{key}: {source}")
        if not isinstance(section["paragraphs"], list):
            raise ValueError(f"how content section {section['id']!r} has a "
                             f"paragraphs value that is not a list: {source}")
    return content


def _prose_blocks(title, paragraphs):
    """One `prose` block per paragraph, with the section's title on the first.

    A block per paragraph rather than one long line: the renderer draws one
    `<p>` per block, so the prose keeps the file's own shape and a dropped
    paragraph is a missing block rather than a shorter sentence.
    """
    texts = [_paragraph(text) for text in paragraphs]
    return [{"kind": "prose", "title": title if index == 0 else None,
             "text": text} for index, text in enumerate(texts)]


def prove_page(document):
    """The construction receipt, never a per-claim computation ledger."""
    page = document["page"]
    claim = document["claim"]
    receipt = document.get("receipt")
    reason = document.get("reason")
    blocks: list[dict] = [{"kind": "page", "title": "Prove It — Notthott", "heading": "Prove It"}]
    if reason:
        subject = page or "this request"
        blocks.append({"kind": "prose", "text": f"Cannot prove {subject}: "
                       + document["detail"]})
        blocks.append({"kind": "refusal", "code": reason,
                       "text": "No proof is claimed.", "detail": f"Claim: {claim}"})
    else:
        blocks.append({"kind": "prose", "text":
                       f"The page for {page} is assembled by {receipt['module']} "
                       "from the committed capability receipt. This proves how "
                       "the page is made, not an individual game value."})
        blocks.append({"kind": "prose", "title": "How it is made", "text":
                       f"Claim: {claim}. Module: {receipt['module']}. Capability: "
                       + "; ".join(receipt["capabilities"]) + "."})
        for title, key in (("Entry points", "entry_points"), ("Gates", "gates")):
            blocks.append({"kind": "kinds", "label": title,
                           "links": [{"text": path, "href": _github(path)}
                                     for path in receipt[key]]})
        if receipt.get("entry_points_truncated"):
            blocks.append({"kind": "notice", "text":
                           f"The compact receipt omits {receipt['entry_points_truncated']} "
                           "additional entry points; the capability matrix names them all.",
                           "href": _github("wow-site/CAPABILITIES.md")})
        blocks.append({"kind": "prose", "title": "Sources and trust", "text":
                       "These are the page family's declared sources, not a finding "
                       "that each source holds this entity. Field ownership follows "
                       "the data-precedence ladder; a trust tier does not override it."})
        blocks.append({"kind": "prose", "text":
                       "The trust chain runs from first-party to first-party-derived, "
                       "then secondary, community and estimate. A source inherits "
                       "the strongest evidenced tier in its chain, not a tier "
                       "inferred from its file name."})
        for sentence in document["sources"]:
            blocks.append({"kind": "prose", "text": sentence})
        blocks.append({"kind": "kinds", "label": "Construction sources",
                       "links": [{"text": path, "href": _github(path)}
                                 for path in [*document["construction_sources"],
                                              "wow-site/data/receipts.json",
                                              "docs/data-precedence.md"]]})
        blocks.append({"kind": "prose", "text":
                       "As-of: no time stamp is recorded in this receipt. The committed "
                       "source digests identify its inputs; no request-time clock is used. "
                       "Per-claim values, source comparisons and computations are not "
                       "provided by this construction receipt."})
    if reason:
        blocks.append({"kind": "kinds", "label": "Pages with construction receipts",
                       "links": [{"text": route, "href": receipts.prove_url(route)}
                                 for route in document["index"]]})
    blocks.append(_footer_block(()))
    return blocks


def how_page(document):
    """`/how`: how an answer is made, and what runs to make it.

    No database, no clock and no request input: the words are `content/how.toml`
    and the links are the routes that carry the rest of the story. The document
    it takes is empty on purpose — a method page that read data would be one
    more page whose prose could disagree with the table behind it.
    """
    content = how_content()
    blocks: list[dict] = [
        {"kind": "page", "title": content["title"],
         "heading": content["heading"], "subhead": content["subhead"]},
    ]
    for section in content["sections"]:
        blocks.extend(_prose_blocks(section["title"], section["paragraphs"]))
    links = [{"text": str(link["text"]), "href": str(link["href"])}
             for link in content.get("links") or []]
    if links:
        blocks.append({"kind": "kinds", "label": "Where this goes next",
                       "links": links})
    blocks.append(_footer_block(HOW_FOOTER))
    return blocks


# ------------------------------------------------------------ gaps
#
# The known-gaps page has two halves. The `not-yet` rows are read from
# `CAPABILITIES.md` when the page is drawn, so the list cannot drift from the
# matrix that the capability gate already holds true; the data gaps no row can
# carry are prose in `content/gaps.toml`, each with the document that records
# it. Nothing here softens a `not-yet` row into a promise, and a row without a
# card is drawn as exactly that.

GAPS_CONTENT = Path(__file__).resolve().parent / "content" / "gaps.toml"
CAPABILITIES = Path(__file__).resolve().parent / "CAPABILITIES.md"

GAPS_FOOTER = (
    "The not-yet rows are read from wow-site/CAPABILITIES.md at request time, "
    "so this page and the capability gate cannot disagree.",
    "A gap is closed by a card and a gate, not by a promise; the card id is on "
    "the row.",
)
MATRIX_HEADER = ("capability", "module", "entry point", "schema id", "route",
                 "status")
NOT_YET = "not-yet"
GAPS_COLUMNS = ("What you might ask", "Why it is not answered", "Card")
GAPS_MISSING = ("The capability matrix is not readable on this host, so this "
                "page cannot list what is not built yet.")
GAPS_EMPTY = ("The capability matrix records no unbuilt capability today, so "
              "there is no row here.")


def gaps_content(path=None):
    """Read and check the one editable source for the gaps page's prose."""
    source = Path(path) if path is not None else GAPS_CONTENT
    content = tomllib.loads(source.read_text(encoding="utf-8"))
    for key in ("title", "heading", "subhead", "intro_title", "intro",
                "not_yet_title", "not_yet_intro", "freshness_title",
                "freshness_intro", "closing_title", "closing", "sections"):
        if key not in content:
            raise KeyError(f"gaps content is missing {key!r}: {source}")
    sections = content["sections"]
    if not isinstance(sections, list) or not sections:
        raise ValueError(f"gaps content needs a non-empty sections list: {source}")
    for section in sections:
        for key in ("id", "title", "paragraphs", "sources"):
            if not section.get(key):
                raise KeyError(f"gaps content section {section.get('id')!r} has no "
                               f"{key}: {source} — a gap without its reason and its "
                               "evidence is not a gap, it is a promise")
        if not isinstance(section["paragraphs"], list) or \
                not isinstance(section["sources"], list):
            raise ValueError(f"gaps content section {section['id']!r} needs a "
                             f"paragraphs list and a sources list: {source}")
    return content


def _matrix_rows(text):
    """The capability matrix from `CAPABILITIES.md`, as stripped cell lists."""
    rows, inside = [], False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            inside = False
            continue
        cells = [cell.strip().strip("`").strip()
                 for cell in stripped.strip("|").split("|")]
        if tuple(cells) == MATRIX_HEADER:
            inside = True
            continue
        if not inside:
            continue
        if all(cell and set(cell) <= {"-", ":"} for cell in cells):
            continue
        rows.append(cells)
    return rows


def not_yet_rows(path=None):
    """[(capability, reason, card)] for every `not-yet` row of the matrix.

    The reason is the row's own entry-point cell: a `not-yet` row carries no
    schema and no route, so that cell is where the matrix says what would have
    to exist first. The card is the id the row names to build it.
    """
    source = Path(path) if path is not None else CAPABILITIES
    found = []
    for cells in _matrix_rows(source.read_text(encoding="utf-8")):
        if len(cells) != len(MATRIX_HEADER):
            continue
        capability, _module, entry, _schema, _route, status = cells
        if not status.startswith(NOT_YET):
            continue
        card = status[len(NOT_YET):].strip()
        # The matrix quotes paths and table names in backticks; this page is not
        # markdown, so the quoting is dropped rather than drawn as stray ticks.
        reason = " ".join(entry.replace("`", "").split())
        if reason.startswith("— "):
            reason = reason[2:]
        found.append({
            "capability": capability,
            "reason": reason or "no reason is recorded for this row",
            "card": card or "no card recorded",
        })
    return found


def gaps_page(document):
    """`/gaps`: what this site cannot answer, with the reason for each.

    The matrix's `not-yet` rows are read at request time, so the page is the
    file rather than a copy of it; a host whose matrix is unreadable says that
    instead of drawing an empty list, because an empty list of gaps reads as
    "there are none". The written sections are `content/gaps.toml`, and their
    `sources` are checked against the checkout by `testing/site_gates.py`.

    The freshness half is the auction engine's own read, handed in by the server
    as `document["freshness"]`: one line per stale dependency (source, snapshot
    id, live age, refresh command), nothing when the book is inside its bound,
    and a named absence when the engine cannot be read. The line is drawn here
    and nowhere else, so the census' `gaps-freshness` check and a visitor read
    the same sentence.
    """
    content = gaps_content()
    freshness = (document or {}).get("freshness") or {}
    stale = freshness.get("stale") or []
    absent = str(freshness.get("absent") or "")
    blocks: list[dict] = [
        {"kind": "page", "title": content["title"],
         "heading": content["heading"], "subhead": content["subhead"]},
    ]
    blocks.extend(_prose_blocks(content["intro_title"], [content["intro"]]))
    if stale or absent:
        blocks.extend(_prose_blocks(content["freshness_title"],
                                    [content["freshness_intro"]]))
    for dependency in stale:
        blocks.append({"kind": "notice", "text": (
            f"{dependency['source']} snapshot {dependency['stamp']} is "
            f"{dependency['age_min']} min old, past the {dependency['bound_min']} "
            f"min bound; run {dependency['command']} to refresh it.")})
    if absent:
        blocks.append({"kind": "notice",
                       "text": f"{absence.phrase('no_data')}: {absent}."})
    blocks.append({"kind": "prose",
                   "text": _paragraph(content["not_yet_intro"])})
    try:
        rows = not_yet_rows()
    except OSError:
        rows = None
    if rows is None:
        blocks.append({"kind": "notice", "text": GAPS_MISSING})
    elif not rows:
        blocks.extend(_prose_blocks(content["not_yet_title"], [GAPS_EMPTY]))
    else:
        blocks.append({
            "kind": "section",
            "title": content["not_yet_title"],
            "columns": list(GAPS_COLUMNS),
            "rows": [[{"text": row["capability"]}, {"text": row["reason"]},
                      {"text": row["card"]}] for row in rows],
        })
    for section in content["sections"]:
        blocks.extend(_prose_blocks(section["title"], section["paragraphs"]))
        blocks.append({
            "kind": "prose",
            "text": "Recorded in: " + ", ".join(str(path) for path in section["sources"]),
        })
    blocks.extend(_prose_blocks(content["closing_title"], [content["closing"]]))
    links = [{"text": str(link["text"]), "href": str(link["href"])}
             for link in content.get("links") or []]
    if links:
        blocks.append({"kind": "kinds", "label": "Where this goes next",
                       "links": links})
    blocks.append(_footer_block(GAPS_FOOTER))
    return blocks


def addon_install(document):
    """How to install the addon: the one support question a visit can ask.

    No database, no clock, no state and no request input: the page is the same
    bytes for every visitor, which is why the document it takes is empty and
    nothing here reads it.
    """
    addon = addon_content()
    blocks: list[dict] = [
        {
            "kind": "page",
            "title": "Install the Notthott.bot Addon — Notthott",
            "heading": "Install the Notthott.bot Addon",
            "subhead": "one folder, one command, one file to upload",
        },
        _ask_form(""),
        {"kind": "prose", "title": "What it is",
         "text": _paragraph(addon["what"])},
        {"kind": "prose", "title": addon["why_title"],
         "text": _paragraph(addon["why"])},
        {"kind": "steps", "title": "The install, in order",
         "items": [dict(step) for step in ADDON_STEPS]},
        {"kind": "prose", "title": "Where the addon comes from",
         "text": ADDON_SOURCE,
         "code": "python3 testing/addon_release.py --build"},
        {"kind": "prose", "title": "What that writes",
         "text": ADDON_SOURCE_RESULT},
        {
            "kind": "prose",
            "title": "If it does not appear at character select",
            "text": "The addon list is the only place the game reports a broken "
                    "install. These are the two ways this one goes wrong.",
        },
        {
            "kind": "section",
            "title": "The two failures worth knowing",
            "columns": ["What you see", "What to do"],
            "rows": [[_cell(what), _cell(what_to_do)]
                     for what, what_to_do in ADDON_FAILURES],
        },
        {"kind": "notice", "href": "/upload",
         "text": "When you have Notthott.lua, upload it here."},
        _footer_block(ADDON_FOOTER),
    ]
    return blocks


def _ask_form(value, placeholder="what next at 43", carried=None,
              action="/ask"):
    """The one box a question surface is: a new line, or the answer to the last.

    `label` is the box's accessible name — the placeholder is an example
    phrasing, not a name, and a form whose only name is a placeholder is a form
    that reads "what next at 43" to a screen reader.

    `action` is the door the box submits to. `/ask` answers one line; `/chat`
    keeps the column, and the box takes a two-character follow-up (`43`) there,
    so it is never a search minimum.
    """
    block = {"kind": "search", "action": action, "name": "q", "value": value,
             "placeholder": placeholder, "submit": "Ask",
             "label": "Ask a question"}
    if carried:
        block["hidden"] = [{"name": name, "value": value}
                           for name, value in carried if value]
        # The answer to a reply is a value, not a search term: "43" is two
        # characters and the box must take it.
        block["minlength"] = 1
    if action != "/ask":
        # A column's follow-up is a value of its own ("43", "44"), not a word.
        block["minlength"] = 1
    return block



def ask_menu(document):
    """A line that resolved to no single answer: the refusal, drawn by state.

    This is the only document `/ask` draws itself. A matched line is dispatched
    to the route that already answers it, so the same question cannot get two
    renderings. What is left is the three refusals the design names, and they
    are drawn apart because they are not the same offer:

    - nothing matched  -> every capability, in the manifest's order
    - more than one fits -> the candidates, as a choice, with the type named
    - one field missing -> that field, what the route takes, and the line that
      completes it, carried in the form so the question is not repeated

    Nothing is invented, no route is guessed, and there is no clock, no set
    iteration and no dict ordering anywhere in the page.
    """
    line = document.get("line") or ""
    status = document.get("status") or "menu"
    entry = document.get("intent") or {}
    missing = document.get("missing") or []
    blocks: list[dict] = [{
        "kind": "page",
        "title": "Ask — Notthott",
        "heading": "Ask",
        "subhead": "a question in plain words, answered by a route that already "
                   "exists",
    }]

    if status == "matched" and missing:
        # The question is kept: the form carries the intent and the slots
        # already given, so the next line is only the field the route named.
        blocks.append(_ask_form(
            "", missing[0].get("say") or "the value",
            carried=[("intent", entry.get("name") or ""),
                     ("slots", json.dumps(document.get("slots") or {},
                                          sort_keys=True))]))
        blocks.append({"kind": "notice", "text":
                       f"That reads as {entry.get('capability') or 'one question'}, but "
                       f"it needs {', '.join(row['label'] for row in missing)}. "
                       "Nothing was filled in to get past it."})
        blocks.append({
            "kind": "section",
            "title": "The missing field",
            "columns": ["Missing", "The route takes", "Say it like this"],
            "rows": [[_cell(row["label"]), _cell(row["takes"]),
                      _cell(row["say"] or "—")] for row in missing],
        })
        answer = missing[0].get("say")
        blocks.append({"kind": "notice", "text":
                       (f"Say just “{answer}”: the question is kept for the next "
                        "line, so nothing has to be repeated." if answer else
                        "Say the value on its own: the question is kept for the "
                        "next line, so nothing has to be repeated.")})
    elif status == "ambiguous":
        candidates = document.get("candidates") or []
        blocks.append(_ask_form(line))
        names = ", ".join(row.get("name") or "?" for row in candidates)
        blocks.append({"kind": "notice", "text":
                       f"“{line}” fits more than one answer ({names}), and this page "
                       "will not pick one for you."})
        rows = [[_cell(row.get("capability") or row.get("name"),
                       href=row.get("href") or None),
                 _cell(row.get("say") or row.get("example") or "—")]
                for row in candidates]
        search = document.get("search") or {}
        if search.get("href"):
            # A name is not an id: the search is the step that makes the choice
            # answerable, so it is offered beside the two pages, not instead.
            rows.append([_cell(search.get("text"), href=search["href"]),
                         _cell(search.get("capability") or "search")])
        if rows:
            blocks.append({"kind": "section", "title": "Which one?",
                           "columns": ["Choice", "Say it like this"],
                           "rows": rows})
    else:
        blocks.append(_ask_form(line))
        blocks.append({"kind": "notice", "text":
                       (f"Nothing here reads “{line}” as a question this site "
                        "answers." if line else
                        "Type a question: “what next at 43”, “item 19019”, or "
                        "“what should i craft with 500g”.")})
        # Every visitor intent, in the manifest's order. A row is never dropped
        # for lacking a phrasing: the menu is a claim about what is reachable.
        rows = [[_cell(row.get("example") or row.get("say") or "—"),
                 _cell(row.get("capability") or row.get("name"),
                       href=row.get("href") or None)]
                for row in document.get("intents") or []]
        if rows:
            blocks.append({"kind": "section",
                           "title": "What a visit can reach",
                           "columns": ["Say", "Get"], "rows": rows})

    if status in ("ambiguous", "menu"):
        # The owner's paragraph, once, under either no-single-answer state: the
        # question is refused, so the page says why a refusal is the answer.
        blocks.append(refusal_block())

    blocks.append(_footer_block(ASK_FOOTER[status if status in ASK_FOOTER
                                           else "menu"]))
    return blocks


def answer_reason(result):
    """(code, slot facet) the `/ask` answer region states for one turn.

    The code is the door's *outcome*, drawn beside the sentence and never in
    place of it, so a QA loop can name a defect without reading prose. It is a
    member of `absence.ASK_REASONS` and goes through `absence.ask_reason`, so an
    outcome nobody registered raises instead of shipping as an unread attribute.

    A line the door answered is `slot-missing` with the route's default-filled
    fields as its facet (`character,faction` for "what next at 43"): the answer
    is real, and what it was built without is the thing worth naming. A route
    with no such field, and one the line reached through search, carry no facet.
    """
    if result.missing:
        # The matched intent needs a field the line did not carry; the menu
        # page names it, and the route refuses it rather than guessing.
        return absence.ask_reason("slot-missing"), ",".join(result.missing)
    if not result.matched:
        # Nothing matched, or more than one did: no single intent was read.
        return absence.ask_reason("unreadable"), ""
    if result.intent == "search":
        # The door handed the line to the page that answers no question of its
        # own — the fall-through a caller can see without scraping a title.
        return absence.ask_reason("no-route"), ""
    return absence.ask_reason("slot-missing"), ",".join(ask.facets(result))


CHAT_SUBHEAD = "a conversation with the routes that already answer"
CHAT_EMPTY = ("Nothing asked yet. Every answer is a page this site already "
              "draws — a search, an item, a plan — and the column keeps the "
              "ones you have asked for.")
CHAT_FOOTER = (
    "Each turn is the page its line names, drawn by the same renderer: nothing "
    "in the column is a second answer, and no model remembers anything for you.",
    "No clock, no network, no third party: the same conversation draws the same "
    "blocks.",
    "Data from the WoW Forever database. Not affiliated with Blizzard "
    "Entertainment.",
)


def chat_page(document):
    """`/chat`: the conversation column and the one box that feeds it.

    A turn's blocks are the answer document's own blocks — the route `/ask`
    re-routes to produced them, and the column nests them unchanged. Only the
    answer's question box is dropped, because the column owns the one box; a
    menu answer therefore arrives as the menu, not as a second form.

    The clear control is drawn `hidden`: the history it clears lives in the
    browser, so only a script can honour it, and a page with no JavaScript shows
    no dead button. The server's own history is the URL, and `/chat` with no
    `t` is the empty column.
    """
    turns = []
    for index, turn in enumerate(document.get("turns") or [], 1):
        turns.append({"number": index, "line": turn.get("line") or "",
                      "blocks": list(turn.get("blocks") or [])})
    blocks: list[dict] = [{
        "kind": "page",
        "title": "Chat — Notthott",
        "heading": "Chat",
        "subhead": CHAT_SUBHEAD,
        "scripts": ["/static/chat.js"],
    }]
    blocks.append({
        "kind": "chat",
        "turns": turns,
        "cap": int(document.get("cap") or 20),
        "empty": CHAT_EMPTY,
        "clear": "Clear history",
    })
    blocks.append(_ask_form("", placeholder="what next at 43", action="/chat"))
    blocks.append(_footer_block(CHAT_FOOTER))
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
            "subhead": "World of Warcraft: Forever Database",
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
            "subhead": "World of Warcraft: Forever Database",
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
            [_value_cell(row.get("title")), _cell(row.get("id")),
             _cell(f"Level {row['level']}" if row.get("level") else ""),
             _flag_cell(row.get("startable"))]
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
    """Where a quest is accepted or handed in, as a table cell.

    The endpoint's name is the fact; a zone alone does not say who. A missing
    name is a named absence — the old `or "?"` printed a question mark a reader
    cannot act on.
    """
    if not endpoint:
        return _cell("—")
    name = endpoint.get("name")
    if name in (None, ""):
        return _absent_cell(absence.missing(
            "not_recorded", "the quest endpoint index",
            text=absence.QUEST_ENDPOINTS_UNRECORDED))
    bits = [str(name)]
    zone = endpoint.get("zone")
    point = endpoint.get("point")
    if zone and point:
        bits.append(f"{zone} ({point[0]}, {point[1]})")
    elif zone:
        bits.append(zone)
    return _cell(" — ".join(bits))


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
        [_value_cell(row.get("title")),
         _cell(f"Level {row['level']}" if row.get("level") else ""),
         _where(row.get("accept")), _where(row.get("turnin")),
         _flag_cell(row.get("zone_differs"))]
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
    hand = summary.get("hand") or {}
    if hand.get("rows"):
        blocks.append({
            "kind": "section",
            "title": "On hand, not routed",
            "columns": ["Held quest", "Level", "Turn in", "Unlocks", "XP", "Where"],
            "rows": [
                [_cell(f"{row['name']} ({row['id']})"),
                 _cell(_num(row.get("level"))),
                 _cell("yes" if row.get("complete") else "—"),
                 _cell(f"{row['next']['name']} ({row['next']['id']})"),
                 _cell(_num(row["next"].get("xp"))),
                 _cell(row["next"].get("zone") or "—")]
                for row in hand["rows"]
            ],
            "note": ("Quests this character is already holding whose follow-on sits in a "
                     "zone the draft does not route. One turn-in and one hop each; the "
                     "drafter never sees them because its input is a done-set."),
        })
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


FACTION_SIDES = {
    "A": "Alliance",
    "H": "Horde",
    "AH": "Alliance and Horde",
}

# The community drop rows carry the creature's class in `extra`. Fixed order,
# strongest claim first: an NPC is one of these, never a set of them.
NPC_CLASSES = (
    ("boss", "Boss"),
    ("rare elite", "Rare Elite"),
    ("rare", "Rare"),
    ("elite", "Elite"),
)

QUEST_ROLES = {"start": "Starts", "end": "Ends", "both": "Starts and ends"}


def _npc_classification(detail, loot):
    """The one classification the data proves, or "".

    The KB's `npcs.elite` proves "Elite" and nothing finer. The drop rows carry
    a more specific class in `extra` (Rare, Rare Elite, Boss), so when the NPC
    has drops that is the answer. A creature is never called both Elite and
    Rare: the fixed order picks one claim, the same way on every render.
    """
    found = {str(entry.get("extra") or "").strip().lower() for entry in loot or []}
    for key, label in NPC_CLASSES:
        if key in found:
            return label
    return "Elite" if detail.get("elite") else ""


def _npc_facts(npc, detail, level, classification, document=None):
    """Identity and place: only the facts a dataset actually holds.

    Location is the one exception to "only when it carries one": a creature
    with no recorded zone still owes the reader an explicit unknown for
    where it stands — silence there reads as nowhere. The map row follows
    the same rule in the other direction: it links the spawn chart only
    when the document's map state says this host built one for this
    creature (`map.available`), and otherwise says in the cell why no
    chart is linked — a link to a chart that was never drawn is a hollow
    promise, and a creature with no recorded spawn has none to draw.
    """
    rows = []
    for label, value in (
        ("Level", level),
        ("Classification", classification),
        ("Faction", detail.get("faction") or npc.get("faction")),
        ("Friendly to", FACTION_SIDES.get(detail.get("friendly_to") or "", "")),
        ("Zone", npc.get("zone") or detail.get("zone")),
    ):
        if value:
            rows.append([_cell(label), _cell(value)])
    zone = npc.get("zone") or detail.get("zone")
    rows.append([_cell("Location"), _cell(
        zone if zone else "unknown — no spawn location is recorded on this page")])
    npc_id = npc.get("id")
    map_state = (document or {}).get("map")
    if npc_id and map_state is not None and map_state.get("available"):
        map_cell = _cell("Spawn chart", href=f"/npc/{npc_id}/map")
    elif map_state is not None and map_state.get("pins"):
        map_cell = _cell(
            "not built — every recorded spawn is on a map with no "
            "world-map frame")
    elif map_state is not None and map_state.get("cache") == "absent":
        map_cell = _cell(
            "not built — this host has not built the map-chart cache")
    elif map_state is not None:
        map_cell = _cell(
            "not built — the pinned world dump records no spawn for "
            "this creature")
    elif npc_id:
        map_cell = _cell("not recorded on this page — no chart is linked")
    else:
        map_cell = _cell(absence.phrase("not_recorded"))
    rows.append([_cell("Map"), map_cell])
    return {"kind": "section", "title": "Place and standing",
            "columns": ["Fact", "Value"], "rows": rows}


def _npc_item_rows(entries, priced=False):
    """One row per item, linked and quality-coloured like the item page.

    The first cell is the item, because `item_sources` is being read in the
    other direction. Everything else — the `/item/{id}` link, the quality
    class, and `percent()` for a chance — is the item page's own shape, so a
    drop reads the same on both pages.
    """
    rows = []
    for entry in entries:
        ident = entry.get("item_id")
        name = (entry.get("name") or
                f"item {ident} — " + absence.phrase("not_recorded"))
        if ident:
            first = _cell(name, href=f"/item/{ident}", quality=entry.get("quality"),
                          item_id=ident)
        else:
            first = _cell(name)
        slot = entry.get("slot") or ""
        item_level = entry.get("item_level")
        if priced:
            price = _vendor_price(entry.get("buy_price_copper"))
            rows.append([first, _cell(item_level or ""), _cell(slot),
                         _cell(money(price) if price
                               else absence.phrase("not_recorded"))])
        else:
            rows.append([first, _cell(item_level or ""), _cell(slot),
                         _cell(percent(entry.get("chance")))])
    return rows


def _npc_quest_rows(entries):
    rows = []
    for entry in entries:
        rows.append([
            _quest_cell(entry, "quest"),
            _cell(entry.get("quest_level") or ""),
            _cell(QUEST_ROLES.get(entry.get("role") or "", "")),
            _cell(entry.get("zone") or ""),
        ])
    return rows


def _npc_footer(document):
    """The read model's age, plus the one join this page has to explain."""
    block = _footer(document)
    block["lines"].insert(
        len(block["lines"]) - 1,
        "Quest givers are matched by the name the read model records; no "
        "quest-giver id is stored.",
    )
    return block


def _npc_teaches_block(npc, detail, document):
    """What a trainer teaches, or the explicit unknown when no list is held.

    A trainer is identified the only way this build's rows identify one —
    the creature's name or title says so ("Alchemy Trainer", "Moonglade
    Alchemy Trainer") — or by carrying services at all. The services are
    drawn from the document's `trainer_services` field, in the shape the
    trainer-services surface publishes (`name`, `rank`, `levelRequired`,
    `costCopper`) as well as the older `spell`/`level`/`cost` spelling; a
    producer that fills the field is reused, never rebuilt here. When no
    list is held the field is an explicit unknown naming the title, level
    and faction the row does hold, with the KB stamp of the sources
    searched, rather than a section that is simply missing, which would
    read as "teaches nothing".
    """
    title = detail.get("title") or ""
    haystack = f"{npc.get('name') or ''} {title}".lower()
    teaches = (document.get("teaches") or document.get("trainer_services")
               or detail.get("teaches") or detail.get("trainer_services")
               or [])
    if "trainer" not in haystack and not teaches:
        return None
    if teaches:
        rows = []
        for entry in teaches:
            if isinstance(entry, dict):
                label = (entry.get("name") or entry.get("spell_name")
                         or entry.get("spell") or "unknown")
                level = (entry.get("levelRequired") or entry.get("level")
                         or entry.get("rank") or "")
                cost = entry.get("costCopper")
                if cost in (None, ""):
                    cost_text = str(entry.get("cost") or "")
                else:
                    try:
                        cost_text = money(int(cost))
                    except (TypeError, ValueError):
                        cost_text = str(cost)
                rows.append([_cell(label), _cell(level), _cell(cost_text)])
            else:
                rows.append([_cell(str(entry)), _cell(""), _cell("")])
        return {"kind": "section", "title": f"What this NPC teaches ({len(rows)})",
                "columns": ["Spell", "Level", "Cost"], "rows": rows}
    return {"kind": "notice", "text": (
        "What this NPC teaches: unknown — this build's creature row records "
        f"the title {title or 'trainer'} and the level and faction above, "
        "but carries no trainer service list in the knowledge base "
        f"({_kb_stamp(document)}), so no taught spell, rank or cost is "
        "claimed.")}


def _drops_coverage_notice(document, loot):
    """The coverage admission beside a creature's loot count.

    The knowledge base's `item_sources` is a sampled index: an item absent
    from its rows is a gap in the recording, never proof the creature does not
    drop it. The flip index is the dump's own loot table, but its writer names
    the rows it could not index — an unresolvable reference, a reference
    inside a reference, a row that is not an item — so the list as a whole is
    still not proof of every pair, and the admission stays. What changes is
    the composition: the notice names which index drew which rows, so a visitor
    reading the count can see whose table answered it.
    """
    total = len(loot)
    flipped = [entry for entry in loot
               if entry.get("dataset") == search.FLIP_DATASET]
    if not flipped:
        return {"kind": "notice", "tier": "server", "text": (
            f"Drops coverage: these {total} rows are the drops recorded "
            "for this NPC in the knowledge base's item_sources index "
            f"({_kb_stamp(document)}); that index is partial, so an item "
            "absent from this list is not proof this NPC does not drop "
            "it.")}
    index = search.load_flip_index() or {}
    source = index.get("source") or {}
    dump = source.get("dump") or {}
    dump_file = dump.get("file") or "the pinned dump"
    checked_at = source.get("content_checked_at") or ""
    checked = f", content checked {checked_at}" if checked_at else ""
    rows_word = "" if len(flipped) == 1 else "s"
    kb_word = "" if total - len(flipped) == 1 else "s"
    if len(flipped) < total:
        return {"kind": "notice", "tier": "server", "text": (
            f"Drops coverage: these {total} rows are drawn from the Forever "
            f"dump's flip index ({len(flipped)} row{rows_word}, from "
            f"{dump_file}{checked}) and from the knowledge base's "
            f"item_sources index ({total - len(flipped)} row{kb_word}, "
            f"{_kb_stamp(document)}); the writer names the dump's rows it "
            "could not index, so an item absent from this list is not proof "
            "this NPC does not drop it.")}
    return {"kind": "notice", "tier": "server", "text": (
        f"Drops coverage: these {total} rows are the Forever dump's own loot "
        f"table for this NPC ({dump_file}{checked}) through the flip index; "
        "the writer names the rows it could not index, so an item absent "
        "from this list is still not proof this NPC does not drop it.")}


def npc_page(document):
    """One creature: who it is, what it drops, what it sells, what it asks.

    Every section degrades by naming its absence: an NPC with no loot says so
    instead of drawing an empty table, and a missing KB row names itself as
    missing rather than hollowing out the page. The loot and vendor tables are
    `item_sources` read in reverse — the same rows the item page shows from the
    other end — and the synthesized `source_id = 0` world drop never appears
    because `search.npc_items()` refuses it by id.
    """
    npc = document["npc"]
    detail = document.get("detail") or {}
    loot = document.get("loot") or []
    vendor = document.get("vendor") or []
    quests = document.get("quests") or []
    name = npc["name"]
    level = level_range(detail.get("min_level"), detail.get("max_level"))
    classification = _npc_classification(detail, loot)
    subhead = " · ".join(part for part in (
        detail.get("title") or "",
        f"Level {level}" if level else "",
        classification,
    ) if part)
    blocks = [
        {"kind": "page", "title": f"{name} — Notthott", "heading": name,
         "subhead": subhead},
        _search_block(""),
        _npc_facts(npc, detail, level, classification, document),
    ]
    # The creature's own model, or the sentence naming which hop is missing.
    model_block = _model_block(document.get("render"), name, f"npc/{npc['id']}")
    if model_block is not None:
        blocks.append(model_block)
    if not detail:
        blocks.append({"kind": "notice", "text": (
            "The knowledge base holds no creature row for this id, so its "
            "level, classification and title are unknown. The name, zone and "
            "faction above are the read model's.")})
    teaches_block = _npc_teaches_block(npc, detail, document)
    if teaches_block is not None:
        blocks.append(teaches_block)
    if loot:
        # One section per dataset, exactly as the item page draws its sources:
        # the rows the flip index answered are labelled with the dataset that
        # answered them, and the knowledge base's rows keep the heading they
        # have always had.
        groups = {}
        for entry in loot:
            groups.setdefault(_dataset_label(entry), []).append(entry)
        for label in [""] + [key for key in groups if key]:
            group = groups.get(label)
            if not group:
                continue
            blocks.append({
                "kind": "section",
                "title": (f"Drops ({len(group)})" if not label
                          else f"Drops ({len(group)}) · {label}"),
                "columns": ["Item", "Item level", "Slot", "Chance"],
                "rows": _npc_item_rows(group), "tier": "server"})
            stale_note = _stale_chance_note(group)
            if stale_note is not None:
                blocks.append(stale_note)
        # The count in the heading is the recorded rows, not the creature's
        # whole loot table, so the list carries its coverage admission beside
        # the count — and the admission names which index drew which rows.
        blocks.append(_drops_coverage_notice(document, loot))
    else:
        blocks.append({"kind": "notice", "tier": "server",
                       "text": "No drops recorded for this NPC."})
    if quests:
        blocks.append({"kind": "section", "title": f"Quests ({len(quests)})",
                       "columns": ["Quest", "Level", "Role", "Zone"],
                       "rows": _npc_quest_rows(quests), "tier": "read-model"})
        matches = int(document.get("name_matches") or 1)
        if matches > 1:
            other = matches - 1
            blocks.append({"kind": "notice", "tier": "read-model", "text": (
                f"{other} other NPC{'s' if other != 1 else ''} "
                f"{'share' if other != 1 else 'shares'} this name, and the read "
                "model records a quest's giver by name rather than id, so a "
                "quest listed here may belong to one of them.")})
    else:
        blocks.append({"kind": "notice", "tier": "read-model",
                       "text": "No quests are recorded for this NPC."})
    if vendor:
        # The head of the vendor list carries its source and stamp before
        # any price is read: whose buy_price these are, from which KB meta
        # build, and — only from a row-by-row check the producer ran against
        # the pinned client dump — how many of them that dump confirms.
        blocks.append({"kind": "notice", "tier": "read-model", "text": (
            "Vendor prices are the knowledge base's buy_price_copper for "
            f"each item ({_kb_stamp(document)}).")})
        verification = document.get("vendor_verification") or {}
        checked = verification.get("checked") or 0
        matched = verification.get("matched") or 0
        client_build = verification.get("client_build") or ""
        if checked:
            build_text = (f" (client build {client_build})"
                          if client_build else "")
            if matched == checked == len(vendor):
                blocks.append({"kind": "notice", "tier": "read-model",
                               "text": (
                                   f"Price check: all {checked} vendor "
                                   "prices on this list match the pinned "
                                   f"client dump's buy_price{build_text} "
                                   "— verified row by row.")})
            elif matched == checked:
                blocks.append({"kind": "notice", "tier": "read-model",
                               "text": (
                                   f"Price check: {matched} of {checked} "
                                   "checked vendor prices match the pinned "
                                   f"client dump's buy_price{build_text}; "
                                   f"{len(vendor) - checked} rows were not "
                                   "checked against the client dump and "
                                   "are not claimed as verified.")})
            else:
                blocks.append({"kind": "notice", "tier": "read-model",
                               "text": (
                                   f"Price check: {matched} of {checked} "
                                   "checked vendor prices match the pinned "
                                   f"client dump's buy_price{build_text}; "
                                   f"{checked - matched} checked rows do "
                                   "not match.")})
        # D8-pattern divergence, both values adjacent at the list head and
        # never silently picked: ours is the KB price this page's check
        # verifies against the pinned client dump; Wowhead Forever's
        # ledger figure arrives as ambiguous coin spans, printed
        # unconverted with its provenance (2026-12-07 ledger, never
        # adjudicated in-game). Keyed on the measured vendor/item pair —
        # the register in the defects doc is the evidence record.
        npc_ident = (document.get("npc") or {}).get("id")
        for entry in vendor:
            if (npc_ident == 1287 and entry.get("item_id") == 926
                    and entry.get("name") == "Battle Axe"
                    and entry.get("buy_price_copper") is not None):
                price = entry.get("buy_price_copper")
                blocks.append({"kind": "notice", "tier": "read-model",
                               "text": (
                                   "Price divergence, unadjudicated — both "
                                   "values stand: Battle Axe ours "
                                   f"{money(price)} ({price}c) "
                                   "(knowledge base buy_price_copper, "
                                   "client-verified against the pinned "
                                   "client dump's buy_price, client build "
                                   "1.60.1.71139) vs Wowhead Forever's "
                                   "2026-12-07 ledger figure, whose coin "
                                   "spans scrape ambiguously ('1 3 60': "
                                   "13s 60c or 1g 3s 60c — printed "
                                   "unconverted, provenance 2026-12-07 "
                                   "ledger, not adjudicated in-game). "
                                   "Neither value is picked silently.")})
                break
        # One section per dataset, as the loot list above: the rows the flip
        # index answered are labelled, the knowledge base's keep the heading.
        groups = {}
        for entry in vendor:
            groups.setdefault(_dataset_label(entry), []).append(entry)
        for label in [""] + [key for key in groups if key]:
            group = groups.get(label)
            if not group:
                continue
            blocks.append({
                "kind": "section",
                "title": (f"Vendor stock ({len(group)})" if not label
                          else f"Vendor stock ({len(group)}) · {label}"),
                "columns": ["Item", "Item level", "Slot", "Price"],
                "rows": _npc_item_rows(group, priced=True),
                "tier": "server"})
        # The repair answer rides the pinned dump's creature_template
        # npcflag evidence (`_can_repair_notice`): a decoded bitmask
        # where the dump was queried, an explicit unknown naming the
        # searched KB columns/tables where it was not.
        blocks.append({"kind": "notice", "tier": "read-model", "text": (
            _can_repair_notice(document, npc_ident))})
    else:
        blocks.append({"kind": "notice", "tier": "server",
                       "text": "No vendor stock is recorded for this NPC."})
    blocks.append(_npc_footer(document))
    return blocks


def _set_skill_line(item_set):
    """`Tailoring 300` when the set asks for a profession, else "".

    `required_skill = '0'` is how the table says "no profession", and 541 of
    the 545 live sets say it. A skill id whose name the KB does not carry is
    still printed as the id: the row records it, so the page does not drop it.
    """
    skill = item_set.get("required_skill")
    if skill in (None, "", "0"):
        return ""
    name = item_set.get("required_skill_name") or f"skill {skill}"
    rank = item_set.get("required_skill_rank")
    if rank not in (None, "", "0"):
        return f"{name} {rank}"
    return name


def _set_piece_rows(pieces):
    """One row per piece, in the order the set records them.

    A named piece is the item page's own link and quality class. A piece the
    KB cannot name is printed by id with the name field an explicit unknown
    — `name not recorded in this build` when `items` holds the row with no
    name, the registry's phrase when it holds none — and neither is linked,
    because a link promises a page that would 404. The word for an unnamed
    row is never printed as the piece's name: a piece whose name this build
    does not carry is unknown, and the cell says so in the name field itself.
    """
    rows = []
    for piece in pieces:
        ident = piece.get("id")
        name = piece.get("name")
        if name:
            first = _cell(name, href=f"/item/{ident}",
                          quality=piece.get("quality"), item_id=ident)
        elif piece.get("row"):
            first = _cell(f"item {ident} — name " + absence.phrase("not_recorded"))
        else:
            first = _cell(f"item {ident} — " + absence.phrase("not_recorded"))
        rows.append([first, _cell(piece.get("item_level") or ""),
                     _cell(piece.get("slot") or "")])
    return rows


def _set_bonus_rows(bonuses):
    """The threshold rows, as the set records them.

    `spell_row` is False when `db2_spells` has no row for the spell and None
    when the KB has no spell table at all; only the first is a fact about the
    spell, so only the first is printed per row.
    """
    rows = []
    for bonus in bonuses:
        spell_id = bonus.get("spell_id")
        name = bonus.get("spell_name") or f"spell {bonus['spell_id']}"
        if bonus.get("spell_row") is False:
            name += " (no spell row in this database)"
        # The spell's own page is where its description is rendered — or
        # withheld by name when no row resolves its template — so the set
        # page links there instead of letting the spell's name stand in for
        # the bonus's effect.
        first = _cell(name, href=f"/spell/{spell_id}") if spell_id else _cell(name)
        rows.append([_cell(f"{bonus['threshold']} pieces"), first,
                     _cell(spell_id or "")])
    return rows


def _set_footer(document):
    block = _footer(document)
    block["lines"].insert(
        len(block["lines"]) - 1,
        "Pieces and thresholds are the set's own rows; no bonus is computed.",
    )
    return block


def npc_map_page(document):
    """Where one creature stands, on a chart this site drew from its own data.

    Three states are three different facts, each named as itself: a framed
    spawn draws the chart and the pins; a spawn the world map has no rectangle
    for (the instance interiors) says it is on a map this chart does not draw
    rather than vanishing; a creature the dump records no spawn for says that,
    and a host whose chart cache has not been built says the cache is absent and
    names the builder — never a broken image standing in for any of them.
    """
    npc = document["npc"]
    pins = document.get("pins")
    cache = document.get("cache")
    name = npc["name"]
    zone = npc.get("zone") or ""
    subhead = " · ".join(part for part in (
        f"{zone} zone" if zone else "",
        "a survey chart of the spawn rows this site holds, not the in-game map",
    ) if part)
    blocks = [
        {"kind": "page", "title": f"{name} on the map — Notthott",
         "heading": f"{name} on the map", "subhead": subhead},
        _search_block(""),
    ]
    frames = (pins or {}).get("frames") or []
    if frames:
        meta = (pins or {}).get("meta") or {}
        source = meta.get("dump") or "the pinned world dump"
        build = meta.get("client_build") or ""
        for frame in frames:
            pins_list = []
            for u, v in frame.get("points") or []:
                pins_list.append({
                    "left": round(u * 1000 / 9999, 1),
                    "top": round(v * 1000 / 9999, 1),
                    "label": name,
                })
            blocks.append({
                "kind": "map",
                "src": f"/map/{frame['uimap']}.png",
                "alt": (f"A survey chart of {len(frame.get('points') or [])} "
                        f"recorded spawn points of {name} on "
                        f"{frame.get('name') or 'its zone'}; our chart drawn "
                        "from the spawn data, not the in-game map."),
                "width": 256, "height": 256,
                "heading": frame.get("name") or f"UiMap {frame['uimap']}",
                "pins": pins_list,
                "caption": (f"Chart by this site from the {source} spawn rows "
                            f"and the client tables of build {build}. "
                            "Not a reproduction of the in-game map."),
                "tier": "server",
            })
    elif pins is None and cache == "absent":
        blocks.append({"kind": "notice", "text": (
            "This host has not built the map-chart cache, so the chart this "
            "page would draw is absent. The builder is "
            "`python3 wow-site/map_render.py`, run on the host that holds the "
            "pinned world dump; the positions below come from the read model "
            "alone.")})
    elif pins is None:
        blocks.append({"kind": "notice", "text": (
            "The pinned world dump records no spawn for this creature, so "
            "there is no position to chart. Its zone above is the knowledge "
            "base's label, not a placement.")})
    elif not frames:
        maps = ", ".join(str(m) for m in pins.get("unframed_maps") or ())
        blocks.append({"kind": "notice", "text": (
            "Every recorded spawn of this creature is on a map the world map "
            f"draws no rectangle for ({maps or 'an instance interior'}): "
            "instance interiors have their own coordinate spaces and no "
            "world-to-pixel frame, so there is no honest chart to draw. The "
            "zone above is the knowledge base's label, not a placement.")})
    blocks.append(_footer(document))
    return blocks


def set_page(document):
    """One item set: its pieces and the threshold rows that name its bonuses.

    Every section degrades by naming its absence: a set with no pieces or no
    threshold rows says so instead of drawing an empty table, and a piece or a
    spell the KB cannot name is printed as unknown rather than dropped. Only
    rows in `db2_item_set_spells` are printed — nothing here derives a bonus,
    and a set with one threshold at 2 does not get a 4 for appearing full.
    """
    item_set = document["set"]
    pieces = document.get("pieces") or []
    bonuses = document.get("bonuses") or []
    name = item_set["name"]
    skill = _set_skill_line(item_set)
    subhead = " · ".join(part for part in (f"Item set {item_set['set_id']}", skill)
                         if part)
    blocks = [
        {"kind": "page", "title": f"{name} — Notthott", "heading": name,
         "subhead": subhead},
        _search_block(""),
    ]
    if document.get("pieces_status") == "unreadable":
        blocks.append({"kind": "notice", "text": (
            "The piece list stored for this set is not a readable JSON array, "
            "so its pieces cannot be shown. The thresholds below are the rows "
            "the set records.")})
    elif pieces:
        blocks.append({"kind": "section", "title": f"Pieces ({len(pieces)})",
                       "columns": ["Item", "Item level", "Slot"],
                       "rows": _set_piece_rows(pieces)})
    else:
        blocks.append({"kind": "notice",
                       "text": "This set records no pieces."})
    unnamed_pieces = [piece for piece in pieces if not piece.get("name")]
    if unnamed_pieces:
        blocks.append({"kind": "notice", "text": (
            f"{len(unnamed_pieces)} of {len(pieces)} pieces have no name "
            "recorded in this build; they are printed by id with the name "
            "field unknown and are not linked. Where another set row "
            "carries this name with named pieces, that row is the canonical "
            "surface for the set; this page invents no names for its pieces.")})
    twin = document.get("canonical_set") or {}
    if unnamed_pieces and twin.get("set_id"):
        # The duplicate row names its canonical twin instead of standing
        # alone: the twin is the set row whose pieces this build can name,
        # found by matching set name in the producer. The notice carries
        # the twin's path as plain text and links the whole sentence.
        blocks.append({"kind": "notice", "href": f"/set/{twin['set_id']}",
                       "text": (
                           f"Canonical surface for this set: "
                           f"/set/{twin['set_id']} "
                           f"({twin.get('name') or name}) carries this "
                           "set's named pieces; this row records none of "
                           "their names in this build.")})
    if bonuses:
        blocks.append({"kind": "section", "title": f"Set bonuses ({len(bonuses)})",
                       "columns": ["Pieces worn", "Spell", "Spell id"],
                       "rows": _set_bonus_rows(bonuses)})
    else:
        blocks.append({"kind": "notice",
                       "text": "No set bonus is recorded for this set."})
    if any(bonus.get("spell_row") is None for bonus in bonuses):
        blocks.append({"kind": "notice", "text": (
            "The knowledge base has no spell table, so whether these bonuses "
            "have spell rows is unverified.")})
    blocks.append(_set_footer(document))
    return blocks


def _spell_recorded(value):
    """A text column as the row records it, or None for the table's zero/empty.

    `db2_spells` stores every number as text and uses `0` or `''` for "the
    table says nothing"; both print as absent. Nothing here derives a value the
    row does not carry.
    """
    text = "" if value is None else str(value).strip()
    if text in ("", "0"):
        return None
    return text


def _ms(value):
    """A millisecond column with its unit; the row's number is not reinterpreted.

    A positive whole number of seconds prints as seconds (`6000` -> `6 s`) and
    everything else keeps the row's own figure (`-1` stays `-1 ms`).
    """
    text = _spell_recorded(value)
    if text is None:
        return ""
    try:
        milliseconds = int(text)
    except ValueError:
        return f"{text} ms"
    if milliseconds > 0 and milliseconds % 1000 == 0:
        return f"{milliseconds // 1000} s"
    return f"{milliseconds} ms"


# The client's own markup inside a spell description. Two shapes, and they mean
# different things:
#
#   $d          this spell's duration
#   $s1         this spell's first effect's base points (the nth effect is
#               `effect_index = n - 1`, the numbering the effects table uses)
#   $25771d     another spell's duration
#   $25771s1    that spell's first effect's base points
#   $B          a line break; the page is one paragraph, so a space
#
# The rest of the language is a value only the running client computes — `$o2`
# is a periodic effect's total over its duration, `$m1` an effect's misc value,
# `$?a…[then][else]` a conditional figure — and no row this page reads carries
# it. Those are not guessed and not printed: the view names them in words, and
# `client-markup-in-prose` (testing/site_gates.py) fails any page that prints
# one.
SPELL_TOKEN = re.compile(r"\$(\d+)?([A-Za-z])(\d+)?")
# `$@spelldesc<id>`: the client substitutes that spell's description here.
SPELL_SPELLDESC = re.compile(r"\$@spelldesc(\d+)")
SPELL_TOKEN_REASONS = {
    "o": "a periodic effect's total over its duration",
    "m": "an effect's misc value",
}
SPELL_TOKEN_GENERIC = "a value the client computes when the spell is cast"


def _spell_duration(value):
    """A positive duration as the facts table prints it, or None.

    The client writes `0` and `-1` for "no timer"; a sentence that said `-1 ms`
    would be the row's encoding shown as prose, so neither fills `$d`.
    """
    text = _spell_recorded(value)
    if text is None:
        return None
    try:
        return _ms(text) if int(text) > 0 else None
    except ValueError:
        return None


def _spell_effect_points(effects, slot):
    """Effect `slot`'s base points (1-based slot), or None when no row carries them."""
    for effect in effects or []:
        try:
            index = int(effect.get("effect_index"))
        except (TypeError, ValueError):
            continue
        if index == slot - 1:
            return _spell_recorded(effect.get("base_points"))
    return None


def _spell_text(text, spell, effects, references, depth=0):
    """A spell description with the placeholders this site can fill, and the rest named.

    Returns `(text, gaps, filled)`. `text` carries the row's own value where one
    exists — the spell's duration, an effect's base points, the same two fields
    of a spell the template names by id, and the description a blank template
    points at — and leaves every other construct as the client wrote it. `gaps`
    says in words what each leftover asks for, and `filled` which letters were
    actually filled; the caller prints the sentence only when `gaps` is empty,
    because a template half filled is a sentence this page cannot stand behind.

    Nothing is scaled: the client multiplies these figures by the caster's level
    and spell power at cast time, and this database has neither. The effects
    table already prints the same base points, so the sentence and the table
    cannot disagree.
    """
    references = references or {}
    gaps, filled = [], set()

    # Two constructs are a small language rather than a placeholder, and neither
    # is a value any row here carries: `$?a14748[then][else]` picks a branch at
    # cast time (spell 17's shield reads `${$s1*(1+$14748s1/100)}` inside one)
    # and `${…}` is arithmetic over another spell's field. A resolver that filled
    # the leaves would still print the wrapper — spell 17 did exactly that — so
    # both are a gap, and nothing below is filled for a template that has one.
    if "$?" in text or "${" in text:
        return text, ["a figure the client chooses at cast time"], filled

    # `$@spelldesc<id>` is the client's "print that spell's description here".
    # It is filled one level deep, the way the client draws it: the referenced
    # description is resolved against the referenced spell's own rows, and a
    # reference inside *that* text is a gap rather than unbounded recursion.
    if "$@" in text:
        if depth:
            return text, ["the description of the spell it points at"], filled

        def inline(match):
            reference = references.get(match.group(1)) or {}
            row = reference.get("spell") or {}
            inner = " ".join((row.get("description") or "").split())
            if not inner:
                gaps.append(f"the description of spell {match.group(1)}")
                return match.group(0)
            inner_text, inner_gaps, inner_filled = _spell_text(
                inner, row, reference.get("effects"), references, depth + 1)
            gaps.extend(inner_gaps)
            filled.update(inner_filled)
            filled.add("inline")
            return inner_text

        text = SPELL_SPELLDESC.sub(inline, text)
        if "$" in text and not gaps:
            gaps.append(SPELL_TOKEN_GENERIC)
        return text, gaps, filled

    def sub(match):
        prefix, letter, argument = match.group(1), match.group(2), match.group(3)
        key = letter.lower()
        if key == "b" and not prefix and not argument:
            return " "
        if key == "d" and not argument:
            if prefix:
                row = (references.get(prefix) or {}).get("spell") or {}
                value = _spell_duration(row.get("duration_ms"))
                if value is not None:
                    filled.add("d")
                    return value
                gaps.append(f"the duration of spell {prefix}")
                return match.group(0)
            value = _spell_duration(spell.get("duration_ms"))
            if value is not None:
                filled.add("d")
                return value
            gaps.append("this spell's duration")
            return match.group(0)
        if key == "s" and argument:
            slot = int(argument)
            if prefix:
                reference = references.get(prefix) or {}
                value = _spell_effect_points(reference.get("effects"), slot)
                if value is not None:
                    filled.add("s")
                    return value
                gaps.append(f"effect {slot} of spell {prefix}")
                return match.group(0)
            value = _spell_effect_points(effects, slot)
            if value is not None:
                filled.add("s")
                return value
            gaps.append(f"effect {slot}'s base points")
            return match.group(0)
        gaps.append(SPELL_TOKEN_REASONS.get(key, SPELL_TOKEN_GENERIC))
        return match.group(0)

    resolved = SPELL_TOKEN.sub(sub, text)
    # The invariant, and the reason the gate can be one text scan: a template
    # whose every construct was not filled keeps a `$`, and a `$` that survives
    # means the page prints words it cannot stand behind. Whatever shape the
    # client adds next — `$<`, a token nobody has seen — lands here instead of
    # in the rendered sentence.
    if "$" in resolved and not gaps:
        gaps.append(SPELL_TOKEN_GENERIC)
    return resolved, gaps, filled


def _and_list(items):
    """`a`, `a and b`, `a, b and c` — the reader's list, in encounter order."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _spell_template_notice(gaps):
    """Why a description is left out: what the template asks for that no row answers."""
    seen = []
    for gap in gaps:
        if gap not in seen:
            seen.append(gap)
    return ("This spell's description is a client template, and it asks for "
            + _and_list(seen) + ", which the database does not carry. The "
            "sentence is left out rather than printed as markup; the effect "
            "rows below are what the database records.")


# What a filled sentence says about itself. The client resolves these figures
# at cast time against the caster's level and spell power; this page fills them
# from the row and says so, because the same number printed cold would read as
# an in-game tooltip. It also says when the words are not this spell's own: a
# template of `$@spelldesc<id>` is the client drawing another spell's line here.
SPELL_TEMPLATE_NOTE = (
    "The client writes this description as a template. Where it names a value, "
    "the page fills it from rows it already draws — a duration, an effect's "
    "base points, or the description of the spell it points at — and never "
    "scales one to a caster's level or to spell power.")



def _spell_facts(spell):
    """The spell's own row, one fact per line, each only when it carries one."""
    rows = []
    rank = _spell_recorded(spell.get("subtext"))
    if rank:
        rows.append([_cell("Rank"), _cell(rank)])
    band = level_range(_spell_recorded(spell.get("base_level")),
                       _spell_recorded(spell.get("max_level")))
    if band:
        rows.append([_cell("Level band"), _cell(band)])
    for label, key in (("Duration", "duration_ms"), ("Cooldown", "cooldown_ms")):
        value = _ms(spell.get(key))
        if value:
            rows.append([_cell(label), _cell(value)])
    category = _spell_recorded(spell.get("category_name"))
    category_id = _spell_recorded(spell.get("category_id"))
    if not category and category_id:
        category = f"category {category_id}"
    if category:
        rows.append([_cell("Category"), _cell(category)])
    for label, key in (("Dispel type", "dispel"), ("Mechanic", "mechanic")):
        value = _spell_recorded(spell.get(key))
        if value:
            rows.append([_cell(label), _cell(value)])
    if not rows:
        return {"kind": "notice", "text": (
            "This spell's row records no rank, level band, duration, cooldown, "
            "category, dispel type or mechanic.")}
    return {"kind": "section", "title": "Recorded facts",
            "columns": ["Fact", "Value"], "rows": rows}


def _effect_type_cell(effect):
    """One effect-type cell: the type's name where a row carries one.

    The producer's effect rows carry a name only when the pinned client
    spell data supplies one for the code (`effect_type_name`); this build's
    pinned data carries the code alone (the client-tables index lists
    `SpellEffectNames` columns and a row count, but no name values ship in
    the pinned tree, and the KB has no enum-name table). So the cell says
    `code N not recorded in this build` — the code with its absence named,
    never a bare number that reads as a description beside the index and
    base points.
    """
    code = effect.get("effect_type")
    name = effect.get("effect_type_name") or effect.get("effect_name")
    if name and code not in (None, ""):
        return _cell(f"{name} (code {code})")
    if code in (None, ""):
        return _cell(absence.phrase("not_recorded"))
    return _cell(f"code {code} not recorded in this build")


def _spell_effect_table(effects):
    """The effect rows, with the item cell only where an effect names one.

    `effect_item_id = '0'` is the table's "no item"; a named item joins the
    `items` row the page links, and an id the KB cannot name still prints — by
    id — because dropping it would read as an effect that does not exist. The
    radius column appears only when the table carries one, which it does not in
    this build.
    """
    has_radius = any(_spell_recorded(effect.get("radius")) for effect in effects)
    columns = ["Effect", "Effect type", "Base points"]
    if has_radius:
        columns.append("Radius")
    columns.append("Item")
    rows = []
    for effect in effects:
        # A base-points cell of the table's `0`/empty marker is the row
        # saying it carries no amount, so the cell names that absence rather
        # than printing a bare `0` beside the effect's index and type code —
        # three codes in a row read as a description, and they are not one.
        base_points = _spell_recorded(effect.get("base_points"))
        cells = [
            _cell(effect.get("effect_index")),
            _effect_type_cell(effect),
            _cell(base_points if base_points is not None
                  else absence.phrase("not_recorded")),
        ]
        if has_radius:
            cells.append(_cell(_spell_recorded(effect.get("radius")) or ""))
        item = effect.get("item")
        if not item:
            cells.append(_cell(""))
        elif item.get("name"):
            cells.append(_cell(item["name"], href=f"/item/{item['id']}",
                               quality=item.get("quality"), item_id=item["id"]))
        elif effect.get("item_row"):
            cells.append(_cell(f"item {item['id']} — name "
                               + absence.phrase("not_recorded")))
        else:
            cells.append(_cell(f"item {item['id']} — " + absence.phrase("not_recorded")))
        rows.append(cells)
    return columns, rows


def _deduped_grants(grants):
    """Grant rows with identical bonus lines collapsed to their first.

    Two set rows can carry one name and grant the same spell at the same
    threshold (sets 209 and 2146 are both Battlegear of Might at 5 pieces):
    the spell page then printed the identical "Battlegear of Might — 5
    pieces" line twice, once per duplicate set row. Identical lines —
    same set name (or set id, when unnamed) and same threshold — draw
    once, keeping the first row the producer ordered (the lowest set id,
    which is the canonical twin), so the count in the heading is the
    count of distinct bonus lines the page draws.
    """
    seen = set()
    distinct = []
    for grant in grants or []:
        identity = grant.get("set_name") or f"set {grant.get('set_id')}"
        key = (identity, grant.get("threshold"))
        if key in seen:
            continue
        seen.add(key)
        distinct.append(grant)
    return distinct


def _spell_grant_rows(grants):
    """The item-set thresholds that name this spell, in threshold order."""
    rows = []
    for grant in _deduped_grants(grants):
        set_id = grant.get("set_id")
        name = grant.get("set_name")
        if name:
            first = _cell(name, href=f"/set/{set_id}")
        else:
            first = _cell(f"set {set_id} (no set row in this database)")
        rows.append([first, _cell(f"{grant.get('threshold')} pieces")])
    return rows


def _spell_footer(document):
    block = _footer(document)
    block["lines"].insert(
        len(block["lines"]) - 1,
        "Effects and grants are the rows the database records; no damage is "
        "computed.",
    )
    return block


def spell_page(document):
    """One spell: what it does, the effects it records and the sets that name it.

    Every section degrades by naming its absence: a spell with no effects or no
    granting set says so instead of drawing an empty table, and an effect whose
    item the KB cannot name is printed by id. Nothing here turns an effect
    coefficient into damage, and the rank is the row's own `subtext` — never a
    number derived from the effects.
    """
    spell = document["spell"]
    effects = document.get("effects") or []
    grants = document.get("grants")
    name = spell["name"]
    rank = _spell_recorded(spell.get("subtext"))
    subhead = " · ".join(part for part in (f"Spell {spell['spell_id']}", rank)
                         if part)
    blocks = [
        {"kind": "page", "title": f"{name} — Notthott", "heading": name,
         "subhead": subhead},
        _search_block(""),
    ]
    description = " ".join((spell.get("description") or "").split())
    if description:
        text, gaps, filled = _spell_text(description, spell, effects,
                                         document.get("references") or {})
        if gaps:
            # The description field exists on this page either way: rendered
            # when every construct the template asks for is a row this page
            # holds, and withheld by name when it is not — never a bare
            # notice that leaves the field itself missing.
            blocks.append({"kind": "prose", "title": "What it does",
                           "text": "Template withheld. "
                                   + _spell_template_notice(gaps)})
        else:
            blocks.append({"kind": "prose", "title": "What it does",
                           "text": text})
            if filled:
                blocks.append({"kind": "notice", "text": SPELL_TEMPLATE_NOTE})
    blocks.append(_spell_facts(spell))
    if effects:
        columns, rows = _spell_effect_table(effects)
        blocks.append({"kind": "section", "title": f"Effects ({len(effects)})",
                       "columns": columns, "rows": rows})
    else:
        blocks.append({"kind": "notice",
                       "text": "This spell records no effects in this database."})
    if grants is None:
        blocks.append({"kind": "notice", "text": (
            "The knowledge base has no item-set table, so whether an item set "
            "grants this spell is unverified.")})
    elif grants:
        distinct_grants = _deduped_grants(grants)
        blocks.append({"kind": "section",
                       "title": f"Granted by item sets ({len(distinct_grants)})",
                       "columns": ["Item set", "Pieces worn"],
                       "rows": _spell_grant_rows(grants)})
    else:
        blocks.append({"kind": "notice", "text": (
            "No item set in this database names this spell as a bonus.")})
    blocks.append(_spell_footer(document))
    return blocks


TIMELINE_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
                   "August", "September", "October", "November", "December")
# What a table's rows are called in a sentence, and how one row is named. The
# page's sentences are templates over the ledger's counts: `40 items renamed` is
# arithmetic, and the noun it is arithmetic over lives here, once.
TIMELINE_TABLES = {
    "Item": {"noun": "Item rows", "row": "item", "route": "/item/{id}"},
    "ItemSparse": {"noun": "items", "row": "item", "route": "/item/{id}"},
    "QuestXP": {"noun": "quest XP rows", "row": "QuestXP row", "route": None},
    "SpellEffect": {"noun": "spell effects", "row": "SpellEffect row", "route": None},
    "SpellName": {"noun": "spells", "row": "spell", "route": None},
    "SpellReagents": {"noun": "reagent rows", "row": "SpellReagents row", "route": None},
}
TIMELINE_LEDE_PARTS = 5
TIMELINE_NODE_MARKS = ("measured here", "reported by", "no data")
# The player-facing grouping of a build's diff. Each table appears once, under
# the one heading a player would look for; nothing is summed across tables
# because two tables can carry the same entity, and a count that double-counts
# is not arithmetic, it is a wrong sentence.
TIMELINE_PATCH_NOTES = (
    ("items", "Items", (("ItemSparse", "item details"), ("Item", "base item records"))),
    ("spells", "Spells", (("SpellName", "spell names"),
                          ("SpellEffect", "spell effects"),
                          ("SpellReagents", "reagent rows"))),
    ("quests", "Quests", (("QuestXP", "quest XP"),)),
)


def _timeline_date(iso):
    """`2026-12-04` -> `4 December 2026`, from the string the export wrote.

    No `datetime`, no locale, no clock: the month names are a fixed tuple so the
    same ledger prints the same sentence on every host.
    """
    if not iso:
        return None
    try:
        year, month, day = str(iso).split("-")
        return f"{int(day)} {TIMELINE_MONTHS[int(month) - 1]} {int(year)}"
    except (ValueError, IndexError):
        return str(iso)


def _timeline_when(kind, version, build_id, stamp):
    bits = [kind]
    if version:
        bits.append(version)
    bits.append(f"build {build_id}" if build_id else "no client build")
    bits.append(f"export fetched {_timeline_date(stamp)}" if stamp
                else "export carries no date")
    return " · ".join(bits)


def _timeline_lede(tables, baseline, diff_from):
    """The one-line event summary, a fixed vocabulary over the diff's counts."""
    if baseline:
        return ("Baseline: the first export this tree holds. Nothing here is a "
                "change — it is the state the next diff is measured from.")
    buckets = {"renamed": [], "changed": [], "added": [], "removed": []}
    for table in tables:
        facts = TIMELINE_TABLES.get(table["table"], {"noun": table["table"]})
        noun = facts["noun"]
        counts = table["counts"]
        renamed = int(table.get("renamed") or 0)
        if renamed:
            buckets["renamed"].append(f"{renamed:,} {noun} renamed")
        changed = counts["changed"] - renamed
        if changed:
            buckets["changed"].append(f"{changed:,} {noun} changed")
        if counts["added"]:
            buckets["added"].append(f"{counts['added']:,} {noun} added")
        if counts["removed"]:
            buckets["removed"].append(f"{counts['removed']:,} {noun} removed")
    parts = [part for kind in ("renamed", "changed", "added", "removed")
             for part in buckets[kind]]
    if not parts:
        return ("No row in the compared tables moved between "
                f"{diff_from} and this build.")
    more = len(parts) - TIMELINE_LEDE_PARTS
    if more > 0:
        parts = parts[:TIMELINE_LEDE_PARTS] + [f"plus {more} more count(s) below"]
    return "; ".join(parts) + "."


def _timeline_cap_line(table, diff_from, build):
    """How many rows of each kind are drawn, out of how many, against which cap."""
    cap = (table.get("cap") or {}).get("per_kind", 0)
    bits = []
    for kind in ("changed", "removed", "added"):
        total = table["counts"][kind]
        if not total:
            continue
        shown = table["listed"].get(kind, 0)
        bits.append(f"{total:,} {kind}" if shown == total
                    else f"{shown} of {total:,} {kind}")
    if not bits:
        return (f"No row in {table['table']} differs between {diff_from} and "
                f"{build}; that is a result, not a missing comparison.")
    line = "row diff: " + ", ".join(bits)
    if any(table["listed"].get(kind, 0) < table["counts"][kind]
           for kind in ("changed", "removed", "added")):
        line += f" (the cap is {cap} rows per kind per table)"
    return line + "."


def _timeline_row(table_name, row, build, diff_from, served):
    """One listed change as the page draws it: a line, and its own card.

    `served` holds the ids this site answers an item page for. A row whose id is
    not in it is drawn as text carrying the reason: `removed` when the build no
    longer has the row, `not-served` when the site's own database has no page
    for it. A link is a promise the page keeps by asking first.
    """
    facts = TIMELINE_TABLES.get(table_name, {"row": table_name, "route": None})
    href = facts["route"].format(id=row["id"]) if facts.get("route") else None
    dead = None
    if href is not None and int(row["id"]) not in served:
        dead = "removed" if row["kind"] == "removed" else "not-served"
        href = None
    entry = {
        "kind": row["kind"],
        "id": row["id"],
        "what": f"{facts['row']} {row['id']}",
        "href": href,
        "dead": dead,
        "table": table_name,
        "build": build,
        "diff_from": diff_from,
        "label": row.get("label") or "",
        "source": f"{table_name}, build {build}",
    }
    if row["kind"] == "changed":
        columns = row.get("columns") or []
        delta = row.get("delta") or {}
        entry["columns"] = [{"column": column,
                             "before": (delta.get(column) or ["", ""])[0],
                             "after": (delta.get(column) or ["", ""])[1]}
                            for column in columns]
        entry["columns_moved"] = int(row.get("columns_moved") or len(columns))
        if columns == ["Display_lang"]:
            entry["before"], entry["after"] = delta["Display_lang"][0], delta["Display_lang"][1]
            entry["rename"] = True
            entry["summary"] = f"renamed: {delta['Display_lang'][0]} → {delta['Display_lang'][1]}"
            entry["title"] = f"{entry['what']} · renamed"
        else:
            first = columns[0] if columns else None
            before, after = (delta.get(first) or ["", ""])[:2] if first else ("", "")
            entry["before"], entry["after"] = before, after
            extra = len(columns) - 1
            entry["summary"] = (f"{first}: {before} → {after}"
                               + (f" (+{extra} more column{'s' if extra != 1 else ''})"
                                  if extra > 0 else ""))
            entry["title"] = f"{entry['what']} · {entry['columns_moved']} column(s) changed"
    elif row["kind"] == "added":
        entry["summary"] = f"added in this build: {row.get('label') or entry['what']}"
        entry["title"] = f"{entry['what']} · added"
    else:
        entry["summary"] = f"removed in this build: {row.get('label') or entry['what']}"
        entry["title"] = f"{entry['what']} · removed"
    return entry


def _timeline_groups(ledger, served):
    build, diff_from = ledger["build"], ledger.get("diff_from")
    groups = []
    for table in ledger["tables"]:
        groups.append({
            "table": table["table"],
            "cap_line": _timeline_cap_line(table, diff_from, build),
            "columns_added": table.get("columns_added") or [],
            "columns_removed": table.get("columns_removed") or [],
            "rows": [_timeline_row(table["table"], row, build, diff_from, served)
                     for row in table["rows"]],
        })
    return groups


def _timeline_patch_line(table, noun, diff_from, build):
    """One table's movement as a sentence a player can read.

    The verbs are fixed and the numbers are the ledger's own: renamed is taken
    out of changed so the same row is not counted twice, exactly as the lede
    does. A table that did not move says so instead of disappearing.
    """
    counts = table["counts"]
    renamed = int(table.get("renamed") or 0)
    bits = []
    if renamed:
        bits.append(f"{renamed:,} renamed")
    changed = counts["changed"] - renamed
    if changed:
        bits.append(f"{changed:,} changed")
    if counts["added"]:
        bits.append(f"{counts['added']:,} added")
    if counts["removed"]:
        bits.append(f"{counts['removed']:,} removed")
    if not bits:
        return (f"Nothing in {noun} differs between {diff_from} and "
                f"{build}; that is a result, not a missing comparison.")
    return f"{noun}: " + "; ".join(bits) + "."


def _timeline_patch_notes(ledger):
    """The diff grouped by what a player would notice, not by table name."""
    by_table = {table["table"]: table for table in ledger.get("tables") or []}
    notes = []
    for key, title, tables in TIMELINE_PATCH_NOTES:
        lines = []
        for name, noun in tables:
            table = by_table.get(name)
            if table is not None:
                lines.append(_timeline_patch_line(table, noun,
                                                  ledger.get("diff_from"),
                                                  ledger["build"]))
        if lines:
            notes.append({"key": key, "title": title, "lines": lines})
    return notes


def _timeline_build_node(ledger, latest, served):
    # A build id is not a version. The ledger's `version` is derived from the
    # build and recorded beside it; when a ledger carries none, the version slot
    # says so instead of lending the build id the version's authority.
    version = ledger.get("version")
    node = {
        "id": "build-" + ledger["build"].replace(".", "-"),
        "kind": "patch",
        "version": version,
        "build": ledger["build"],
        "build_id": str(ledger.get("build_id") or ""),
        "stamp": _timeline_date(ledger.get("stamp")),
        "stamp_iso": ledger.get("stamp"),
        "headline": version or f"build {ledger['build']}",
        "tagline": "newest build this tree can read" if ledger is latest else "",
        "lede": _timeline_lede(ledger.get("tables") or [], ledger.get("baseline"),
                               ledger.get("diff_from")),
        "patch_notes": ([] if ledger.get("baseline")
                        else _timeline_patch_notes(ledger)),
        "baseline": bool(ledger.get("baseline")),
        "diff_from": ledger.get("diff_from"),
        "aggregates": [{"table": table["table"],
                        "added": table["counts"]["added"],
                        "removed": table["counts"]["removed"],
                        "changed": table["counts"]["changed"]}
                       for table in ledger.get("tables") or []],
        "groups": (_timeline_groups(ledger, served)
                   if ledger.get("tables") else []),
        "notes": ledger.get("notes") or [],
        "href": None,
    }
    if version is None:
        node["nulls"] = {"version": "no_data"}
        node["when"] = _timeline_when("patch", _absent(node, "version"),
                                      str(ledger.get("build_id") or ""),
                                      ledger.get("stamp"))
    else:
        node["when"] = _timeline_when("patch", version,
                                      str(ledger.get("build_id") or ""),
                                      ledger.get("stamp"))
    return node


def _timeline_hotfix_node(node):
    changes = node.get("changes") or []
    label = node.get("title") or (f"{len(changes)} server-side change"
                                 + ("s" if len(changes) != 1 else ""))
    when = _timeline_when("hotfix", "", node.get("build") or "", node.get("stamp"))
    return {
        "id": "hotfix-" + str(node.get("id")),
        "kind": "hotfix",
        "version": "",
        "build": node.get("build") or "",
        "build_id": "",
        "stamp": _timeline_date(node.get("stamp")),
        "stamp_iso": node.get("stamp"),
        "when": when,
        "headline": label,
        "tagline": "server override, no client build",
        "lede": " ".join(node.get("notes") or []) or
                ("The server overrode its own shipped table; the client build "
                 "did not move."),
        "baseline": False,
        "diff_from": None,
        "aggregates": [],
        "groups": [],
        "notes": node.get("notes") or [],
        "changes": changes,
        "source": node.get("source"),
        "href": None,
    }


def _timeline_prehistory_node(node):
    # The ledger's mark `no data` is a classification, so the page words it with
    # the site's one absence phrase rather than printing the ledger's shorthand.
    mark = node.get("mark") or "no data"
    if mark == "no data":
        mark = absence.phrase("no_data")
    return {
        "id": "pre-" + str(node.get("id")),
        "kind": "prehistory",
        "version": node.get("version") or "",
        "build": node.get("build") or "",
        "build_id": "",
        "stamp": _timeline_date(node.get("date")),
        "stamp_iso": node.get("date"),
        "when": " · ".join(bit for bit in ("before the first export",
                                           _timeline_date(node.get("date")),
                                           node.get("version") or "") if bit),
        "headline": node.get("label") or node.get("version") or "unrecorded build",
        "tagline": "",
        "lede": node.get("text") or "",
        "mark": mark,
        "reason": node.get("reason") or "",
        "measured": node.get("measured") or "",
        "source": node.get("source") or "",
        "baseline": False,
        "diff_from": None,
        "aggregates": [],
        "groups": [],
        "notes": [],
        "href": node.get("href"),
    }


# The design this page took, credited where the attribution ledger says it is
# credited: the timeline's own footer. No script, no external asset — a link.
TIMELINE_CREDITS = (
    ("Timeline design after the StarCraft II balance timeline ", "https://p.migdal.pl/sc2-balance-timeline/"),
    ("its scroll source ", "https://github.com/stared/sc2-balance-timeline"),
    ("Dota 2 patch tracker ", "https://dota2protracker.com"),
    ("Baldur's Gate 3 patch timeline ", "https://gamewatcher.com/baldurs-gate-3-patch-notes-timeline"),
    ("Project 1999 patch history ", "http://wiki.project1999.com/Patch_history"),
    ("Scrollama ", "https://github.com/russellsamora/scrollama"),
    ("The Pudding ", "https://pudding.cool"),
)


def _timeline_footer(document):
    lines = ["Ledgers are computed from per-build client exports; each ledger's "
             "source names its URL and the sha256 of every table it read."]
    for text, href in TIMELINE_CREDITS:
        lines.append({"text": text.strip(), "href": href})
    return _footer_block(lines)


def _timeline_server(document):
    """The server layer: the world dump's dated update log, mapped for the page.

    The document is `wow-timeline`'s projection of the dump's own `updates`
    table. This function adds no fact: every number is a count in the
    projection, and every sentence is a template over those counts.
    """
    server = document or {}
    if not server.get("available"):
        return {"available": False,
                "note": server.get("note") or "No server update log is committed."}
    source = server.get("source") or {}
    counts = server.get("counts") or {}
    groups = server.get("groups") or []
    other = server.get("uncategorized") or {}
    labels = {group["key"]: group["label"] for group in groups}
    labels["other"] = "no subject in the file name"
    total = int(counts.get("updates") or 0)
    released = int(counts.get("released") or 0)
    named = sum(int(group.get("released") or 0) for group in groups)
    other_released = int(other.get("released") or 0)
    first, last = (server.get("range") or {}).get("updates") or [None, None]
    rfirst, _rlast = (server.get("range") or {}).get("released") or [None, None]
    if first and last:
        lede = (f"The pinned world dump records {total:,} applied server updates "
                f"from {_timeline_date(first)} to {_timeline_date(last)}; "
                f"{released:,} of them are released updates since {_timeline_date(rfirst)}."
                if released else
                f"The pinned world dump records {total:,} applied server updates "
                f"from {_timeline_date(first)} to {_timeline_date(last)}; "
                "none of them is a released update.")
    else:
        lede = f"The pinned world dump records {total:,} applied server updates."
    if released:
        lede += (f" {named:,} name a player-facing subject and "
                 f"{other_released:,} carry only a generic file name.")
    rows = [{"label": group["label"], "released": int(group.get("released") or 0),
             "updates": int(group.get("updates") or 0)}
            for group in groups if int(group.get("updates") or 0)]
    if other.get("updates"):
        rows.append({"label": labels["other"],
                     "released": other_released,
                     "updates": int(other.get("updates") or 0)})
    recent = [{"date": row.get("date"), "name": row.get("name"),
               "label": labels.get(row.get("group"), row.get("group"))}
              for row in server.get("recent") or []]
    days = len(server.get("days") or [])
    if released and days:
        lede += (f" The released updates land on {days} date"
                 + ("s" if days != 1 else "") + ".")
    source_line = (
        f"{absence.text_of(source.get('dump'))}, "
        f"{absence.labelled('size', source.get('bytes') or None, lambda v: f'{int(v):,} bytes', text=absence.TIMELINE_SIZE_UNWRITTEN)}, "
        f"{absence.labelled('sha256', source.get('sha256'), lambda v: f'sha256 {v}', text=absence.TIMELINE_DIGEST_UNTAKEN)}. "
        f"{source.get('db_version') or absence.phrase('not_recorded')}, "
        f"core {source.get('core_revision') or absence.phrase('not_recorded')}, "
        f"dumped " + (_timeline_date(source.get("dumped"))
                     or "at a time " + absence.phrase("not_recorded")) + "."
    )
    return {"available": True, "title": "Server patch log", "lede": lede,
            "rows": rows, "recent": recent, "source_line": source_line,
            "notes": server.get("notes") or []}


def timeline_page(document):
    """The patch timeline: builds, hotfixes and pre-history on one spine.

    The document is `wow-timeline`'s committed dataset. This function only maps
    it: which node sits where, what a node's sentence says, and which row of a
    diff links to a page. The renderer draws it, and the enhancement script may
    dim and reveal — never add a row.
    """
    builds = list(document.get("builds") or [])
    hotfixes = (document.get("hotfixes") or {}).get("nodes") or []
    hotfix_note = (document.get("hotfixes") or {}).get("note") or ""
    prehistory = list(document.get("prehistory") or [])

    # The route asks the served database which item pages exist and hands the
    # ids here; a row outside the set is drawn as text with the reason, so the
    # page links only pages this site answers.
    served = frozenset(document.get("_item_pages") or ())
    nodes = [_timeline_prehistory_node(node) for node in prehistory]
    latest = builds[-1] if builds else None
    placed = set()
    for ledger in builds:
        nodes.append(_timeline_build_node(ledger, latest, served))
        for node in hotfixes:
            if node.get("build") == ledger["build"]:
                nodes.append(_timeline_hotfix_node(node))
                placed.add(str(node.get("id")))
    if not builds:
        for node in hotfixes:
            nodes.append(_timeline_hotfix_node(node))
            placed.add(str(node.get("id")))
    for node in hotfixes:
        if str(node.get("id")) not in placed:
            nodes.append(_timeline_hotfix_node(node))

    readout = {"version": latest.get("version") if latest else "",
               "build": str(latest.get("build_id") or "") if latest else "",
               "stamp": _timeline_date(latest.get("stamp")) if latest else ""}
    blocks = [{
        "kind": "page",
        "title": "Patch timeline — Notthott",
        "heading": "Patch timeline",
        "subhead": ("Every client build this tree holds a ledger for, what moved "
                    "between it and the one before it, and what the server "
                    "overrode afterwards. No sentence here was written by a model; "
                    "each is a template over the diff's own counts."),
        "scripts": ["/static/timeline.js"],
    }, {
        "kind": "timeline",
        "nodes": nodes,
        "readout": readout,
        "hotfix_note": hotfix_note,
        "hotfix_snapshots": int((document.get("hotfixes") or {}).get("snapshots") or 0),
        "server": _timeline_server(document.get("server") or {}),
        "prehistory_note": ("No node before the first export is recorded yet."
                            if not prehistory else ""),
        "empty": "" if nodes else ("No ledger is committed yet, so there is nothing "
                                   "on the spine. The module builds one from two "
                                   "exports; until then this page is empty on purpose."),
    }, _timeline_footer(document)]
    return blocks


# ------------------------------------------------------------ roadmap
#
# The roadmap has two committed halves. The editorial one — the theme order, each
# theme's outcome, and what is not being done — is `docs/roadmap.md`. The state
# one is `wow-site/data/roadmap.json`, generated from that doc, the capability
# matrix and the board by `testing/roadmap_snapshot.py`. This page draws both and
# holds no list of its own: an item comes from the snapshot, its words are the
# matrix cell the snapshot copied, and an item naming a theme the doc does not
# carry is not drawn under an invented heading.
#
# The doc is read by its own small reader rather than by importing the gate's:
# a page that imports the code auditing it proves nothing, `testing/` is not on
# this module's import path, and `testing/roadmap_gate.py` reads the same grammar
# independently precisely so the two can disagree.

ROADMAP_THEME_LINE = re.compile(r"^## Theme: (?P<key>\S+) \u2014 (?P<title>.+)$")
ROADMAP_NOT_DOING = "## Not doing"
ROADMAP_DASH = " \u2014 "
ROADMAP_STATES = ("shipped", "building", "next", "considering", "shelved")
# The modules whose screens answer from a pinned auction book rather than from
# the tree. `/roadmap` names such a route and its condition instead of linking
# it: the static page cannot promise a fresh book, and a link that answers 409
# is a promise the page breaks on the click.
ROADMAP_NO_ROUTE = "\u2014"
ROADMAP_MARKET_MODULES = frozenset({"wow-auction"})
ROADMAP_MARKET_CONDITION = "answers from a pinned auction snapshot"
ROADMAP_MISSING_DOC = (
    "The roadmap document (docs/roadmap.md) is not committed in this tree, so "
    "there are no themes or outcomes to draw. The committed snapshot holds the "
    "items, but a list without the document that orders it is not a roadmap, so "
    "this page draws neither rather than guessing the order.")
ROADMAP_FOOTER = (
    "The themes, their order and the reasons under Not doing are docs/roadmap.md; "
    "each item's words are its capability-matrix cell, and its state is the "
    "committed snapshot built from the matrix and the board.",
    "No date, no percentage and no countdown: the order here is editorial, and a "
    "date on a static page is a promise nothing in this tree keeps.",
)


def roadmap_document(text):
    """(intro paragraphs, themes, not-doing) read from `docs/roadmap.md`.

    Raises ValueError naming the line when the document is not the shape its own
    contract fixes, so the page can say what is wrong with it instead of drawing
    the half that parsed. The capability bullets are not returned: the page takes
    its items from the snapshot, which is the doc's bullets joined to the matrix
    and the board, so reading them here would be a second list.
    """
    intro, themes, not_doing = [], [], []
    paragraphs: list[str] = []
    current: dict | str | None = None   # the theme being filled, "not-doing", or None
    in_capabilities = False

    def flush():
        nonlocal paragraphs
        body = " ".join(part.strip() for part in paragraphs).strip()
        paragraphs = []
        if not body:
            return
        if isinstance(current, dict):
            current["paragraphs"].append(body)
        elif current is None:
            intro.append(body)

    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("## "):
            in_capabilities = False
            flush()
            if stripped == ROADMAP_NOT_DOING:
                current = "not-doing"
                continue
            match = ROADMAP_THEME_LINE.match(stripped)
            if match is None:
                raise ValueError(f"line {number}: {stripped!r} is neither a theme "
                                 "heading nor Not doing")
            current = {"key": match.group("key"),
                       "title": match.group("title").strip(),
                       "paragraphs": [], "bullets": []}
            themes.append(current)
            continue
        if stripped == "Capabilities:":
            if not isinstance(current, dict):
                raise ValueError(f"line {number}: 'Capabilities:' outside a theme")
            in_capabilities = True
            flush()
            continue
        if stripped.startswith("- "):
            entry = stripped[2:].strip()
            if in_capabilities:
                if not isinstance(current, dict):
                    raise ValueError(f"line {number}: a capability bullet outside a theme")
                if not entry:
                    raise ValueError(f"line {number}: an empty capability bullet")
                current["bullets"].append(entry)
            elif current == "not-doing":
                name, separator, reason = entry.partition(ROADMAP_DASH)
                if not separator or not name.strip() or not reason.strip():
                    raise ValueError(f"line {number}: {stripped!r} is not "
                                     "'<what is not being done> \u2014 <reason>'")
                not_doing.append({"name": name.strip(), "reason": reason.strip()})
            continue
        if not stripped:
            flush()
            continue
        if in_capabilities or stripped.startswith("# "):
            continue
        paragraphs.append(stripped)
    flush()
    if not themes:
        raise ValueError("the document names no theme")
    return intro, themes, not_doing


def _roadmap_modules():
    """capability -> module, from the matrix the page's items come from.

    Read at request time like `/gaps` reads its `not-yet` rows, so the page
    cannot disagree with the matrix about which module serves a capability.
    """
    try:
        text = CAPABILITIES.read_text(encoding="utf-8")
    except OSError:
        return {}
    return {cells[0]: cells[1] for cells in _matrix_rows(text)
            if len(cells) == len(MATRIX_HEADER)}


def _roadmap_link(state, route, module):
    """(href, condition) for one item: a link only when the tree can serve it.

    A route template is not a page, the em dash is the matrix saying there is no
    route, and a market screen answers only from a pinned auction book. Each is
    drawn as text; a market route also names its condition. Everything else is
    a link the page can keep.
    """
    if not isinstance(route, str) or not route:
        return None, None
    if state != "shipped" or route == ROADMAP_NO_ROUTE:
        return None, None
    if "{" in route or "}" in route:
        return None, None
    if module in ROADMAP_MARKET_MODULES:
        return None, ROADMAP_MARKET_CONDITION
    return route, None


def roadmap_page(document):
    """`/roadmap`: the doc's themes and order, each item in its public state.

    The document holds the snapshot and the doc's own text; this function joins
    them and nothing else. A state is one of five words, a shipped item carries
    the matrix's route cell byte for byte (a template stays a template), and the
    snapshot's card id is never drawn: the page shows the visitor's words.
    """
    document = document or {}
    snapshot = document.get("snapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    items = [item for item in snapshot.get("items") or [] if isinstance(item, dict)]
    blocks: list[dict] = [{"kind": "page", "title": "Roadmap \u2014 Notthott",
                           "heading": "Roadmap"}]
    text = document.get("doc")
    if not isinstance(text, str) or not text.strip():
        blocks.append({"kind": "notice", "text": ROADMAP_MISSING_DOC})
        blocks.append(_footer_block(ROADMAP_FOOTER))
        return blocks
    try:
        intro, themes, not_doing = roadmap_document(text)
    except ValueError as error:
        blocks.append({"kind": "notice",
                       "text": f"The roadmap document does not parse ({error}), so "
                               "this page draws no themes rather than half of them."})
        blocks.append(_footer_block(ROADMAP_FOOTER))
        return blocks
    blocks.extend({"kind": "prose", "text": paragraph} for paragraph in intro)
    keys = {theme["key"] for theme in themes}
    placed: dict[str, list[dict]] = {}
    unplaced = 0
    modules = _roadmap_modules()
    for item in items:
        theme = item.get("theme")
        if not isinstance(theme, str) or theme not in keys:
            unplaced += 1
            continue
        capability = str(item.get("capability") or "")
        state = str(item.get("state") or "")
        route = item.get("route")
        href, condition = _roadmap_link(state, route, modules.get(capability))
        placed.setdefault(theme, []).append({
            "capability": capability,
            "state": state,
            "route": route,
            "href": href,
            "condition": condition,
            "note": item.get("note"),
        })
    for theme in themes:
        theme["items"] = placed.get(theme["key"], [])
    blocks.append({"kind": "roadmap", "themes": themes,
                   "not_doing_title": "Not doing", "not_doing": not_doing})
    if unplaced:
        blocks.append({"kind": "notice",
                       "text": "Some committed items name a theme the roadmap "
                               "document does not carry, so they are not drawn "
                               "here; the roadmap gate names them."})
    blocks.append(_footer_block(ROADMAP_FOOTER))
    return blocks


def _talent_display(talent):
    """The one number the row shows, with the tier that produced it.

    A score prints per point; a client value prints the magnitude the client
    stores and says it is a fact. Both carry a tier string, and the page never
    shows a number without one.
    """
    score = talent.get("score")
    if score:
        sign = "+" if score["per_point"] >= 0 else ""
        return {
            "value": f"{sign}{score['per_point']:g} {score['unit']} per point, as stated",
            "outcome": score["outcome"],
            "tier": score["tier"],
            "basis": score["basis"],
            "kind": "score",
        }
    fact = talent.get("client_value")
    if fact:
        sign = "+" if fact["value"] >= 0 else ""
        where = " on rank 1's spell" if fact.get("note") else ""
        basis = f"{fact['note']}. {fact['basis']}" if fact.get("note") else fact["basis"]
        return {
            "value": f"{sign}{fact['value']:g} {fact['unit']}{where}",
            "outcome": fact["outcome"],
            "tier": fact["tier"],
            "basis": basis,
            "kind": "fact",
        }
    return {"value": "no client value", "outcome": "", "tier": "facts only",
            "basis": "", "kind": "fact"}


def talents_page(document):
    """The talent trees: facts, then a score where the client supplies scaling.

    The document belongs to `wow-talents`. This function adds the one thing that
    depends on the visitor's level — whether a talent has opened yet — and never
    changes a stored number. A tree's verdict and every score's tier come from
    the document, so the page cannot upgrade evidence by drawing it.
    """
    level = int(document.get("level") or 60)
    points = int(document.get("points") or 0)
    classes = document.get("classes") or []
    blocks = [{
        "kind": "page",
        "title": "Talents — Notthott",
        "heading": "Talents",
        "subhead": (f"Every talent in every tree, from the client at "
                    f"{document.get('build') or 'an unrecorded build'}. A score is "
                    f"printed only where the client carries the rank scaling; every "
                    f"number carries the tier that produced it."),
    }]
    if document.get("notice"):
        blocks.append({"kind": "notice", "text": document["notice"]})
    blocks.append({"kind": "prose", "title": f"Level {level}",
                   "text": (f"{points} talent point{'s' if points != 1 else ''} at level "
                            f"{level} — the client's own NumTalentsAtLevel table. A tree's "
                            f"tier opens after 5 points per tier, and a prerequisite "
                            f"talent's ranks count toward that. Reachability is arithmetic "
                            f"over the client's values, not a build suggestion.")})
    tier_text = "; ".join(
        f"{row['rank']}. {row['tier']}" + (" (used here)" if row.get("used_in_this_build") else "")
        for row in document.get("tiers") or [])
    blocks.append({"kind": "prose", "title": "What a score is worth",
                   "text": (f"Evidence tiers, highest first: {tier_text}. No combat "
                            f"sample, simulator run or parse backs a score here, which "
                            f"is why every score prints the fifth tier. A fact is the "
                            f"client's own stored value and is not a score. "
                            f"`facts only` marks a talent the client does not let this "
                            f"build score.")})
    classes_block = {"kind": "talents", "classes": []}
    for entry in classes:
        tabs = []
        for tab in entry.get("tabs") or []:
            rows = []
            for talent in tab.get("talents") or []:
                unlock = int(talent.get("unlock_points") or 0)
                rows.append({
                    "name": talent.get("name") or f"talent {talent.get('id')}",
                    "tier": talent.get("tier"),
                    "column": talent.get("column"),
                    "ranks": talent.get("ranks"),
                    "unlock": unlock,
                    "reachable": points >= unlock,
                    "description": talent.get("description") or "",
                    "rank_texts": talent.get("rank_texts") or [],
                    "display": _talent_display(talent),
                })
            tabs.append({"name": tab.get("name"), "verdict": tab.get("verdict"),
                         "rollup": tab.get("rollup") or [], "rows": rows})
        classes_block["classes"].append({"name": entry.get("name"), "tabs": tabs})
    blocks.append(classes_block)
    footer: list[object] = ["Talents read from the client's Talent, TalentTab, NumTalentsAtLevel, "
              "Spell and SpellEffect tables. The document is built by "
              "`wow-talents/build.py`; this page maps it and never recomputes it."]
    if document.get("class_index"):
        links = [name for name in document["class_index"]]
        footer.append({"text": "Classes: " + ", ".join(links),
                       "href": "/talents"})
    blocks.append(_footer_block(footer))
    return blocks


STATS_FOOTER = (
    "Every count is taken live from the read model's own tables, read-only, "
    "at the snapshot stamp above. Each figure links to its own result on this "
    "page's JSON census, which returns that figure's number; "
    "`testing/site_gates.py` (`stats-dashboard`) recomputes each figure from "
    "raw SQL independently and refuses a link whose result disagrees.",
    "A number with no recorded value is drawn as its own row — quality, "
    "item class and profession not recorded are counts of the absence, "
    "never folded into a neighbour.",
)


def _stats_key(row):
    """The stable key one figure is known by on its proving JSON surface.

    `kind` separates the five totals and keeps a distribution row from a
    same-named total; the label is the row the visitor reads. Both are values
    the document already carries, so a key cannot drift from the figure it
    names — no clock, no set iteration, one key per figure.
    """
    return f"{row.get('kind') or 'items'}/{row.get('label') or ''}"


def _stats_href(row):
    """The proving result for one figure: the page's own JSON census.

    A figure is a count of read-model rows, not a name search. The old
    `/search?q=<facet>` link was capped at 50 name matches (217 for "Armor")
    and said "50 results" beside a figure of 15,209 rows of
    `item_class='Armor'` — a receipt that could not demonstrate the number.
    This link names the figure in the `figure` query and resolves to `/stats`,
    whose `stats-proof` JSON surface returns that figure's own count. The gate
    recomputes the figure from raw SQL and refuses a link whose result differs.
    """
    return "/stats?figure=" + quote(_stats_key(row), safe="")


def _stats_section(title, rows):
    return {"kind": "section", "title": title,
            "columns": ["Figure", "Records"],
            "rows": [[{"text": row.get("label") or "",
                       "href": _stats_href(row)},
                      {"text": str(int(row.get("count") or 0))}]
                     for row in rows]}


def stats_page(document):
    """`/stats`: the read model's census, each figure linked to its own result.

    The document is counted by `server.stats_document` from the `r_*`
    tables at the snapshot `built_at` names; this function maps it and
    counts nothing. An empty model (every total zero, or a table absent)
    draws the totals at zero and one explicit 0-records notice at the
    stamp — never a placeholder, never an omission dressed as a page with
    nothing on it. The read model carries no `required_skill` column, so
    no per-skill figure is drawn, and the intro says so by name.

    Each figure's link is a `?figure=` query resolved on this same page,
    whose `stats-proof` JSON island returns that figure's count. The island
    is projected from the very rows the tables draw, so a visitor's link
    and the printed number cannot disagree; the gate recomputes every
    figure from raw SQL and refuses a link whose result differs.
    """
    document = document or {}
    built_at = str(document.get("built_at") or "").strip()
    stamp = built_at or "unrecorded"
    blocks: list[dict] = [{
        "kind": "page",
        "title": "Stats — Notthott",
        "heading": "Stats",
        "subhead": (f"Counts over the read model built {built_at}."
                    if built_at else
                    "Counts over the read model, whose snapshot stamp is "
                    "unrecorded."),
    }, {
        "kind": "prose",
        "text": ("Every figure below is counted from the same read-model "
                 "tables the search and detail pages read, at this "
                 "snapshot, and links to this page's JSON result for that "
                 "figure — a result that returns its number rather than a "
                 "50-capped name search. The read model records no "
                 "required_skill for items or sets, so this page draws no "
                 "per-skill count."),
    }]
    totals = document.get("totals") or []
    blocks.append(_stats_section("Records", totals))
    # The rows whose figures the proof surface returns: the totals always,
    # the facet sections only when the model is not empty (the same rows the
    # page draws). One pass, document order, no set iteration.
    figure_rows = list(totals)
    if document.get("empty"):
        notice = (f"0 records: this read model holds no items, quests, "
                  f"NPCs, spells or sets at snapshot {stamp}.")
        absent = document.get("absent") or []
        if absent:
            notice += f" Tables absent from the model: {', '.join(absent)}."
        blocks.append({"kind": "notice", "text": notice})
    else:
        for title, key in (("Item quality", "quality"),
                           ("Item classes", "item_classes"),
                           ("Coverage", "coverage"),
                           ("Sets by profession", "sets_by_profession")):
            rows = document.get(key) or []
            if rows:
                blocks.append(_stats_section(title, rows))
                figure_rows.extend(rows)
    figures = {}
    for row in figure_rows:
        figures[_stats_key(row)] = {
            "label": row.get("label") or "",
            "kind": row.get("kind") or "items",
            "facet": row.get("facet"),
            "count": int(row.get("count") or 0),
        }
    # A deterministic JSON data island: sorted keys and fixed separators give
    # the same bytes twice, and `<`/`>`/`&` are escaped as \\uXXXX so a
    # recorded label can never break out of the <script> element.
    proof_json = json.dumps({"built_at": built_at, "figures": figures},
                            sort_keys=True, separators=(",", ":"))
    proof_json = (proof_json.replace("<", "\\u003c")
                            .replace(">", "\\u003e")
                            .replace("&", "\\u0026"))
    blocks.append({"kind": "stats-proof", "json": proof_json})
    blocks.append(_footer_block(STATS_FOOTER))
    return blocks


def _pulse_run_label(stamp):
    """A column head short enough to fit: `12-06 03:00` from an ISO stamp."""
    text = str(stamp or "")
    if len(text) >= 16 and text[4] == "-" and text[10] in "T ":
        return f"{text[5:10]} {text[11:16]}"
    return text or "run"


PULSE_BLIND_SPOT = ("answered is not correct — this counts answers, and the "
                    "corpus of expected answers does not exist yet.")


def pulse_page(document):
    """`/pulse`: the loop's own record, drawn from one committed artefact.

    The document is `wow-site/data/loop.json`, written by `testing/loop_export.py`
    from the torture ledger, the scheduled runs and the board. This function
    maps it and nothing else: it opens no database and reads no clock, so the
    page is the same bytes for every visitor and a second render cannot differ.

    Two panels, one job each. The grid shows state — every question in the
    corpus, one column per run, and whether that run answered it. The labour
    panel shows the work — one line per defect class, from its sightings to the
    card, the fix and the verification the ledger records. The figures beside
    every encoding are the encoding: colour and shape are redundant here on
    purpose, and a reader who cannot see the colour loses nothing.
    """
    probes = document.get("probes") or {}
    rows = document.get("rows") or []
    runs = document.get("runs") or []
    sources = document.get("sources") or {}
    receipt = sources.get("last_receipt") or {}
    board = sources.get("board") or {}
    labour = document.get("labour") or {}

    expected = int(probes.get("expected") or len(rows))
    answered = int(probes.get("answered") or 0)
    rate = str(probes.get("answer_rate") or "")
    counts = {name: int(probes.get(name) or 0)
              for name in ("answered", "refused", "searched", "crashed")}

    # Families in the artefact's order (most answers first), rows inside a
    # family answered-first: the page answers "does this ever work" before
    # "what is its name", which is the order a reader asks the question.
    order = {entry.get("family"): position
             for position, entry in enumerate(document.get("families") or [])}
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("family") or "unknown"), []).append(row)
    groups = []
    for family in sorted(grouped, key=lambda name: (order.get(name, 999), name)):
        members = sorted(grouped[family],
                         key=lambda row: (0 if row.get("answered_runs") else 1,
                                          str(row.get("id"))))
        groups.append({
            "family": family,
            "probes": len(members),
            "answered": sum(1 for row in members if row.get("answered_runs")),
            "rows": [{
                "id": row.get("id"),
                "title": row.get("title") or "",
                "answered": int(row.get("answered_runs") or 0),
                "ever": bool(row.get("answered_runs")),
                "cells": [{"outcome": cell} for cell in row.get("cells") or []],
            } for row in members],
        })

    columns = [{"label": _pulse_run_label(run.get("run_at")),
                "stamp": run.get("run_at"),
                "answered": run.get("answered"),
                "ledger": run.get("source") == "ledger",
                "digest": bool(run.get("digest_recorded"))}
               for run in runs]
    ledger_columns = sum(1 for column in columns if column["ledger"])

    if receipt:
        receipt_line = (f"last receipt {receipt.get('run_at')} · "
                        f"canary {((receipt.get('canary') or {}).get('state'))} · "
                        f"{(receipt.get('outcomes') or {}).get('answered')}/"
                        f"{receipt.get('probes_expected')} answered")
    else:
        receipt_line = ("no receipt on this host — the loop has not run since "
                        "this artefact was built")

    honesty = (f"{board.get('done_cards')} done cards over "
               f"{board.get('attempts')} attempts — "
               f"{board.get('attempts_per_card')} attempts per card"
               + (f", as of {board['as_of']}" if board.get("as_of") else ""))

    defects = []
    for defect in document.get("defects") or []:
        track = set(defect.get("track") or [])
        segments = []
        for name, stamped, detail in (
                ("carded", defect.get("carded_at"), defect.get("card")),
                ("fixed", defect.get("fixed_at"),
                 (defect.get("fix") or {}).get("commit")),
                ("verified", defect.get("verified_at"), None)):
            segments.append({"name": name, "at": stamped or "",
                             "filled": bool(stamped),
                             "detail": str(detail or "")})
        defects.append({
            "key": defect.get("defect_key"),
            "state": defect.get("state"),
            "sightings": int(defect.get("sightings") or 0),
            "probes": len(defect.get("probe_keys") or []),
            "probe_keys": list(defect.get("probe_keys") or []),
            "ticks": [position in track for position in range(len(columns))],
            "segments": segments,
            "off_grid": int(defect.get("off_grid") or 0),
        })

    blocks: list[dict] = [{
        "kind": "page",
        "title": "Pulse — the loop's own record",
        "heading": "Pulse",
        "subhead": ("What the question corpus asked, what the loop answered, "
                    "and the work standing behind each defect class. One "
                    "generated artefact, one grid, no live query."),
    }, {
        "kind": "pulse",
        "generated_at": document.get("generated_at") or "",
        "digest": str(document.get("sha256") or ""),
        "receipt_line": receipt_line,
        "grid": {
            "expected": expected,
            "answered": answered,
            "rate": rate,
            "counts": counts,
            "columns": columns,
            "groups": groups,
            "runs": len(columns),
            "ledger_columns": ledger_columns,
        },
        "honesty": honesty,
        "blind_spot": PULSE_BLIND_SPOT,
        "labour": {
            "classes": int(labour.get("classes") or 0),
            "sightings": int(labour.get("sightings") or 0),
            "carded": int(labour.get("carded") or 0),
            "fixed": int(labour.get("fixed") or 0),
            "verified": int(labour.get("verified") or 0),
            "defects": defects,
            "runs": len(columns),
        },
    }]
    blocks.append(_footer_block([
        "Generated by `testing/loop_export.py` from the torture ledger, the "
        "scheduled runs' own files and the board, read once; the page reads the "
        "committed artefact and never the database.",
        f"`python3 testing/loop_export.py --verify` refuses an artefact whose "
        f"counts have moved from its sources.",
    ]))
    return blocks


SCHEMAS = {
    "pulse-page": pulse_page,
    "search-results": search_results,
    "item-page": item_page,
    "item-tooltip": item_tooltip,
    "quest-page": quest_page,
    "npc-page": npc_page,
    "npc-map-page": npc_map_page,
    "set-page": set_page,
    "spell-page": spell_page,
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
    "wow-auction-professions/1": auction_professions_page,
    "ask-menu": ask_menu,
    "chat-page": chat_page,
    "addon-install": addon_install,
    "how-page": how_page,
    "prove-page": prove_page,
    "gaps-page": gaps_page,
    "thanks-page": thanks_page,
    "about-page": about_page,
    "timeline-page": timeline_page,
    "roadmap-page": roadmap_page,
    "stats-dashboard/1": stats_page,
    "talents-page": talents_page,
    "not-found": not_found,
    "unavailable": unavailable,
}


def blocks(schema_id, document):
    """Map a document to blocks; an unknown schema id is an error, not a dump.

    The mapping is the handler's; the provenance layer is this function's. One
    pass attaches a source chip to every block that carries a number and the
    projected receipt to the footer, so no renderer and no page builder has to
    remember the promise in `docs/data-precedence.md` rule 5.
    """
    handler = SCHEMAS.get(schema_id)
    if handler is None:
        _unknown_schema(schema_id)
    return _annotate(schema_id, document, handler(document))
