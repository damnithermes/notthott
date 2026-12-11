"""The words a page uses when a fact is absent, judged per surface.

A cell that states a value where the data has none is the defect this module
exists for: `0 - 1 Damage` claims a minimum the row never carried, and
`0 bytes` claims a file the probe never wrote. The wrapper carries the machine
answers (`value`, `reason`, `source`); the sentence is chosen by the surface
that draws it, because "the probe wrote no file" and "the dump's sha256 was
never taken" are different facts, and one registry phrase made them read the
same.

Two rules:

1. **A fact column names its absence; an optional detail may stay blank.** A
   vendor's title line is detail, so a row without one keeps its blank cell. A
   drop's Type and a quest reward's Effect are facts about the row and say so.
2. **The sentence is judged per surface.** The six surfaces this card named
   carry their own sentence in `SURFACES`. A surface not named there still
   resolves its reason through `phrase`, the closed set the wrapper carries; a
   new surface is a decision, not a spelling.

The reason set stays closed on purpose:

  not_recorded    the build has no value for this fact (a row or column absent,
                  or the client recorded a null)
  not_computed    this site owns the derivation and did not derive it (the fact
                  is a function of a value the row does not carry)
  no_data         the source cannot be read here (a table missing or unreadable,
                  a dataset this host cannot open)
  not_applicable  the request makes the fact meaningless (a return on a spend
                  of nothing)

A hole has two shapes, and both live here:

  - **a judged sentence for a surface** (`TIMELINE_SIZE_UNWRITTEN`,
    `client_fact`, and the rest of `SURFACES`), passed to `missing` as `text`.
  - **a reason-carrying wrapper for a key the builder has and a value it does
    not** (`missing`):::

        {"value": null, "reason": "<code>", "source": "<which index or export>",
         "text": "<the surface's sentence>"}

    A builder that receives a null from a JSON document cannot tell the
    renderer *why* it is null, so the wrapper carries the closed-set code and
    the index it looked in. The renderer resolves the sentence (`sentence_of`)
    and sends the source to a tooltip: evidence for a reviewer, not reading
    matter for the visitor. `text_of` and `labelled` are the prose lookups that
    used to be `str(value)`; `unnamed` is the safety net for a bare null a
    builder let through, never the contract.

What is not in here, deliberately:

  - "Sharable"/"Not sharable" are facts, not absences: the client's flags bit
    is a value, and the page draws it only where the bit was read.
  - a zero is a value. A zero that means "the client records no transaction" is
    `not_applicable` at the cell that would have shown it, not a sentence here.
    The one exception is a recorded size of zero, which for the patch log's
    source means the probe wrote no file.
  - optional detail stays blank. This module is for facts; an unrecorded
    vendor's extra line is not a fact column and draws nothing.
  - the auction documents' three codes are `view.ABSENT_TEXT`'s, and
    `site_gates.py`'s `absence-phrases` case holds that table to the engine's
    own set. This module owns the site's fact-column wording.

`testing/absence_gate.py` owns the checks: every surface sentence names the
thing that is missing (not a bare reason code), each one reaches a rendered
page, and a planted placeholder per surface turns the gate red naming that
surface. It no longer asks that no two reason codes share a phrase: the codes
are machine answers, and two codes can honestly describe one sentence's fact.
"""
from __future__ import annotations

__all__ = ["REASONS", "PHRASES", "FIELDS", "SURFACES", "phrase", "named",
           "ASK_REASONS", "ask_reason",
           "missing", "is_missing", "source_of", "sentence_of", "unnamed",
           "text_of", "labelled", "client_fact",
           "TYPE_UNRECORDED", "EFFECT_UNRECORDED", "DAMAGE_MAX_UNRECORDED",
           "SOURCE_UNRECORDED",
           "TIMELINE_SIZE_UNWRITTEN", "TIMELINE_DIGEST_UNTAKEN",
           "QUEST_SHARABLE_UNREAD", "DUMP_NAME_UNRECORDED",
           "OPEN_QUESTS_UNRECORDED", "QUEST_ENDPOINTS_UNRECORDED",
           "CLASS_COLOUR_UNRECORDED"]

# The closed set, in the order a reader of a page meets them.
REASONS = ("not_recorded", "not_computed", "no_data", "not_applicable")

# The fallback phrase per code. A surface named in `SURFACES` does not use
# these; a builder that has not been given a judged sentence still resolves
# through them, so a null never becomes a Python repr.
PHRASES = {
    "not_recorded": "not recorded in this build",
    "not_computed": "not computed by this site",
    "no_data": "no data available",
    "not_applicable": "not applicable",
}

# The wrapper always has these keys. `text` is optional and rides alongside
# when the surface judged the sentence; a renderer that reads a value and gets
# a bare `None` has a builder that forgot its contract, and still names the
# absence rather than printing the Python repr.
FIELDS = ("value", "reason", "source")

# ------------------------------------------------ the judged surface sentences
#
# One sentence per surface, written for the reader of that surface. The two
# halves of the patch log's source line are separate surfaces on purpose: a size
# of zero means the probe wrote no file, while a missing sha256 means the dump
# was never hashed. Those are not the same fact and must not share words.

# The patch log's source line: a size of zero (or none) is a file the probe
# never wrote, so the cell names the file instead of printing "0 bytes".
TIMELINE_SIZE_UNWRITTEN = "the probe wrote no file, so it has no size"
# The same line's digest: a never-hashed dump, not a never-written file.
TIMELINE_DIGEST_UNTAKEN = "the dump's sha256 was never taken"

# The quest's Quick Facts row. The client carried flags but the decode did not
# produce the sharable bit: that is a fact about the unread bit, not a claim
# that the quest cannot be shared.
QUEST_SHARABLE_UNREAD = "the sharable bit was never read from the client's flags"

# An addon dump row that recorded no display name. It names the row, never "no
# source exists": the dump is the source and it is simply missing a name.
DUMP_NAME_UNRECORDED = "the dump recorded no display name for this character"

# The two leveling exports. The open-quests row and the endpoint row answer
# different questions, so they say what their own export omitted. The endpoint
# sentence is the card's one sentence for the turn-in surface.
OPEN_QUESTS_UNRECORDED = (
    "the open-quests export carries no title or startable flag for this quest")
QUEST_ENDPOINTS_UNRECORDED = "the export carries no endpoints for this quest"

# The comments roster drops a member with no name (a stranger invented at
# request time); a member with no class colour is still drawn, and the disc
# says the roster never recorded the colour instead of painting the grey.
CLASS_COLOUR_UNRECORDED = "the roster recorded no class colour"


def client_fact(field):
    """The client export cell's sentence for the field it does not carry.

    The field is the reader's noun ("name", "quality", "item level"), not the
    export's column, because the cell sits under the header the reader sees.
    """
    return f"the build does not carry the {field}"


# The surfaces the gate holds. `client_fact` is called with its sample field so
# the map is plain strings; the call sites fill in the field they draw.
SURFACES = {
    "timeline-file": (TIMELINE_SIZE_UNWRITTEN,),
    "timeline-digest": (TIMELINE_DIGEST_UNTAKEN,),
    "client-fact": (client_fact("name"),),
    "quest-sharable": (QUEST_SHARABLE_UNREAD,),
    "dump-name": (DUMP_NAME_UNRECORDED,),
    "leveling-quest": (OPEN_QUESTS_UNRECORDED, QUEST_ENDPOINTS_UNRECORDED),
    "comments-colour": (CLASS_COLOUR_UNRECORDED,),
}


def phrase(code: str) -> str:
    """The fallback phrase for `code`. An unknown code raises: the set is closed."""
    try:
        return PHRASES[code]
    except KeyError:
        raise KeyError(
            "unknown absence reason {!r}; the set is {}".format(
                code, ", ".join(REASONS))) from None


# The ask door's outcome codes. They are a second closed set, not four more
# entries in `PHRASES`: a phrase would invite a renderer to print the code's
# words where the surface already has its own sentence, and the whole point is
# that the code rides *beside* the sentence in `data-reason` so a copy edit
# stays a copy edit. (Adding them to `REASONS` would also break `phrase` and
# `absence_gate`, which require one phrase — and one consumer — per code.)
#
#   slot-missing  a slot of the matched intent was not in the line; on the
#                 menu page the route refuses it by name, on an answered page
#                 the route filled it from its own default
#   unreadable    the line resolved to no single intent (nothing matched, or
#                 more than one did), so the page is the menu/choice
#   no-route      the door handed the line to the search page, which answers
#                 no question of its own
ASK_REASONS = ("slot-missing", "unreadable", "no-route")


def ask_reason(code: str) -> str:
    """`code` if it names an ask-door outcome; an unknown code raises.

    Closed for the same reason the phrase set is: a typo is a build failure,
    not an attribute nobody reads. A surface that wants a new outcome adds a
    code here first, and the gate sees it.
    """
    if code not in ASK_REASONS:
        raise ValueError(
            "unknown ask reason {!r}; the set is {}".format(
                code, ", ".join(ASK_REASONS)))
    return code


# Search records are produced offline by loot_vendor_diff.py --absence --export.
# Runtime reads only the resulting data contract; it never opens the world dump.
SEARCH_VERDICTS = ("not held by this source", "held with zero rows",
                   "held and unread", "held and read")


def search_record(item_id, path=None):
    import json
    import os
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    target = Path(path or os.environ.get("NOTTHOTT_ABSENCE_RECORD") or
                  root / "wow-site/data/absence-search.json")
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
        if record.get("schema") != "notthott-absence-search/1":
            return None
        if int(item_id) not in record["items"]:
            return None
        sources = record["sources"]
        if not sources or len({row["source"] for row in sources}) != len(sources):
            return None
        for row in sources:
            if (row["verdict"] not in SEARCH_VERDICTS or not row["query"]
                    or len(row["pin"]) != 64):
                return None
        return record
    except (OSError, ValueError, KeyError, TypeError):
        return None


def search_sentence(item_id, record):
    """Every searched source, query and full pin; no global negative from a miss."""
    if record is None:
        return ("Recorded source search unavailable for this item; "
                "no per-item dump search is claimed.")
    entries = []
    for row in record["sources"]:
        count = row["hits"].get(str(item_id), 0)
        entries.append(f"{row['source']}: {row['verdict']}; query "
                       f"{row['query']} (:item={item_id}); {count} matching rows; "
                       f"sha256 {row['pin']}")
    return "Recorded source search: " + " | ".join(entries) + "."


def named(value, placeholder):
    """`value`, or `placeholder` when the fact was never recorded.

    `""` counts as absent because every reader in this package stores an
    unrecorded string as an empty one; `0` does not, because a recorded zero is
    a value (a vendored price of nothing, a chance of 0%) and belongs to the
    caller's own rule.
    """
    if value is None or value == "":
        return placeholder
    return value


def missing(reason, source, text=None):
    """The wrapper a builder emits where it has a key but no value.

    Raises on an unknown code instead of rendering a phrase nobody wrote: the
    set is closed so a typo is a build failure, not a page. `text` is the
    judged sentence for the surface; without it the renderer falls back to
    `phrase(reason)`, which is the honest answer only for a surface nobody has
    judged yet.
    """
    if reason not in PHRASES:
        raise ValueError(f"unknown absence reason {reason!r}; "
                         f"the set is {sorted(PHRASES)}")
    entry = {"value": None, "reason": reason, "source": source}
    if isinstance(text, str) and text:
        entry["text"] = text
    return entry


def is_missing(value):
    """True only for the wrapper shape — a dict with a null and a legal code."""
    return (isinstance(value, dict)
            and value.get("value", 1) is None
            and value.get("reason") in PHRASES)


def source_of(entry):
    """The index or export the builder names as the place the value is not."""
    return entry.get("source") or ""


def sentence_of(entry):
    """The wrapper's judged sentence, else the fallback phrase for its reason.

    The renderer calls this, never `str(value)`: a wrapper whose surface judged
    the words prints them, and one that did not still gets the closed-set
    phrase instead of a Python repr.
    """
    if isinstance(entry, dict):
        text = entry.get("text")
        if isinstance(text, str) and text:
            return text
        reason = entry.get("reason")
        if reason in PHRASES:
            return phrase(reason)
    return phrase("not_recorded")


def unnamed():
    """The wrapper a renderer substitutes for a bare null a builder let through.

    This is the safety net, not the contract: a builder that forgot to call
    ``missing`` still must not leak the word "None" onto a page, so a bare
    ``None`` reads as ``not_recorded`` against an unstated export. The gates
    assert the builders emit their own wrappers with a real source.
    """
    return missing("not_recorded", "an unstated export")


def text_of(value, render=None, text=None):
    """A wrapper's sentence, or ``render`` applied to a real datum.

    This is the lookup a prose builder calls where it used to write
    ``str(value)``. A bare ``None`` is still an absence — a builder that skipped
    the wrapper is not allowed to leak the word "None" onto a page — and takes
    the surface's ``text`` when the builder judged one.
    """
    if is_missing(value):
        return sentence_of(value)
    if value is None:
        return text or phrase(unnamed()["reason"])
    return (render or str)(value)


def labelled(label, value, render=None, text=None):
    """A datum as ``render`` makes it, or the surface's sentence for its absence.

    Prose has no table header to say which field a bare phrase belongs to, so a
    missing field names itself. A surface that judged a whole sentence passes
    it as ``text`` and the sentence replaces the label too, because it already
    names what is missing ("the probe wrote no file, so it has no size"). A
    present datum gets no label, so the sentence it was already in does not
    move.
    """
    if is_missing(value) or value is None:
        return text or f"{label} {text_of(value)}"
    return (render or str)(value)


# The named fact columns. Each is the fallback phrase for its reason, never a
# second spelling: the reward Effect is the phrase `quest.py` prints, so the CLI
# and the page quote the same bytes.
TYPE_UNRECORDED = phrase("not_recorded")
EFFECT_UNRECORDED = phrase("not_recorded")
# The item card's availability chip when `item_sources` holds no row for the
# item. A bare fragment reads as an error message in a chip that otherwise
# answers "where can I get this" (`vendor · 2 sellers`, `quest only`), so the
# subject is part of the sentence. The claim stays the registry's: the row is
# not in the build this page serves, which is not the same statement as "the
# game has no source" — the page's notice says which index was checked.
SOURCE_UNRECORDED = "source " + phrase("not_recorded")

# A damage range needs both ends. When only the maximum is recorded the page
# prints the one value it has (`1 Damage`); when only the *minimum* is recorded
# no range can be stated, so the cell names the missing end with the registry
# phrase for the same reason, not a private wording. A row with neither end
# recorded keeps no damage line at all: an item that deals no damage is not
# missing a fact. (The client writes 0 for both ends on exactly two named rows,
# and 0 for the minimum alone on 49, in the pinned build.)
DAMAGE_MAX_UNRECORDED = phrase("not_recorded")
