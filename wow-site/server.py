"""server.py — the Notthott web surface. Standard library, plus vendor/.

Routes are thin: each one builds a document, `view.py` maps it to blocks and
`render/html.py` draws them. This file is the only place that knows a URL.
"""
from __future__ import annotations

import argparse
import contextlib
import contextvars
import http.cookies
import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import search
import view
from render import html as html_render

import ask
import avatars
import character
import clientdata
import credits
import comments
import drafted
import dump
import icons
import leveling
import lua
import possession
import quest
import renders

MODULE_DIR = Path(__file__).resolve().parent
STATIC_DIR = MODULE_DIR / "static"
# The patch ledger is a neighbour module's committed dataset, read-only, through
# its documented contract: `wow-timeline/data/timeline.json`, whose shape is in
# `wow-timeline/MODULE.md`. No script is imported and no query learns what a
# page looks like; this file only hands the document to the view layer.
TIMELINE_DOCUMENT = MODULE_DIR.parent / "wow-timeline/data/timeline.json"
# The talent trees are `wow-talents`' committed dataset, one file per client
# build. The newest build wins; the page names the build it read, so an older
# document cannot be mistaken for the current client. Shape: `wow-talents/MODULE.md`.
TALENTS_DIR = MODULE_DIR.parent / "wow-talents/data"

# Third-party copies live in the repository, not in site-packages. Putting the
# directory on the path is the whole install: `vendor/MANIFEST.json` names what
# may be imported and `testing/vendor_gate.py` keeps the bytes honest.
_VENDOR_DIR = MODULE_DIR.parent / "vendor"
if _VENDOR_DIR.is_dir() and str(_VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(_VENDOR_DIR))

# The plan engine lives in another module. This file reaches it the way the
# repository allows: it runs the documented CLI and reads its JSON and exit
# codes, because importing a neighbour's script is what the boundary forbids.
# The path is one literal, and `testing/portability.py` allowlists exactly this
# file and exactly this module (CROSS_MODULE_ALLOWED) — the exception is
# reviewed where the rule lives, not hidden in a path built from fragments.
AUCTION_SCRIPTS = MODULE_DIR.parent / "wow-auction/router/scripts"
PLAN_SCRIPT = "auction_plan.py"
REPORT_SCRIPT = "auction_report.py"
FLIPS_SCRIPT = "all_recipe_flips.py"
FLIP_SCAN_SCRIPT = "wow_blizzard_flip_scan.py"
VENDOR_SCRIPT = "wow_vendor_watch.py"
PROFESSIONS_SCRIPT = "profession_economics.py"
PLAN_SCHEMA = "wow-auction-plan/1"
REPORT_SCHEMA = "wow-auction-report/1"
FLIPS_SCHEMA = "wow-auction-flips/1"
FLIP_SCAN_SCHEMA = "wow-auction-flip-scan/1"
VENDOR_SCHEMA = "wow-auction-vendor-watch/1"
PROFESSIONS_SCHEMA = "wow-auction-professions/1"
DISPATCH_TIMEOUT = 60.0
BUDGET = re.compile(r"^[0-9]+(\.[0-9]+)?$")
# One icon per request, named by the client's own file data id. No listing, no
# archive: the cache is display material, not a distribution channel.
ICON_PATH = re.compile(r"^(\d{1,10})\.png$")

STATIC_TYPES = {
    "style.css": "text/css; charset=utf-8",
    "theme-2006.css": "text/css; charset=utf-8",
    "tokens.css": "text/css; charset=utf-8",
    "tooltip.css": "text/css; charset=utf-8",
    "tooltip.js": "text/javascript; charset=utf-8",
    "chat.js": "text/javascript; charset=utf-8",
    "timeline.js": "text/javascript; charset=utf-8",
}

# The vendored release, served from where the manifest hashes it. A fixed map,
# not a directory walk: no request path ever reaches the filesystem, so
# `/vendor/../server.py` has nothing to resolve against, and the bytes stay in
# vendor/ where `testing/vendor_gate.py` can see them. Pinned by sha256 and by
# version, so the response is immutable — a change is a new name, not a new byte
# under the old one.
VENDOR_STATIC = {
    "bootstrap.min.css": ("text/css; charset=utf-8",
                          MODULE_DIR.parent / "vendor" / "bootstrap" / "bootstrap.min.css"),
}

HTML = "text/html; charset=utf-8"


class Response(NamedTuple):
    status: int
    content_type: str
    body: bytes
    headers: dict


def _html(status, text, headers=None):
    extra = {"Cache-Control": "no-store"}
    extra.update(headers or {})
    return Response(status, HTML, text.encode("utf-8"), extra)


def _plain(status, text):
    return Response(status, "text/plain; charset=utf-8", text.encode("utf-8"),
                    {"Cache-Control": "no-store"})


def _search_document(read_conn, term, kind=None):
    document = search.search(read_conn, term, kind=kind)
    document["counts"] = search.counts(read_conn)
    document["built_at"] = search.built_at(read_conn)
    return document


def _item_document(read_conn, kb_conn, item_id):
    item = search.item(kb_conn, item_id)
    if item is None or not item.get("name"):
        # 7,500 rows in the live model have no name; they are not items a
        # visitor can ask for, and the page would have no title.
        return None
    return {
        "item": item,
        "sources": search.item_sources(kb_conn, item_id, read_conn),
        "counts": search.counts(read_conn),
        "built_at": search.built_at(read_conn),
        # The KB's own build stamp, so the page can say which build answered
        # "does this index hold a source row" instead of naming a table alone.
        "build": search.build(read_conn),
    }


# How many same-model rows the page draws. A display id can cover dozens of
# items (the largest group in this build is 67); the page names the total and
# shows this many, so the block stays a discovery path instead of a dump.
SAME_MODEL_LIMIT = 12


def _same_model_document(kb_conn, item_id, client):
    """The client's "what else wears this model", narrowed to what the KB names.

    The client answer lists item ids; the page can only link the ones the
    knowledge base holds a row for. Both counts are kept: `total` is what the
    client says shares the model (minus this item), `known` is how many of them
    this site can show.
    """
    answer = (client or {}).get("same_model") or {}
    if answer.get("refused"):
        return {"status": "unavailable",
                "detail": str(answer.get("detail") or answer.get("refused"))[:200]}
    if not answer.get("resolved"):
        return {"status": "unknown"}
    siblings = [int(sid) for sid in answer.get("items") or []
                if _is_other_item(sid, item_id)]
    known = []
    for sibling_id in siblings:
        row = search.item(kb_conn, sibling_id)
        if row and row.get("name"):
            known.append({"id": sibling_id, "name": row["name"],
                          "quality": row.get("quality"),
                          "item_level": row.get("item_level")})
    known.sort(key=lambda row: (row["name"].casefold(), row["id"]))
    return {
        "status": "resolved",
        "display_id": answer.get("display_id"),
        "total": len(siblings),
        "known": len(known),
        "shown": known[:SAME_MODEL_LIMIT],
    }


def _is_other_item(sibling, item_id):
    try:
        return int(sibling) != int(item_id)
    except (TypeError, ValueError):
        return False
def _npc_document(read_conn, kb_conn, npc_id):
    """One creature's page document, or None when the id names no NPC.

    The read model owns the identity a visitor clicked (name, zone, faction);
    the KB's own `npcs` row supplies the level band, title and elite flag; and
    `item_sources` is read in reverse for loot and vendor stock. The quest join
    is by the giver name the read model records, so the page carries how many
    NPCs share that name.
    """
    npc = search.npc(read_conn, npc_id)
    if npc is None:
        return None
    return {
        "npc": npc,
        "detail": search.npc_detail(kb_conn, npc_id),
        "loot": search.npc_items(kb_conn, npc_id, "drop"),
        "vendor": search.npc_items(kb_conn, npc_id, "vendor"),
        "quests": search.npc_quests(read_conn, npc["name"]),
        "name_matches": search.npc_name_count(read_conn, npc["name"]),
        "counts": search.counts(read_conn),
        "built_at": search.built_at(read_conn),
    }


def _set_document(read_conn, kb_conn, set_id):
    """One item set's page document, or None when the id names no set.

    The set row and its thresholds are the KB's own `db2_*` rows; the pieces
    are that row's `item_ids_json` joined to `items`. Nothing here derives a
    bonus or a rank — a threshold the table does not carry is not printed.
    """
    item_set = search.item_set(kb_conn, set_id)
    if item_set is None:
        return None
    pieces = search.item_set_pieces(kb_conn, item_set.get("item_ids_json"))
    return {
        "set": item_set,
        "pieces": pieces["pieces"],
        "pieces_status": pieces["status"],
        "bonuses": search.item_set_spells(kb_conn, set_id),
        "counts": search.counts(read_conn),
        "built_at": search.built_at(read_conn),
    }


def set_response(set_id, read_db, kb_db):
    """`/set/{id}`: the set's name, its pieces, and what wearing 2/4/6 unlocks.

    An id with no set row is a 404 that says which set is absent, with the
    search field as the next step; a set row whose pieces or thresholds are
    empty is the page, with each absent section named.
    """
    if _missing(read_db, kb_db):
        return unavailable_response("database")
    with closing(search.connect(read_db)) as read_conn, \
            closing(search.connect(kb_db)) as kb_conn:
        document = _set_document(read_conn, kb_conn, set_id)
        counts = search.counts(read_conn)
        built_at = search.built_at(read_conn)
    if document is None:
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "item set", "id": set_id,
                                  "counts": counts, "built_at": built_at}),
        )
    return _html(HTTPStatus.OK, _render("set-page", document))


def spell_response(spell_id, read_db, kb_db):
    """`/spell/{id}`: what the spell does, the effects it records, what grants it.

    An id with no spell row is a 404 that says which spell is absent, with the
    search field as the next step; a spell with no effect rows is the page, with
    the absence named. The rows are the KB's own `db2_*` tables; nothing here
    computes damage from an effect coefficient.
    """
    if _missing(read_db, kb_db):
        return unavailable_response("database")
    with closing(search.connect(read_db)) as read_conn, \
            closing(search.connect(kb_db)) as kb_conn:
        spell = search.spell(kb_conn, spell_id)
        counts = search.counts(read_conn)
        built_at = search.built_at(read_conn)
        document = None
        if spell is not None:
            document = {
                "spell": spell,
                "effects": search.spell_effects(kb_conn, spell_id),
                "grants": search.spell_grants(kb_conn, spell_id),
                "counts": counts,
                "built_at": built_at,
            }
    if document is None:
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "spell", "id": spell_id,
                                  "counts": counts, "built_at": built_at}),
        )
    return _html(HTTPStatus.OK, _render("spell-page", document))


def npc_response(npc_id, read_db, kb_db):
    """`/npc/{id}`: identity, loot, vendor stock and quests for one creature.

    A named read-model row is the page even when the KB has no creature row for
    it: the missing facts are named on the page rather than the page missing.
    An id with no named row is a 404 that says which NPC is absent.
    """
    if _missing(read_db, kb_db):
        return unavailable_response("database")
    with closing(search.connect(read_db)) as read_conn, \
            closing(search.connect(kb_db)) as kb_conn:
        document = _npc_document(read_conn, kb_conn, npc_id)
        counts = search.counts(read_conn)
        built_at = search.built_at(read_conn)
    if document is None:
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "NPC", "id": npc_id,
                                  "counts": counts, "built_at": built_at}),
        )
    return _html(HTTPStatus.OK, _render("npc-page", document))


# The answer region is a property of the request, not of a document: `/ask?q=what
# next at 43` is answered by the leveling route, and that route draws the same
# page whoever asked. The ask door sets this for the length of one response, so
# the page it hands back announces its answer and no route function has to know
# it was reached through `/ask`. A context, not a module global, because the
# server answers requests on threads.
_ANNOUNCING = contextvars.ContextVar("notthott_announcing", default=False)


@contextlib.contextmanager
def _answering():
    token = _ANNOUNCING.set(True)
    try:
        yield
    finally:
        _ANNOUNCING.reset(token)


# A chat turn is the document a route already draws, never a second rendering.
# `/chat` runs the same `_route` the answer lives behind inside this capture:
# `_render_page` records the schema id and the blocks the view layer produced —
# before the Archive's fiction is appended — and hands back the answer as a
# fragment instead of a page. A context, not a module global, because requests
# are answered on threads.
_CAPTURED: contextvars.ContextVar = contextvars.ContextVar(
    "notthott_captured", default=None)


@contextlib.contextmanager
def _capturing():
    record = []
    token = _CAPTURED.set(record)
    try:
        yield record
    finally:
        _CAPTURED.reset(token)


def _render(schema_id, document, fragment=False):
    return _render_page(schema_id, document, fragment=fragment)


def _render_page(schema_id, document, comment_block=None, fragment=False):
    """Render a page, with a fiction block appended below its answer.

    The answer document is untouched: `view.blocks` maps exactly the document it
    was given, and the comments block is appended at page level, between the
    answer and the footer. Tooltips are fragments and never pass a comment
    block; no plan or ask document has one.
    """
    blocks = view.blocks(schema_id, document)
    captured = _CAPTURED.get()
    if captured is not None:
        # A chat turn takes the answer document and nothing a page adds to it:
        # the fixture below never reaches the column.
        captured.append((schema_id, blocks))
        return html_render.render(blocks, fragment=True)
    if comment_block:
        tail = blocks.pop() if blocks and blocks[-1].get("kind") == "footer" else None
        blocks.append(comment_block)
        if tail is not None:
            blocks.append(tail)
    return html_render.render(blocks, fragment=fragment,
                              announce=_ANNOUNCING.get() and not fragment)


def _missing(*paths):
    return not all(Path(path).is_file() for path in paths)


# ------------------------------------------------------------- plan dispatch

class Auction(NamedTuple):
    """How this server reaches the plan engine, and the market it prices.

    None of this is a URL. The settings file is the market the site offers (the
    visitor never picks a house), `now` exists so a gate can replay a pinned
    snapshot, and `env` carries a relocated data root for the fixture tree.
    """

    scripts: Path
    settings: Path | None = None
    now: str | None = None
    max_age_minutes: float | None = None
    env: dict | None = None
    timeout: float = DISPATCH_TIMEOUT


def default_auction():
    return Auction(scripts=AUCTION_SCRIPTS)


def auction_command(script, argv, auction, out=True):
    """The exact argv of one engine call: a list, never a shell string.

    `--out` names the null device deliberately. The plan engine writes its
    document to a file as well as stdout, and a request must write nothing, so
    the file half of that contract is spent nowhere. The three screens beyond
    the plan have no `--out`: their machine mode prints the document and writes
    no file at all, so there is nothing to spend.
    """
    command = [sys.executable, str(Path(auction.scripts) / script), "--json"]
    if out:
        command.extend(["--out", os.devnull])
    return command + list(argv)


def auction_call(script, argv, auction, out=True):
    """Run one engine call with the server's environment, never a shell.

    Bytecode is not written: the engine imports its `db_paths` from the data
    root, and a request that leaves a `__pycache__` there has still written to
    the host. `PYTHONDONTWRITEBYTECODE` is forced rather than defaulted.
    """
    env = dict(os.environ)
    env.update(auction.env or {})
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(auction_command(script, argv, auction, out=out),
                          capture_output=True, text=True, check=False,
                          timeout=auction.timeout, env=env)


def _first(query, name):
    for value in query.get(name) or []:
        if value and value.strip():
            return value.strip()
    return ""


def _professions(query):
    names = []
    for value in query.get("professions") or []:
        names.extend(part.strip() for part in value.split(",") if part.strip())
    return names


def auction_argv(query, auction):
    """Visitor inputs -> engine argv, or the refusal document that stops them.

    Every value travels as one `--flag=value` token, so a visitor's string can
    never be read as a flag. The values themselves are validated by the settings
    layer (`bad_character`, `unknown_profession`, `unknown_race`,
    `faction_race_conflict`, ...): nothing about a market is re-derived here.

    Three inputs are checked before dispatch. A budget that is not a number, a
    profession name that would be read as an option (the engine takes
    `--professions NAME...`, so a leading `-` is argv, not vocabulary), and a
    visitor input the committed defaults would otherwise answer for: the engine
    is never asked to price the operator's character for a stranger. argparse
    would answer all three with exit 2 and a usage dump, which is not a named
    refusal.
    """
    character = _first(query, "character")
    professions = _professions(query)
    faction = _first(query, "faction")
    race = _first(query, "race")
    missing = [name for name, value in (("character", character),
                                        ("professions", professions)) if not value]
    if not (faction or race):
        missing.append("faction or race")
    if missing:
        return None, {
            "ok": False,
            "refused": "settings_incomplete",
            "detail": ("the request supplied no " + ", ".join(missing)
                       + "; a character, its professions and its faction or race "
                       "describe the visitor, and the server never fills them "
                       "from the committed defaults"),
        }
    budget = _first(query, "budget_g")
    if budget and not BUDGET.match(budget):
        return None, {
            "ok": False,
            "refused": "settings_shape",
            "detail": f"budget_g must be a number of gold, got {budget!r}",
        }
    if any(name.startswith("-") for name in professions):
        return None, {
            "ok": False,
            "refused": "settings_shape",
            "detail": "a profession name may not begin with '-': the engine "
                      "would read it as an option rather than a profession",
        }

    argv = [f"--character={character}", "--professions", *professions]
    for flag, value in (("--faction", faction), ("--race", race),
                        ("--realm", _first(query, "realm")),
                        ("--budget-g", budget)):
        if value:
            argv.append(f"{flag}={value}")
    if auction.settings:
        argv.extend(["--settings", str(auction.settings)])
    if auction.now:
        argv.extend(["--now", auction.now])
    if auction.max_age_minutes is not None:
        argv.extend(["--max-age-minutes", f"{auction.max_age_minutes:g}"])
    return argv, None


def _json_object(text):
    try:
        document = json.loads(text)
    except (TypeError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def _engine_failed(script, detail, what="plan engine", notice=None):
    """A failed dispatch is a page, never a stack trace in the browser.

    The engine's stderr goes to this host's log, where an operator can read it.
    It does not go on the page: a visitor gets the state of the request, not the
    planner's internals.
    """
    sys.stderr.write(f"notthott: {script} failed: {detail}\n")
    return unavailable_response(
        what,
        notice or "The plan engine could not answer this request. Nothing is "
                  "priced here rather than showing a stale or guessed plan.")


def engine_response(script, schema, argv, auction, out=True, what="plan engine",
                    notice=None):
    """Dispatch one engine call and draw its own document.

    The engine's exit 3 with a named `refused` is a 409 page in its vocabulary;
    any other failure is a 503 page and its stderr stays in the host's log.
    """
    try:
        completed = auction_call(script, argv, auction, out=out)
    except (OSError, subprocess.SubprocessError) as exc:
        return _engine_failed(script, f"{type(exc).__name__}: {exc}", what, notice)
    document = _json_object(completed.stdout)
    if completed.returncode == 3 and document and document.get("refused"):
        # The runner's named refusal, rendered as a page in its own vocabulary.
        return _html(HTTPStatus.CONFLICT, _render(schema, document))
    if completed.returncode != 0:
        return _engine_failed(
            script, f"exit {completed.returncode}: "
                    + completed.stderr.strip()[-400:], what, notice)
    if document is None or document.get("schema") != schema:
        return _engine_failed(
            script, "answered something that is not " + schema, what, notice)
    return _html(HTTPStatus.OK, _render(schema, document))


def plan_response(query, auction, script=None, schema=None):
    """`/plan`: dispatch the engine and draw what it answered."""
    script = script or PLAN_SCRIPT
    schema = schema or PLAN_SCHEMA
    argv, refusal = auction_argv(query, auction)
    if refusal is not None:
        return _html(HTTPStatus.CONFLICT, _render(schema, refusal))
    return engine_response(script, schema, argv, auction)


def report_response(query, auction):
    return plan_response(query, auction, REPORT_SCRIPT, REPORT_SCHEMA)


def flips_response(query, auction):
    """`/flips`: per-craft margins for the visitor's own recipes."""
    argv, refusal = auction_argv(query, auction)
    if refusal is not None:
        return _html(HTTPStatus.CONFLICT, _render(FLIPS_SCHEMA, refusal))
    return engine_response(
        FLIPS_SCRIPT, FLIPS_SCHEMA, argv, auction, out=False,
        what="margin engine",
        notice="The margin engine could not answer this request. No craft is "
               "priced here rather than showing a stale or invented margin.")


def market_argv(auction):
    """The tokens a market-wide screen needs; no visitor fields apply.

    A flip scan reads one house's listings and a vendor watch compares that
    book to vendor prices. Neither prices a character's recipes, so neither
    takes a character; `house`, `ruleset` and `cut` stay in the settings.
    """
    argv = []
    if auction.settings:
        argv.extend(["--settings", str(auction.settings)])
    if auction.now:
        argv.extend(["--now", auction.now])
    return argv


def flip_scan_response(auction):
    return engine_response(
        FLIP_SCAN_SCRIPT, FLIP_SCAN_SCHEMA, market_argv(auction), auction,
        out=False, what="flip scanner",
        notice="The flip scanner could not read this book. No dislocation is "
               "reported here rather than a stale or guessed one.")


def vendor_response(auction):
    return engine_response(
        VENDOR_SCRIPT, VENDOR_SCHEMA, market_argv(auction), auction,
        out=False, what="vendor watch",
        notice="The vendor watch could not read its prices. No vendor flip is "
               "reported here rather than an undated or guessed one.")


def professions_argv(auction, query):
    """The tokens the profession screen needs: the market, and maybe a pair.

    The visitor may name the professions they are weighing; with none named the
    engine ranks every profession the recipe index carries. No character is
    read: a visitor asking what to take has no recipes yet. A name that begins
    with `-` would be read as an option by the engine's `--professions NAME...`,
    so it is refused here as argv, not vocabulary.
    """
    names = _professions(query)
    if any(name.startswith("-") for name in names):
        return None, {
            "ok": False,
            "refused": "settings_shape",
            "detail": "a profession name may not begin with '-': the engine "
                      "would read it as an option rather than a profession",
        }
    argv = market_argv(auction)
    if names:
        argv.extend(["--professions", *names])
    return argv, None


def professions_response(query, auction):
    argv, refusal = professions_argv(auction, query)
    if refusal is not None:
        return _html(HTTPStatus.CONFLICT, _render(PROFESSIONS_SCHEMA, refusal))
    return engine_response(
        PROFESSIONS_SCRIPT, PROFESSIONS_SCHEMA, argv, auction,
        out=False, what="profession screen",
        notice="The profession screen could not read this book. No profession "
               "is ranked here rather than a stale or invented recommendation.")


def _wants_report(query):
    return _first(query, "report").lower() in ("1", "true", "yes", "on")


def search_response(term, read_db, kb_db, kind=None):
    if _missing(read_db):
        return unavailable_response("read model")
    with closing(search.connect(read_db)) as read_conn:
        try:
            document = _search_document(read_conn, term, kind)
        except search.UnknownKind as refusal:
            # A typo in `kind` is a question the site cannot answer, not an
            # empty result. The page names the kinds it can search, each one a
            # link, so the visitor has a next step (design-system §2.5).
            document = {
                "term": search.normalise(term),
                "short": False,
                "kind": refusal.raw,
                "kinds": list(search.KINDS),
                "refused": "unknown_kind",
                "items": [], "quests": [], "npcs": [], "spells": [], "sets": [],
                "total": 0,
                "counts": search.counts(read_conn),
                "built_at": search.built_at(read_conn),
            }
            return _html(HTTPStatus.BAD_REQUEST,
                         _render("search-results", document))
        return _html(HTTPStatus.OK, _render("search-results", document))


def item_response(item_id, read_db, kb_db):
    if _missing(read_db, kb_db):
        return unavailable_response("database")
    with closing(search.connect(read_db)) as read_conn, \
            closing(search.connect(kb_db)) as kb_conn:
        document = _item_document(read_conn, kb_conn, item_id)
        counts = search.counts(read_conn)
        built_at = search.built_at(read_conn)
        if document is None:
            return _html(
                HTTPStatus.NOT_FOUND,
                _render("not-found", {"what": "item", "id": item_id,
                                      "counts": counts, "built_at": built_at}),
            )
        # What the install itself answers for this id. The page shows it beside
        # the knowledge base's row, or says why it cannot: a tooltip is a hover
        # card and does not carry it, so only the page pays for the lookup.
        document["client"] = clientdata.facts(item_id)
        document["models"] = _same_model_document(kb_conn, item_id,
                                                  document["client"])
        return _html(HTTPStatus.OK,
                     _render_page("item-page", document,
                                  comment_block=comments.for_item(document)))


def tooltip_response(item_id, read_db, kb_db):
    if _missing(read_db, kb_db):
        return unavailable_response("database")
    with closing(search.connect(read_db)) as read_conn, \
            closing(search.connect(kb_db)) as kb_conn:
        document = _item_document(read_conn, kb_conn, item_id)
        if document is None:
            return _html(
                HTTPStatus.NOT_FOUND,
                f'<p class="notice">No item {int(item_id)} in this database.</p>',
            )
        return _html(HTTPStatus.OK,
                     _render("item-tooltip", document, fragment=True))


def character_response(slug, character_dir=None, claim=None):
    """A character page needs the state folder, not either database.

    Reading `wow-character/` is read-only; the importer in `wow-sync` stays the
    only writer. `claim` is the possession digest the browser holds, if any; the
    folder's install id is compared to it and never rendered.
    """
    document = character.load(slug, character_dir, claim)
    if document is None:
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "character", "id": slug,
                                  "counts": {}, "built_at": ""}),
        )
    return _html(HTTPStatus.OK, _render("character-page", document))


def document_response(document, close=False, headers=None):
    extra = {"Connection": "close"} if close else None
    if headers:
        extra = {**(extra or {}), **headers}
    return _html(dump.status(document), _render("dump-plan", document), extra)


def upload_form_response():
    """The upload form, with nothing read yet."""
    return document_response(dump.blank_document())


def upload_response(body, content_type=""):
    """A visitor's dump, read in memory. Writes nothing; returns a page.

    The one thing that outlives the request is the visitor's own cookie: when
    the dump names its installation, the response carries a claim — the sha256
    of that id — so this browser can recognise the folders that installation
    wrote. The id itself is not in the cookie, the page or any server state.
    """
    document = dump.plan(body, content_type)
    held = document.pop("claim", "")
    headers = None
    if held:
        headers = {"Set-Cookie": (
            f"{possession.COOKIE}={held}; Path=/; "
            f"Max-Age={possession.MAX_AGE}; HttpOnly; SameSite=Lax")}
        document["claimed"] = True
    return document_response(document, headers=headers)


def addon_install_response():
    """`/addon`: how to install the addon. No database, no state, no input.

    The page is the same bytes for every visitor, so it takes no query and
    reads no file: the procedure is a copy of the addon's README held in
    `view.py`, because this module may not read a neighbour's `router/`.
    """
    return _html(HTTPStatus.OK, _render("addon-install", {}))


def thanks_response():
    """`/thanks`: the credit ledger's human face. No database and no query.

    The document is the projection committed under `data/`, written by
    `credits.py` when the ledger changed. This route never opens
    `ATTRIBUTION.md`: a request reads what the build wrote, so the page cannot
    fail on a file outside this module and cannot disagree with the ledger
    without the gate going red. A projection missing on a host says so in the
    page's own vocabulary instead of falling back to the database notice.
    """
    try:
        document = credits.load()
    except (OSError, ValueError) as error:
        sys.stderr.write(
            f"notthott: credits projection unreadable: {type(error).__name__}\n")
        return unavailable_response(
            "credit ledger",
            "The credits projection this page renders is not on this host. "
            "Nothing is listed here rather than a list that is not the ledger's.")
    return _html(HTTPStatus.OK, _render("thanks-page", document))


def how_response():
    """`/how`: how an answer is made. No database, no query, no state.

    The words are `wow-site/content/how.toml`; every claim in them names the
    file or the gate beside it, and `testing/site_gates.py` (`how-page`) fails
    the page when one of those paths is not in the checkout.
    """
    return _html(HTTPStatus.OK, _render("how-page", {}))


def gaps_response():
    """`/gaps`: what this site cannot answer, and why. No database, no query.

    The `not-yet` rows come from `wow-site/CAPABILITIES.md`, read when the page
    is drawn, so the page cannot drift from the matrix the capability gate
    already holds true. The written gaps are `wow-site/content/gaps.toml`, and
    each names the document that records it.
    """
    return _html(HTTPStatus.OK, _render("gaps-page", {}))


def timeline_response():
    """`/timeline`: the committed patch ledger, drawn by the one renderer.

    The document belongs to `wow-timeline`; this route reads it and nothing
    else. A tree with the module but no committed ledger answers 503 naming the
    missing file, because a timeline guessed from the read model would be a
    different thing wearing the same name.
    """
    if not TIMELINE_DOCUMENT.is_file():
        return _html(HTTPStatus.SERVICE_UNAVAILABLE, _render("unavailable", {
            "what": "patch timeline",
            "notice": "No timeline document is committed in this tree: "
                      "wow-timeline/data/timeline.json is absent, so there is no "
                      "ledger to draw.",
            "counts": {}, "built_at": ""}))
    try:
        document = json.loads(TIMELINE_DOCUMENT.read_text(encoding="utf-8"))
    except ValueError as error:
        return _html(HTTPStatus.SERVICE_UNAVAILABLE, _render("unavailable", {
            "what": "patch timeline",
            "notice": f"wow-timeline/data/timeline.json is not JSON ({error}), so "
                      "there is no ledger to draw.",
            "counts": {}, "built_at": ""}))
    if not isinstance(document, dict) or document.get("kind") != "timeline":
        return _html(HTTPStatus.SERVICE_UNAVAILABLE, _render("unavailable", {
            "what": "patch timeline",
            "notice": "wow-timeline/data/timeline.json is not a timeline document, "
                      "so there is no ledger to draw.",
            "counts": {}, "built_at": ""}))
    return _html(HTTPStatus.OK, _render("timeline-page", document))


def _talents_path():
    """The newest committed talent document, by version tuple then build id."""
    if not TALENTS_DIR.is_dir():
        return None
    def key(path):
        try:
            return tuple(int(part) for part in path.stem.split("-", 1)[1].split("."))
        except (IndexError, ValueError):
            return ()
    found = sorted(TALENTS_DIR.glob("talents-*.json"), key=key)
    return found[-1] if found else None


def _class_slug(name):
    return str(name or "").casefold().replace(" ", "-")


def talents_response(query, slug=""):
    """`/talents`: the client's talent trees, read from `wow-talents`' document.

    The route only selects: one class or all nine, one character level. Every
    number, tree verdict and tier comes from the document, so the page cannot
    score a talent the module did not score.
    """
    path = _talents_path()
    if path is None:
        return _html(HTTPStatus.SERVICE_UNAVAILABLE, _render("unavailable", {
            "what": "talents",
            "notice": "No talent document is committed in this tree: "
                      "wow-talents/data/talents-<build>.json is absent, so there is "
                      "no table to draw.",
            "counts": {}, "built_at": ""}))
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        return _html(HTTPStatus.SERVICE_UNAVAILABLE, _render("unavailable", {
            "what": "talents",
            "notice": f"wow-talents/data/{path.name} is not JSON ({error}), so there "
                      "is no table to draw.",
            "counts": {}, "built_at": ""}))
    if not isinstance(document, dict) or document.get("kind") != "talents":
        return _html(HTTPStatus.SERVICE_UNAVAILABLE, _render("unavailable", {
            "what": "talents",
            "notice": f"wow-talents/data/{path.name} is not a talents document, so "
                      "there is no table to draw.",
            "counts": {}, "built_at": ""}))
    classes = document.get("classes") or []
    names = [entry.get("name") for entry in classes]
    chosen = None
    if slug:
        chosen = next((entry for entry in classes
                       if _class_slug(entry.get("name")) == _class_slug(slug)), None)
        if chosen is None:
            return _plain(HTTPStatus.NOT_FOUND, "no such class\n")
    raw_level = (query.get("level") or ["60"])[0]
    try:
        level = int(raw_level)
    except (TypeError, ValueError):
        level = None
    points = {int(row["level"]): int(row["points"])
              for row in document.get("points_at_level") or []}
    notice = ""
    if level not in points:
        level = 60
        notice = (f"Level {raw_level!r} is not in the client's table; this page shows "
                  f"level 60 and makes no claim about any other level.")
    selected = [chosen] if chosen is not None else classes
    return _html(HTTPStatus.OK, _render("talents-page", {
        "kind": "talents",
        "build": document.get("build"),
        "level": level,
        "points": points.get(level, 0),
        "tiers": document.get("tiers") or [],
        "class_index": names,
        "notice": notice,
        "classes": selected,
    }))


def about_response():
    """`/about`: who runs this and why. No database and no request input.

    The words are `wow-site/content/about.toml`; the portrait is the cached
    render the armory sync wrote. Neither is a query, so the page is the same
    bytes for every visitor on a host whose sync has run.
    """
    return _html(HTTPStatus.OK, _render("about-page", {}))


def about_portrait_response():
    """The cached cropped render as a PNG, or a named 404.

    The page only points at this route when the cache exists; the 404 is for a
    stale link or a curious visitor, and it says what is missing rather than
    drawing a broken box.
    """
    content = view.about_content()
    slug = content.get("character") or ""
    data = renders.png(slug)
    if data is None:
        return _plain(HTTPStatus.NOT_FOUND,
                      f"no cached armory render for {slug or 'the about page'}\n")
    return Response(HTTPStatus.OK, "image/png", data,
                    {"Cache-Control": "public, max-age=300"})


def avatar_response(name):
    """One commenter's cached 3D render, or a named 404.

    The route is `/avatar/<cast-id>.png` and reads the render cache only; the
    comment block asks `avatars.has()` before it points here, so a cold cache
    draws the class-coloured disc instead and never requests a missing file.
    Nothing renders at request time.
    """
    retina = name.endswith("@2x.png")
    slug = name[:-len("@2x.png")] if retina else (name[:-4] if name.endswith(".png") else "")
    if not avatars.valid_slug(slug):
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    data = avatars.png(slug, retina=retina)
    if data is None:
        return _plain(HTTPStatus.NOT_FOUND,
                      f"no cached archive render for {slug}\n")
    return Response(HTTPStatus.OK, "image/png", data,
                    {"Cache-Control": "public, max-age=300"})


def quest_response(quest_id, read_db):
    """One quest from the read model. `quest.answer()` owns the join.

    The page needs no second database: objectives, rewards, requirements and
    the chain all live in `wow_read.db`, so the document carries one build and
    one content date.
    """
    if _missing(read_db):
        return unavailable_response("read model")
    document = quest.answer(read_db, quest_id)
    if document is None:
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "quest", "id": quest_id,
                                  "counts": {}, "built_at": ""}),
        )
    return _html(HTTPStatus.OK,
                 _render_page("quest-page", document,
                              comment_block=comments.for_quest(document)))


def unavailable_response(kind="read model", notice=None):
    document = {
        "what": kind,
        "notice": notice or "The read model is unavailable on this host.",
        "counts": {},
        "built_at": "",
    }
    return _html(HTTPStatus.SERVICE_UNAVAILABLE,
                 _render("unavailable", document))


def _one(query, name):
    """The single non-empty value of a query parameter, or None."""
    values = query.get(name) or []
    if not values:
        return None
    value = values[0].strip()
    return value or None


def _http_level(raw):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if leveling.MIN_LEVEL <= value <= leveling.MAX_LEVEL else None


def leveling_plan_response(query):
    """The forward route by level; open quest work only when a log was supplied.

    A refusal about the *request* (no level, a level that is not 1-60) is a 400
    with a named code. A refusal about the *host* (no route model, no quest
    state, no tool) is still a rendered page: the request was answerable, the
    answer says which part could not be built and why.
    """
    raw = _one(query, "level")
    if raw is None:
        return _html(HTTPStatus.BAD_REQUEST,
                     _render("leveling-plan",
                             leveling.leveling_refusal("level_required")))
    level = _http_level(raw)
    if level is None:
        return _html(HTTPStatus.BAD_REQUEST,
                     _render("leveling-plan",
                             leveling.leveling_refusal("level_invalid", level=raw)))
    faction = _one(query, "faction") or "Alliance"
    if faction not in leveling.LEGAL_FACTIONS:
        return _html(HTTPStatus.BAD_REQUEST,
                     _render("leveling-plan",
                             leveling.leveling_refusal("faction_invalid", level=level)))
    slug = _one(query, "character")
    if slug is not None and not character.valid_slug(slug):
        return _html(HTTPStatus.BAD_REQUEST,
                     _render("leveling-plan",
                             leveling.leveling_refusal("character_invalid",
                                                       level=level, faction=faction)))
    document = leveling.plan(level, faction, slug)
    return _html(HTTPStatus.OK, _render("leveling-plan", document))


def drafted_guide_response(slug):
    """The guide a batch draft wrote, read from its folder; never drafted here.

    A bad slug is about the *request* (400). A missing folder, a host with no
    Node or no polestar checkout, or a folder whose own validation failed is
    about the *host*: still a rendered page, naming exactly what is missing.
    """
    if not character.valid_slug(slug):
        return _html(HTTPStatus.BAD_REQUEST,
                     _render("drafted-guide",
                             drafted.refusal_document(
                                 slug, drafted.Refusal("character_invalid",
                                                       f"character {slug!r} is not a slug"))))
    return _html(HTTPStatus.OK, _render("drafted-guide", drafted.guide(slug)))


def _http_ids(raw):
    """(ids, None) or (None, refusal code)."""
    if raw is None:
        return None, "ids_required"
    ids = []
    for token in raw.replace(" ", "").split(","):
        if not token:
            continue
        if not token.isdigit():
            return None, "ids_invalid"
        value = int(token)
        if value <= 0:
            return None, "ids_invalid"
        if value not in ids:
            ids.append(value)
    if not ids:
        return None, "ids_required"
    if len(ids) > leveling.MAX_QUEST_IDS:
        return None, "ids_too_many"
    return ids, None


def turnins_response(query):
    ids, code = _http_ids(_one(query, "ids"))
    if code is not None:
        return _html(HTTPStatus.BAD_REQUEST,
                     _render("quest-endpoints", leveling.turnin_refusal(code)))
    try:
        document = leveling.turnins(ids)
    except leveling.Refusal as refusal:
        # The request was valid; the host could not answer it. A rendered page
        # that names the code, never a traceback.
        document = leveling.turnin_refusal(refusal.code, refusal.detail, ids)
    return _html(HTTPStatus.OK, _render("quest-endpoints", document))


PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _ask_href(entry, slots):
    """The URL an intent entry names, or "" while a slot is still unknown."""
    intent = ask.BY_NAME.get(entry.get("name") or "")
    if intent is None:
        return ""
    probe = ask.Result("matched", intent.name,
                       {key: value for key, value in slots.items()
                        if key in intent.slots}, (), "")
    target = ask_target(probe)
    if target is None:
        return ""
    path, pairs = target
    return path + (f"?{urlencode(pairs)}" if pairs else "")


def ask_target(result):
    """The route a matched line names, filled from its slots, or None.

    `ask.py` owns the intent table and its route templates; this is where one
    becomes a URL, because this file is the only file that knows a URL. A slot
    the visitor did not say is neither filled nor guessed: a route whose path
    needs it cannot be reached without inventing a value, so the target is None
    and the menu asks for the field by name instead. A slot the route string
    omits but the contract takes (`budget_g`, `faction`) travels as its own
    query key when the visitor said it, because dropping it would price the
    request against the operator's default purse.
    """
    intent = ask.BY_NAME.get(result.intent or "")
    if intent is None or not intent.route or result.missing:
        return None
    values = {name: str(value) for name, value in result.slots.items()}

    def fill(text):
        return PLACEHOLDER.sub(
            lambda match: quote(values[match.group(1)], safe=""), text)

    path, _, query_text = intent.route.partition("?")
    pairs = []
    for part in (query_text.split("&") if query_text else ()):
        key, _, value = part.partition("=")
        placeholder = PLACEHOLDER.fullmatch(value or "")
        if placeholder is not None:
            # A placeholder-valued key is a slot, and the slot is named by the
            # key the route reads: `?character={slug}` takes the character's
            # slug, so the value comes from `character`, not from a key called
            # `slug` that no intent declares. Reading the placeholder's own
            # name dropped `open_quests` on the floor with a KeyError.
            pairs.append((key, values[key]))
        else:
            pairs.append((key, value))
    listed = {key for key, _ in pairs}
    for name in intent.optional:
        if name in values and name not in listed:
            pairs.append((name, values[name]))
    return fill(path), pairs


def ask_menu_document(result):
    """The reply document `/ask` draws, with the URLs only this file knows.

    `ask.to_document` is the meaning: the table's own words, the field the
    route is missing, the candidates a tie fits, the slots already given. This
    adds the two things that need a URL — the route each entry names, and the
    search that turns a name into an id — and nothing else.
    """
    document = ask.to_document(result)
    for entry in ([document["intent"]] if document["intent"] else []
                  ) + document["candidates"] + document["intents"]:
        entry["href"] = _ask_href(entry, entry.get("slots") or {})
    if result.ambiguous:
        document["search"] = {
            "text": f"search for \u201c{result.text}\u201d",
            "href": "/search?q=" + quote(result.text, safe=""),
            "capability": ask.BY_NAME["search"].capability,
        }
    return document


def _carried_turn(query):
    """The turn a reply page handed forward, as the document `ask.resume` reads.

    The page is stateless, so the carry is two form fields — the intent the page
    asked about and the slots already given — not a session. It is untrusted
    input like everything else: `ask.resume` keeps only the intent's own slots
    and drops a value the route would refuse.
    """
    name = _first(query, "intent")
    if not name:
        return None
    slots = {}
    raw = _first(query, "slots")
    if raw:
        try:
            slots = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(slots, dict):
        return None
    return {"status": "matched", "intent": {"name": name}, "slots": slots}


def ask_response(query, read_db, kb_db, character_dir=None, auction=None):
    """`/ask`: a line of text, answered by the route that already answers it.

    The dispatch is the answer. A matched line whose slots are all present is
    re-routed through `_route` with the intent's own route and values, so
    `/ask?q=what next at 43` and `/plan/leveling?level=43` are not two documents
    that agree — they are one document, served through two doors. A line that
    matches nothing, fits two intents, or names an intent without the field its
    route takes is the `ask-menu` page; nothing is guessed to avoid it.

    A reply page hands the turn forward in two hidden fields, so the second
    line ("43") completes the question instead of starting over.

    Both answers are drawn inside the page's status region: the line a visitor
    typed is the question, and the page that comes back is the answer to it.
    """
    result = ask.resume(_carried_turn(query), _first(query, "q"))
    target = ask_target(result)
    with _answering():
        if target is not None:
            path, pairs = target
            return _route(path, parse_qs(urlencode(pairs), keep_blank_values=True),
                          read_db, kb_db, character_dir, auction=auction)
        return _html(HTTPStatus.OK, _render("ask-menu", ask_menu_document(result)))


# ------------------------------------------------------------- conversation

# The column's history is the questions, never the answers: the server derives
# every answer from the lines it is given, so a shared link re-renders the same
# conversation and no slot can travel in the URL. The cap is the column's, and
# the oldest turn is what goes when it is reached.
CHAT_TURN_CAP = 20
CHAT_LINE_MAX = 240


def chat_lines(query):
    """The conversation a request names: `t`, one line per turn, then `q`.

    `t` is the whole history — the questions only — so `/chat?t=` is a link
    somebody can send, and the server answers it with the documents the lines
    name. `q` is the newest line, which is how the form submits with no script:
    one question in, one answer page out.
    """
    raw = _first(query, "t")
    lines = [line.strip() for line in (raw or "").split("\n")]
    lines = [line[:CHAT_LINE_MAX] for line in lines if line]
    question = _first(query, "q")
    if question:
        lines.append(question.strip()[:CHAT_LINE_MAX])
    return lines


def _turn_carry(result):
    """The previous turn as the document `ask.resume` reads, or None.

    The carry is the triple the design names — intent and the slots already
    given — and nothing else: the previous turn's answer is not context, so a
    line can override a value but cannot inherit a fact the previous document
    happened to contain.
    """
    if result is None or not result.matched or result.intent == ask.MENU:
        return None
    return ask.to_document(result)


def chat_turn(line, previous, read_db, kb_db, character_dir=None, auction=None):
    """One turn: the line, resolved against the previous turn, and its blocks.

    `ask.resume` keeps only the previous intent's declared slots and drops a
    value the route would refuse, so a turn boundary cannot smuggle a slot into
    a turn that did not say it: the only thing that crosses is the intent the
    last line named and the values the visitor typed for it.
    """
    result = ask.resume(_turn_carry(previous), line)
    blocks = None
    target = ask_target(result)
    if target is not None:
        path, pairs = target
        with _capturing() as drawn:
            _route(path, parse_qs(urlencode(pairs), keep_blank_values=True),
                   read_db, kb_db, character_dir, auction=auction)
        if drawn:
            blocks = drawn[-1][1]
    if blocks is None:
        blocks = view.blocks("ask-menu", ask_menu_document(result))
    # The column owns the one box. An answer that draws its own question box —
    # the menu's, the reply page's — keeps everything else it says and loses
    # that box, so a turn can never offer a second way to ask.
    return result, [block for block in blocks if block.get("kind") != "search"]


def chat_document(lines, read_db, kb_db, character_dir=None, auction=None):
    """A conversation: every line answered in order, each against the last.

    The cap lives here, on the conversation, not on one door: a link may carry
    more lines than the column keeps, and the oldest turn is what goes. The
    question is trimmed off the front, never the answer re-worded.
    """
    turns, previous = [], None
    for line in list(lines)[-CHAT_TURN_CAP:]:
        result, blocks = chat_turn(line, previous, read_db, kb_db,
                                   character_dir, auction)
        turns.append({"line": line, "blocks": blocks})
        previous = result
    return {"turns": turns, "cap": CHAT_TURN_CAP}


def chat_response(query, read_db, kb_db, character_dir=None, auction=None):
    """`/chat`: the column, or one turn of it as the fragment a script appends.

    `fragment=1` answers with the newest turn alone, so the page's script can
    append what the server drew instead of drawing anything itself. Both modes
    run the same `chat_document`, so a turn appended live and the same turn
    restored from a shared link are one document from one renderer.
    """
    lines = chat_lines(query)
    if _wants_fragment(query):
        if not lines:
            return _plain(HTTPStatus.BAD_REQUEST, "no turn to answer\n")
        document = chat_document(lines, read_db, kb_db, character_dir, auction)
        turn = document["turns"][-1]
        blocks = [{"kind": "turn", "number": len(document["turns"]),
                   "line": turn["line"], "blocks": turn["blocks"]}]
        return _html(HTTPStatus.OK, html_render.render(blocks, fragment=True))
    document = chat_document(lines, read_db, kb_db, character_dir, auction)
    return _html(HTTPStatus.OK, _render("chat-page", document))


def _wants_fragment(query):
    return _first(query, "fragment").lower() in ("1", "true", "yes", "on")


def static_response(name):
    content_type = STATIC_TYPES.get(name)
    if content_type is None:
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    path = STATIC_DIR / name
    if not path.is_file():
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    return Response(HTTPStatus.OK, content_type, path.read_bytes(),
                    {"Cache-Control": "public, max-age=300"})


def vendor_static_response(name):
    """One vendored stylesheet, by the name the page links.

    The map is closed (see `VENDOR_STATIC`): a name it does not hold is a 404,
    whether it names a file or not. The bytes come from `vendor/`, where the
    manifest pins them, and they are immutable for a year because the pin is the
    contract — a version bump changes the entry and the hash, so a browser can
    cache this without a revalidation it would only ever confirm.
    """
    entry = VENDOR_STATIC.get(name)
    if entry is None:
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    content_type, path = entry
    if not path.is_file():
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    return Response(HTTPStatus.OK, content_type, path.read_bytes(),
                    {"Cache-Control": "public, max-age=31536000, immutable"})


def icon_response(name):
    """One item icon from the client, or a named placeholder for one we lack.

    The route is `/icon/<fdid>.png` and reads the extraction cache only. A
    missing icon is a 200 with a placeholder tile, because a broken image in the
    middle of an item card tells a visitor nothing; the tile says which file id
    is missing and the page's own text says why. Served bytes are immutable —
    the client's art for an fdid never changes — while a placeholder is
    `no-store` so it upgrades the moment the extractor catches up.
    """
    match = ICON_PATH.match(name)
    fdid = int(match.group(1)) if match else 0
    if fdid <= 0:
        # `/icon/`, `/icon/135349.png/extra`, a negative or a non-number: there
        # is nothing here to serve, and no directory to list.
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    data = icons.png(fdid)
    if data is None:
        return Response(HTTPStatus.OK, "image/svg+xml", icons.placeholder(fdid),
                        {"Cache-Control": "no-store", "X-Icon-Status": "missing"})
    return Response(HTTPStatus.OK, "image/png", data,
                    {"Cache-Control": "public, max-age=31536000, immutable",
                     "X-Icon-Status": "served"})


def _parse_id(raw):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _route(path, query, read_db, kb_db, character_dir=None, method="GET",
           body=b"", content_type="", auction=None, claim=None):
    if path in ("", "/"):
        return search_response("", read_db, kb_db)
    if path == "/search":
        terms = query.get("q") or [""]
        kinds = query.get("kind") or [None]
        return search_response(terms[0], read_db, kb_db, kinds[0])
    if path == "/ask":
        # A line of text. The answer is the route that already answers it, so
        # this door cannot drift from the page behind it; only a line that
        # resolves to no single answer gets a document of its own.
        return ask_response(query, read_db, kb_db, character_dir, auction)
    if path == "/chat":
        # The same answers kept as a column: a turn is the document the route
        # its line names already draws, so there is no second rendering. With
        # no script the form submits `?q=` and this is one answer page; with a
        # script, `fragment=1` appends the newest turn. The history is the
        # question lines alone, so a shared link carries no slot to smuggle.
        return chat_response(query, read_db, kb_db, character_dir, auction)
    if path == "/healthz":
        return _plain(HTTPStatus.OK, "ok\n")
    if path == "/plan":
        # One route, two documents: the plan a visitor acts on, and the report
        # that carries its verdict for an agent. Neither needs either database.
        auction = auction or default_auction()
        if _wants_report(query):
            return report_response(query, auction)
        return plan_response(query, auction)
    if path == "/flips":
        # Margins for the visitor's own recipes: same visitor fields as /plan.
        return flips_response(query, auction or default_auction())
    if path == "/flip-scan":
        # One house's book, screened: the visitor supplies no market and no
        # character, so there is nothing here to read from a default.
        return flip_scan_response(auction or default_auction())
    if path == "/vendor-watch":
        # The book against vendor prices. Vendor stock is finite and the price
        # file carries its own age; the page refuses rather than guesses.
        return vendor_response(auction or default_auction())
    if path == "/professions":
        # Which professions the book pays, market-wide. The visitor may name
        # the pair they are weighing; no character is read. The page states the
        # power-ranking refusal on the same page as the gold table.
        return professions_response(query, auction or default_auction())
    if path == "/upload":
        # No database, no state folder: the dump is the whole request.
        if method == "POST":
            return upload_response(body, content_type)
        return upload_form_response()
    if path == "/addon":
        # The one support question about our own tool: a fixed page, reached
        # directly and through `/ask`, with no database behind it.
        return addon_install_response()
    if path == "/about":
        # Who runs this and why. No database, no query; the portrait is the
        # cache the armory sync fills and the words are one TOML file.
        return about_response()
    if path == "/thanks":
        # The credit ledger's human face: the committed projection of
        # ATTRIBUTION.md, never the ledger at request time.
        return thanks_response()
    if path == "/how":
        # How an answer is made: written prose with the gates named in it.
        # No database and no request input; the page is the same bytes for
        # every visitor.
        return how_response()
    if path == "/gaps":
        # What this site cannot answer: the matrix's `not-yet` rows read at
        # request time, plus the data gaps no row can carry.
        return gaps_response()
    if path == "/timeline":
        # What changed, when: wow-timeline's committed ledger, read-only.
        return timeline_response()
    if path == "/talents" or path == "/talents/":
        # The client's talent trees, by class and level: wow-talents' document.
        return talents_response(query)
    if path.startswith("/talents/"):
        return talents_response(query, path[len("/talents/"):])
    if path == "/about/portrait.png":
        return about_portrait_response()
    if path.startswith("/static/"):
        return static_response(path[len("/static/"):])
    if path.startswith("/vendor/"):
        # The vendored stylesheets, by a closed name map: Bootstrap's CSS is the
        # machinery the shell's nav is drawn on, and it lives in vendor/ where
        # the manifest hashes every byte of it.
        return vendor_static_response(path[len("/vendor/"):])
    if path.startswith("/icon/"):
        # The client's item art by file data id. One id per request; the page
        # links to it, nothing enumerates the cache.
        return icon_response(path[len("/icon/"):])
    if path.startswith("/avatar/"):
        # The Archive cast's cached renders. Same display-only rule as icons:
        # Blizzard art lives in a gitignored cache and is never committed.
        return avatar_response(path[len("/avatar/"):])
    if path == "/plan" or path == "/plan/":
        return _html(HTTPStatus.NOT_FOUND,
                     _render("not-found", {"what": "page", "id": None,
                                           "counts": {}, "built_at": ""}))
    if path == "/plan/leveling":
        return leveling_plan_response(query)
    if path == "/plan/turnins":
        return turnins_response(query)
    if path.startswith("/plan/guide/"):
        # The drafted guide: a folder a batch job left behind. The slug is the
        # whole request; no query string is read and nothing is written.
        return drafted_guide_response(path[len("/plan/guide/"):].strip("/"))
    if path == "/character" or path == "/character/":
        return _html(HTTPStatus.NOT_FOUND,
                     _render("not-found", {"what": "page", "id": None,
                                           "counts": {}, "built_at": ""}))
    if path.startswith("/character/"):
        parts = path.strip("/").split("/")
        if len(parts) == 2 and character.valid_slug(parts[1]):
            return character_response(parts[1], character_dir, claim)
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "page", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    if path == "/item" or path == "/item/":
        return _html(HTTPStatus.NOT_FOUND,
                     _render("not-found", {"what": "item", "id": None,
                                           "counts": {}, "built_at": ""}))
    if path.startswith("/item/"):
        parts = path.strip("/").split("/")
        if len(parts) in (2, 3):
            item_id = _parse_id(parts[1])
            if item_id is not None:
                if len(parts) == 2:
                    return item_response(item_id, read_db, kb_db)
                if parts[2] == "tooltip":
                    return tooltip_response(item_id, read_db, kb_db)
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "page", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    if path == "/quest" or path == "/quest/":
        return _html(HTTPStatus.NOT_FOUND,
                     _render("not-found", {"what": "quest", "id": None,
                                           "counts": {}, "built_at": ""}))
    if path.startswith("/quest/"):
        parts = path.strip("/").split("/")
        if len(parts) == 2:
            quest_id = _parse_id(parts[1])
            if quest_id is not None:
                return quest_response(quest_id, read_db)
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "page", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    if path == "/npc" or path == "/npc/":
        # A creature: the other half of every drop and quest-giver link. The
        # id is the whole request; nothing else is read from the URL.
        return _html(HTTPStatus.NOT_FOUND,
                     _render("not-found", {"what": "NPC", "id": None,
                                           "counts": {}, "built_at": ""}))
    if path.startswith("/npc/"):
        parts = path.strip("/").split("/")
        if len(parts) == 2:
            npc_id = _parse_id(parts[1])
            if npc_id is not None:
                return npc_response(npc_id, read_db, kb_db)
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "NPC", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    if path == "/set" or path == "/set/":
        # An item set: the pieces and the thresholds that name its bonuses.
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "item set", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    if path.startswith("/set/"):
        parts = path.strip("/").split("/")
        if len(parts) == 2:
            set_id = _parse_id(parts[1])
            if set_id is not None:
                return set_response(set_id, read_db, kb_db)
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "page", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    if path == "/spell" or path == "/spell/":
        # A spell: what it does, the effects it records and what grants it.
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "spell", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    if path.startswith("/spell/"):
        parts = path.strip("/").split("/")
        if len(parts) == 2:
            spell_id = _parse_id(parts[1])
            if spell_id is not None:
                return spell_response(spell_id, read_db, kb_db)
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "page", "id": None,
                                  "counts": {}, "built_at": ""}),
        )
    return _html(
        HTTPStatus.NOT_FOUND,
        _render("not-found", {"what": "page", "id": None,
                              "counts": {}, "built_at": ""}),
    )


def respond(path, query, read_db, kb_db, character_dir=None, *, method="GET",
            body=b"", content_type="", auction=None, claim=None):
    """Route a request to a Response. Raises nothing a client should see."""
    try:
        return _route(path, query, Path(read_db), Path(kb_db), character_dir,
                      method, body, content_type, auction, claim)
    except FileNotFoundError:
        return unavailable_response("database")
    except sqlite3.Error:
        return unavailable_response("database")


class NotthottServer(ThreadingHTTPServer):
    """A ThreadingHTTPServer that carries the two database paths."""

    read_db: str
    kb_db: str
    character_dir: str
    auction: Auction
    quiet: bool
    daemon_threads = True
    # socketserver's default is a listen backlog of 5: a burst of visitors
    # queues four and the rest are refused, before a thread is even started.
    request_queue_size = 128


# A reverse proxy in front of this server (nginx, and Nginx Proxy Manager on
# top of it) is the only thing that talks to it, so the socket peer is always
# the proxy. The visitor's address only exists in `X-Forwarded-For`, and only
# that header from a trusted peer may be believed: a request from anywhere else
# that carries one is naming an address it does not own.
TRUSTED_PROXIES = [
    hop.strip() for hop in
    (os.environ.get("NOTTHOTT_TRUSTED_PROXIES") or "127.0.0.1,::1").split(",")
    if hop.strip()
]


class Handler(BaseHTTPRequestHandler):
    server_version = "Notthott/0.1"
    protocol_version = "HTTP/1.1"
    # Headers and body leave in separate small writes; without this, Nagle plus
    # the client's delayed ACK puts 40 ms on every keep-alive request.
    disable_nagle_algorithm = True
    # A client that trickles a body is cut off rather than held open; the
    # reader also checks its own deadline between reads.
    timeout = 20

    def _config(self) -> NotthottServer:
        return self.server  # type: ignore[return-value]

    def visitor_address(self):
        """The visitor's address for a log line, never one it merely claimed.

        Behind a reverse proxy the socket peer is the proxy, so the left-most
        `X-Forwarded-For` hop is the visitor — but only when the peer is a
        trusted proxy. Any other peer carrying that header is naming an address
        it does not own, and the log records the peer instead.
        """
        peer = self.client_address[0] if self.client_address else "-"
        if peer not in TRUSTED_PROXIES:
            return peer
        forwarded = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return forwarded or peer

    def log_message(self, format, *args):
        if not self._config().quiet:
            sys.stderr.write(f"notthott: {self.visitor_address()} "
                             + (format % args) + "\n")

    def _claim(self):
        """The possession digest this browser holds, or "" — never the id."""
        raw = self.headers.get("Cookie")
        if not raw:
            return ""
        try:
            jar = http.cookies.SimpleCookie(raw)
        except http.cookies.CookieError:
            return ""
        morsel = jar.get(possession.COOKIE)
        return possession.read_claim(morsel.value) if morsel else ""

    def _write(self, response, head_only=False, close=False):
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        for key, value in response.headers.items():
            self.send_header(key, value)
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if not head_only:
            self.wfile.write(response.body)

    def _send(self, head_only=False):
        parsed = urlsplit(self.path)
        config = self._config()
        # A body this route does not read must not be parsed as the next
        # request: close the connection instead of leaving bytes in the buffer.
        unsolicited = bool(self.headers.get("Content-Length")
                           or self.headers.get("Transfer-Encoding"))
        try:
            response = respond(parsed.path, parse_qs(parsed.query, keep_blank_values=True),
                               config.read_db, config.kb_db, config.character_dir,
                               auction=config.auction, claim=self._claim())
        except Exception as exc:  # no traceback to the client
            self.log_message("internal error: %s: %s", type(exc).__name__, exc)
            response = unavailable_response("page")
        self._write(response, head_only=head_only, close=unsolicited)

    def do_GET(self):
        self._send()

    def do_HEAD(self):
        self._send(head_only=True)

    def do_POST(self):
        """One POST route: /upload, body capped from the header before it is read."""
        if urlsplit(self.path).path != "/upload":
            self._write(_plain(HTTPStatus.METHOD_NOT_ALLOWED,
                               "POST is accepted at /upload only\n"), close=True)
            return
        declared = self.headers.get("Content-Length")
        if self.headers.get("Transfer-Encoding") or declared is None:
            self._write(_plain(
                HTTPStatus.LENGTH_REQUIRED,
                f"a Content-Length is required; the body cap is "
                f"{dump.MAX_UPLOAD_BYTES:,} bytes\n"), close=True)
            return
        try:
            length = int(declared)
            if length < 0:
                raise ValueError(declared)
        except ValueError:
            self._write(_plain(HTTPStatus.BAD_REQUEST, "bad Content-Length\n"),
                        close=True)
            return
        if length > dump.MAX_UPLOAD_BYTES:
            # Refused from the header alone: the body is never read.
            document = dump.refusal_document(
                lua.TOO_LARGE,
                f"the request announced {length:,} bytes, over the "
                f"{dump.MAX_UPLOAD_BYTES:,}-byte cap")
            self._write(document_response(document), close=True)
            return
        try:
            body = dump.read_limited(self.rfile, length)
        except lua.Refusal as refusal:
            self._write(document_response(
                dump.refusal_document(refusal.code, refusal.detail)), close=True)
            return
        except OSError as error:  # socket timeout, or the client went away
            self.log_message("upload body failed: %s", type(error).__name__)
            self._write(document_response(dump.refusal_document(
                lua.TOO_SLOW,
                "the request body did not arrive inside the time limit")), close=True)
            return
        try:
            response = upload_response(body, self.headers.get("Content-Type", ""))
        except Exception as exc:  # a bug here is a 503 page, never a dead socket
            self.log_message("upload failed: %s: %s", type(exc).__name__, exc)
            response = unavailable_response("upload")
        self._write(response)


def make_server(host="127.0.0.1", port=8765, read_db=None, kb_db=None, quiet=False,
                character_dir=None, auction=None):
    default_read, default_kb = search.default_paths()
    server = NotthottServer((host, port), Handler)
    server.read_db = str(read_db or default_read)
    server.kb_db = str(kb_db or default_kb)
    server.character_dir = str(character_dir or character.default_root())
    server.auction = auction or default_auction()
    server.quiet = quiet
    return server


def main(argv=None):
    default_read, default_kb = search.default_paths()
    parser = argparse.ArgumentParser(description="Notthott — a World of Warcraft: Forever database website.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--read-db", default=str(default_read),
                        help="wow_read.db (search read model)")
    parser.add_argument("--db", default=str(default_kb),
                        help="wow_forever.db (item detail and sources)")
    parser.add_argument("--character-dir", default=str(character.default_root()),
                        help="wow-character/ state folders (character pages)")
    parser.add_argument("--auction-settings", default=None,
                        help="auction settings JSON for /plan (default: the "
                             "committed wow-auction defaults)")
    args = parser.parse_args(argv)
    auction = default_auction()._replace(
        settings=Path(args.auction_settings) if args.auction_settings else None)
    server = make_server(args.host, args.port, args.read_db, args.db,
                         character_dir=args.character_dir, auction=auction)
    host, port = server.server_address[:2]
    print(f"Notthott on http://{host}:{port} (read model: {args.read_db})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
