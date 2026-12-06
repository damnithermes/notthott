"""The one vocabulary for a fact this site does not hold.

Eleven phrasings for the same idea — "no known source", "Icon not read",
"level unrecorded", "no effect recorded" — is why every one of those bugs had to
be found by hand: no single place owned the words, so no gate could ask "is
every absence phrase true?". This module is that place. A renderer imports it
and prints `phrase(code)`; it never writes its own wording for an absence.

The reason set is closed on purpose. A fifth code is a decision, not a
spelling, and the four already cover the site's facts:

  not_recorded    the build has no value for this fact (a row or column absent,
                  or the client recorded a null)
  not_computed    this site owns the derivation and did not derive it (the fact
                  is a function of a value the row does not carry)
  no_data         the source cannot be read here (a table missing or unreadable,
                  a dataset this host cannot open)
  not_applicable  the request makes the fact meaningless (a return on a spend
                  of nothing)

Every fact column names its absence; an optional detail may stay blank. A
vendor's title line is detail — a row without one keeps its blank cell — while
a drop's Type and a quest reward's Effect are facts about the row and say so.
A cell that states a value where the data has none is the defect this module
exists for: `0 - 1 Damage` claims a minimum the row never carried.

A hole has two shapes, and both live here:

  - **a fixed phrase for a fact column** (`named`, and the module constants
    built from `phrase`). One phrase, one home — the quest CLI (`quest.py`) and
    the page (`view.py`) both say `no effect recorded`, so they import it from
    here rather than each spelling it out.
  - **a reason-carrying wrapper for a key the builder has and a value it does
    not** (`missing`):::

        {"value": null, "reason": "<code>", "source": "<which index or export>"}

    A builder that receives a null from a JSON document cannot tell the
    renderer *why* it is null, so the wrapper carries the closed-set code and
    the index it looked in. The renderer resolves the code through `phrase`
    and sends the source to a tooltip: evidence for a reviewer, not reading
    matter for the visitor. `text_of` and `labelled` are the prose lookups that
    used to be `str(value)`; `unnamed` is the safety net for a bare null a
    builder let through, never the contract.

What is not in here, deliberately:

  - "Sharable"/"Not sharable" are facts, not absences: the client's flags bit
    is a value, and the page draws it only where the bit was read.
  - a zero is a value. A zero that means "the client records no transaction" is
    `not_applicable` at the cell that would have shown it, not a phrase here.
  - optional detail stays blank. The registry is for facts; an unrecorded
    vendor's extra line is not a fact column and draws nothing.
  - the auction documents' three codes are `view.ABSENT_TEXT`'s, and
    `site_gates.py`'s `absence-phrases` case holds that table to the engine's
    own set. This registry owns the site's fact-column wording, which is where
    the four codes above earn their keep.

`testing/absence_gate.py` owns the checks: every phrase a seeded page renders
is a value from this table, no two codes share a phrase, and every code is
consumed by at least one rendered page (an unused phrase is a phrase nobody
checked).
"""
from __future__ import annotations

__all__ = ["REASONS", "PHRASES", "FIELDS", "phrase", "named", "ASK_REASONS",
           "ask_reason",
           "missing", "is_missing", "source_of", "unnamed", "text_of",
           "labelled",
           "TYPE_UNRECORDED", "EFFECT_UNRECORDED", "DAMAGE_MAX_UNRECORDED",
           "SOURCE_UNRECORDED"]

# The closed set, in the order a reader of a page meets them.
REASONS = ("not_recorded", "not_computed", "no_data", "not_applicable")

# One phrase per code, each a sentence fragment that is true when its reason is
# true. The text is plain and terminal-safe on purpose: the CLI and the page
# print the same bytes, so "quest.py says X, the page says Y" cannot happen.
PHRASES = {
    "not_recorded": "not recorded in this build",
    "not_computed": "not computed by this site",
    "no_data": "no data available",
    "not_applicable": "not applicable",
}

# The wrapper always has exactly these keys. A renderer that reads a value and
# gets a bare `None` has a builder that forgot its contract; the renderer still
# names the absence rather than printing the Python repr.
FIELDS = ("value", "reason", "source")


def phrase(code: str) -> str:
    """The one phrase for `code`. An unknown code raises: the set is closed."""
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


def missing(reason, source):
    """The wrapper a builder emits where it has a key but no value.

    Raises on an unknown code instead of rendering a phrase nobody wrote: the
    set is closed so a typo is a build failure, not a page.
    """
    if reason not in PHRASES:
        raise ValueError(f"unknown absence reason {reason!r}; "
                         f"the set is {sorted(PHRASES)}")
    return {"value": None, "reason": reason, "source": source}


def is_missing(value):
    """True only for the wrapper shape — a dict with a null and a legal code."""
    return (isinstance(value, dict)
            and value.get("value", 1) is None
            and value.get("reason") in PHRASES)


def source_of(entry):
    """The index or export the builder names as the place the value is not."""
    return entry.get("source") or ""


def unnamed():
    """The wrapper a renderer substitutes for a bare null a builder let through.

    This is the safety net, not the contract: a builder that forgot to call
    ``missing`` still must not leak the word "None" onto a page, so a bare
    ``None`` reads as ``not_recorded`` against an unstated export. The gates
    assert the builders emit their own wrappers with a real source.
    """
    return missing("not_recorded", "an unstated export")


def text_of(value, render=None):
    """A wrapper's phrase, or ``render`` applied to a real datum.

    This is the lookup a prose builder calls where it used to write
    ``str(value)``. A bare ``None`` is still an absence — a builder that skipped
    the wrapper is not allowed to leak the word "None" onto a page.
    """
    if is_missing(value):
        return phrase(value["reason"])
    if value is None:
        return phrase(unnamed()["reason"])
    return (render or str)(value)


def labelled(label, value, render=None):
    """A datum as ``render`` makes it, or ``label`` plus the reason's phrase.

    Prose has no table header to say which field a bare phrase belongs to, so a
    missing field names itself: "sha256 not recorded in this build", never a
    sentence with two identical holes in it. A present datum gets no label, so
    the sentence it was already in does not move.
    """
    if is_missing(value) or value is None:
        return f"{label} {text_of(value)}"
    return (render or str)(value)


# The named fact columns. Each is the registry value for its reason, never a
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
