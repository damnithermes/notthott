"""server.py — the Notthott web surface. Standard library, plus vendor/.

Routes are thin: each one builds a document, `view.py` maps it to blocks and
`render/html.py` draws them. This file is the only place that knows a URL.
"""
from __future__ import annotations

import argparse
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
from urllib.parse import parse_qs, urlsplit

import search
import view
from render import html as html_render

import character
import drafted
import dump
import leveling
import lua
import quest

MODULE_DIR = Path(__file__).resolve().parent
STATIC_DIR = MODULE_DIR / "static"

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
PLAN_SCHEMA = "wow-auction-plan/1"
REPORT_SCHEMA = "wow-auction-report/1"
FLIPS_SCHEMA = "wow-auction-flips/1"
FLIP_SCAN_SCHEMA = "wow-auction-flip-scan/1"
VENDOR_SCHEMA = "wow-auction-vendor-watch/1"
DISPATCH_TIMEOUT = 60.0
BUDGET = re.compile(r"^[0-9]+(\.[0-9]+)?$")

STATIC_TYPES = {
    "style.css": "text/css; charset=utf-8",
    "tooltip.css": "text/css; charset=utf-8",
    "tooltip.js": "text/javascript; charset=utf-8",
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


def _search_document(read_conn, term):
    document = search.search(read_conn, term)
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
        "sources": search.item_sources(kb_conn, item_id),
        "counts": search.counts(read_conn),
        "built_at": search.built_at(read_conn),
    }


def _render(schema_id, document, fragment=False):
    return html_render.render(view.blocks(schema_id, document), fragment=fragment)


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


def _wants_report(query):
    return _first(query, "report").lower() in ("1", "true", "yes", "on")


def search_response(term, read_db, kb_db):
    if _missing(read_db):
        return unavailable_response("read model")
    with closing(search.connect(read_db)) as read_conn:
        document = _search_document(read_conn, term)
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
        return _html(HTTPStatus.OK, _render("item-page", document))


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


def character_response(slug, character_dir=None):
    """A character page needs the state folder, not either database.

    Reading `wow-character/` is read-only; the importer in `wow-sync` stays the
    only writer.
    """
    document = character.load(slug, character_dir)
    if document is None:
        return _html(
            HTTPStatus.NOT_FOUND,
            _render("not-found", {"what": "character", "id": slug,
                                  "counts": {}, "built_at": ""}),
        )
    return _html(HTTPStatus.OK, _render("character-page", document))


def document_response(document, close=False):
    headers = {"Connection": "close"} if close else None
    return _html(dump.status(document), _render("dump-plan", document), headers)


def upload_form_response():
    """The upload form, with nothing read yet."""
    return document_response(dump.blank_document())


def upload_response(body, content_type=""):
    """A visitor's dump, read in memory. Writes nothing; returns a page."""
    return document_response(dump.plan(body, content_type))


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
    return _html(HTTPStatus.OK, _render("quest-page", document))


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


def static_response(name):
    content_type = STATIC_TYPES.get(name)
    if content_type is None:
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    path = STATIC_DIR / name
    if not path.is_file():
        return _plain(HTTPStatus.NOT_FOUND, "not found\n")
    return Response(HTTPStatus.OK, content_type, path.read_bytes(),
                    {"Cache-Control": "public, max-age=300"})


def _parse_id(raw):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _route(path, query, read_db, kb_db, character_dir=None, method="GET",
           body=b"", content_type="", auction=None):
    if path in ("", "/"):
        return search_response("", read_db, kb_db)
    if path == "/search":
        terms = query.get("q") or [""]
        return search_response(terms[0], read_db, kb_db)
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
    if path == "/upload":
        # No database, no state folder: the dump is the whole request.
        if method == "POST":
            return upload_response(body, content_type)
        return upload_form_response()
    if path.startswith("/static/"):
        return static_response(path[len("/static/"):])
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
            return character_response(parts[1], character_dir)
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
    return _html(
        HTTPStatus.NOT_FOUND,
        _render("not-found", {"what": "page", "id": None,
                              "counts": {}, "built_at": ""}),
    )


def respond(path, query, read_db, kb_db, character_dir=None, *, method="GET",
            body=b"", content_type="", auction=None):
    """Route a request to a Response. Raises nothing a client should see."""
    try:
        return _route(path, query, Path(read_db), Path(kb_db), character_dir,
                      method, body, content_type, auction)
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


class Handler(BaseHTTPRequestHandler):
    server_version = "Notthott/0.1"
    protocol_version = "HTTP/1.1"
    # A client that trickles a body is cut off rather than held open; the
    # reader also checks its own deadline between reads.
    timeout = 20

    def _config(self) -> NotthottServer:
        return self.server  # type: ignore[return-value]

    def log_message(self, format, *args):
        if not self._config().quiet:
            sys.stderr.write("notthott: " + (format % args) + "\n")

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
                               auction=config.auction)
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
    parser = argparse.ArgumentParser(description="Notthott — a WoW database website.")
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
