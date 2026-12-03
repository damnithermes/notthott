"""server.py — the Notthott web surface. Standard library only.

Routes are thin: each one builds a document, `view.py` maps it to blocks and
`render/html.py` draws them. This file is the only place that knows a URL.
"""
from __future__ import annotations

import argparse
import sqlite3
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
import dump
import leveling
import lua

MODULE_DIR = Path(__file__).resolve().parent
STATIC_DIR = MODULE_DIR / "static"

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


def unavailable_response(kind="read model"):
    document = {
        "what": kind,
        "notice": "The read model is unavailable on this host.",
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


def _parse_item_id(raw):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _route(path, query, read_db, kb_db, character_dir=None, method="GET",
           body=b"", content_type=""):
    if path in ("", "/"):
        return search_response("", read_db, kb_db)
    if path == "/search":
        terms = query.get("q") or [""]
        return search_response(terms[0], read_db, kb_db)
    if path == "/healthz":
        return _plain(HTTPStatus.OK, "ok\n")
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
            item_id = _parse_item_id(parts[1])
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
    return _html(
        HTTPStatus.NOT_FOUND,
        _render("not-found", {"what": "page", "id": None,
                              "counts": {}, "built_at": ""}),
    )


def respond(path, query, read_db, kb_db, character_dir=None, *, method="GET",
            body=b"", content_type=""):
    """Route a request to a Response. Raises nothing a client should see."""
    try:
        return _route(path, query, Path(read_db), Path(kb_db), character_dir,
                      method, body, content_type)
    except FileNotFoundError:
        return unavailable_response("database")
    except sqlite3.Error:
        return unavailable_response("database")


class NotthottServer(ThreadingHTTPServer):
    """A ThreadingHTTPServer that carries the two database paths."""

    read_db: str
    kb_db: str
    character_dir: str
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
                               config.read_db, config.kb_db, config.character_dir)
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
                character_dir=None):
    default_read, default_kb = search.default_paths()
    server = NotthottServer((host, port), Handler)
    server.read_db = str(read_db or default_read)
    server.kb_db = str(kb_db or default_kb)
    server.character_dir = str(character_dir or character.default_root())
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
    args = parser.parse_args(argv)
    server = make_server(args.host, args.port, args.read_db, args.db,
                         character_dir=args.character_dir)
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
