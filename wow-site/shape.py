"""shape.py — the one definition of a well-shaped committed document.

Four documents the site draws are not this module's: `/timeline` reads
`wow-timeline/data/timeline.json`, `/talents` reads the newest
`wow-talents/data/talents-<build>.json`, `/roadmap` reads
`wow-site/data/roadmap.json`, and `/character/<slug>` reads a state folder. Each
page indexes its document directly, so a field that is not there raises
somewhere inside the renderer — and the handler's last-resort `except Exception`
answers that as "The read model is unavailable on this host". That is a wrong
diagnosis: the database is fine, and an operator who acts on it restarts a
service that was never broken.

So the shape is declared once, here, and asserted twice: `server.py` asserts it
when it loads a document and answers a 503 naming the document and the key, and
`testing/site_gates.py`'s `shape-vs-host` case asserts it over every committed
document as a build gate — a document that is not well-shaped never reaches a
request, and one that does says which document and which key rather than
blaming the host.

The declaration is data, not a schema language: a `Record` is an ordered tuple
of `Field`s, and a field says the kind it must be, a literal it must equal, the
choices it must be one of, and the `Record` its value or its items carry. The
first field that does not match is the one a `DocumentShapeError` names, walked
in declaration order, so the same document always reports the same key.

The host failure keeps its own message ("The read model is unavailable on this
host"): it is correct for its case, and two diagnoses that share one page are
two diagnoses an operator cannot tell apart.
"""
from __future__ import annotations

import re
from typing import Any, Callable, NamedTuple

# The four states a roadmap item may name. Part of the document's shape, not a
# display choice: `testing/roadmap_snapshot.py` writes one of these and no page
# invents a fifth. Board statuses `done` and `archived` deliberately have no
# state here: the snapshot and the roadmap gate refuse them by name (an
# unedited matrix, or a card the board no longer holds as live work) rather
# than mapping them to a guessed state.
ROADMAP_STATES = ("shipped", "building", "next", "considering")


class DocumentShapeError(Exception):
    """A committed document whose shape the reader refuses, named by document.

    `document` is what the page says out loud — `timeline:ledger`,
    `talents:warrior`, `roadmap:snapshot`, `character:douglas-falcon` — and
    `key` is the dotted path to the field, so the message is actionable without
    the traceback the client never sees.
    """

    def __init__(self, document, key, problem):
        super().__init__(f"{document}: {key} {problem}")
        self.document = document
        self.key = key
        self.problem = problem

    def notice(self):
        return (f"{self.document} is not a well-shaped document: `{self.key}` "
                f"{self.problem}. The committed document is the defect, not this "
                "host, so this page refuses it instead of guessing.")


class Field(NamedTuple):
    """One field of a `Record`, in the order the page reads it."""

    name: str
    kind: str
    record: "Record | None" = None
    equals: Any = None
    optional: bool = False
    choices: tuple = ()
    # A labelled field's items are a document of their own: the name the error
    # reports switches as the walk descends, so a bad talent row says
    # `talents:warrior` rather than `talents:document`.
    label: "Callable[[Any], str] | None" = None


class Record(NamedTuple):
    """An object's shape: its fields, plus fields that are only sometimes due.

    `conditional` is (field, value, required names): when `field` reads `value`,
    every name in `required` must be present. A changed timeline row carries its
    `columns` and `delta`; an added or removed row does not.
    """

    fields: tuple = ()
    conditional: tuple = ()


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool)


# The kinds a field may declare. Deliberately small: every one of them says what
# the page would do with the value, not what the producer thought it was.
KINDS: dict[str, Callable[[Any], bool]] = {
    "text": lambda value: isinstance(value, str),
    "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
    "count": _is_count,
    "flag": lambda value: isinstance(value, bool),
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    # An entity id: the client's own number, or a string an export kept.
    "either": lambda value: _is_count(value) or isinstance(value, str) or value is None,
    "text-or-none": lambda value: isinstance(value, str) or value is None,
    "count-or-none": lambda value: _is_count(value) or value is None,
    "object-or-array": lambda value: isinstance(value, (dict, list)),
    "records": lambda value: isinstance(value, list),
    "record": lambda value: isinstance(value, dict),
}

_WORD = re.compile(r"[^a-z0-9]+")


def _slug(value):
    """The document-name form of a class or slug: lowercased, hyphenated."""
    return _WORD.sub("-", str(value or "").strip().casefold()).strip("-") or "unnamed"


def _fail(document, key, problem):
    raise DocumentShapeError(document, key, problem)


def _walk(document, value, record, path):
    """Assert one `Record` against one value, or name the first field that differs."""
    if not isinstance(value, dict):
        _fail(document, path or "document", "is not an object")
    where = f"{path}." if path else ""
    for field in record.fields:
        key = f"{where}{field.name}"
        if field.name not in value:
            if field.optional:
                continue
            _fail(document, key, "is missing")
        item = value[field.name]
        if item is None and field.optional:
            # An optional field the producer wrote as null is the same stated
            # fallback as leaving it out; the page reads both with `.get()`.
            continue
        check = KINDS[field.kind]
        if not check(item):
            _fail(document, key, f"is {type(item).__name__}, not {_kind_phrase(field.kind)}")
        if field.equals is not None and item != field.equals:
            _fail(document, key, f"reads {item!r}, not {field.equals!r}")
        if field.choices and item not in field.choices:
            _fail(document, key, f"reads {item!r}, not one of {field.choices}")
        if field.kind in ("record", "records") and field.record is not None:
            if field.kind == "record":
                _walk(document, item, field.record, key)
                continue
            for index, entry in enumerate(item):
                # A labelled list's items are documents of their own: the name
                # the error reports follows the item down (`talents:warrior`).
                name = (field.label(entry)
                        if field.label is not None and isinstance(entry, dict)
                        else document)
                _walk(name, entry, field.record, f"{key}[{index}]")
    for name, equals, required in record.conditional:
        if value.get(name) != equals:
            continue
        for needed in required:
            if needed not in value:
                _fail(document, f"{where}{needed}",
                      f"is missing, and a {name} row carries it")


def _kind_phrase(kind):
    return {
        "text": "text",
        "number": "a number",
        "count": "a whole number",
        "flag": "true or false",
        "object": "an object",
        "array": "a list",
        "either": "an id or null",
        "text-or-none": "text or null",
        "count-or-none": "a whole number or null",
        "object-or-array": "an object or a list",
        "records": "a list of objects",
        "record": "an object",
    }[kind]


def check(document, value, spec, key=""):
    """Raise `DocumentShapeError` unless `value` is the shape `spec` declares.

    `spec` is a `Record`, or a kind name for a document whose whole shape is its
    container (a reputation table is a mapping or a list of rows, nothing more).
    `key` is the root of the dotted path, which a caller names after the file it
    read: `douglas-completed-quests.json.quests` is a place to look.
    """
    if isinstance(spec, str):
        if not KINDS[spec](value):
            _fail(document, key or "document",
                  f"is {type(value).__name__}, not {_kind_phrase(spec)}")
        return
    _walk(document, value, spec, key)


# ---------------------------------------------------------------- the documents
#
# Every record below names keys the renderer reads by subscript, because those
# are the ones whose absence is a traceback today. Fields the page reads with
# `.get()` are optional here: a missing optional value has a stated fallback on
# the page, and refusing it would invent a requirement the page does not have.

# One row of a timeline table, as `view._timeline_row` reads it.
TIMELINE_ROW = Record((
    Field("kind", "text", choices=("added", "removed", "changed")),
    Field("id", "either"),
    Field("label", "text-or-none", optional=True),
    Field("columns", "array", optional=True),
    Field("delta", "object", optional=True),
    Field("columns_moved", "count", optional=True),
), conditional=(("kind", "changed", ("columns", "delta")),))

# One table in a patch ledger, as `view._timeline_groups` and its cap line read it.
TIMELINE_TABLE = Record((
    Field("table", "text"),
    Field("counts", "record", record=Record((
        Field("added", "count"),
        Field("removed", "count"),
        Field("changed", "count"),
    ))),
    Field("listed", "object"),
    Field("rows", "records", record=TIMELINE_ROW),
    Field("renamed", "count", optional=True),
    Field("cap", "object", optional=True),
    Field("columns_compared", "count", optional=True),
    Field("columns_added", "array", optional=True),
    Field("columns_removed", "array", optional=True),
))

# One per-build ledger: the committed file, and each entry in the document's
# `builds`. `view._timeline_build_node` reads `build` and `tables` by subscript.
TIMELINE_LEDGER = Record((
    Field("build", "text"),
    Field("version", "text"),
    Field("build_id", "either", optional=True),
    Field("kind", "text", equals="ledger", optional=True),
    Field("baseline", "flag"),
    Field("diff_from", "text-or-none", optional=True),
    Field("stamp", "text-or-none", optional=True),
    Field("tables", "records", record=TIMELINE_TABLE),
    Field("notes", "array", optional=True),
    Field("tables_not_compared", "array", optional=True),
    Field("source", "object", optional=True),
))

TIMELINE_PREHISTORY = Record((
    Field("id", "text"),
    Field("label", "text"),
    Field("mark", "text"),
    Field("reason", "text"),
    Field("date", "text-or-none", optional=True),
    Field("version", "text-or-none", optional=True),
    Field("build", "text-or-none", optional=True),
    Field("text", "text-or-none", optional=True),
    Field("source", "text-or-none", optional=True),
    Field("measured", "text-or-none", optional=True),
))

TIMELINE_HOTFIX = Record((
    Field("id", "either"),
    Field("title", "text-or-none", optional=True),
    Field("build", "text-or-none", optional=True),
    Field("stamp", "text-or-none", optional=True),
    Field("changes", "array"),
))

TIMELINE_SERVER_GROUP = Record((
    Field("key", "text"),
    Field("label", "text"),
    Field("released", "count", optional=True),
    Field("updates", "count", optional=True),
))

TIMELINE_SERVER_DAY = Record((
    Field("date", "text"),
    Field("groups", "object"),
    Field("released", "count"),
))

TIMELINE_SERVER = Record((
    Field("available", "flag"),
    Field("counts", "object"),
    Field("groups", "records", record=TIMELINE_SERVER_GROUP, optional=True),
    Field("days", "records", record=TIMELINE_SERVER_DAY, optional=True),
    Field("recent", "array", optional=True),
    Field("uncategorized", "object", optional=True),
    Field("range", "object", optional=True),
    Field("years", "array", optional=True),
    Field("notes", "array", optional=True),
    Field("source", "object", optional=True),
))

# `wow-timeline/data/timeline.json`: the assembled document `/timeline` draws.
TIMELINE = Record((
    Field("kind", "text", equals="timeline"),
    Field("builds", "records", record=TIMELINE_LEDGER),
    Field("prehistory", "records", record=TIMELINE_PREHISTORY, optional=True),
    Field("hotfixes", "record", record=Record((
        Field("nodes", "records", record=TIMELINE_HOTFIX, optional=True),
        Field("note", "text", optional=True),
        Field("snapshots", "count", optional=True),
    )), optional=True),
    Field("server", "record", record=TIMELINE_SERVER, optional=True),
    Field("notes", "array", optional=True),
))

# A talent's own number, with the tier that produced it. `view._talent_display`
# subscripts every one of these, so a score without its `basis` is a traceback.
TALENT_VALUE = Record((
    Field("value", "number"),
    Field("unit", "text"),
    Field("outcome", "text"),
    Field("tier", "text"),
    Field("basis", "text"),
    Field("note", "text-or-none", optional=True),
))

TALENT_SCORE = Record((
    Field("per_point", "number"),
    Field("unit", "text"),
    Field("outcome", "text"),
    Field("tier", "text"),
    Field("basis", "text"),
))

TALENT = Record((
    Field("name", "text"),
    Field("tier", "either"),
    Field("column", "either"),
    Field("ranks", "count", optional=True),
    Field("unlock_points", "count", optional=True),
    Field("description", "text-or-none", optional=True),
    Field("rank_texts", "array", optional=True),
    Field("id", "count", optional=True),
    Field("score", "record", record=TALENT_SCORE, optional=True),
    Field("client_value", "record", record=TALENT_VALUE, optional=True),
))

TALENT_TAB = Record((
    Field("name", "text"),
    Field("talents", "records", record=TALENT),
    Field("verdict", "text-or-none", optional=True),
    Field("rollup", "records", record=Record((
        Field("outcome", "text"),
        Field("talents", "count"),
        Field("unit", "text"),
        Field("tier", "text"),
    )), optional=True),
    Field("id", "either", optional=True),
    Field("order", "count", optional=True),
))

TALENT_CLASS = Record((
    Field("name", "text"),
    Field("tabs", "records", record=TALENT_TAB),
    Field("mask", "either", optional=True),
))

# The newest `wow-talents/data/talents-<build>.json`. The class records are
# labelled, so a bad row names its own class: `talents:warrior`.
TALENTS = Record((
    Field("kind", "text", equals="talents"),
    Field("schema", "text", equals="notthott-talents/1", optional=True),
    Field("build", "text"),
    Field("product", "text", optional=True),
    Field("tiers", "records", record=Record((
        Field("rank", "count"),
        Field("tier", "text"),
        Field("used_in_this_build", "flag", optional=True),
    ))),
    Field("points_at_level", "records", record=Record((
        Field("level", "count"),
        Field("points", "count"),
    ))),
    Field("classes", "records", record=TALENT_CLASS,
          label=lambda entry: "talents:" + _slug(entry.get("name"))),
))

# `wow-site/data/roadmap.json`: the committed projection `/roadmap` draws. The
# page reads `state`, `theme` and `capability` for every item it places, and a
# state outside the four reads as a fifth state nothing defines.
ROADMAP_ITEM = Record((
    Field("capability", "text"),
    Field("state", "text", choices=ROADMAP_STATES),
    Field("theme", "text"),
    Field("route", "text-or-none", optional=True),
    Field("card", "text-or-none", optional=True),
    Field("note", "text-or-none", optional=True),
))

ROADMAP = Record((
    Field("schema", "text", equals="notthott-roadmap/1"),
    Field("items", "records", record=ROADMAP_ITEM),
    Field("generated_at", "text", optional=True),
    Field("source_sha", "text", optional=True),
    Field("doc_sha256", "text", optional=True),
    Field("board", "object", optional=True),
))

# One character state folder, checked file by file. `character.py` owns which
# file is which; the keys here are the ones `view.character_page` subscripts
# after the folder has been read.
CHARACTER_IDENTITY = Record((
    Field("name", "text-or-none", optional=True),
    Field("level", "count-or-none", optional=True),
    Field("class", "text-or-none", optional=True),
    Field("race", "text-or-none", optional=True),
    Field("faction", "text-or-none", optional=True),
    Field("guild", "text-or-none", optional=True),
    Field("region", "text-or-none", optional=True),
    Field("ruleset", "text-or-none", optional=True),
    Field("lastUpdated", "text-or-none", optional=True),
    Field("nameComplete", "flag", optional=True),
    Field("isOutdated", "flag", optional=True),
))

CHARACTER_ARMORY = Record((
    Field("identity", "record", record=CHARACTER_IDENTITY),
    Field("professions", "object-or-array", optional=True),
    Field("reputation", "object-or-array", optional=True),
    Field("reputations", "object-or-array", optional=True),
    Field("source", "text-or-none", optional=True),
    Field("captured_at_et", "text-or-none", optional=True),
))

CHARACTER_QUESTS = Record((
    Field("quests", "array"),
    Field("completed_count", "count-or-none", optional=True),
    Field("resolved", "count-or-none", optional=True),
    Field("unresolved_ids", "array", optional=True),
    Field("ignored_values", "count-or-none", optional=True),
    Field("log", "array", optional=True),
    Field("log_dropped", "count", optional=True),
    Field("character", "text-or-none", optional=True),
    Field("captured_from", "text-or-none", optional=True),
))

# The dump's own reputation table: a mapping of faction name to its standing, or
# a list of the same rows. Both are read; neither is reformatted here, so the
# document's shape is the container alone.
CHARACTER_REPUTATIONS = "object-or-array"
