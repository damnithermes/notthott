#!/usr/bin/env python3
"""slots.py — what a slot value means, read from the line instead of guessed.

`ask.py` answers *which* capability a line names. This module answers *what
value* each slot holds, and that is where a chat surface usually starts lying: a
number becomes a level because a page wanted one, `500g` becomes level 500, or
`alchemy and baking` becomes Alchemy because half the phrase matched.

Every reader is a closed vocabulary or a stated shape, never a best guess:

  level       1-60, cued by `at`/`level`/`lvl`, and never a gold amount
  budget_g    a number written in gold (`500g`, `50 gold`), whole or decimal
  faction     `alliance` or `horde`
  character   a slug or display name: case folded, spaces hyphenated, 1-3 words
  slug        the same grammar, for `/character/{slug}` and `/plan/guide/{slug}`
  realm       free text that may contain spaces, only when the line says `realm`
  professions the recipe database's own names plus shorthands, all or nothing

`PROFESSIONS` is a copy of the recipe database's own list
(`SELECT DISTINCT profession FROM recipes`), not a memory of what vanilla had.
`testing/site_gates.py` compares it to the recorded list in
`testing/fixtures/chat-intent-corpus/professions.json` and, when a live database
is present, to that database. A name the database does not carry is never
produced: a phrase that half-matches is not normalised, it fails to fill.

Text handed to a reader is already normalised — lowercased, one space between
words, no trailing punctuation — because that is what `ask.parse` passes down.

No model, no network, no clock, stdlib only.
"""
from __future__ import annotations

import re

import search

__all__ = ("PROFESSIONS", "PROFESSION_ALIASES", "RANGE_WORDS", "READERS", "fill",
           "slugify", "resolve_professions", "gold_follows", "range_follows",
           "vocabulary_problems", "read_level", "read_gold", "read_faction",
           "read_character", "read_realm", "entity_request", "resolve_entity")

# The profession vocabulary is the recipe database's own list, alphabetically,
# exactly as `SELECT DISTINCT profession FROM recipes` returns it. Class skills
# the recipes table files under the same column (Demonology, Poisons,
# Comprehension) are carried here for the same reason: this list is what the
# planner can actually price, not what a player would call a profession.
PROFESSIONS = (
    "Alchemy", "Blacksmithing", "Comprehension", "Cooking", "Demonology",
    "Enchanting", "Engineering", "First Aid", "Fishing", "Herbalism",
    "Leatherworking", "Mining", "Poisons", "Skinning", "Tailoring",
)

# Shorthands a player types. Every target is a name in PROFESSIONS and no key is
# a canonical name, so resolution can only ever return a profession the database
# carries. `vocabulary_problems` holds both halves of that.
PROFESSION_ALIASES = {
    "alch": "Alchemy", "alchy": "Alchemy",
    "bs": "Blacksmithing", "smith": "Blacksmithing", "blacksmith": "Blacksmithing",
    "eng": "Engineering", "engineer": "Engineering",
    "ench": "Enchanting", "enchant": "Enchanting",
    "herb": "Herbalism", "herbs": "Herbalism",
    "lw": "Leatherworking", "leather": "Leatherworking",
    "skin": "Skinning", "cook": "Cooking", "fish": "Fishing",
    "tailor": "Tailoring", "fa": "First Aid", "firstaid": "First Aid",
}

_PROFESSION_CANON = {name.lower(): name for name in PROFESSIONS}
_PROFESSION_CANON.update(PROFESSION_ALIASES)


def _profession_pattern():
    """One alternation of every name and shorthand, longest first.

    Longest first so `first aid` cannot be read as `fa`, and `leatherworking`
    cannot be read as `leather`.
    """
    keys = sorted(_PROFESSION_CANON, key=lambda key: (-len(key), key))
    words = [r"\s+".join(re.escape(part) for part in key.split()) for key in keys]
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(words) + r")(?![a-z0-9])")


_PROFESSION = _profession_pattern()
_PROFESSION_SEPARATOR = re.compile(r"\s*(?:,|/|\+|&|\band\b)\s*")
# A word that ends a profession run without naming one: "alchemy on ravencrest"
# is two slots, while "alchemy and baking" names something the database does not
# carry and therefore fills nothing at all.
_PROFESSION_STOP = frozenset((
    "on", "for", "at", "with", "in", "from", "using", "to", "of", "the", "my",
    "a", "an", "as", "please", "thanks", "character", "char", "realm", "server",
    "level", "budget", "gold", "g", "alliance", "horde", "and", "or", "plan",
))


def resolve_professions(text):
    """The professions a line names, canonical and comma-joined, else None.

    All or nothing: every profession named in one conjunction run has to be one
    the recipe database carries. "alchemy and herbalism" fills two; "alchemy and
    baking" fills nothing, because dropping `baking` would price a plan for a
    character the visitor did not describe.
    """
    matches = list(_PROFESSION.finditer(text or ""))
    if not matches:
        return None
    starts = {match.start() for match in matches}
    word = re.compile(r"[a-z0-9][a-z0-9'’.-]*")
    for match in matches:
        separator = _PROFESSION_SEPARATOR.match(text, match.end())
        if separator is None:
            continue
        following = word.match(text, separator.end())
        if following is None or following.start() in starts:
            continue
        if following.group(0) not in _PROFESSION_STOP:
            return None
    ordered = []
    for match in matches:
        name = _PROFESSION_CANON[re.sub(r"\s+", " ", match.group(0).strip())]
        if name not in ordered:
            ordered.append(name)
    return ",".join(ordered)


# The ways a player writes "through", in one place: the reader below and the
# range template in `ask.py` have to agree, or a line means one thing to the
# cue and another to the template that claims it first. An en or em dash is
# what a paste or an autocorrect produces for the same range.
RANGE_WORDS = "(?:to|through|thru|[-–—])"
_RANGE_TAIL = re.compile(r"\s*" + RANGE_WORDS + r"\s*\d")

_LEVEL_CUE = re.compile(r"(?<![\w.])(?:at|level|lvl)\s*#?(?P<level>\d{1,2})(?!\d)"
                        r"(?!\s*(?:g|gold)\b)"
                        # a cue followed by a range states a range, not a level:
                        # "level 40 to 45" must not fill 40, because the route
                        # answers one level and the low end would be invented.
                        r"(?!\s*" + RANGE_WORDS + r"\s*\d)")
_GOLD = re.compile(r"(?<![\d.])(?P<amount>\d{1,9}(?:\.\d{1,2})?)\s*(?:g|gold)\b")
_FACTION = re.compile(r"\b(?P<faction>alliance|horde)\b")
_SLUG_WORD = re.compile(r"[a-z0-9][a-z0-9'’]*")
_SLUG_FULL = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_SLUG_REJECT = frozenset((
    "the", "my", "a", "an", "its", "their", "please", "thanks", "character",
    "char", "quest", "item", "level", "plan", "guide", "realm", "professions",
))
_CHARACTER_CUE = re.compile(r"(?<![a-z])(?:character|char|for)\s+")
_CHARACTER_STOP = _SLUG_REJECT | frozenset((
    "on", "with", "at", "and", "or", "in", "from", "using", "as", "of", "to",
    "alliance", "horde", "budget", "gold",
))
_REALM_CUES = (
    # `on the venture co realm` — the word last, so a name with spaces survives
    re.compile(r"\bon\s+(?P<realm>[a-z][a-z' -]{1,39}[a-z])\s+"
               r"(?:realm|server|shard)\b"),
    # `realm ravencrest` — the word first, at the end of the line
    re.compile(r"\b(?:realm|server|shard)(?:\s*[:=]\s*|\s+)"
               r"(?:is\s+|called\s+|named\s+)?"
               r"(?P<realm>[a-z][a-z' -]{0,39}[a-z])\s*$"),
)
_REALM_REJECT = frozenset(("the", "my", "a", "an", "this", "that"))
# A realm name is a proper noun, so a candidate that contains a word about the
# question is the rest of the sentence, not a name: "on ravencrest realm with
# alchemy" must not read `with alchemy` as the realm.
_REALM_WORDS = frozenset((
    "with", "using", "for", "at", "on", "and", "or", "in", "of", "from", "as",
    "level", "budget", "gold", "professions", "profession", "character", "char",
    "buy", "craft", "crafts", "plan", "please", "thanks",
))


def gold_follows(match, group):
    """True when a captured number is written in gold, so it is not a level.

    `_clean_slots` drops the group instead of rejecting the template: "what next
    at 50 gold" is still a leveling question, it just did not say a level.
    """
    if match is None:
        return False
    try:
        tail = match.string[match.end(group):]
    except (IndexError, KeyError):
        return False
    return re.match(r"\s*(?:g|gold)\b", tail) is not None


def range_follows(match, group):
    """True when a captured number opens a range, so it is not one level.

    A template that captures a level sees only the number it matched. This says
    whether the line then wrote the other end: "what next at 40 to 45" names a
    range, so the capture is dropped exactly as a gold amount is, and the
    surface asks which level the player means instead of answering for 40.
    """
    if match is None:
        return False
    try:
        tail = match.string[match.end(group):]
    except (IndexError, KeyError):
        return False
    return _RANGE_TAIL.match(tail) is not None


def slugify(value):
    """A captured character token -> the slug shape a route takes, or None.

    Casing is already folded upstream; spaces and underscores become hyphens, so
    a display name ("Douglas Falcon") and its slug are one value. A token that
    is a number (an item id), an interface word, or too long is not a name.
    """
    words = _SLUG_WORD.findall((value or "").lower())
    if not words or len(words) > 3:
        return None
    slug = "-".join(words)
    if not 3 <= len(slug) <= 24 or slug.isdigit():
        return None
    if any(word in _SLUG_REJECT for word in words):
        return None
    return slug if _SLUG_FULL.fullmatch(slug) else None


def read_level(text):
    """A level the line states with a cue, in range, not written in gold.

    The low end of a range is not a level either: `level 40 to 45` names a
    range, so nothing fills and the surface asks which level the player means.
    """
    for match in _LEVEL_CUE.finditer(text or ""):
        number = int(match.group("level"))
        if 1 <= number <= 60:
            return number
    return None


def read_gold(text):
    """The purse the line names, in gold. `500g`, `50 gold`, `500.5g`.

    Whole gold is an int; a decimal keeps its digits as a string, because the
    planner's purse is copper-precise and truncating a visitor's number would be
    a guess about what they meant.
    """
    match = _GOLD.search(text or "")
    if match is None:
        return None
    amount = match.group("amount")
    return float(amount) if "." in amount else int(amount)


def read_faction(text):
    """`alliance` or `horde`, in the spelling the settings layer canonicalises."""
    match = _FACTION.search(text or "")
    return match.group("faction").capitalize() if match else None


def read_character(text):
    """The character a line names, as the slug shape a route takes.

    The cue is a word (`character`, `char`, `for`), then up to three words that
    are not interface words: `douglas`, `douglas falcon`, `douglas-6796`. The
    display name is not looked up: turning it into a state folder is a directory
    read, and this layer reads none.
    """
    match = _CHARACTER_CUE.search(text or "")
    if match is None:
        return None
    words = []
    for word in _SLUG_WORD.findall(text[match.end():]):
        if len(words) == 3 or word in _CHARACTER_STOP:
            break
        words.append(word)
    return slugify(" ".join(words)) if words else None


def read_realm(text):
    """A realm, which may contain spaces, only when the line names the word.

    `on ravencrest` is not accepted on its own: on a plan line "how should i
    spend 500g on potions" would then read as a realm called `potions`. The word
    `realm`, `server` or `shard` has to be in the line for the slot to fill.
    """
    for pattern in _REALM_CUES:
        match = pattern.search(text or "")
        if match is None:
            continue
        value = re.sub(r"\s+", " ", match.group("realm")).strip(" \t\r\n.,;:!?\"'")
        if len(value) < 3 or value.isdigit() or value in _REALM_REJECT:
            continue
        if any(word in _REALM_WORDS for word in value.split()):
            continue
        return value
    return None


# Entity cues bind a route slot to exactly one read-model kind. Patterns capture
# no route slots: the name remains data until SQL has proved its identity.
ENTITY_READERS = {
    "turnins": ("quests", "ids", (
        r"(?:where (?:do|can|should) i )?(?:turn[ -]*ins?|hand[ -]*ins?) (?:locations? )?(?:for |of )?(?:quests? )?(.+)",)),
    "item_tooltip": ("items", "id", (
        r"(?:tooltip|hover card) (?:for |of )?(?:item )?(.+)",)),
    "repair_cost": ("items", "id", (
        r"(?:repair cost for|repair price for|what does it cost to repair|repair) (?:item )?(.+)",)),
    "item_model": ("items", "id", (
        r"show the model for item (.+)", r"what does item (.+) look like")),
    "npc_model": ("npcs", "id", (
        r"show the model for (?:npc|creature) (.+)",
        r"what does (?:npc|creature) (.+) look like")),
    "npc_map": ("npcs", "id", (
        r"map for (?:npc )?(.+)", r"where does npc (.+) stand",
        r"where is (?:npc )?(.+) on the map")),
    "item_set": ("sets", "id", (
        r"(?:item )?set (.+)", r"what does (?:item )?set (.+) unlock")),
    "spell": ("spells", "id", (
        r"spell (.+)", r"what does spell (.+) do")),
    "quest": ("quests", "id", (r"(?:show )?quest (?!log\b|drop rate\b)(.+)",)),
    "npc": ("npcs", "id", (
        r"(?:who is )?(?:npc|creature) (.+)",)),
    "item": ("items", "id", (
        r"item (?!set\b)(.+)", r"who drops item (.+)", r"where does item (.+) drop")),
}


def entity_request(text):
    """A complete entity phrasing -> (intent, kind, slot, term), or None.

    Numeric forms stay with the existing id grammar, including its refusal of
    ranges. Full matches keep arbitrary question fragments out of SQL.
    """
    for intent, (kind, slot, patterns) in ENTITY_READERS.items():
        for pattern in patterns:
            match = re.fullmatch(pattern, text)
            if match is None:
                continue
            term = match.group(1).strip().strip('"')
            if term and not re.match(r"#?\d", term):
                return intent, kind, slot, term
    return None


def resolve_entity(conn, kind, term):
    """One name -> id, or None for zero/tied best rows. Never pick by id.

    Exact and prefix tiers query the whole kind, not an FTS-limited shortlist.
    The remaining tier reuses the read model's FTS SQL/ranking (no scaffold
    windows: shortening an unknown name can silently identify another object).
    Two best rows with the same semantic rank are ambiguous; id only orders a
    search list and cannot decide which entity the visitor meant.
    """
    if kind not in search.KINDS:
        return None
    table = "r_" + kind  # closed vocabulary, never input SQL
    # A player types the name without its punctuation: "rise thunderfury" for
    # "Rise, Thunderfury!", "jitters growling gut" for "Jitters' Growling Gut".
    # Fold both sides to letters and digits before comparing, and narrow by the
    # first word so the scan stays a LIKE over one kind rather than every row.
    def fold(value):
        return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()

    folded = fold(term)
    if folded:
        head = folded.split(" ", 1)[0]
        rows = conn.execute(
            "SELECT id, name FROM " + table + " WHERE lower(name) LIKE ?"
            " ORDER BY length(name), name COLLATE NOCASE, id",
            ("%" + head + "%",),
        ).fetchall()
        for matches in ([row for row in rows if fold(row["name"]) == folded],
                        [row for row in rows if fold(row["name"]).startswith(folded)]):
            if matches:
                if len(matches) > 1:
                    return None  # a tie is ambiguous, never resolved by id
                return int(matches[0]["id"])
        # No exact or prefix row: the read model's own ranking decides, exactly
        # as search does. A contains match is a shortlist, not an answer.
    for predicate in ("lower(name) = lower(?)", "instr(lower(name), lower(?)) = 1"):
        rows = conn.execute(
            "SELECT id, name FROM " + table + " WHERE " + predicate
            + " ORDER BY length(name), name COLLATE NOCASE, id LIMIT 2",
            (term,),
        ).fetchall()
        if rows:
            break
    else:
        sql = {"items": search.ITEM_SEARCH_SQL, "quests": search.QUEST_SEARCH_SQL,
               "npcs": search.NPC_SEARCH_SQL, "sets": search.SET_SEARCH_SQL,
               "spells": search.SPELL_SEARCH_SQL}[kind]
        # Do not let the search SQL's candidate cap hide a duplicate/tie.
        sql = sql.replace(" LIMIT :inner_limit", "")
        rows = conn.execute(sql, {"match": search._phrase(term), "term": term,
                                  "limit": 2}).fetchall()
    if not rows:
        return None
    def rank(row):
        return len(row["name"]), row["name"].lower()
    if len(rows) > 1 and rank(rows[0]) == rank(rows[1]):
        return None
    return int(rows[0]["id"])


READERS = {
    "level": read_level,
    "budget_g": read_gold,
    "faction": read_faction,
    "character": read_character,
    "slug": read_character,
    "realm": read_realm,
    "professions": resolve_professions,
}


def fill(declared, text, captured):
    """Fill declared slots a template did not capture, in the order declared.

    A template is a cue for the intent; this is the grammar of its values. A
    slot with no reader (`id`, `ids`, `q`, `race`) is only ever captured by a
    template, never invented here.
    """
    filled = dict(captured)
    for name in declared:
        if name in filled:
            continue
        reader = READERS.get(name)
        if reader is None:
            continue
        value = reader(text)
        if value is not None:
            filled[name] = value
    return filled


def vocabulary_problems(intents, professions=None, aliases=None):
    """The slot vocabulary is closed and every name round-trips through it.

    `intents` is `ask.INTENTS`: a reader that fills a slot no intent declares is
    a value the routes never asked for, which is exactly the invented slot this
    module exists to prevent.
    """
    professions = PROFESSIONS if professions is None else professions
    aliases = PROFESSION_ALIASES if aliases is None else aliases
    declared = {name for intent in intents
                for name in tuple(getattr(intent, "slots", ()))
                + tuple(getattr(intent, "optional", ()))}
    problems = []
    for name in READERS:
        if name not in declared:
            problems.append(f"a reader fills {name!r}, which no route declares")
    lowered = [name.lower() for name in professions]
    if len(set(lowered)) != len(lowered):
        problems.append(f"PROFESSIONS repeats a name: {list(professions)}")
    for alias, target in sorted(aliases.items()):
        if target not in professions:
            problems.append(f"alias {alias!r} normalises to {target!r}, which the "
                            "recipe database does not carry")
        if alias in lowered:
            problems.append(f"alias {alias!r} is also a canonical profession")
    for name in professions:
        if resolve_professions(name.lower()) != name:
            problems.append(f"profession {name!r} does not resolve to itself")
    for name, reader in sorted(READERS.items()):
        if reader("") is not None:
            problems.append(f"the {name!r} reader fills an empty line")
    return problems
