"""comments.py — the Moonbrook Archive: comments from players who do not exist.

This is the one generated surface on the site, and it is fenced off from every
answer. The generator seeds on ``(page_kind, page_id, comment_index)`` only:
no clock, no ``random``, no database recency and no request state. The same page
therefore renders the same commenters and the same words byte for byte, and a
rebuild of the read model cannot move the block as long as the facts it cites
still exist.

The roster and the templates are data files under ``data/comments/``. The
roster is a hundred people built once by ``make_cast.py``; a page draws a
stable slice of them by seed, never a stranger invented at request time. A
commenter is a person before the comment exists: the template is filtered to
that person's class, level band and faction first, and to the page's own
vocabulary second. A level 40 warrior and a level 58 priest therefore do not
deliver the same line with the names swapped.

A template declares the page facts it needs (``requires``); a page that lacks
one of them never selects that template. That is what keeps the content
referential without letting a missing fact turn into an invention: a comment
may say "dropped on my second Brontus kill" only because the page already names
Brontus. No template may print a drop chance, a price or any other figure that
would read as data.

The year a comment speaks from is the page's own, and it is a window rather
than a date. A row placed in the 2004-2006 game publishes ``era_phrase``
("sometime between 2004 and 2006"); a Forever addition publishes 2026; a row
whose origin cannot be pinned publishes neither, so no era-bearing line is
selected for it. A template that spells a year is refused at load
(``era-literal``), and a rendered year outside the page's window is refused at
render (``era-window``), because a wrong year here is the failure this rule was
written for.

A template that names a container (a guild bank, a mailbox, a bank alt) also
declares the bindings it is true for: ``binds`` lists the binding classes the
item may have, and ``institutions`` names the containers the sentence mentions.
``data/world.json`` owns the era's bindings and what each container accepts, so
a soulbound item is never placed in a shared tab: the generator asks the world
model before it picks a sentence, and ``testing/site_gates.py`` checks the
templates against the same model.

A commenter never falls below the page's own requirement, and never has their
level raised to fit it either: the roster level is the person's level, so a
member under the page's floor is simply not drawn. The same person is the same
level on every page.

Nothing here is read by ``ask.py``, ``view.py`` or an answer renderer. The page
appends the block below the answer (``server._render_page``), and the tooltip
and every plan are rendered from their own documents and never see it.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import avatars

DATA_DIR = Path(__file__).resolve().parent / "data" / "comments"
WORLD_PATH = DATA_DIR.parent / "world.json"
REALM = "Moonbrook"
# The archive's own "now": a fixed instant, so "2 hours ago" is an offset from a
# stable anchor rather than from the server's clock. It is the date the mockup's
# banner names, 14 June 2007.
ANCHOR = "2007-06-14T18:00:00Z"
ANCHOR_LABEL = "14 June 2007"
MIN_COMMENTS = 3
MAX_COMMENTS = 6
BANDS = ("low", "mid", "high")
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
# Facts the generator supplies for every comment, so a template may cite them
# without the page having to carry them.
_UNIVERSAL = {"level"}
# Facts that name something on the page (a drop NPC, a zone, a vendor, a quest
# giver) rather than a generic attribute. The first comment on a page is drawn
# from these when the commenter has one, so a thread always mentions the thing
# the page is about.
_SOURCE_FACTS = {"drop_npc", "drop_zone", "vendor_npc", "vendor_zone",
                 "quest_name", "start_npc", "end_npc", "reward", "objective",
                 "drops", "sells", "grant_set", "piece", "piece_other", "bonus"}
# The era facts a page publishes when its own row can be placed on the timeline.
# A template that uses either token is selected only on a page that carries it,
# so a page whose origin cannot be pinned never speaks from a guessed year.
ERA_FACTS = ("era_phrase", "era_year")
# A four-digit year in a template is the defect this file exists to stop: the
# year belongs to the page, so the text interpolates and never spells it. The
# same expression bounds a rendered year to the page's own window.
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
# The id boundaries the era rule reads. They are the evidence themselves: a
# high id is a Forever addition, a low id places a row in the id space of an
# era, and the bands between are stated as unknown rather than rounded. Counts
# and the reasoning are in `_era_name`.
QUEST_CLIENT_MAX_ID = 10_000
QUEST_FOREVER_MIN_ID = 90_000
ITEM_CLIENT_MAX_ID = 30_000
ITEM_FOREVER_MIN_ID = 200_000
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


def world():
    """The era's bindings and the containers it has, from `data/world.json`."""
    return json.loads(WORLD_PATH.read_text(encoding="utf-8"))


def era_windows(model=None):
    """The years a comment may speak from, from `data/world.json`.

    A window is `{from, to, phrase}`. `from`/`to` bound every year the page is
    allowed to render, and `phrase` is the wording a template interpolates when
    the data pins the era but not the day a row shipped. A malformed window is
    refused by name rather than rendered, because a wrong year here is the exact
    defect the era fact exists to end.
    """
    model = model or world()
    eras = model.get("eras")
    if not isinstance(eras, dict) or not eras:
        raise ValueError("world model names no eras (era-world)")
    for name, spec in sorted(eras.items()):
        start = (spec or {}).get("from")
        end = (spec or {}).get("to")
        phrase = (spec or {}).get("phrase")
        if (not isinstance(start, int) or not isinstance(end, int)
                or start > end or not isinstance(phrase, str) or not phrase):
            raise ValueError(
                f"era {name!r} needs integer from/to (from <= to) and a phrase "
                f"(era-world)")
        for year in _YEAR.findall(phrase):
            if not start <= int(year) <= end:
                raise ValueError(
                    f"era {name!r}'s phrase names {year} outside its window "
                    f"{start}-{end} (era-world)")
    return eras


def _era_name(page_kind, row):
    """Which era a page's own row belongs to, or None when it cannot be pinned.

    The rule is provenance first, then id space, and there is one rule for both
    page kinds. It is written down here with the counts it was measured on (the
    live read model, 2026-12-05) because the boundary is uneven: a high id is
    evidence of a Forever addition, a low id only places a row in the id space
    of an era, and the bands between belong to neither.

    Quests — `r_quests`, 6,142 rows:

    * `source_db` is `wow_forever.db`: the row is in the client's own DB2
      export. 4,244 rows, every id under 10,000. Client era.
    * `source_db` is `quests.json` (the pfQuest / Questie merge) and the id is
      under 10,000: the vanilla quest-id space, 78 rows with ids 1-9,556. A low
      id does not date the row; it places it in the era, which is why the fact
      is a window and not a year.
    * `source_db` is `quests.json` and the id is 90,000 or more: the merge's
      custom range, 1,492 rows all in 90,000-100,000, none of them in the
      client export, zones the 2004 game never had (*Bloodmaster's Ring*,
      94,964, Riverglades). Forever.
    * anything else: the merge's 328 rows between 10,000 and 90,000 — seasonal
      ids such as Winter Veil's *A Special Gift* (60,870) and Love is in the
      Air's *Hearts of the Lovers* (65,593), which belong to neither the
      shipped client nor a Forever addition. No era.

    Items — `r_items`, 32,011 rows:

    * id under 30,000: the vanilla item-id space, 17,837 rows (Thunderfury is
      19,019). The KB's `wowhead` column is a Forever link on all 32,011 rows,
      so it cannot discriminate here and is not consulted. Client era.
    * id 200,000 or more: 14,089 rows Forever added. Forever era.
    * between: 85 rows (Sinister Squashling, 33,154; the WotLK winter clothes),
      neither era. No era.

    A quest row whose `source_db` is missing is still placed by its id space:
    the page's own row is the evidence, and refusing it entirely would turn a
    nameable era into an absence.
    """
    value = (row or {}).get("id")
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        ident = int(value)
    except (TypeError, ValueError):
        return None
    if page_kind == "quest":
        source = str((row or {}).get("source_db") or "")
        if source == "wow_forever.db" or ident < QUEST_CLIENT_MAX_ID:
            return "client"
        if source == "quests.json" and ident >= QUEST_FOREVER_MIN_ID:
            return "forever"
        return None
    if page_kind == "item":
        if ident < ITEM_CLIENT_MAX_ID:
            return "client"
        if ident >= ITEM_FOREVER_MIN_ID:
            return "forever"
        return None
    return None


def era_facts(page_kind, row):
    """The era facts a page publishes, or {} when its origin cannot be pinned.

    `era_year` exists only when the window is a single year, which is the case
    only for Forever (2026). A client-era page carries `era_phrase` and the
    window and never a year: the data pins the era, not the patch, and a
    plausible year is the invention this rule exists to stop.
    """
    name = _era_name(page_kind, row)
    if name is None:
        return {}
    spec = era_windows()[name]
    start, end = int(spec["from"]), int(spec["to"])
    facts = {"era_window": {"from": start, "to": end},
             "era_phrase": spec["phrase"]}
    if start == end:
        facts["era_year"] = str(start)
    return facts


def binding_token(bonding, model=None):
    """The world model's token for an item's binding phrase.

    An unrecognised phrase is `unknown`, never a guess: a template that requires
    a transferable binding will not fire for it.
    """
    model = model or world()
    return (model.get("bindings") or {}).get(bonding or "", "unknown")


def cast():
    """The recurring roster: a hundred people from the one realm that does not exist."""
    return _load("cast.json")["members"]


TEMPLATE_KEYS = frozenset({"id", "requires", "text", "voice", "institutions",
                           "binds", "assumes_transferable"})


def templates(page_kind):
    """The templates for one page kind, validated against their own requires."""
    data = _load(page_kind + ".json")
    model = world()
    era_windows(model)
    institution_ids = set(model.get("institutions") or {})
    binding_tokens = set((model.get("bindings") or {}).values())
    for entry in data["templates"]:
        unknown = (set(_PLACEHOLDER.findall(entry["text"]))
                   - set(entry["requires"]) - _UNIVERSAL)
        if unknown:
            raise ValueError(
                f"comment template {entry['id']!r} uses undeclared fact(s) "
                f"{sorted(unknown)}")
        stray = set(entry) - TEMPLATE_KEYS
        if stray:
            raise ValueError(
                f"comment template {entry['id']!r} has unknown key(s) "
                f"{sorted(stray)}")
        voice = entry.get("voice") or {}
        stray = set(voice) - {"classes", "bands", "factions"}
        if stray:
            raise ValueError(
                f"comment template {entry['id']!r} has unknown voice key(s) "
                f"{sorted(stray)}")
        if set(voice.get("bands") or ()) - set(BANDS):
            raise ValueError(
                f"comment template {entry['id']!r} names an unknown level band")
        declared = entry.get("institutions")
        if declared is not None:
            if not isinstance(declared, list) or set(declared) - institution_ids:
                raise ValueError(
                    f"comment template {entry['id']!r} names institution(s) "
                    f"absent from the world model: "
                    f"{sorted(set(declared or []) - institution_ids)}")
        binds = entry.get("binds")
        if binds is not None:
            if not isinstance(binds, list) or not binds or set(binds) - binding_tokens:
                raise ValueError(
                    f"comment template {entry['id']!r} has unknown binding(s) "
                    f"{sorted(set(binds or []) - binding_tokens)}")
        if entry.get("assumes_transferable") and (not binds or "bop" in binds):
            raise ValueError(
                f"comment template {entry['id']!r} assumes a transferable item "
                f"without a `binds` list that excludes bop")
        year = _YEAR.search(entry["text"])
        if year:
            raise ValueError(
                f"comment template {entry['id']!r} hard-codes the year "
                f"{year.group(0)} (era-literal); the year belongs to the page, "
                f"so write {{era_year}} or {{era_phrase}} instead")
    return data["templates"]


def _world_matches(entry, facts, model=None):
    """Is this template true of the item's binding, per the world model?"""
    allowed = entry.get("binds")
    if allowed is None and entry.get("assumes_transferable"):
        # A declaration with no list still cannot mean a soulbound item. The
        # gate requires the list; this keeps a bad file from claiming otherwise.
        allowed = [token for token in set((model or world())["bindings"].values())
                   if token != "bop"]
    if allowed is None:
        return True
    return binding_token(facts.get("bonding"), model) in allowed


def eligible(page_kind, facts):
    """Templates this page can use: every required fact and the world conditions.

    `requires` says the page states the fact. `binds` says the item's binding is
    one the sentence stays true for. Voice is a person-level filter and is
    applied by `block`, not here.
    """
    model = world()
    return [entry for entry in templates(page_kind)
            if all(facts.get(name) for name in entry["requires"])
            and _world_matches(entry, facts, model)]


def _band(level):
    if level < 45:
        return "low"
    if level < 55:
        return "mid"
    return "high"


def _voice_matches(entry, member):
    """Does this template belong to this person's voice?"""
    voice = entry.get("voice") or {}
    if "classes" in voice and member["class"] not in voice["classes"]:
        return False
    if "bands" in voice and _band(member["level"]) not in voice["bands"]:
        return False
    if "factions" in voice and member["faction"] not in voice["factions"]:
        return False
    return True


def _shuffled(members, kind, page_id):
    """A stable cast order for one page: Fisher-Yates over seed-derived picks."""
    order = list(range(len(members)))
    for position in range(len(order) - 1, 0, -1):
        choice = _number(kind, page_id, "cast", position) % (position + 1)
        order[position], order[choice] = order[choice], order[position]
    return [members[index] for index in order]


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
    return name[:1].upper()


def _drawable(member):
    """Is this roster member a person the page can draw?

    A commenter is a name, a race, a class and a level before the comment
    exists: the block's whole promise is that these are the same hundred people
    on every page. A member the roster data lost one of those for is not drawn
    — a "?" initial and an unnamed author would be a stranger invented at
    request time, which is exactly what the committed roster prevents. The
    class colour is decoration, not identity: an absent colour draws a plain
    disc that says so, because the CSS grey would read as a real class colour.
    """
    return all(member.get(field) not in (None, "")
               for field in ("name", "class", "race", "level"))


def _ink(colour):
    """Readable initial colour for a class disc: dark on light, white on dark."""
    value = colour.lstrip("#")
    red, green, blue = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return "#101010" if (red * 299 + green * 587 + blue * 114) / 1000 > 150 else "#ffffff"


def _rendered(entry, facts):
    """The template's text with the page's facts, or a refusal if a year escapes.

    A template asks for `{era_year}`/`{era_phrase}`; the page supplies them from
    its own era window. Every four-digit year the rendered text carries is then
    checked against that window, so the interpolation is a rule and not a hope:
    a phrase or a fact that drifts outside `from <= year <= to` cannot ship.
    """
    text = entry["text"].format(**facts)
    window = facts.get("era_window") or {}
    low = window.get("from")
    high = window.get("to")
    for year in _YEAR.findall(text):
        if low is None or high is None or not low <= int(year) <= high:
            raise ValueError(
                f"comment template {entry['id']!r} renders the year {year} "
                f"outside its era window {window} (era-window)")
    return text


def _body(kind, page_id, index, facts, eligible, used, prefer=False, era=False):
    """One comment's text, chosen for the person and the page.

    ``eligible`` is already filtered to the commenter's class, level band and
    faction plus the page's own facts. The start offset comes from the seed, and
    the walk skips a template this page has already used, so six comments do not
    open with the same joke.

    ``prefer`` asks for a template that cites a named source (a drop NPC, a drop
    zone, a vendor or a quest) rather than only a generic attribute. The page's
    first comment earns it: a thread that never mentions the thing the page is
    about reads like filler, and the block's whole promise is that it is
    referential.

    ``era`` asks for a template anchored to the page's own era, and the last
    comment earns it. A page that pins an era always carries one line from that
    era; a page that cannot pin one has no eligible era template, so it carries
    none rather than a guessed year.
    """
    candidates = eligible
    if prefer:
        named = [entry for entry in eligible
                 if set(_PLACEHOLDER.findall(entry["text"]))
                 & _SOURCE_FACTS]
        candidates = named or eligible
    elif era:
        anchored = [entry for entry in eligible
                    if set(_PLACEHOLDER.findall(entry["text"]))
                    & set(ERA_FACTS)]
        candidates = anchored or eligible
    order = sorted(
        range(len(candidates)),
        key=lambda position: _number(kind, page_id, "template", position))
    start = _number(kind, page_id, "template-pick", index) % len(order)
    for step in range(len(order)):
        entry = candidates[order[(start + step) % len(order)]]
        if entry["id"] not in used:
            used.add(entry["id"])
            return _rendered(entry, facts)
    # The preferred candidates are exhausted (the era slot can be the only
    # source-citing or era-bearing line the page has). Spend an unused template
    # from the whole page before repeating one: a thread that says the same
    # sentence twice reads as a bug, not as an archive.
    if candidates is not eligible:
        rest = [entry for entry in eligible if entry["id"] not in used]
        if rest:
            entry = rest[_number(kind, page_id, "template-fallback", index)
                         % len(rest)]
            used.add(entry["id"])
            return _rendered(entry, facts)
    # Every eligible template has been used on this page; repeat one rather than
    # fail. Six comments and eight-plus eligible templates make this rare.
    entry = candidates[order[start]]
    return _rendered(entry, facts)


def _count(kind, page_id):
    return MIN_COMMENTS + _number(kind, page_id, "count") % (
        MAX_COMMENTS - MIN_COMMENTS + 1)


def block(page_kind, page_id, facts, floor=None):
    """The comments block for one page, or None when no template can apply.

    ``facts`` holds the page's own vocabulary. ``floor`` is the page's level: a
    roster member below it is not drawn, because the person's level is fixed and
    the page is not allowed to promote them.
    """
    eligible_templates = eligible(page_kind, facts)
    roster = [member for member in cast() if _drawable(member)]
    roster = [member for member in roster
              if floor is None or member["level"] >= int(floor)]
    roster = [member for member in roster
              if any(_voice_matches(entry, member) for entry in eligible_templates)]
    if not eligible_templates or not roster:
        return None
    order = _shuffled(roster, page_kind, page_id)
    count = min(_count(page_kind, page_id), len(order))
    used = set()
    own_by_member = [
        [entry for entry in eligible_templates if _voice_matches(entry, member)]
        for member in order[:count]
    ]
    # The earliest commenter who can cite a named source opens the thread.
    prefer_index = next(
        (index for index, own in enumerate(own_by_member)
         if any(set(_PLACEHOLDER.findall(entry["text"])) & _SOURCE_FACTS
                for entry in own)),
        None,
    )
    # The last commenter speaks from the page's era when the page has one. The
    # era templates are in `eligible` only when the page pinned a window, so
    # this index exists exactly when the page can honestly carry a year.
    era_pinned = any(set(_PLACEHOLDER.findall(entry["text"])) & set(ERA_FACTS)
                     for own in own_by_member for entry in own)
    era_index = count - 1 if era_pinned else None
    items = []
    for index in range(count):
        member = order[index]
        local = dict(facts)
        local["level"] = member["level"]
        minutes = _AGES[index % len(_AGES)] + _number(
            page_kind, page_id, "jitter", index) % 41
        colour = member.get("colour")
        slug = member.get("id") or ""
        items.append({
            "name": member["name"],
            "initial": _initial(member["name"]),
            "race": member["race"],
            "class": member["class"],
            "level": member["level"],
            "realm": REALM,
            "guild": member.get("guild") or "",
            "played_since": member.get("played_since") or "",
            "colour": colour,
            "ink": _ink(colour) if colour else "",
            "avatar": f"/avatar/{slug}.png" if avatars.has(slug) else "",
            "avatar2x": f"/avatar/{slug}@2x.png" if avatars.has(slug, retina=True) else "",
            "score": _score(page_kind, page_id, index),
            "age": _age_label(minutes),
            "body": _body(page_kind, page_id, index, local, own_by_member[index],
                          used, prefer=index == prefer_index,
                          era=index == era_index),
        })
    return {
        "kind": "comments",
        # Machine-readable non-data marker, for any extraction path that
        # reads the block (or its rendered HTML, which carries the same
        # marker as `data-non-data`): this block is labelled fiction, and
        # nothing in it is an answer, a fact or a source. `marker` is the
        # same claim as plain text: the page prints it in its own notice
        # block immediately before this one, so a tag-stripping reader meets
        # the words before a single comment body.
        "is_data": False,
        "data_status": "non-data",
        "marker": ("NON-DATA: fictional simulation — nothing in the comments "
                   "below is game data."),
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
    # The effect fact is the page's own effect text with its Use:/Equip:
    # prefix taken off, cleaned by the view's placeholder rules first: a
    # comment must never be the one place on the page where a literal
    # `X%` still ships. The import is local and one-way (the view never
    # imports this module), so the cleaning cannot drift from the card's.
    import view as _view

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
                         _view._item_effects_text(item)).strip(),
    }
    # Only a row with a real source id is an entity a commenter can meet. A
    # `source_id = 0` drop row is the knowledge base's synthesized aggregate
    # ("World drop: 191 creatures"); it names a category, and naming it in a
    # slot the templates treat as a creature produced "I have killed World
    # drop more times than the archive has rows".
    drop = next((entry for entry in sources
                 if entry.get("kind") == "drop" and entry.get("name")
                 and entry.get("source_id")), None)
    if drop:
        facts["drop_npc"] = drop["name"]
        facts["drop_type"] = drop.get("extra") or ""
        facts["drop_zone"] = drop.get("zone") or ""
    vendor = next((entry for entry in sources
                   if entry.get("kind") == "vendor" and entry.get("name")
                   and entry.get("source_id")), None)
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
    facts.update(era_facts("item", item))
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
        "end_npc": core.get("end_npc") or "",
    }
    # Some quests start from an item in the bag; the page says "the item X".
    # An NPC template would read as nonsense there, so keep them apart.
    start = core.get("start_npc") or ""
    if start.startswith("the item "):
        facts["start_item"] = start[len("the item "):]
    else:
        facts["start_npc"] = start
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
    facts.update(era_facts("quest", core))
    return facts


def for_quest(document):
    """The comments block for a quest page."""
    core = document.get("quest") or {}
    return block("quest", core.get("id"), quest_facts(document),
                 floor=core.get("required_level"))


def _recorded(value):
    """A stored text column as the page prints it, or "" for the table's zero.

    `db2_spells` stores every number as text and uses `0` or `''` for "the
    table says nothing"; the page prints both as absent, and so does this.
    """
    text = "" if value is None else str(value).strip()
    return "" if text in ("", "0") else text


def _level_band(low, high):
    """The level text the page prints for a range, with the zero as absent."""
    low, high = _recorded(low), _recorded(high)
    if not low:
        return high
    if low == high or not high:
        return low
    return f"{low}-{high}"


def _present(facts):
    """Only the facts the page actually holds; an absent one is not a key."""
    return {name: value for name, value in facts.items() if value}


def npc_facts(document):
    """The creature page's own vocabulary, gathered for the templates.

    The page states the name, the zone it stands in, the title the knowledge
    base records, and the level band it prints; its loot, vendor stock and quest
    lists are the same rows the page draws, so the first named one of each is a
    fact a comment may cite. Deliberately absent: drop chances, prices, any
    count, and the classification — the page derives that with its own rule,
    and a second derivation here could disagree with the heading it sits under.
    """
    npc = document.get("npc") or {}
    detail = document.get("detail") or {}
    facts = {
        "name": npc.get("name") or "",
        "zone": npc.get("zone") or detail.get("zone") or "",
        "title": detail.get("title") or "",
        "npc_level": _level_band(detail.get("min_level"), detail.get("max_level")),
    }
    first = next((row for row in document.get("loot") or [] if row.get("name")), None)
    if first:
        facts["drops"] = first["name"]
    first = next((row for row in document.get("vendor") or [] if row.get("name")), None)
    if first:
        facts["sells"] = first["name"]
    first = next((row for row in document.get("quests") or [] if row.get("name")), None)
    if first:
        facts["quest_name"] = first["name"]
    return _present(facts)


def for_npc(document):
    """The comments block for a creature page."""
    npc = document.get("npc") or {}
    detail = document.get("detail") or {}
    return block("npc", npc.get("id"), npc_facts(document),
                 floor=detail.get("min_level") or None)


def spell_facts(document):
    """The spell page's own vocabulary, gathered for the templates.

    The page states the row's name, its `subtext` as the rank, the level band,
    the category (or the category id under the page's own wording), the dispel
    type and the mechanic, and it lists the sets whose thresholds name the
    spell. No class is recorded for a spell, so none is invented here, and no
    damage, duration or cooldown figure enters the fiction.
    """
    spell = document.get("spell") or {}
    facts = {
        "name": spell.get("name") or "",
        "rank": _recorded(spell.get("subtext")),
        "spell_level": _level_band(spell.get("base_level"), spell.get("max_level")),
        "category": _recorded(spell.get("category_name")),
        "dispel": _recorded(spell.get("dispel")),
        "mechanic": _recorded(spell.get("mechanic")),
    }
    if not facts["category"]:
        category_id = _recorded(spell.get("category_id"))
        if category_id:
            facts["category"] = f"category {category_id}"
    grant = next((row for row in document.get("grants") or []
                  if row.get("set_name")), None)
    if grant:
        facts["grant_set"] = grant["set_name"]
    return _present(facts)


def for_spell(document):
    """The comments block for a spell page."""
    spell = document.get("spell") or {}
    return block("spell", spell.get("spell_id"), spell_facts(document),
                 floor=_recorded(spell.get("base_level")) or None)


def set_facts(document):
    """The item-set page's own vocabulary, gathered for the templates.

    The page states the set's name, its pieces in the order the set records
    them, the profession line when the row carries one, and the bonus spells
    its thresholds name. The set row records no class and no binding, so no
    template claims either, and no threshold or piece count enters the fiction.
    """
    item_set = document.get("set") or {}
    pieces = [row for row in document.get("pieces") or [] if row.get("name")]
    facts = {
        "name": item_set.get("name") or "",
        "profession": item_set.get("required_skill_name") or "",
    }
    if pieces:
        facts["piece"] = pieces[0]["name"]
    if len(pieces) > 1:
        facts["piece_other"] = pieces[1]["name"]
    bonus = next((row for row in document.get("bonuses") or []
                  if row.get("spell_name")), None)
    if bonus:
        facts["bonus"] = bonus["spell_name"]
    return _present(facts)


def for_set(document):
    """The comments block for an item-set page."""
    item_set = document.get("set") or {}
    return block("set", item_set.get("set_id"), set_facts(document))
