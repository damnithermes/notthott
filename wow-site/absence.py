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

What is not in here, deliberately:

  - "Sharable"/"Not sharable" are facts, not absences: the client's flags bit
    is a value, and the page draws it only where the bit was read.
  - a zero is a value. A zero that means "the client records no transaction" is
    `not_applicable` at the cell that would have shown it, not a phrase here.
  - optional detail stays blank. The registry is for facts; an unrecorded
    vendor's extra line is not a fact column and draws nothing.

`testing/absence_gate.py` owns the checks: every phrase a seeded page renders
is a value from this table, no two codes share a phrase, and every code is
consumed by at least one rendered page (an unused phrase is a phrase nobody
checked).
"""
from __future__ import annotations

__all__ = ["REASONS", "PHRASES", "phrase", "named",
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


def phrase(code: str) -> str:
    """The one phrase for `code`. An unknown code raises: the set is closed."""
    try:
        return PHRASES[code]
    except KeyError:
        raise KeyError(
            "unknown absence reason {!r}; the set is {}".format(
                code, ", ".join(REASONS))) from None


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
