"""The site's one spelling of absence: a phrase, or a null with a reason.

A page that prints "None", "sha256 None", "0 bytes" or "Not sharable" has turned
a value the document does not contain into a fact. The audit (`t_a555de4e`)
found six renderers doing exactly that, and the fix is not a placeholder in each
one. This module owns both shapes a hole may take on this site.

**A fixed phrase for a fact column** (``named``). A drop's Type is a fact about
that row, so a row whose type was never recorded says so; a vendor's title line
is detail, so a row without one keeps its blank cell. `0 - 1 Damage` claims a
minimum the row never carried, and an empty `<td>` under a "Type" heading reads
as a type nobody named (`t_c25d54d4`). One phrase, one home — the quest CLI
(`quest.py`) and the page (`view.py`) both say `no effect recorded`, so they
import it from here rather than each spelling it out.

**A reason-coded wrapper for a key the builder has and a value it does not**
(``missing``)::

    {"value": null, "reason": "<code>", "source": "<which index or export>"}

`reason` is a closed set, and it is the same closed set `wow-auction`'s
`router/scripts/absent.py` owns: ``not_computed`` (the producer never measured
it), ``no_data`` (the source the document reads has no row or no field) and
``not_applicable`` (the request makes the figure meaningless). The site cannot
import that module — AGENTS.md forbids a module reaching into a neighbour's
tree, and `testing/portability.py` enforces it — so the codes and their phrases
are copied verbatim rather than reinterpreted. A new code is a decision, not a
spelling: add it in both files or neither, and `site_gates.py`'s
`absence-literal` case refuses a drift in either direction.

The reason owns the phrase, so a reader who has learned one page's wording has
learned all of them. The source travels beside the phrase as a tooltip rather
than in the sentence: it is evidence for the reviewer, not reading matter for
the visitor.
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

# The closed set, copied from wow-auction/router/scripts/absent.py. Keep the
# phrases identical: a site that paraphrases a code has two spellings again.
REASONS = {
    "not_computed": "not computed for this document",
    "no_data": "not recorded in this build",
    "not_applicable": "not applicable to this request",
}

# The wrapper always has exactly these keys. A renderer that reads a value and
# gets a bare `None` has a builder that forgot its contract; the renderer still
# names the absence rather than printing the Python repr.
FIELDS = ("value", "reason", "source")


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
    if reason not in REASONS:
        raise ValueError(f"unknown absence reason {reason!r}; "
                         f"the set is {sorted(REASONS)}")
    return {"value": None, "reason": reason, "source": source}


def is_missing(value):
    """True only for the wrapper shape — a dict with a null and a legal code."""
    return (isinstance(value, dict)
            and value.get("value", 1) is None
            and value.get("reason") in REASONS)


def phrase(entry):
    """The sentence the wrapper's reason owns."""
    return REASONS[entry["reason"]]


def source_of(entry):
    """The index or export the builder names as the place the value is not."""
    return entry.get("source") or ""


def unnamed():
    """The wrapper a renderer substitutes for a bare null a builder let through.

    This is the safety net, not the contract: a builder that forgot to call
    ``missing`` still must not leak the word "None" onto a page, so a bare
    ``None`` reads as ``no_data`` against an unstated export. The gates assert
    the builders emit their own wrappers with a real source.
    """
    return missing("no_data", "an unstated export")


def text_of(value, render=None):
    """A wrapper's phrase, or ``render`` applied to a real datum.

    This is the lookup a prose builder calls where it used to write
    ``str(value)``. A bare ``None`` is still an absence — a builder that skipped
    the wrapper is not allowed to leak the word "None" onto a page.
    """
    if is_missing(value):
        return phrase(value)
    if value is None:
        return phrase(unnamed())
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
