"""The words a page uses when a fact is absent.

Two rules, and they are deliberately not "make every absence loud":

1. **A fact column names its absence; an optional detail may stay blank.** A
   drop's Type is a fact about that row, so a row whose type was never recorded
   says so. A vendor's title line is detail: a row without one keeps its blank
   cell and the page stays quiet.
2. **One phrase, one home.** The quest CLI (`quest.py`) and the page
   (`view.py`) both say `no effect recorded`, so they import it from here rather
   than each spelling it out — a page that improves on the CLI's wording is two
   answers to one question.

A cell that states a value where the data has none is the defect this module
exists for: `0 - 1 Damage` claims a minimum the row never carried, and an empty
`<td>` under a "Type" heading reads as a type nobody named (t_c25d54d4).
"""
from __future__ import annotations

# A fact column's placeholder. Only ever used where the column is a fact about
# the row itself; an optional detail keeps its blank instead.
TYPE_UNRECORDED = "type not recorded"
EFFECT_UNRECORDED = "no effect recorded"

# A damage range needs both ends. When only the maximum is recorded the page
# prints the one value it has (`1 Damage`); when only the *minimum* is recorded
# no range can be stated, so the cell names the end that is missing. A row with
# neither end recorded keeps no damage line at all: an item that deals no damage
# is not missing a fact. (The client writes 0 for both ends on exactly two named
# rows, and 0 for the minimum alone on 49, in the pinned build.)
DAMAGE_MAX_UNRECORDED = "max not recorded"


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
