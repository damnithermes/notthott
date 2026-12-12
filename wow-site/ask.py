#!/usr/bin/env python3
"""ask.py — a line of text to (intent, slots), or an honest refusal.

This is the seam `lab/chat/DESIGN.md` calls dispatch: the only place in the
system where ambiguity is allowed. Everything downstream is deterministic — a
command runs, a document comes back, a schema id names its shape — so a line that
does not resolve to exactly one intent stops here.

Three outcomes, no fourth:

  matched    one intent, its slots, the route that already answers it
  ambiguous  more than one intent fits and the line does not choose; the
             candidates are named, sorted, and nothing is dispatched
  menu       nothing fits, or the slots a route requires were never said

No model, no network, no clock, no randomness, stdlib only. `INTENTS` is the
table; `RULES` is the matcher; `CAPABILITIES.md` is the source of truth for both
and `audit_manifest` fails when they drift from it.

Slots are the route's own placeholders and query parameters, never invented:
`/item/{id}` gives `id`, `/plan?character={player}&race={race}` gives the query
keys. A line whose route needs a field the visitor did not say still matches —
the missing key is visible in `Result.missing`, and the route refuses it by
name. That is the design's "slot missing" clarification, not a guess.

A name is not an id. Entity cues bind a name to a read-model kind; SQL in
`slots.resolve_entity` proves a unique best row before filling the id. Unknown
or tied names land on search with the term preserved. With no cue at all a
name stays ambiguous between the item and quest pages. It never picks one. A
line that asks a question is never that candidate: a scaffolding word (`professions`, `respec`, `layer`, `install`, `addon`, `quest`, `level`) or
a question opener (`do`, `how`, `can i`, `the`) is the menu, because a false
ambiguity offers two pages, one of them invented, and dispatches on the answer.

Slots are read, never assumed from the shape of a number. `43` is a level when
the line says so (`at 43`, `level 43`, `lvl 43`); on its own it is an item id, a
quest id and a level at once, so it is ambiguous and names all three. `500g` is
gold. A profession is matched against the recipe database's own names and its
shorthands; a word that list does not carry is never normalised into one.

Run: python3 wow-site/ask.py --self-test
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from slots import (PROFESSIONS, RANGE_WORDS, fill as fill_slot_values,
                   gold_follows, range_follows, resolve_professions, slugify,
                   vocabulary_problems, entity_request, resolve_entity)

__all__ = ("INTENTS", "RULES", "Result", "parse", "menu", "audit_manifest",
           "route_slots", "example_problems", "rule_problems", "slot_problems",
           "self_test", "SURFACE_ROUTE", "SLOT_FORMS", "slot_label", "say_form",
           "to_document", "resume", "SLOT_CASES", "OPTIONAL_SLOTS", "PROFESSIONS",
           "ROUTE_FACETS", "facets")

MENU = "menu"

# The one shipped row that is not an intent: the question surface itself. Its
# route is the door the other rows are reached through, so it names no answer of
# its own and the table does not repeat it.
SURFACE_ROUTE = "/ask?q={q}"
# A shipped row with no route has no visit surface: it is CLI-first, and the
# capability gate proves its script's `--self-test`. It is not an intent and the
# menu must not offer it, because there is nothing a visit could reach.
NO_ROUTE = "\u2014"

_MATRIX_HEADER = ("capability", "module", "entry point", "schema id", "route",
                  "status")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
# A character slug or display name: `character.valid_slug`'s shape
# (`[a-z0-9]+(-[a-z0-9]+)*`) plus apostrophes, so `ada-lovelace`, `douglas` and
# `douglas-6796` are one grammar. Casing is folded by `_normalise`; the value a
# template captures is put through `slots.slugify`, which drops an interface
# word or a bare number rather than keeping it as a name.
_SLUG = r"[a-z0-9][a-z0-9'’]*(?:-[a-z0-9][a-z0-9'’]*)*"
# The nine client classes, in the client's own order. `TalentTab.ClassMask`
# names one of these and no other, and the talents route accepts the same nine.
TALENT_CLASSES = ("warrior", "paladin", "hunter", "rogue", "priest", "shaman",
                  "mage", "warlock", "druid")
_CLASS = "(?:" + "|".join(TALENT_CLASSES) + ")"

# Slots a route does not list but its contract takes. `CHAT-CONTRACT.md` names
# `budget_g` optional on `/plan` and `/flips` ("budget_g overrides the server's
# default budget"), and `faction` as the alternative to `race`; the manifest
# route string carries neither, so they are optional slots: captured when the
# visitor says them, never counted as missing.
OPTIONAL_SLOTS = ("budget_g", "faction")


# The fields a route fills from its own defaults when the line does not say
# them. These are the facets a *successful* answer was built without — the
# difference between "answered" and "answered for something you did not name".
# The list is the contract's, not this table's invention: `CHAT-CONTRACT.md`
# takes `/plan/leveling?level=N[&faction=F][&character=SLUG]`, and names
# `budget_g` and `faction` as optional on the auction routes. A route with no
# entry has no facet — nothing about its answer came from a default.
ROUTE_FACETS = {
    "leveling": ("character", "faction"),
    "auction_plan": ("budget_g", "faction"),
    "auction_report": ("budget_g", "faction"),
    "recipe_flips": ("budget_g", "faction"),
}


# ---------------------------------------------------------------- the table

@dataclass(frozen=True)
class Intent:
    """One visitor-facing capability, or the menu."""

    name: str
    capability: str | None      # the exact first cell of its CAPABILITIES.md row
    route: str | None           # the exact route cell, placeholders included
    slots: tuple[str, ...]      # path placeholders + placeholder-valued query keys
    kind: str                   # "query", "action", or "menu"
    examples: tuple[str, ...]   # phrasings that must resolve to this intent
    optional: tuple[str, ...] = ()   # contract slots the route string omits


# One entry per shipped capability row, in manifest order, then the menu. The
# order is not decoration: it is the order the menu offers and the order ties
# inside one intent are broken in.
INTENTS = (
    Intent(name="chat", capability="hold a conversation with history",
           route="/chat", slots=(), kind="query",
           examples=("open the conversation", "start a chat",
                     "show the chat history")),
    Intent(name="search",
           capability="search everything the database knows — items, quests, NPCs, spells, sets — and filter by kind",
           route="/search?q={q}", slots=("q",), kind="query",
           examples=("search for thunderfury", "look up arcanite",
                     "who drops thunderfury", "where do i get thunderfury",
                     "where does thunderfury come from",
                     "where to farm arcanite")),
    Intent(name="item", capability="item detail — stats, drops, vendors, quests, crafted",
           route="/item/{id}", slots=("id",), kind="query",
           examples=("item Ardent Custodian", "who drops item Ardent Custodian",
                     "where does item Ardent Custodian drop")),
    Intent(name="item_tooltip", capability="item hover card",
           route="/item/{id}/tooltip", slots=("id",), kind="query",
           examples=("tooltip for Ardent Custodian", "hover card Ardent Custodian")),
    Intent(name="item_set",
           capability="an item set — its pieces and what wearing 2/4/6 unlocks",
           route="/set/{id}", slots=("id",), kind="query",
           examples=("set The Gladiator", "item set The Gladiator",
                     "what does set The Gladiator unlock")),
    Intent(name="spell",
           capability="a spell — what it does, its ranks, what grants it",
           route="/spell/{id}", slots=("id",), kind="query",
           examples=("spell Fireball", "spell Blessing of Protection",
                     "what does spell Fireball do")),
    Intent(name="repair_cost",
           capability="repair cost on an item (what a vendor charges to repair it)",
           route="/item/{id}", slots=("id",), kind="query",
           examples=("repair cost for item Ardent Custodian",
                     "what does it cost to repair item Ardent Custodian",
                     "repair Ardent Custodian")),
    Intent(name="quest", capability="quest detail — objectives, rewards, gains (XP and reputation), quest items, description, completion text, sharable and difficulty, chain",
           route="/quest/{id}", slots=("id",), kind="query",
           examples=("quest Thunderbrew", "show quest Thunderbrew")),
    Intent(name="npc", capability="NPC detail — level, faction, drops, vendor stock, quests",
           route="/npc/{id}", slots=("id",), kind="query",
           examples=("npc Brontus", "npc Morgaine the Sly", "who is npc Brontus",
                     "creature Brontus")),
    Intent(name="npc_map", capability="where this NPC stands, on the map",
           route="/npc/{id}/map", slots=("id",), kind="query",
           examples=("map for Brontus", "where does npc Brontus stand",
                     "where is Brontus on the map")),
    Intent(name="item_model",
           capability="the item's own client model, drawn on its page",
           route="/item/{id}", slots=("id",), kind="query",
           examples=("show the model for item Ardent Custodian",
                     "what does item Ardent Custodian look like")),
    Intent(name="npc_model",
           capability="the NPC's own client model, drawn on its page",
           route="/npc/{id}", slots=("id",), kind="query",
           examples=("show the model for npc Brontus",
                     "what does creature Brontus look like")),
    Intent(name="leveling", capability='leveling chain, "what next at 43"',
           route="/plan/leveling?level={level}", slots=("level",), kind="query",
           examples=("what should i quest next at 43", "where do i quest at 43",
                     "what next at 43", "stuck at 33", "fastest route to 60",
                     "level 43", "what next", "where do i go", "where to go",
                     "just hit 60", "50 to 60 help")),
    Intent(name="turnins", capability="turn-in locations",
           route="/plan/turnins?ids={ids}", slots=("ids",), kind="query",
           examples=("Where do I turn in Bitter Rivals", "turn in Thunderbrew",
                     "turn-ins for Thunderbrew")),
    Intent(name="open_quests", capability="route and open quests by level",
           route="/plan/leveling?level={level}&character={slug}",
           slots=("level", "character"), kind="query",
           examples=("open quests at 43 for ada-lovelace",)),
    Intent(name="drafted_guide", capability="a drafted guide from a character's state",
           route="/plan/guide/{slug}", slots=("slug",), kind="query",
           examples=("draft my guide for ada-lovelace",)),
    Intent(name="auction_plan", capability='purse plan, "what should I craft with 500g"',
           route="/plan?character={player}&race={race}&professions={professions}&realm={realm}",
           slots=("character", "race", "professions", "realm"), kind="query",
           optional=OPTIONAL_SLOTS,
           examples=("what should i craft with 500g", "plan my crafts",
                     "purse plan")),
    Intent(name="auction_report", capability="plan verdict, and the snapshot it stands on",
           route="/plan?report=1&character={player}&race={race}&professions={professions}&realm={realm}",
           slots=("character", "race", "professions", "realm"), kind="query",
           optional=OPTIONAL_SLOTS,
           examples=("plan verdict", "report on my plan", "how's my plan")),
    Intent(name="recipe_flips", capability="per-craft margins",
           route="/flips?character={player}&race={race}&professions={professions}&realm={realm}",
           slots=("character", "race", "professions", "realm"), kind="query",
           optional=OPTIONAL_SLOTS,
           examples=("per-craft margins", "which recipes make money",
                     "what can i flip")),
    Intent(name="profession_gold",
           capability="which professions pay on this book, and why it is not a tier list",
           route="/professions", slots=(), kind="query",
           examples=("what professions should i take",
                     "which profession makes the most gold",
                     "best professions in wow forever",
                     "which professions are worth leveling for gold")),
    Intent(name="flip_scan", capability="flip scan",
           route="/flip-scan", slots=(), kind="query",
           examples=("flip scan", "scan the auction house for deals")),
    Intent(name="vendor_watch", capability="vendor watch",
           route="/vendor-watch", slots=(), kind="query",
           examples=("vendor watch", "what should i flip from vendors")),
    Intent(name="addon_install", capability="install the Notthott.bot Addon",
           route="/addon", slots=(), kind="query",
           examples=("how do i install the addon",
                     "where do i download the addon",
                     "the addon isn't showing up")),
    Intent(name="timeline", capability="what changed between two client builds, and when",
           route="/timeline", slots=(), kind="query",
           examples=("what changed in the patch", "patch notes",
                     "what changed between builds", "the patch timeline")),
    Intent(name="talents",
           capability="the talent trees, and what a talent point buys — all nine classes, at any level",
           route="/talents/{class}?level={level}", slots=("class", "level"),
           kind="query",
           examples=("talents for a mage at 40", "mage talents at 60",
                     "what talents should a mage take")),
    Intent(name="about", capability="who runs this, and why",
           route="/about", slots=(), kind="query",
           examples=("who made this", "who runs notthott",
                     "who runs this site", "who's behind this")),
    Intent(name="thanks",
           capability="who made this possible, and how does something get on that list",
           route="/thanks", slots=(), kind="query",
           examples=("who made this possible", "thanks", "credits",
                     "how does something get on that list")),
    Intent(name="how",
           capability="how an answer is made",
           route="/how", slots=(), kind="query",
           examples=("how does this site answer a question",
                     "how is an answer made",
                     "how does the site work")),
    Intent(name="prove", capability="how this page is made — its construction receipt",
           route="/prove", slots=(), kind="query", examples=("prove it",)),
    Intent(name="gaps",
           capability="what this site cannot answer, and why",
           route="/gaps", slots=(), kind="query",
           examples=("what can't this site answer", "known gaps",
                     "what is missing")),
    Intent(name="stats",
           capability="a stats dashboard over the read model — quality mix, item distribution, class and profession coverage, each number linked to the page that proves it",
           route="/stats", slots=(), kind="query",
           examples=("stats dashboard", "how many items are there",
                     "what does the database hold", "site statistics")),
    Intent(name="roadmap",
           capability="what is being built next, and where each item stands",
           route="/roadmap", slots=(), kind="query",
           examples=("what are you building next", "what is on the roadmap",
                     "what is being built next")),
    Intent(name="pulse",
           capability="the loop's own record — what it answered, what it "
                      "refused, and the work behind each defect",
           route="/pulse", slots=(), kind="query",
           examples=("the pulse", "how is the loop doing",
                     "what has the loop answered")),
    Intent(name="dump_upload", capability="upload a Notthott.bot Addon dump, see your characters",
           route="/upload", slots=(), kind="action",
           examples=("upload my dump", "import my addon dump")),
    Intent(name="character", capability="professions, reputations, quest log",
           route="/character/{slug}", slots=("slug",), kind="query",
           examples=("show character ada-lovelace", "character ada-lovelace")),
    Intent(name=MENU, capability=None, route=None, slots=(), kind="menu",
           examples=()),
)

BY_NAME = {intent.name: intent for intent in INTENTS}


# ---------------------------------------------------------------- the matcher

@dataclass(frozen=True)
class Rule:
    """One phrasing template. Named groups are slots; priority breaks ties."""

    intent: str
    pattern: re.Pattern
    priority: int


def _rule(intent, pattern, priority):
    return Rule(intent, re.compile(pattern, re.IGNORECASE), priority)


# Higher priority wins; a tie across two intents is ambiguity, never a coin
# flip. Declaration order breaks a tie inside one intent. Every template may
# only capture slots its intent declares — rule_problems() holds that line.
RULES = (
    # the chat column is a door, not an answer: it takes no slot, so it only
    # fires on lines that name it and would otherwise fall to the menu.
    _rule("chat", r"\b(?:open|start|show)\s+(?:a\s+|the\s+)?(?:conversation|chat)\b", 80),
    _rule("chat", r"\bchat\s+history\b", 80),
    # turn-in questions carve ids out of a sentence, so they outrank the
    # single-quest template that would read "quest 3371" on its own.
    _rule("turnins", r"\bturn[\s-]*ins?\b\s+(?:locations?\s+)?(?:for\s+|of\s+)?(?:quests?\s+)?"
                      r"#?(?P<ids>\d{1,7}(?:\s*(?:,|and|&)\s*#?\d{1,7})*)", 90),
    _rule("turnins", r"\bhand[\s-]*ins?\b\s+(?:for\s+)?(?:quests?\s+)?"
                      r"#?(?P<ids>\d{1,7}(?:\s*(?:,|and|&)\s*#?\d{1,7})*)", 90),
    _rule("drafted_guide", r"\b(?:draft|drafted)\s+(?:my\s+|a\s+|the\s+)?guide\s+"
                           r"(?:for|of)\s+(?P<slug>" + _SLUG + r")\b", 90),
    _rule("drafted_guide", r"\b(?:my|the)\s+drafted\s+guide\s+(?:for\s+)?"
                           r"(?P<slug>" + _SLUG + r")\b", 90),
    # the open-quests half of the leveling route needs both a level and a slug,
    # so it only fires when the line carries both.
    _rule("open_quests", r"\bopen\s+quests?\b.*\bat\s+(?P<level>\d{1,2})\b.*"
                         r"\b(?:for|character)\s+(?P<character>" + _SLUG + r")\b", 85),
    _rule("open_quests", r"\bquest\s+log\b.*\b(?:at|level)\s*(?P<level>\d{1,2})\b.*"
                         r"\b(?:for|character)\s+(?P<character>" + _SLUG + r")\b", 85),
    # leveling: every phrasing has to say a level, because the route needs one.
    # A range names the leveling question without naming one level. The route
    # takes a single level, so the range fills nothing and `Result.missing` asks
    # for the level; the low end is not quietly promoted to the slot. The
    # pattern is anchored at the start of the line because a bare `40-45` in
    # the middle of a sentence is more often a damage range than a route, and
    # both ends are bounded to 1-60 here because there is no captured slot for
    # `_clean_slots` to validate.
    _rule("leveling", r"^(?:levels?\s+)?(?:[1-9]|[1-5]\d|60)\s*"
                      r"(?:" + RANGE_WORDS + r")\s*(?:[1-9]|[1-5]\d|60)\b", 82),
    _rule("leveling", r"\b(?:what|where)\s+(?:should|do|can|could)\s+i\s+"
                      r"(?:quest|go|level|grind)\b.*\bat\s+(?P<level>\d{1,2})\b", 80),
    _rule("leveling", r"\bwhat(?:\s+is|'s)?\s+next\b.*\bat\s+(?P<level>\d{1,2})\b", 80),
    _rule("leveling", r"\bstuck\s+at\s+(?P<level>\d{1,2})\b", 80),
    # Arrival at 60 is both the end of the leveling route and the "what now"
    # question, and a player states it as `just hit 60`, not as `at 60`.
    _rule("leveling", r"\b(?:just\s+|already\s+)?hit\s+(?P<level>\d{1,2})\b", 80),
    _rule("leveling", r"\blevel(?:ing)?\b.*\b(?:at|to|from)\s+(?P<level>\d{1,2})\b", 80),
    _rule("leveling", r"\broute\b.*\b(?:to|at|from)\s+(?P<level>\d{1,2})\b", 80),
    _rule("leveling", r"\bwhere\s+(?:should|do)\s+i\s+(?:quest|go)\b.*"
                      r"\b(?P<level>\d{1,2})\b", 75),
    _rule("leveling", r"\bquest\b.*\bat\s+(?P<level>\d{1,2})\b", 78),
    # The same questions without a level. They still are the leveling intent;
    # the result simply carries no `level`, which `Result.missing` names so the
    # surface can ask for it instead of guessing one.
    _rule("leveling", r"\bwhat\s+should\s+i\s+(?:quest|do\s+next)\b"
                      r"(?:\s+next)?(?:\s+at\s+(?P<level>\d{1,2})\b)?", 40),
    _rule("leveling", r"\bwhat(?:\s+is|'s)?\s+next\b"
                      r"(?:\s+at\s+(?P<level>\d{1,2})\b)?", 40),
    _rule("leveling", r"\bwhere\s+(?:should|do)\s+i\s+(?:quest|go|level|grind)\b"
                      r"(?:\s+at\s+(?P<level>\d{1,2})\b)?", 40),
    _rule("leveling", r"\bwhere\s+to\s+(?:quest|level|go)\b"
                      r"(?:\s+at\s+(?P<level>\d{1,2})\b)?", 40),
    _rule("leveling", r"^(?:level|lvl|lev)\s*[:#]?\s*(?P<level>\d{1,2})$", 60),
    _rule("leveling", r"^at\s+(?P<level>\d{1,2})$", 60),
    # Repair questions name the bill, so they outrank the bare item template
    # that would read "item 868" out of "repair cost for item 868" and land
    # on the same page without the question answered any differently — the
    # page is the item page either way; the intent exists so the menu names
    # the capability a visitor asked for.
    _rule("repair_cost", r"\brepair\s+(?:cost|price|bill)\b.*\b(?:item\s+)?"
                         r"#?(?P<id>\d{1,7})\b", 90),
    _rule("repair_cost", r"\bwhat\s+does\s+it\s+cost\s+to\s+repair\b.*"
                         r"\b(?:item\s+)?#?(?P<id>\d{1,7})\b", 90),
    _rule("repair_cost", r"\brepair\s+(?:for\s+)?(?:item\s+)?#?"
                         r"(?P<id>\d{1,7})\b", 88),
    _rule("item_tooltip", r"\btooltip\s+(?:for\s+|of\s+)?(?:item\s+)?#?(?P<id>\d{1,7})\b", 80),
    _rule("item_tooltip", r"\bhover\s*(?:card|text)?\s+(?:for\s+)?(?:item\s+)?"
                          r"#?(?P<id>\d{1,7})\b", 80),
    # A set is its own page and its own word. The templates are anchored on
    # `set` as a noun — a bare `set <n>` or `item set <n>`, or the question a
    # player asks about one — because `set` is also a verb and an unanchored
    # pattern would take "set my hearth at 43" for a page.
    _rule("item_set", r"^(?:show\s+|tell\s+me\s+about\s+)?(?:the\s+)?(?:item\s+)?"
                      r"set\s*:?\s*(?:id\s*|#)?(?P<id>\d{1,7})$", 66),
    _rule("item_set", r"\b(?:item\s+)?set\s+(?:id\s*|#)(?P<id>\d{1,7})\b", 66),
    _rule("item_set", r"\bwhat\s+does\s+(?:the\s+)?(?:item\s+)?set\s*:?\s*"
                      r"(?:id\s*|#)?(?P<id>\d{1,7})\s+(?:unlock|do)\b", 66),
    # A spell is the set rule's sibling: anchored on `spell` as a noun so
    # "spell it out" never becomes a page, and the id is the whole request.
    _rule("spell", r"^(?:show\s+|tell\s+me\s+about\s+)?(?:the\s+)?spell\s*:?\s*"
                   r"(?:id\s*|#)?(?P<id>\d{1,7})$", 66),
    _rule("spell", r"\bspell\s+(?:id\s*|#)(?P<id>\d{1,7})\b", 66),
    _rule("spell", r"\bwhat\s+does\s+(?:the\s+)?spell\s*:?\s*"
                   r"(?:id\s*|#)?(?P<id>\d{1,7})\s+do\b", 66),
    _rule("flip_scan", r"\bflip[\s-]*scan\b", 80),
    _rule("flip_scan", r"\bscan\s+(?:the\s+)?(?:auction|book|market|house|listings?)\b", 80),
    _rule("flip_scan", r"\b(?:mispriced|underpriced|dislocated)\b", 80),
    _rule("flip_scan", r"\bdislocations?\b", 80),
    _rule("vendor_watch", r"\bvendor\s*watch\b", 80),
    _rule("vendor_watch", r"\b(?:buy|flip)\b.*\bfrom\s+(?:a\s+)?vendors?\b", 80),
    _rule("vendor_watch", r"\bvendor\s+(?:flips?|prices?|stock)\b", 80),
    # Who runs the place is our own tool's question, like the install page: it
    # has a page and the phrasings name the site, not a game entity. The object
    # is explicit so "who made thunderfury" never lands here.
    # The patch ledger: a question about what moved between client builds. The
    # timeline page is the whole answer, so nothing is parsed out of the line.
    _rule("timeline", r"\b(?:patch|build|client)\s+(?:notes|timeline|history|changes)\b", 90),
    _rule("timeline", r"\bwhat\s+changed\b", 88),
    _rule("timeline", r"\b(?:patch|build)\s+timeline\b", 86),
    # Talents: the class is the subject and the level decides what has opened.
    # The route takes both, so a line naming one still resolves and `missing`
    # names the other rather than guessing it.
    _rule("talents", r"\btalents?\b.*\b(?:for|as)\s+(?:a\s+|an\s+|the\s+)?"
                     r"(?P<class>" + _CLASS + r")\b.*\bat\s+(?P<level>\d{1,2})\b", 85),
    _rule("talents", r"\btalents?\b.*\bat\s+(?P<level>\d{1,2})\b.*"
                     r"\b(?:for|as)\s+(?:a\s+|an\s+|the\s+)?(?P<class>" + _CLASS + r")\b", 85),
    _rule("talents", r"\b(?P<class>" + _CLASS + r")\s+talents?\b.*"
                     r"\bat\s+(?P<level>\d{1,2})\b", 84),
    _rule("talents", r"\btalents?\b.*\b(?:a\s+|an\s+|the\s+)?(?P<class>" + _CLASS + r")\b"
                     r"(?=.*\b(?:take|pick|choose|need|best|have|get)\b)", 82),
    _rule("talents", r"\btalent\s*(?:trees?|builds?|specs?)\b.*"
                     r"\b(?:for|as)\s+(?:a\s+|an\s+|the\s+)?(?P<class>" + _CLASS + r")\b"
                     r"(?:\s+at\s+(?P<level>\d{1,2})\b)?", 80),
    _rule("talents", r"\btalents?\b.*\bat\s+(?P<level>\d{1,2})\b", 62),
    _rule("talents", r"\btalent\s*(?:trees?|builds?|specs?|points?)\b", 60),
    _rule("about", r"\bwho\s+(?:made|built|runs|owns|maintains|wrote)\s+"
                   r"(?:this|the\s+site|notthott(?:\.?bot)?|it)\b", 86),
    _rule("about", r"\bwho(?:'s|\s+is)\s+behind\s+"
                   r"(?:this|it|the\s+site|notthott(?:\.?bot)?)\b", 86),
    _rule("about", r"\babout\s+(?:this\s+site|the\s+site|notthott(?:\.?bot)?)\b", 86),
    _rule("about", r"^about$", 86),
    # The ledger's page is a courtesy question about the site's debts, not about
    # the person running it. "who made this possible" also fits `about`'s
    # "who made this" template, so this phrasing has to outrank it: the visitor
    # asked who is owed, and the operator's page is not the answer to that.
    _rule("thanks", r"\bwho\s+made\s+this\s+possible\b", 88),
    _rule("thanks", r"\bwho\s+(?:do|should)\s+(?:i|we)\s+thank\b", 88),
    _rule("thanks", r"\bhow\s+does\s+(?:something|a\s+project|someone)\s+get\s+"
                    r"(?:on|onto|into)\s+(?:that|this|the)\s+list\b", 88),
    _rule("thanks", r"\bthank[-\s]?you\s+page\b", 86),
    _rule("thanks", r"^(?:thanks|credits|acknowledgements?)$", 86),
    # The two pages about the site's own method and its limits. The object has
    # to be explicit — "an answer", "this site" — so "how do i install the
    # addon" stays the install page and "how does something get on that list"
    # stays the credits. "Known gaps" is the page's own name for itself.
    _rule("how", r"\bhow\s+(?:is|are)\s+(?:an?\s+)?answers?\s+"
                 r"(?:made|built|assembled|worked\s+out|produced)\b", 92),
    _rule("how", r"\bhow\s+does\s+(?:this|the)\s+site\s+"
                 r"(?:answer|work|decide|know)\b", 92),
    _rule("how", r"\bhow\s+(?:this|the)\s+site\s+answers?\b", 90),
    _rule("prove", r"\bprove\s+it\b", 90),
    _rule("gaps", r"\bknown\s+gaps?\b", 92),
    _rule("gaps", r"\bgaps?\s+page\b", 92),
    _rule("gaps", r"\bwhat\s+can(?:'?t|not)\s+(?:this|the)\s+site\s+"
                  r"(?:answer|tell)\b", 92),
    _rule("gaps", r"\bwhat\s+(?:is|'s)\s+(?:missing|not\s+covered)\b", 90),
    _rule("gaps", r"^gaps?$", 90),
    # The dashboard is the site's own census: the phrasings name the holding
    # itself, never an item (`item stats` stays the item page's question).
    _rule("stats", r"\bstats?\s+dashboard\b", 92),
    _rule("stats", r"\bsite\s+statistics\b", 92),
    _rule("stats", r"\bhow\s+many\s+(?:items?|quests?|npcs?|spells?|sets?)\s+"
                   r"(?:are\s+there|do\s+we\s+have|exist)\b", 90),
    _rule("stats", r"\bwhat\s+does\s+the\s+(?:database|read\s+model)\s+hold\b", 90),
    _rule("stats", r"^stats$", 90),
    # The roadmap is the site's own plan, so the object has to be the plan: a
    # bare "what's next" is the leveling question and stays there.
    _rule("roadmap", r"\broadmap\b", 92),
    _rule("roadmap", r"\bwhat\s+are\s+you\s+building(?:\s+next)?\b", 90),
    _rule("roadmap", r"\bwhat\s+is\s+being\s+built(?:\s+next)?\b", 90),
    _rule("roadmap", r"\bwhat(?:'s|\s+is)\s+(?:still\s+)?coming\s+next\b", 88),
    # The loop's record is the site's record about itself: `/pulse`. A bare
    # "pulse" is the page's own name, and a question about the loop's health
    # names the loop, never the game, so nothing here reads an entity.
    _rule("pulse", r"\bpulse\s+page\b", 92),
    _rule("pulse", r"\bthe\s+pulse\b", 92),
    _rule("pulse", r"^pulse$", 90),
    _rule("pulse", r"\bhow\s+is\s+the\s+loop\s+(?:doing|going|behaving)\b", 90),
    _rule("pulse", r"\bwhat\s+has\s+the\s+loop\s+"
                   r"(?:answered|refused|crashed|done)\b", 90),
    # Installing the addon is support for our own tool, not a fact about the
    # game, so it is the one ask that has a page instead of the menu. The cue
    # has to be the addon itself: "import my addon dump" is still the upload,
    # and a bare "addon" is a word, so the phrasings below all name a problem
    # with the install. `it` is allowed only after a verb that can only mean
    # this tool's install, because a pronoun alone is not evidence.
    _rule("addon_install", r"\binstall(?:ing|ed)?\s+(?:the\s+|my\s+|this\s+)?"
                           r"(?:notthott\.?bot\s+)?addon\b", 85),
    _rule("addon_install", r"\bhow\s+(?:do|can|should)\s+i\s+install\s+"
                           r"(?:it|this|the\s+addon)\b", 85),
    _rule("addon_install", r"\baddon\s+(?:install|installation|setup)\b", 85),
    _rule("addon_install", r"\bwhere\s+(?:do|can)\s+i\s+download\s+"
                           r"(?:it|this|the\s+addon)\b", 85),
    _rule("addon_install", r"\b(?:download|get)\s+(?:the\s+|this\s+)?"
                           r"(?:notthott\.?bot\s+)?addon\b", 85),
    _rule("addon_install", r"\bnotthott\.?bot\s+addon\b", 85),
    _rule("addon_install", r"\b(?:the\s+)?addon\s+(?:isn'?t|is\s+not|won'?t|"
                           r"doesn'?t|does\s+not|not|never)\s+(?:showing|show|"
                           r"appearing|appear|loading|load|working|work|listed)\b", 85),
    _rule("addon_install", r"\baddon\s+(?:is\s+)?(?:missing|not\s+showing|"
                           r"not\s+listed)\b", 85),
    _rule("addon_install", r"\baddon\s+(?:list|menu)\b", 85),
    _rule("addon_install", r"^(?:the\s+)?(?:notthott\.?bot\s+)?addons?$", 85),
    _rule("dump_upload", r"^(?:please\s+)?upload\b", 80),
    _rule("dump_upload", r"\bimport\s+(?:my\s+)?(?:addon\s+)?dump\b", 80),
    _rule("auction_report", r"\bplan\s+(?:verdict|report)\b", 80),
    _rule("auction_report", r"\b(?:report|verdict)\s+(?:on|for)\s+(?:my\s+)?plan\b", 80),
    _rule("auction_report", r"\bis\s+my\s+plan\s+(?:any\s+good|good|ok|sound)\b", 80),
    _rule("auction_report", r"\bhow(?:'s|\s+is)\s+my\s+plan\b", 80),
    # A profession question is about the book, not a name. The gold half has a
    # page; the power half has no data anywhere, so the page refuses it in words.
    # An explicit intent beats the bare "professions" word, which stays the menu.
    _rule("profession_gold", r"\bwhich\s+professions?\b", 78),
    _rule("profession_gold", r"\bbest\s+professions?\b", 78),
    _rule("profession_gold", r"\bprofessions?\s+(?:should\s+i\s+)?"
                             r"(?:take|pick|choose|level)\b", 78),
    # `(?![\w-])` keeps "money-bananastand" from reading as the money half: a
    # character slug is not a gold word.
    _rule("profession_gold", r"\bprofessions?\s+(?:for|worth|to\s+make)\s+"
                             r"(?:gold|money|leveling|levelling)(?![\w-])", 78),
    _rule("recipe_flips", r"\bper[\s-]*craft\s+margins?\b", 75),
    _rule("recipe_flips", r"\b(?:craft|recipe|profession)\s+margins?\b", 75),
    _rule("recipe_flips", r"\bmargins?\s+(?:on|for)\s+(?:my\s+)?(?:crafts?|recipes?)\b", 75),
    _rule("recipe_flips", r"\bwhich\s+recipes?\s+(?:make|earn|turn)\b", 75),
    _rule("recipe_flips", r"\bwhat\s+can\s+i\s+flip\b", 75),
    # a numeric id with an item cue is exact; a name falls to search below,
    # because only search maps a name to an id.
    _rule("item", r"\b(?:who|what)\s+(?:drops|sells)\s+#?(?P<id>\d{1,7})\b", 70),
    _rule("item", r"\bwhere\s+(?:does|do)\s+#?(?P<id>\d{1,7})\s+drop\b", 70),
    _rule("character", r"\b(?:show|open|view)\s+(?:my\s+|the\s+)?character\s+"
                       r"(?P<slug>" + _SLUG + r")\b", 70),
    _rule("character", r"\bcharacter\s+(?P<slug>" + _SLUG + r")\b", 70),
    _rule("character", r"\b(?:my|the)\s+(?:professions|reputations?|quest\s+log)\b.*"
                       r"\b(?:for|of)\s+(?P<slug>" + _SLUG + r")\b", 70),
    _rule("auction_plan", r"\bwhat\s+should\s+i\s+(?:craft|make|buy|spend)\b", 70),
    _rule("auction_plan", r"\b(?:purse|crafting)\s+plan\b", 70),
    _rule("auction_plan", r"\bplan\s+(?:my\s+)?(?:purse|crafts?)\b", 70),
    _rule("auction_plan", r"\bhow\s+should\s+i\s+spend\b", 70),
    _rule("quest", r"^(?:show\s+|tell\s+me\s+about\s+)?(?:the\s+)?quest\s*:?\s*"
                   r"(?:id\s*|#)?(?P<id>\d{1,7})$", 65),
    _rule("quest", r"\bquest\s+(?:id\s*|#)(?P<id>\d{1,7})\b", 65),
    # A creature is its own page, and the word `npc` or `creature` is the cue.
    # It outranks the bare-number reading of `item`, which would otherwise take
    # `npc 14322`'s id for an item id.
    _rule("npc", r"^(?:show\s+|tell\s+me\s+about\s+)?(?:the\s+)?"
                 r"(?:npc|creature)\s*:?\s*(?:id\s*|#)?(?P<id>\d{1,7})$", 66),
    _rule("npc", r"\b(?:npc|creature)\s+(?:id\s*|#)(?P<id>\d{1,7})\b", 66),
    _rule("npc", r"\bwho\s+is\s+(?:the\s+)?(?:npc|creature)\s*:?\s*"
                 r"#?(?P<id>\d{1,7})\b", 66),
    # the map page is a route, not an entity: the cues name the chart. They
    # outrank the bare-name reading, which would otherwise offer a visitor a
    # choice between the item page and the quest page for the creature's id.
    _rule("npc_map", r"\b(?:the\s+)?map\s+(?:for|of)\s+(?:the\s+)?"
                    r"(?:npc|creature\s+)?#?(?P<id>\d{1,7})\b", 75),
    _rule("npc_map", r"\bwhere\s+(?:does|is)\s+(?:the\s+)?(?:npc|creature)\s*"
                    r"#?(?P<id>\d{1,7})\s+(?:stand|stand\s+on|located)\b", 75),
    _rule("npc_map", r"\bwhere\s+is\s+#?(?P<id>\d{1,7})\s+on\s+(?:the\s+)?"
                    r"map\b", 75),
    # The model pages are routes too, and the cue is the drawing: a line that
    # names the model outranks the bare-entity reading, which would answer with
    # the page rather than with the render on it.
    _rule("item_model", r"\b(?:the\s+)?(?:model|render)\s+(?:for|of)\s+(?:the\s+)?"
                        r"item\s*:?\s*(?:id\s*|#)?(?P<id>\d{1,7})\b", 76),
    _rule("npc_model", r"\b(?:the\s+)?(?:model|render)\s+(?:for|of)\s+(?:the\s+)?"
                       r"(?:npc|creature)\s*:?\s*(?:id\s*|#)?(?P<id>\d{1,7})\b", 76),
    _rule("item_model", r"\bwhat\s+does\s+(?:the\s+)?item\s*:?\s*(?:id\s*|#)?"
                        r"(?P<id>\d{1,7})\s+look\s+like\b", 76),
    _rule("npc_model", r"\bwhat\s+does\s+(?:the\s+)?(?:npc|creature)\s*:?\s*"
                       r"(?:id\s*|#)?(?P<id>\d{1,7})\s+look\s+like\b", 76),
    _rule("item", r"\bitem\s*:?\s*(?:id\s*|#)?(?P<id>\d{1,7})"
                  r"(?!\s*(?:to|through|-)\s*\d)\b", 60),
    _rule("item", r"\bitem\s+(?:id\s*|#)(?P<id>\d{1,7})\b", 60),
    # a name with an entity cue goes to search: the capability that turns a
    # name into an id. The question's answer is one hop away, never invented.
    _rule("search", r"\b(?:who|what)\s+(?:drops|sells)\s+(?P<q>.+)$", 50),
    _rule("search", r"\bwhere\s+does\s+(?P<q>.+?)\s+drop\b", 50),
    # The acquisition verbs. A player asks where a thing comes from far more
    # often than "who drops <name>", and every one of these names an entity the
    # search intent already maps to an id. `(?!to\s+\d)` keeps "where do i get
    # to 60" out of a name search: the rest of that line is a destination, not
    # a thing, and the leveling templates own it.
    _rule("search", r"\bwhere\s+(?:do|can|could|would|should)\s+i\s+"
                    r"(?:get|find|farm|buy|obtain|pick\s+up)\s+(?!to\s+\d{1,2}\b)"
                    r"(?P<q>.+)$", 52),
    _rule("search", r"\bwhere\s+to\s+(?:get|find|farm|buy|obtain)\s+"
                    r"(?P<q>.+)$", 52),
    _rule("search", r"\bwhere\s+does\s+(?P<q>.+?)\s+come\s+from\b", 52),
    _rule("search", r"^(?:please\s+)?(?:search|look\s*up|lookup|find)\s+(?:for\s+)?"
                    r"(?P<q>\S.*)$", 50),
    _rule("search", r"\btell\s+me\s+about\s+(?P<q>.+)$", 50),
    _rule("search", r"^what\s+(?:is|are)\s+(?P<q>.+)$", 45),
)

# A closed list of words that are about the interface, not about an entity. A
# line made only of these never claims to name an item or a quest.
META_WORDS = frozenset((
    "help", "menu", "hello", "hi", "hey", "thanks", "thank", "yo", "ok", "okay",
    "please", "quest", "quests", "item", "items", "character", "characters",
    "npc", "npcs", "creature", "creatures",
    "level", "levels", "leveling", "levelling", "route", "routes", "plan",
    "plans", "guide", "guides", "upload", "dump", "search", "tooltip", "flip",
    "flips", "vendor", "vendors", "auction", "margin", "margins", "report",
    "verdict", "scan", "price", "prices", "next", "what", "where", "who",
    # The addon is our own tool, not a game entity: a line that only names it is
    # not a name for the item page and the quest page to fight over.
    "addon", "addons",
    "map", "maps",
))

# Scaffolding: the words a question uses to say *which* answer it wants. They
# are the intent table's own vocabulary — a profession is what the plan prices,
# a respec is server policy the site does not hold, a layer is state no dataset
# sees, the addon is our own tool — and none of them is an item or a quest. A
# line containing one of these is a question, so it never claims an entity
# however name-shaped the rest of the line looks. `quest`, `quests`, `level`,
# `levels`, `leveling` and `levelling` are already above; this set is the family
# the corpus added, and a new intent adds its own words here.
SCAFFOLD_WORDS = frozenset((
    "profession", "professions", "profession's", "professions'",
    "respec", "respecs", "respeccing", "respecced",
    "layer", "layers", "layering", "layered",
    "install", "installs", "installed", "installing", "installation",
    "addon", "addons", "addon's", "addons'",
    "map", "maps",
))

# The words a sentence opens with when it is asking rather than naming: an
# article, a pronoun, an auxiliary or modal, an interrogative, a preposition, a
# conjunction, or the quantifier/adjective a question starts with. A name can
# begin with one of these ("The Deadmines"), but with no read model in the loop
# there is no way to tell that name from a question, so the line gets the menu —
# and quoting it is how a visitor says "this is a name, not a sentence". Only
# the first token is tested: "hand of justice" is a name with a preposition in
# the middle, while "how do i install the addon" opens with a question.
SENTENCE_OPENERS = frozenset((
    "a", "an", "the", "i", "we", "you", "they", "he", "she", "it", "my", "our",
    "your", "its", "their", "is", "are", "was", "were", "am", "be", "been",
    "being", "do", "does", "did", "can", "could", "should", "would", "will",
    "shall", "may", "might", "must", "have", "has", "had", "how", "why", "when",
    "which", "whose", "in", "on", "at", "of", "to", "for", "from", "with", "by",
    "about", "after", "before", "and", "or", "but", "if", "so", "not", "no",
    "any", "some", "all", "more", "most", "every", "each", "best", "anyone",
    "someone", "there", "this", "that", "these", "those",
))

# Words that rule a line out as an entity name, whichever position they hold.
_ENTITYLESS_WORDS = META_WORDS | SCAFFOLD_WORDS

# The quote pairs a visitor may wrap a name in. A quoted line is read as a name
# even when its first word is a question word.
_QUOTE_PAIRS = (('"', '"'), ("'", "'"), ("`", "`"),
                ("\u201c", "\u201d"), ("\u2018", "\u2019"))

_VOWEL = re.compile(r"[aeiouy]")
_NAME_SHAPE = re.compile(r"[a-z0-9'’., -]+")
_TRAILING = " \t\r\n.,;:!?\"'"


# ---------------------------------------------------------------- result

@dataclass(frozen=True)
class Result:
    """What one line resolved to. Never a guess, never a silent fallback."""

    status: str                      # "matched", "ambiguous" or "menu"
    intent: str | None               # the chosen intent, or None
    slots: dict                      # captured slots, in template order
    candidates: tuple[str, ...] = ()  # sorted intents when status is ambiguous
    text: str = ""                    # the normalised line that was parsed

    def __iter__(self):
        """`intent, slots = parse(line)` — the shape the design names."""
        yield self.intent
        yield self.slots

    @property
    def matched(self):
        return self.status == "matched"

    @property
    def ambiguous(self):
        return self.status == "ambiguous"

    @property
    def needs_menu(self):
        return self.status == "menu"

    @property
    def missing(self):
        """Declared slots this result did not capture, in route order.

        A matched intent that lacks a slot is not a failure — it is the design's
        "slot missing" clarification: the surface asks for these instead of
        inventing them. Empty for the menu, for an ambiguity, and when the line
        supplied everything the route takes.
        """
        if not self.matched or self.intent is None:
            return ()
        return tuple(name for name in BY_NAME[self.intent].slots
                     if name not in self.slots)


def menu():
    """The visitor-facing intents, in manifest order, for the refusal menu."""
    return tuple(intent for intent in INTENTS if intent.name != MENU)


def facets(result):
    """The route's optional fields an answer was built without, sorted.

    The door's answer is complete when this is empty. A non-empty tuple is a
    facet the visitor did not name and the route filled from its own default —
    `("character", "faction")` for `what next at 43` — which is the difference
    between "answered" and "answered for something you did not say".
    """
    if not result.matched or result.intent is None:
        return ()
    names = ROUTE_FACETS.get(result.intent, ())
    return tuple(sorted(name for name in names if name not in result.slots))


# ---------------------------------------------------------------- parsing

def _normalise(line):
    text = (line or "")
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"\s+", " ", text)
    return text.strip().strip(_TRAILING).lower()


def _clean_slots(groups, match=None):
    """Groups -> slots, or None when a captured value is not a usable value.

    A level outside 1-60 is not a level the leveling route takes, so the
    template that captured it does not count as a match. A number followed by a
    gold unit is not a level: that group is dropped, so "what next at 50 gold"
    stays a leveling question whose level is missing instead of becoming level
    50. The low end of a range is dropped the same way, whichever part of the
    grammar captured it: "what next at 40 to 45" states a range, and answering
    for 40 would invent the level the player did not give. Numbers are ints; ids
    are a comma list in the order said; a slug is the
    route's own shape, and a profession is one the recipe database carries.
    """
    slots = {}
    for key, value in groups.items():
        if value is None:
            continue
        value = value.strip()
        if not value:
            continue
        if key in ("id", "level"):
            try:
                number = int(value)
            except ValueError:
                return None
            if key == "level":
                if not 1 <= number <= 60:
                    return None
                if gold_follows(match, key) or range_follows(match, key):
                    continue
            if key == "id" and number < 1:
                return None
            slots[key] = number
        elif key == "ids":
            ordered = []
            for token in re.findall(r"\d{1,7}", value):
                if token not in ordered:
                    ordered.append(token)
            if not ordered:
                return None
            slots[key] = ",".join(ordered)
        elif key == "professions":
            resolved = resolve_professions(value)
            if resolved is None:
                return None
            slots[key] = resolved
        elif key in ("slug", "character", "player"):
            slug = slugify(value)
            if slug is None:
                return None
            slots[key] = slug
        elif key == "class":
            if value.casefold() not in TALENT_CLASSES:
                return None
            slots[key] = value.capitalize()
        else:
            cleaned = value.strip(_TRAILING)
            if not cleaned:
                return None
            slots[key] = cleaned
    return slots


def _ranked(text, rules):
    """Every usable (priority, -order, rule, slots), best first."""
    found = []
    for order, rule in enumerate(rules):
        match = rule.pattern.search(text)
        if match is None:
            continue
        slots = _clean_slots(match.groupdict(), match)
        if slots is None:
            continue
        found.append((rule.priority, -order, rule, slots))
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return found


def _is_quoted(text):
    """True when the whole line sits inside one pair of quotes."""
    text = (text or "").strip()
    return (len(text) > 1
            and any(text[0] == left and text[-1] == right
                    for left, right in _QUOTE_PAIRS))


def _bare_candidates(text, quoted=False):
    """The candidates for a line that looks like a bare name or id, else None.

    Shape, not meaning: this cannot know that "thunderfury" names both an item
    and a quest without reading a database, and it must not read one. What it
    can say is that the line is a name and nothing else — a keyboard mash (no
    vowel in a long token), a symbol, an interface word, a scaffolding word
    ("professions", "respec", "layer", "install", "addon", "quest", "level")
    and a line that opens a question ("do …", "how …", "can i …") are all
    something else, so they get the menu instead of a fake entity.

    A false ambiguity is worse than a menu: it invites a visitor to choose
    between two pages, one of which the parser invented, and then dispatches on
    their answer. So the line has to read as a name on its face. Quoting it
    (`"the deadmines"`) is how a visitor says "this is a name, not a sentence",
    and it is the only thing that overrules the question opener; a scaffolding
    word rules the line out either way, quoted or not.
    """
    if re.fullmatch(r"\d{1,7}", text):
        # Above 60 a number can only be an item id or a quest id. Inside 1-60 it
        # is also a level the leveling route takes, and the line says nothing
        # that chooses between them, so all three pages are named and none is
        # picked. That is the bare "43" case: the honest answer is a question.
        return (("item", "leveling", "quest") if 1 <= int(text) <= 60
                else ("item", "quest"))
    if not _NAME_SHAPE.fullmatch(text):
        return None
    tokens = [token for token in re.split(r"[\s.,]+", text) if token]
    if not tokens or len(tokens) > 6:
        return None
    if any(token in _ENTITYLESS_WORDS for token in tokens):
        return None
    if not quoted and tokens[0] in SENTENCE_OPENERS:
        return None
    if len(tokens) > 1 and all(token.isdigit() for token in tokens):
        return None          # a bare list of numbers is not a name
    if not any(len(token) >= 3 for token in tokens):
        return None
    for token in tokens:
        if len(token) >= 6 and not _VOWEL.search(token):
            return None
    return ("item", "quest")


def _resolve(text, rules, quoted=False, read_conn=None):
    found = _ranked(text, rules)
    entity = entity_request(text)
    if entity is not None:
        name = entity[0]
        # Entity-specific cues beat generic search, but not a more specific
        # unrelated question (e.g. a model question is not bare item detail).
        rule = Rule(name, re.compile(""), 90)
        found.append((90, 0, rule, {}))
        # Same ordering as _ranked; the distinct binding keeps the canary in
        # testing/ask_eval.py able to name the one sort it mutates.
        found.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    if found:
        best = found[0][0]
        top = [item for item in found if item[0] == best]
        chosen = sorted({item[2].intent for item in top})
        if len(chosen) > 1:
            return Result("ambiguous", None, {}, tuple(chosen), text)
        _, _, rule, slots = top[0]
        intent = BY_NAME.get(rule.intent)
        if entity is not None and rule.intent == entity[0] and read_conn is not None:
            _, kind, slot, term = entity
            ident = resolve_entity(read_conn, kind, term)
            if ident is None:
                return Result("matched", "search", {"q": term}, (), text)
            slots[slot] = str(ident) if slot == "ids" else ident
        declared = (intent.slots + intent.optional) if intent is not None else ()
        return Result("matched", rule.intent,
                      fill_slot_values(declared, text, slots), (), text)
    candidates = _bare_candidates(text, quoted=quoted)
    if candidates:
        return Result("ambiguous", None, {}, candidates, text)
    return Result("menu", MENU, {}, (), text)


def parse(line, read_conn=None):
    """A line of text -> a Result. Unmatched input is the menu, never a guess.

    Quoting is read from the raw line, because `_normalise` strips the quotes
    before the shape test can see them: a visitor says "this is a name, not a
    sentence" by wrapping it, and the wrap has to survive normalisation as a
    fact about the line.
    """
    return _resolve(_normalise(line), RULES, quoted=_is_quoted(line),
                    read_conn=read_conn)


# --------------------------------------------------------------- spike seam
# SPIKE ONLY (t_760b8c2d / subagent-sa-0-73ddf04a) — nothing lands on main.
#
# One line through the vendored engine is a Result in BY_NAME's names and
# _clean_slots' validation, or the menu. This is the integration point the
# refusal-shape card grows from; parse() above is untouched, so every gate
# that reads the regex door reads the same door as before.
#
# Two facts the spike established about the engine's bytes:
#   - a range slot arrives as the engine's own float string ('33.0'), so the
#     coercion is exact: only '<digits>.0+' becomes the integer, and '33.5'
#     is not a level;
#   - a template may capture what the route does not declare (a zone, a quest
#     name, an item); those entities are dropped here, never invented into a
#     slot.
# The templates and the probes they answer live in
# testing/fixtures/hassil-spike/. The engine loads lazily — importing ask.py
# never touches vendor/ — and vendor/ goes on sys.path the way server.py
# puts it there for the site.

_FLOAT_TAIL = re.compile(r"^(\d+)\.0+$")

_SPIKE_ENGINE = None


def _spike_engine():
    """The vendored engine, loaded once: vendor/ on sys.path, then hassil."""
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    vendor = root / "vendor"
    if str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    from hassil.intents import Intents
    from hassil.recognize import recognize_best
    templates = root / "testing" / "fixtures" / "hassil-spike" / "intents.yaml"
    return Intents.from_files([templates]), recognize_best


def parse_engine(line):
    """One line through the vendored engine -> a Result. Spike-only.

    Unmatched input is the menu, never a guess. A template that names an
    intent the table does not carry is a template bug and raises: the table
    is the contract, and a silent fallback would be the guess this door
    exists to refuse.
    """
    global _SPIKE_ENGINE
    text = _normalise(line)
    if _SPIKE_ENGINE is None:
        _SPIKE_ENGINE = _spike_engine()
    intents, recognize = _SPIKE_ENGINE
    best = recognize(text, intents)
    if best is None:
        return Result("menu", None, {}, (), text)
    name = best.intent.name
    if name not in BY_NAME:
        raise ValueError(f"template intent {name!r} is not in BY_NAME — the "
                         "templates name an intent the table does not carry")
    intent = BY_NAME[name]
    declared = intent.slots + intent.optional
    groups = {}
    for slot, entity in best.entities.items():
        if slot not in declared:
            continue
        value = str(entity.value)
        exact = _FLOAT_TAIL.match(value)
        groups[slot] = exact.group(1) if exact else value
    slots = _clean_slots(groups, match=None)
    if slots is None:
        return Result("menu", None, {}, (), text)
    return Result("matched", name, slots, (), text)


# ---------------------------------------------------------------- the manifest

def _matrix_rows(text):
    """The capability matrix from CAPABILITIES.md, as stripped cell lists."""
    rows, inside = [], False
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            inside = False
            continue
        cells = [cell.strip().strip("`").strip()
                 for cell in line.strip().strip("|").split("|")]
        if tuple(cells) == _MATRIX_HEADER:
            inside = True
            continue
        if not inside:
            continue
        if all(cell and set(cell) <= {"-", ":"} for cell in cells):
            continue
        rows.append(cells)
    return rows


def route_slots(route):
    """The slot names a route template takes, in the order it takes them.

    Path placeholders first, then query keys whose value is a placeholder. A
    literal query value (`report=1`) is the route's own switch, not a slot the
    visitor fills, so it is not one.
    """
    path, _, query = route.partition("?")
    slots = list(_PLACEHOLDER.findall(path))
    for pair in query.split("&") if query else ():
        key, _, value = pair.partition("=")
        if _PLACEHOLDER.fullmatch(value or ""):
            slots.append(key)
    return tuple(slots)


def audit_manifest(text, intents=None):
    """Every routed row has exactly one intent at that route.

    A row is routed when it names a route and its page exists: `shipped`, or
    `not-yet` with a route — the page is built and refuses by name until its
    data arrives, so a question about it still lands on the page that explains
    why. One row is the exception and it is named, not inferred: the row whose
    route is `SURFACE_ROUTE` is `/ask` itself — the door, not an answer, because
    its answers are the other rows' documents. It must exist exactly once and
    the table must not repeat it. A row whose route is `NO_ROUTE` is CLI-first
    and is not a visit surface at all, so it is not an intent either.

    Returns a list of problems; empty means the table and the manifest agree.
    `intents` is injectable so the self-test can prove a drift is caught.
    """
    intents = INTENTS if intents is None else intents
    problems = []
    rows = [row for row in _matrix_rows(text) if len(row) == 6]
    shipped = [row for row in rows if row[5] == "shipped"]
    surfaces = [row for row in shipped if row[4] == SURFACE_ROUTE]
    if len(surfaces) != 1:
        problems.append(f"exactly one shipped row must be the question surface "
                        f"whose route is {SURFACE_ROUTE}; found {len(surfaces)}")
    answer_rows = [row for row in rows
                   if row[4] not in (SURFACE_ROUTE, NO_ROUTE)
                   and (row[5] == "shipped" or row[5].startswith("not-yet"))]
    named = [intent for intent in intents if intent.capability is not None]

    manifest_caps = [row[0] for row in answer_rows]
    table_caps = [intent.capability for intent in named]
    if manifest_caps != table_caps:
        missing = [cap for cap in manifest_caps if cap not in table_caps]
        extra = [cap for cap in table_caps if cap not in manifest_caps]
        problems.append(
            "the intent table and CAPABILITIES.md name different capabilities "
            f"or the same ones in a different order; missing from the table "
            f"{missing}, not in the manifest {extra}")

    by_capability = {row[0]: row for row in answer_rows}
    for intent in named:
        row = by_capability.get(intent.capability)
        if row is None:
            continue
        if intent.route != row[4]:
            problems.append(f"{intent.name}: route {intent.route!r} is not the "
                            f"manifest's {row[4]!r}")
        expected = route_slots(row[4])
        if intent.slots != expected:
            problems.append(f"{intent.name}: slots {intent.slots} do not match "
                            f"the slots of {row[4]!r} ({expected})")
        if intent.kind not in ("query", "action"):
            problems.append(f"{intent.name}: kind {intent.kind!r} is neither "
                            "query nor action")

    reserved = [intent for intent in intents if intent.capability is None]
    if len(reserved) != 1 or reserved[0].name != MENU:
        problems.append(f"exactly one intent with no capability must be the menu; "
                        f"found {[intent.name for intent in reserved]}")
    else:
        if reserved[0].route is not None or reserved[0].slots:
            problems.append("the menu intent must have no route and no slots")
        if reserved[0].kind != "menu":
            problems.append(f"the menu intent has kind {reserved[0].kind!r}")

    names = [intent.name for intent in intents]
    if len(set(names)) != len(names):
        problems.append(f"duplicate intent names in {names}")
    return problems


def rule_problems(rules=None, intents=None):
    """Every template targets a real intent and captures only its own slots."""
    rules = RULES if rules is None else rules
    intents = INTENTS if intents is None else intents
    by_name = {intent.name: intent for intent in intents}
    problems = []
    covered = set()
    for rule in rules:
        intent = by_name.get(rule.intent)
        if intent is None:
            problems.append(f"a template targets unknown intent {rule.intent!r}")
            continue
        extra = sorted(set(rule.pattern.groupindex)
                       - set(intent.slots) - set(intent.optional))
        if extra:
            problems.append(f"{rule.intent}: template captures {extra}, which "
                            "the route does not take")
        covered.add(rule.intent)
    for intent in intents:
        if intent.name != MENU and intent.name not in covered:
            problems.append(f"{intent.name}: no template reaches this intent")
    if by_name.get(MENU) is not None and MENU in covered:
        problems.append("the menu needs no template; it is the fallback")
    return problems


def example_problems(intents=None, rules=None):
    """Every declared phrasing must resolve to its own intent."""
    intents = INTENTS if intents is None else intents
    rules = RULES if rules is None else rules
    problems = []
    for intent in intents:
        for line in intent.examples:
            if (any(slot in intent.slots for slot in ("id", "ids"))
                    and re.search(r"(?<![\w])#?\d+\b", line)):
                problems.append(f"{intent.name}: bare entity integer in example {line!r}")
            result = _resolve(_normalise(line), rules)
            if result.status != "matched" or result.intent != intent.name:
                problems.append(f"{intent.name}: {line!r} resolved to "
                                f"{result.status}/{result.intent}")
    return problems


# ---------------------------------------------------------------- slot cases

# The forms a chat surface starts lying on, and the whole verdict each must
# produce: status, chosen intent (or the sorted candidates), and the values.
# A substring match would let "level 43" pass while the level was 4.
SLOT_CASES = (
    # a bare id: above the level range, so only the item and quest pages take it
    ("19019", "ambiguous", ("item", "quest"), {}),
    ("4241", "ambiguous", ("item", "quest"), {}),
    ("thunderfury", "ambiguous", ("item", "quest"), {}),
    # the same shape inside 1-60 is also a level, so it names all three pages
    ("43", "ambiguous", ("item", "leveling", "quest"), {}),
    # a range names the leveling question and no level: the low end is not
    # promoted to the slot, so the result carries none and asks for it
    ("50 to 60", "matched", "leveling", {}),
    ("levels 40 to 45", "matched", "leveling", {}),
    # arrival at 60, in the words a player arrives with
    ("just hit 60", "matched", "leveling", {"level": 60}),
    # a range with a level cue is still a range: the cue does not promote the
    # low end to the slot
    ("level 40 to 45", "matched", "leveling", {}),
    # a template captures the number it matched, not the range around it, so
    # the same rule has to hold where the cue is part of the template
    ("what next at 40 to 45", "matched", "leveling", {}),
    ("stuck at 40 to 45", "matched", "leveling", {}),
    # an en dash is what a paste or an autocorrect writes for the same range
    ("level 40–45", "matched", "leveling", {}),
    # the range template is anchored at the line's start, so a range inside
    # another question stays that question
    ("what should i craft 40-45", "matched", "auction_plan", {}),
    # an id inside a sentence, with the cue still present, and never the low
    # end of a range the player wrote
    ("what does item 868 do", "matched", "item", {"id": 868}),
    ("item 40 to 45", "menu", "menu", {}),
    # a level, written four ways
    ("at 43", "matched", "leveling", {"level": 43}),
    ("level 43", "matched", "leveling", {"level": 43}),
    ("lvl 43", "matched", "leveling", {"level": 43}),
    ("what should i quest next at 43", "matched", "leveling", {"level": 43}),
    # a slug and a display name differ only in casing; a discriminator survives
    ("character douglas", "matched", "character", {"slug": "douglas"}),
    ("character Douglas", "matched", "character", {"slug": "douglas"}),
    ("character Douglas-6796", "matched", "character", {"slug": "douglas-6796"}),
    # professions written together, canonical and shorthand
    ("plan my crafts for douglas-falcon with alchemy and herbalism", "matched",
     "auction_plan", {"character": "douglas-falcon",
                      "professions": "Alchemy,Herbalism"}),
    ("plan my crafts for douglas-falcon with alchemy+herbalism", "matched",
     "auction_plan", {"character": "douglas-falcon",
                      "professions": "Alchemy,Herbalism"}),
    ("plan my crafts for douglas-falcon with alch/herb", "matched",
     "auction_plan", {"character": "douglas-falcon",
                      "professions": "Alchemy,Herbalism"}),
    # half a phrase is not a match: a profession the recipe database does not
    # carry fills nothing rather than being dropped or normalised
    ("plan my crafts for douglas-falcon with alchemy and baking", "matched",
     "auction_plan", {"character": "douglas-falcon"}),
    # a realm is the one slot that may contain spaces
    ("plan my crafts for douglas-falcon on the venture co realm with alchemy",
     "matched", "auction_plan",
     {"character": "douglas-falcon", "realm": "the venture co",
      "professions": "Alchemy"}),
    # gold is gold: never a level, and never an id
    ("what should i craft with 500g", "matched", "auction_plan",
     {"budget_g": 500}),
    ("what should i craft with 50 gold", "matched", "auction_plan",
     {"budget_g": 50}),
    ("what next at 500g", "matched", "leveling", {}),
    # an optional slot the contract names and the route string omits
    ("plan my crafts for douglas-falcon with alchemy as alliance", "matched",
     "auction_plan", {"character": "douglas-falcon", "professions": "Alchemy",
                      "faction": "Alliance"}),
    # a talent question names the class; the level is captured when it is said,
    # and named as missing when it is not
    ("talents for a mage at 40", "matched", "talents", {"class": "Mage", "level": 40}),
    ("mage talents at 60", "matched", "talents", {"class": "Mage", "level": 60}),
    ("what talents should a mage take", "matched", "talents", {"class": "Mage"}),
    ("talent tree for a warlock at 40", "matched", "talents",
     {"class": "Warlock", "level": 40}),
    # a class the nine do not include is not a class: the level survives and the
    # page asks for the class instead of accepting a name the client does not have
    ("talents for a bard at 40", "matched", "talents", {"level": 40}),
    # the acquisition question, in the four shapes a player types. Each names an
    # entity, so each is the search intent's — the capability that turns a name
    # into an id — and never the menu the bare sentence used to land on.
    ("where do i get linen cloth", "matched", "search", {"q": "linen cloth"}),
    ("where do i find arcanite bar", "matched", "search", {"q": "arcanite bar"}),
    ("where to farm arcanite", "matched", "search", {"q": "arcanite"}),
    ("where does thunderfury come from", "matched", "search",
     {"q": "thunderfury"}),
    # the acquisition verb in front of a destination is still a level question
    # with no level said, and never a name: "to 60" is not a thing to search for
    ("where do i get to 60", "menu", "menu", {}),
)


def slot_case_problems(rules=None):
    """Every line above must produce its whole verdict, not a plausible one."""
    rules = RULES if rules is None else rules
    problems = []
    for line, status, target, slots in SLOT_CASES:
        result = _resolve(_normalise(line), rules)
        got = result.candidates if status == "ambiguous" else result.intent
        if (result.status, got, result.slots) != (status, target, slots):
            problems.append(f"{line!r}: expected {status} {target} {slots}, got "
                            f"{result.status} {got} {result.slots}")
    return problems


def slot_problems(intents=None):
    """The slot vocabulary is closed, and optional means the contract's list."""
    intents = INTENTS if intents is None else intents
    problems = list(vocabulary_problems(intents))
    for intent in intents:
        overlap = sorted(set(intent.slots) & set(intent.optional))
        if overlap:
            problems.append(f"{intent.name}: {overlap} are both required and "
                            "optional")
        extra = sorted(set(intent.optional) - set(OPTIONAL_SLOTS))
        if extra:
            problems.append(f"{intent.name}: optional slot(s) {extra} are not "
                            f"named by the contract ({list(OPTIONAL_SLOTS)})")
    return problems


# ---------------------------------------------------------------- candidate cases

# The line a surface gets wrong when the shape test is too generous: a question
# asked with scaffolding words, and a single scaffolding word on its own, must be
# the menu rather than an item/quest ambiguity. The last group is the guard rail
# — the two real ambiguities the design signs off on, a two-word name, and a
# quoted name — because a fix that silences real ambiguity looks like success.
CANDIDATE_CASES = (
    # not a name: a scaffolding word anywhere, and no template claims the line
    ("what layer am i on", "menu", ()),
    ("do respec costs drop weekly", "menu", ()),
    ("can i get a different layer", "menu", ()),
    ("layer", "menu", ()),
    ("professions", "menu", ()),
    ("respec", "menu", ()),
    # a line that opens with a question word is a sentence, not a name
    ("can i get a different one", "menu", ()),
    ("the deadmines", "menu", ()),
    # the real ambiguities, which the shape test must never silence
    ("thunderfury", "ambiguous", ("item", "quest")),
    ("quel'serrar", "ambiguous", ("item", "quest")),
    # two content words and no cue: a name the parser cannot resolve, so it asks
    ("lionheart helm", "ambiguous", ("item", "quest")),
    # quoting is how a visitor says "this is a name, not a sentence"
    ('"the deadmines"', "ambiguous", ("item", "quest")),
)


def candidate_problems(rules=None):
    """Every line above must produce its whole verdict, not a plausible one."""
    rules = RULES if rules is None else rules
    problems = []
    for line, status, target in CANDIDATE_CASES:
        result = parse(line) if rules is RULES else _resolve(
            _normalise(line), rules, quoted=_is_quoted(line))
        got = result.candidates if status == "ambiguous" else result.intent
        want = target if status == "ambiguous" else MENU
        if (result.status, got) != (status, want):
            problems.append(f"{line!r}: expected {status} {want}, got "
                            f"{result.status} {got}")
    return problems


# ---------------------------------------------------------------- self-test

FORBIDDEN_IMPORTS = ("time", "datetime", "random", "socket", "urllib", "http")


def _acceptance_problems(rules):
    """The three cases the card is signed off on."""
    problems = []
    result = _resolve("what should i quest next at 43", rules)
    if (result.status, result.intent, result.slots) != ("matched", "leveling",
                                                        {"level": 43}):
        problems.append("'what should i quest next at 43' must be leveling/43, "
                        f"got {result.status}/{result.intent}/{result.slots}")
    result = _resolve("thunderfury", rules)
    if result.status != "ambiguous" or result.candidates != ("item", "quest"):
        problems.append("'thunderfury' must be ambiguous between item and quest, "
                        f"got {result.status}/{result.candidates}")
    if result.intent is not None:
        problems.append("'thunderfury' picked an intent; ambiguity must not")
    result = _resolve("zxcvbnm", rules)
    if (result.status, result.intent) != ("menu", MENU):
        problems.append(f"'zxcvbnm' must be the menu, got {result.status}/{result.intent}")
    result = _resolve("what next", rules)
    if (result.status, result.intent, result.slots, result.missing) != (
            "matched", "leveling", {}, ("level",)):
        problems.append("'what next' must be leveling with the level missing, "
                        f"got {result.status}/{result.intent}/{result.slots}/"
                        f"{result.missing}")
    # The install is the one ask the site is obliged to answer rather than
    # refuse. All three ways a player asks it have to land on the page, and
    # "import my addon dump" has to stay the upload: the ask that reads a file
    # must not become the ask that explains the file.
    for line in ("how do i install the addon", "where do i download it",
                 "the addon isn't showing up", "addon not working"):
        result = _resolve(line, rules)
        if (result.status, result.intent) != ("matched", "addon_install"):
            problems.append(f"{line!r} must be addon_install, got "
                            f"{result.status}/{result.intent}")
    if _resolve("import my addon dump", rules).intent != "dump_upload":
        problems.append("'import my addon dump' must stay the upload")
    # "What professions should I take" is answered for its gold half and refused
    # for its power half on the same page, so every phrasing a player arrives
    # with has to reach that page rather than the menu.
    for line in ("best professions in wow forever",
                 "what professions should i take",
                 "which profession makes the most gold",
                 "which professions are worth leveling for gold"):
        result = _resolve(line, rules)
        if (result.status, result.intent) != ("matched", "profession_gold"):
            problems.append(f"{line!r} must be profession_gold, got "
                            f"{result.status}/{result.intent}")
    return problems


def _reply_problems(carry=True):
    """The three refusal states as documents, and the follow-up that closes one.

    `carry=False` reads the second line as a fresh parse — the defect the
    self-test plants to prove this check can go red.
    """
    problems = []
    missing = _resolve("what next", RULES)
    document = to_document(missing)
    if (document["status"], document["intent"]["name"]) != ("matched", "leveling"):
        problems.append(f"'what next' must carry leveling, got {document}")
    if [row["slot"] for row in document["missing"]] != ["level"]:
        problems.append(f"'what next' must name the level, got {document['missing']}")
    completed = resume(document, "43") if carry else parse("43")
    if (completed.status, completed.intent, completed.slots) != (
            "matched", "leveling", {"level": 43}):
        problems.append("'43' after 'what next' must complete the leveling "
                        f"question, got {completed}")
    if parse("43").status != "ambiguous":
        problems.append("a bare '43' with nothing carried must stay ambiguous")
    if resume(document, "help").status != MENU:
        problems.append("'help' after a carried intent must still be the menu")
    if resume(document, "flip scan").intent != "flip_scan":
        problems.append("a new question must outrank the carried intent")

    # The same follow-up written as a sentence. A column's second line is "43";
    # its third is "what about 44". The wrapper may only complete a pending
    # question — with nothing pending the line is the menu — and a value the
    # slot refuses is still refused, wrapper or not.
    for line, want in (("what about 44", 44), ("and 44?", 44),
                       ("what about at 45", 45), ("and what about 46", 46)):
        completed = resume(document, line)
        if (completed.status, completed.intent, completed.slots) != (
                "matched", "leveling", {"level": want}):
            problems.append(f"{line!r} after 'what next' must complete level "
                            f"{want}, got {completed.status}/{completed.intent}/"
                            f"{completed.slots}")
    if resume(document, "what about 99").status == "matched":
        problems.append("a wrapper around an out-of-range level was accepted")
    if parse("what about 44").status != MENU:
        problems.append("a follow-up wrapper with nothing pending must be the menu")

    ambiguous = to_document(_resolve("thunderfury", RULES))
    if [row["name"] for row in ambiguous["candidates"]] != ["item", "quest"]:
        problems.append(f"'thunderfury' must offer item and quest, got "
                        f"{ambiguous['candidates']}")
    if ambiguous["intent"] is not None:
        problems.append("an ambiguity must carry no intent")

    menu_document = to_document(_resolve("zxcvbnm", RULES))
    if [row["capability"] for row in menu_document["intents"]] != [
            intent.capability for intent in menu()]:
        problems.append("the menu document must list every visitor intent, in "
                        "manifest order")
    return problems


def self_test(manifest_text=None):
    """Prove the table matches the manifest, and that the checks can go red."""
    from pathlib import Path

    if manifest_text is None:
        manifest_text = Path(__file__).with_name("CAPABILITIES.md").read_text(
            encoding="utf-8")
    failures = 0

    def check(label, problems):
        nonlocal failures
        if problems:
            failures += 1
            print(f"FAIL {label}")
            for problem in problems:
                print(f"  {problem}")
        else:
            print(f"PASS {label}")

    check("manifest", audit_manifest(manifest_text))
    check("rules", rule_problems())
    check("examples", example_problems())
    planted_examples = tuple(replace(intent, examples=("item 19019",))
                             if intent.name == "item" else intent
                             for intent in INTENTS)
    check("canary: bare entity integer in example", [] if any(
        "item: bare entity integer" in problem
        for problem in example_problems(intents=planted_examples))
          else ["the item example's bare integer was not refused by name"])
    check("acceptance", _acceptance_problems(RULES))
    check("candidates", candidate_problems())
    check("reply", _reply_problems())
    check("slots vocabulary", slot_problems())

    source = Path(__file__).read_text(encoding="utf-8")
    imports = [name for name in FORBIDDEN_IMPORTS
               if re.search(rf"^\s*(?:from|import)\s+{name}\b", source, re.MULTILINE)]
    check("no clock, no network, no randomness", 
          [f"ask.py imports {name}" for name in imports])

    # One line per slot case, so "all passing" is readable and a miss names the
    # line, the verdict expected and the verdict produced.
    print(f"slot cases ({len(SLOT_CASES)}):")
    slot_problems_found = slot_case_problems()
    for line, status, target, want in SLOT_CASES:
        result = _resolve(_normalise(line), RULES)
        got = result.candidates if status == "ambiguous" else result.intent
        ok = (result.status, got, result.slots) == (status, target, want)
        print(f"  {'PASS' if ok else 'FAIL'} {line!r} -> {result.status} "
              f"{got} {result.slots}")
    if slot_problems_found:
        failures += 1
        for problem in slot_problems_found:
            print(f"  {problem}")

    # Canary 1: a manifest with a row missing must be reported, not passed.
    without = "\n".join(line for line in manifest_text.splitlines()
                        if "| flip scan |" not in line)
    check("canary: a dropped manifest row",
          [] if audit_manifest(without) else
          ["a manifest missing the flip-scan row passed the audit"])

    # Canary 2: one route typo must be reported.
    broken = tuple(replace(intent, route="/no-such-route")
                   if intent.name == "flip_scan" else intent
                   for intent in INTENTS)
    check("canary: a route typo",
          [] if audit_manifest(manifest_text, broken) else
          ["a broken route passed the audit"])

    # Canary 3: the question surface is the door every answer travels through.
    # Drop its row and the audit must say so, or a visit could lose the only
    # route that names the other rows.
    without_surface = "\n".join(line for line in manifest_text.splitlines()
                                if SURFACE_ROUTE not in line)
    check("canary: a dropped question-surface row",
          [] if audit_manifest(without_surface) else
          [f"a manifest with no {SURFACE_ROUTE} row passed the audit"])

    # Canary 4: a template that claims a bare name must break the acceptance
    # case, which is the rule this module exists to keep.
    rogue = (_rule("item", r"^thunderfury$", 100),) + RULES
    check("canary: a template that claims a bare name",
          [] if _acceptance_problems(rogue) else
          ["a rogue template made 'thunderfury' matched and the case stayed green"])

    # Canary 4b: a template that claims a scaffolding line. A line that is a
    # question about the interface — not a name — must not be turned into an
    # entity by a new template, or "a scaffolding word is not a name" is a claim
    # no test holds.
    rogue_scaffold = (_rule("item", r"^what layer.*$", 100),) + RULES
    check("canary: a template that claims a scaffolding line",
          [] if candidate_problems(rogue_scaffold) else
          [f"a rogue template answered {CANDIDATE_CASES[0][0]!r} and the "
           "candidate check stayed green"])

    # Canary 5: a follow-up read as a fresh parse. Without the carry, "43" is a
    # bare number and the leveling question is gone, so the reply check must go
    # red — otherwise "one number completes it" is a claim no test holds.
    check("canary: a follow-up without the carried intent",
          [] if _reply_problems(carry=False) else
          ["a fresh parse of '43' passed the reply check"])

    # Canary 6: a template that reads a bare number as a level. The "43" case
    # must break, or the number a player is most likely to type silently becomes
    # a level with no cue in the line.
    rogue_level = (_rule("leveling", r"^(?P<level>\d{1,2})$", 100),) + RULES
    check("canary: a template that reads a bare number as a level",
          [] if slot_case_problems(rogue_level) else
          ["a rogue template made bare '43' a level and the slot cases stayed green"])

    # Canary 7: an alias pointing at a profession the recipe database does not
    # carry must be reported, or the closed vocabulary is only closed on paper.
    check("canary: a profession alias outside the database",
          [] if vocabulary_problems(INTENTS, aliases={"alch": "Baking"}) else
          ["an alias to a profession the database does not carry passed"])

    if failures:
        print(f"FAIL self-test: {failures} check(s) failed")
        return 1
    print("PASS self-test: the table matches the manifest and every planted "
          "defect went red")
    return 0


# ---------------------------------------------------------------- the reply

# What a route slot takes, and one value it accepts. The description is the
# slot's own domain; the example is a value the follow-up parser accepts, so the
# page can offer a line that works instead of a free-text prompt.
SLOT_FORMS = {
    "level": ("a whole number from 1 to 60", "43"),
    "id": ("an item or quest id", "19019"),
    "ids": ("one or more quest ids, comma separated", "3371, 3372"),
    "q": ("a name to search for", "thunderfury"),
    "slug": ("a character's first-last slug", "ada-lovelace"),
    "character": ("a character's first-last slug", "ada-lovelace"),
    "player": ("a character's first-last slug", "ada-lovelace"),
    "race": ("a race name", "Human"),
    "professions": ("one or more professions, comma separated",
                    "Alchemy, Enchanting"),
    "realm": ("a realm name", ""),
    "class": ("one of the nine class names", "mage"),
}

# The line a visitor can say to complete a carried intent, one pattern per slot.
# A follow-up is a value read against the slot the page asked for, never matched
# against the whole template table again.
_FOLLOWUP = {
    "level": re.compile(r"^(?:at\s+|level\s+)?(?P<level>\d{1,2})$"),
    "id": re.compile(r"^(?:id\s+)?#?(?P<id>\d{1,7})$"),
    "ids": re.compile(r"^(?:quests?\s+)?#?"
                      r"(?P<ids>\d{1,7}(?:\s*(?:,|and|&)\s*#?\d{1,7})*)$"),
    "slug": re.compile(r"^(?:character\s+)?(?P<slug>" + _SLUG + r")$"),
    "character": re.compile(r"^(?:character\s+)?(?P<character>" + _SLUG + r")$"),
    "player": re.compile(r"^(?:character\s+)?(?P<player>" + _SLUG + r")$"),
    "race": re.compile(r"^(?P<race>[a-z][a-z' -]{2,20})$"),
    "professions": re.compile(r"^(?P<professions>[a-z][a-z' -]{2,40}"
                              r"(?:\s*,\s*[a-z][a-z' -]{2,40})*)$"),
    "realm": re.compile(r"^(?P<realm>[a-z][a-z' -]{2,30})$"),
    "q": re.compile(r"^(?P<q>.+)$"),
    "class": re.compile(r"^(?:class\s+)?(?P<class>" + _CLASS + r")$"),
}

# The conversational wrapper a follow-up arrives in, stripped only when a slot
# is already pending: after "what next" a column's next line is "43", and the
# line after that is usually "what about 44". The wrapper is removed from the
# front only, and what remains must still be exactly one value for the slot the
# page asked for, so a wrapper can complete a question and never start one.
_FOLLOWUP_WRAPPER = re.compile(
    r"^(?:and|but)\s+(?:what|how)\s+about\s+"
    r"|^(?:what|how)\s+about\s+"
    r"|^(?:and|so|ok|okay)\b[,:]?\s+",
    re.IGNORECASE)
_FOLLOWUP_TRAILING = " ?!.,;:"


def _followup_forms(text):
    """The line, then the line with a conversational wrapper taken off.

    The exact line comes first, so "43" is never rewritten. A wrapper is
    stripped at most twice, because that is how "and what about 44" arrives;
    the remainder is still required to be one slot value, never a sentence.
    """
    yield text
    trimmed = text.strip(_FOLLOWUP_TRAILING)
    for _ in range(2):
        stripped = _FOLLOWUP_WRAPPER.sub("", trimmed, count=1).strip(
            _FOLLOWUP_TRAILING).strip()
        if not stripped or stripped == trimmed:
            break
        trimmed = stripped
        yield stripped


def slot_label(slot):
    """`character` -> `Character`: the row label a page shows for a slot."""
    return slot.replace("_", " ").capitalize()


def say_form(intent, slots=None):
    """The line shape that reaches this intent: `/item/{id}` -> `item <id>`.

    Derived from the route, never written by hand. A slot the visitor has
    already supplied is filled in, so an ambiguous `3371` offers `item 3371`
    rather than a template the visitor would have to finish themselves.
    """
    slots = slots or {}
    words = []
    for piece in (intent.route or "").split("?", 1)[0].strip("/").split("/"):
        match = _PLACEHOLDER.fullmatch(piece)
        if match is None:
            words.append(piece)
            continue
        value = slots.get(match.group(1))
        words.append(str(value) if value is not None else f"<{match.group(1)}>")
    return " ".join(words)


def _entry(name, slots=None):
    """One intent as a page row: what it answers, a real phrasing, its shape."""
    intent = BY_NAME[name]
    slots = dict(slots or {})
    return {
        "name": intent.name,
        "capability": intent.capability,
        "example": intent.examples[0] if intent.examples else say_form(intent),
        "say": say_form(intent, slots),
        "slots": {key: value for key, value in slots.items()
                  if key in intent.slots + intent.optional},
    }


def to_document(result):
    """A Result as the reply page's document: one shape for three statuses.

    Renderer-neutral on purpose, and URL-free: the table's own words, a line
    that reaches each route, the slots already given, and the fields the route
    still needs. A surface adds hrefs; it never has to reconstruct a meaning.

    A matched result with nothing missing is not a reply — it is dispatched, so
    its document is an intent entry and nothing else.
    """
    document = {"line": result.text, "status": result.status, "intent": None,
                "slots": dict(result.slots), "missing": [], "candidates": [],
                "intents": []}
    if result.intent is not None and result.intent != MENU:
        document["intent"] = _entry(result.intent, result.slots)
    for slot in result.missing:
        takes, example = SLOT_FORMS.get(slot, ("a value", ""))
        document["missing"].append({"slot": slot, "label": slot_label(slot),
                                    "takes": takes, "say": example})
    if result.status == "ambiguous":
        # A bare number is an id, so each candidate's shape can be shown with
        # it filled: `item 3371` beside `quest 3371`.
        by_id = ({"id": int(result.text)}
                 if re.fullmatch(r"\d{1,7}", result.text) else result.slots)
        document["candidates"] = [_entry(name, by_id)
                                  for name in result.candidates]
    elif result.status == MENU:
        document["intents"] = [_entry(intent.name) for intent in menu()]
    return document


def _carried(document):
    """The pending Result a reply document carries, or None.

    The document is untrusted: only the slots the intent declares are kept, and
    a value the route would refuse is dropped rather than carried forward.
    """
    if not isinstance(document, dict) or document.get("status") != "matched":
        return None
    entry = document.get("intent")
    name = entry.get("name") if isinstance(entry, dict) else entry
    intent = BY_NAME.get(name or "")
    if intent is None or intent.name == MENU:
        return None
    slots = document.get("slots") or {}
    if not isinstance(slots, dict):
        return None
    kept = _clean_slots({key: str(value) for key, value in slots.items()
                         if key in intent.slots + intent.optional})
    if kept is None:
        return None
    return Result("matched", intent.name, kept, (),
                  str(document.get("line") or ""))


def _completion(pending, text):
    """The carried intent completed by `text` as its next missing slot.

    The line is tried as itself first, then with a conversational wrapper
    removed ("what about 44", "and 43?"), because a column's follow-up arrives
    in a sentence far more often than as a bare value. Every form still has to
    be exactly one value for the slot the previous turn asked for: the wrapper
    is a politeness, not a licence to read a sentence as a slot.
    """
    if not pending.missing:
        return None
    slot = pending.missing[0]
    pattern = _FOLLOWUP.get(slot)
    if pattern is None:
        return None
    for candidate in _followup_forms(text):
        if any(token in META_WORDS
               for token in re.split(r"[\s.,]+", candidate) if token):
            continue
        match = pattern.fullmatch(candidate)
        if match is None:
            continue
        values = _clean_slots(match.groupdict())
        if not values or set(values) != {slot}:
            continue
        slots = dict(pending.slots)
        slots.update(values)
        return Result("matched", pending.intent, slots, (), pending.text)
    return None


def resume(document, line, read_conn=None):
    """A second line answering a reply page: the carried intent, completed.

    Design's follow-up is a slot override on the last turn, not a fresh parse:
    after "what next" the page asks for a level, so "43" completes the leveling
    question instead of becoming a bare number that fits an item and a quest.
    A line that is itself a confident match for another intent starts a new
    turn — that is the one case where the carried intent loses.
    """
    pending = _carried(document)
    result = parse(line, read_conn=read_conn)
    if pending is None or result.intent == pending.intent:
        return result
    return _completion(pending, result.text) or result

if __name__ == "__main__":
    import sys
    sys.exit(self_test())
