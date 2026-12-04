"""comments.py — the Moonbrook Archive: comments from players who do not exist.

This is the one generated surface on the site, and it is fenced off from every
answer. The generator seeds on ``(page_kind, page_id, comment_index)`` only:
no clock, no ``random``, no database recency and no request state. The same page
therefore renders the same commenters and the same words byte for byte, and a
rebuild of the read model cannot move the block as long as the facts it cites
still exist.

The cast and the templates are data files under ``data/comments/``. A template
declares the page facts it needs (``requires``); a page that lacks one of them
never selects that template. That is what keeps the content referential without
letting a missing fact turn into an invention: a comment may say "dropped on my
second Brontus kill" only because the page already names Brontus.

Nothing here is read by ``ask.py``, ``view.py`` or an answer renderer. The page
appends the block below the answer (``server._with_comments``), and the tooltip
and every plan are rendered from their own documents and never see it.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data" / "comments"
REALM = "Moonbrook"
# The archive's own "now": a fixed instant, so "2 hours ago" is an offset from a
# stable anchor rather than from the server's clock. It is the date the mockup's
# banner names, 14 June 2007.
ANCHOR = "2007-06-14T18:00:00Z"
ANCHOR_LABEL = "14 June 2007"
MIN_COMMENTS = 3
MAX_COMMENTS = 6
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
# Facts the generator supplies for every comment, so a template may cite them
# without the page having to carry them.
_UNIVERSAL = {"level"}
# Fixed age ladder, in minutes. Deterministic jitter is added from the seed so
# two comments do not share a timestamp on the same page.
_AGES = (37, 245, 1500, 3000, 9000, 16000, 30000, 60000)


def _number(*parts):
    """A stable non-negative integer for the given seed parts."""
    text = ":".join(str(part) for part in parts)
    digest = hashlib.sha256(("moonbrook:" + text).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _load(name):
    path = DATA_DIR / name
    return json.loads(path.read_text(encoding="utf-8"))


def cast():
    """The recurring cast, every member from the one realm that does not exist."""
    return _load("cast.json")["members"]


def templates(page_kind):
    """The templates for one page kind, validated against their own requires."""
    data = _load(page_kind + ".json")
    for entry in data["templates"]:
        unknown = (set(_PLACEHOLDER.findall(entry["text"]))
                   - set(entry["requires"]) - _UNIVERSAL)
        if unknown:
            raise ValueError(
                f"comment template {entry['id']!r} uses undeclared fact(s) "
                f"{sorted(unknown)}")
    return data["templates"]


def _shuffled(members, kind, page_id):
    """A stable cast order for one page: Fisher-Yates over seed-derived picks."""
    order = list(range(len(members)))
    for position in range(len(order) - 1, 0, -1):
        choice = _number(kind, page_id, "cast", position) % (position + 1)
        order[position], order[choice] = order[choice], order[position]
    return [members[index] for index in order]


def _level(member, floor):
    """The commenter's level, never below what the page itself requires."""
    level = int(member.get("level") or 60)
    if floor:
        level = max(level, int(floor))
    return min(level, 60)


def _age_label(minutes):
    if minutes < 60:
        return "1 minute ago" if minutes == 1 else f"{minutes} minutes ago"
    hours = minutes // 60
    if hours < 24:
        return "1 hour ago" if hours == 1 else f"{hours} hours ago"
    days = hours // 24
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    if days < 30:
        weeks = days // 7
        return "1 week ago" if weeks == 1 else f"{weeks} weeks ago"
    months = days // 30
    return "1 month ago" if months == 1 else f"{months} months ago"


def _score(kind, page_id, index):
    return 2 + _number(kind, page_id, "score", index) % 55


def _initial(name):
    return (name or "?")[:1].upper()


def _ink(colour):
    """Readable initial colour for a class disc: dark on light, white on dark."""
    value = colour.lstrip("#")
    red, green, blue = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return "#101010" if (red * 299 + green * 587 + blue * 114) / 1000 > 150 else "#ffffff"


def _fill(template, facts):
    return template.format(**facts)


def _body(kind, page_id, index, facts, eligible):
    """One comment's text: a stable template order, then cycle by index.

    Ordering the eligible templates by a per-page hash and stepping through it
    means two comments on one page do not repeat a template until every eligible
    one has been used.
    """
    order = sorted(
        range(len(eligible)),
        key=lambda position: _number(kind, page_id, "template", position))
    entry = eligible[order[index % len(order)]]
    return _fill(entry["text"], facts)


def _count(kind, page_id):
    return MIN_COMMENTS + _number(kind, page_id, "count") % (
        MAX_COMMENTS - MIN_COMMENTS + 1)


def block(page_kind, page_id, facts, floor=None):
    """The comments block for one page, or None when no template can apply.

    ``facts`` holds the page's own vocabulary. ``floor`` is the page's level, so
    a commenter is never below the requirement the page states.
    """
    members = cast()
    eligible = [entry for entry in templates(page_kind)
                if all(facts.get(name) for name in entry["requires"])]
    if not eligible:
        return None
    order = _shuffled(members, page_kind, page_id)
    count = min(_count(page_kind, page_id), len(order))
    items = []
    for index in range(count):
        member = order[index]
        level = _level(member, floor)
        local = dict(facts)
        local["level"] = level
        minutes = _AGES[index % len(_AGES)] + _number(
            page_kind, page_id, "jitter", index) % 41
        colour = member.get("colour") or "#7a7a7a"
        items.append({
            "name": member["name"],
            "initial": _initial(member["name"]),
            "race": member["race"],
            "class": member["class"],
            "level": level,
            "realm": REALM,
            "guild": member.get("guild") or "",
            "played_since": member.get("played_since") or "",
            "colour": colour,
            "ink": _ink(colour),
            "score": _score(page_kind, page_id, index),
            "age": _age_label(minutes),
            "body": _body(page_kind, page_id, index, local, eligible),
        })
    return {
        "kind": "comments",
        "title": "The Moonbrook Archive",
        "fiction": ("Simulated players from a realm that does not exist. "
                    "Nothing below is data."),
        "anchor": ANCHOR_LABEL,
        "count": len(items),
        "items": items,
    }


def item_facts(document):
    """The item page's own vocabulary, gathered for the templates.

    Deliberately absent: drop chances, prices and any other number that could be
    read as a fact. A comment cites the page; it never adds a figure to it.
    """
    item = document.get("item") or {}
    sources = document.get("sources") or []
    facts = {
        "name": item.get("name") or "",
        "quality_name": item.get("quality_name") or "",
        "item_class": item.get("item_class") or "",
        "subclass": item.get("subclass") or "",
        "slot": item.get("slot") or "",
        "bonding": item.get("bonding") or "",
        "item_level": item.get("item_level") or "",
        "required_level": item.get("required_level") or "",
        "effect": re.sub(r"^(Equip|Use|Hit|Chance on hit):\s*", "",
                         item.get("effects") or "").strip(),
    }
    drop = next((entry for entry in sources
                 if entry.get("kind") == "drop" and entry.get("name")), None)
    if drop:
        facts["drop_npc"] = drop["name"]
        facts["drop_type"] = drop.get("extra") or ""
        facts["drop_zone"] = drop.get("zone") or ""
    vendor = next((entry for entry in sources
                   if entry.get("kind") == "vendor" and entry.get("name")), None)
    if vendor:
        facts["vendor_npc"] = vendor["name"]
        facts["vendor_zone"] = vendor.get("zone") or ""
    quest = next((entry for entry in sources
                  if entry.get("kind") == "quest" and entry.get("name")), None)
    if quest:
        facts["quest_name"] = quest["name"]
    crafted = next((entry for entry in sources
                    if entry.get("kind") == "crafted" and entry.get("name")), None)
    if crafted:
        facts["craft_profession"] = crafted.get("extra") or crafted["name"]
    return facts


def for_item(document):
    """The comments block for an item page."""
    item = document.get("item") or {}
    return block("item", item.get("id"), item_facts(document),
                 floor=item.get("required_level"))


def quest_facts(document):
    """The quest page's own vocabulary. No XP figure and no invented fee."""
    core = document.get("quest") or {}
    objectives = document.get("objectives") or []
    rewards = document.get("rewards") or []
    chain = document.get("chain") or {}
    detail = document.get("detail") or {}
    facts = {
        "name": core.get("name") or "",
        "zone": core.get("zone") or "",
        # "Both" is the page saying no side is excluded; a comment that says
        # "half of you cannot take it" would contradict the page it sits on.
        "faction": core.get("faction") if core.get("faction") not in ("", "Both") else "",
        "quest_level": core.get("quest_level") or "",
        "required_level": core.get("required_level") or "",
        "start_npc": core.get("start_npc") or "",
        "end_npc": core.get("end_npc") or "",
    }
    if objectives:
        first = objectives[0]
        facts["objective"] = (first.get("target_name") or first.get("text") or "")
        facts["objective_count"] = len(objectives)
    if rewards:
        facts["reward"] = rewards[0].get("name") or ""
    following = chain.get("next") or []
    if following and following[0].get("name"):
        facts["chain_next"] = following[0]["name"]
    previous = chain.get("pre") or []
    if previous and previous[0].get("name"):
        facts["chain_pre"] = previous[0]["name"]
    if detail.get("repeatable"):
        facts["repeatable"] = "yes"
    return facts


def for_quest(document):
    """The comments block for a quest page."""
    core = document.get("quest") or {}
    return block("quest", core.get("id"), quest_facts(document),
                 floor=core.get("required_level"))
