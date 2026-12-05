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

__all__ = ["REASONS", "PHRASES", "phrase"]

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
