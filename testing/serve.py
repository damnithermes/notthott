#!/usr/bin/env python3
"""serve.py — one command that serves the site from this checkout.

    python3 testing/serve.py

Resolves every database the site reads, refuses by name when one is missing,
and prints the URL and the read model's `built_at`. It takes no arguments in
the normal path:

  read model   wow_read.db    (search, item, quest, npc counts)
  Forever DB   wow_forever.db (item detail and sources)
  characters   wow-character/ (one folder per imported character)

Display caches are resolved too, but they are display material by design, so a
cold cache is a named warning rather than a refusal:

  icons        client-tables/<build>/icons/
  renders      character-renders/
  avatars      comment-avatars/

A missing icon or render cache is the fallback the site already draws — the
named placeholder tile and the "portrait not cached" line — not an error page.
A missing database is not survivable, and this script will not substitute a
fixture or a default for one: that would hide the thing the owner opened the
demo to look at.

`NOTTHOTT_HOME` selects the data tree (the code still comes from this file's
tree), so a worktree can serve the checkout's live databases. `--fixture DIR`
serves `DIR/read.db` instead and reads character folders from
`DIR/../character-state`, the shape `testing/capability_gate.py` already names.

Exit 0 while serving, 2 on a named refusal.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULE_DIR = HERE.parent / "wow-site"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

CLIENT_TABLES = "wow-sync/databases/polestar/data/sources/client-tables"
RENDERS = "wow-sync/databases/character-renders"
AVATARS = "wow-sync/databases/comment-avatars"


class Refusal(Exception):
    """A named reason the demo cannot start, and what would fix it."""

    def __init__(self, code, detail, hint=""):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.hint = hint


def _site():
    if str(MODULE_DIR) not in sys.path:
        sys.path.insert(0, str(MODULE_DIR))
    import server  # noqa: E402
    import search  # noqa: E402
    import icons  # noqa: E402
    import character  # noqa: E402
    import view  # noqa: E402
    return server, search, icons, character, view


def _readable_database(path):
    """None when `path` is a readable SQLite database, else a named problem."""
    if not path.is_file():
        return "missing"
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.Error as exc:
        return f"unreadable ({type(exc).__name__}: {exc})"
    return None


def _state_folders(character, root):
    """The state folders `character.load` can actually read, sorted by slug."""
    try:
        folders = sorted(path.name for path in root.iterdir()
                         if path.is_dir() and character.valid_slug(path.name))
    except OSError:
        return []
    return [slug for slug in folders if character.load(slug, root) is not None]


def resolve(fixture=""):
    """Every path the site reads, or a named refusal for a missing database."""
    server, search, icons, character, view = _site()

    if fixture:
        fixture = Path(fixture).expanduser().resolve()
        read_db = fixture / "read.db"
        kb_db = read_db
        character_root = fixture.parent / "character-state"
        fixture_hint = ("point --fixture at testing/fixtures/chat-read-model "
                        "(it holds a committed read.db)")
    else:
        data_root = search.module_root()
        read_db, kb_db = search.default_paths()
        character_root = character.default_root()
        fixture_hint = ""

    for code, path, hint in (
        ("read_model_missing", read_db,
         fixture_hint or "build it with python3 wow-sync/router/scripts/wow_read_build.py"),
        ("forever_db_missing", kb_db,
         fixture_hint or "restore it from "
         "wow-sync/databases/recipes/wow-forever-db/MANIFEST.json or run the "
         "database sync"),
    ):
        problem = _readable_database(path)
        if problem == "missing":
            raise Refusal(code, str(path), hint)
        if problem:
            raise Refusal(code.replace("_missing", "_unreadable"),
                          f"{path} ({problem})", hint)

    if not character_root.is_dir():
        raise Refusal(
            "character_state_missing", str(character_root),
            "the state folder is part of the checkout; wow-character/STATE-CONTRACT.md "
            "defines it, and wow_character_sync.py writes one folder per character")

    data_root = search.module_root()
    tables_root = Path(os.environ["NOTTHOTT_ICONS"]).expanduser() \
        if os.environ.get("NOTTHOTT_ICONS") \
        else data_root / CLIENT_TABLES
    icon_dir = icons.find_icons_dir(None if os.environ.get("NOTTHOTT_ICONS")
                                    else tables_root)
    render_dir = (Path(os.environ["NOTTHOTT_RENDERS"]).expanduser()
                  if os.environ.get("NOTTHOTT_RENDERS") else data_root / RENDERS)
    avatar_dir = (Path(os.environ["NOTTHOTT_AVATARS"]).expanduser()
                  if os.environ.get("NOTTHOTT_AVATARS") else data_root / AVATARS)

    return {
        "server": server,
        "search": search,
        "view": view,
        "data_root": data_root,
        "read_db": read_db,
        "kb_db": kb_db,
        "character_root": character_root,
        "state_folders": _state_folders(character, character_root),
        "icon_dir": icon_dir,
        "icon_count": len(list(icon_dir.glob("*.png"))) if icon_dir else 0,
        "render_dir": render_dir,
        "render_slug": (view.about_content().get("character") or ""),
        "avatar_dir": avatar_dir,
        "avatar_count": len(list(avatar_dir.glob("*.png"))) if avatar_dir.is_dir() else 0,
    }


def _warn(code, detail):
    sys.stdout.flush()
    print(f"  warning    : {code}: {detail}", file=sys.stderr)
    sys.stderr.flush()


def describe(ctx):
    """The resolution, printed before the URL. One line each, no guesswork."""
    print("Notthott demo")
    counts, built_at = {}, ""
    try:
        with closing(ctx["search"].connect(ctx["read_db"])) as conn:
            counts = ctx["search"].counts(conn)
            built_at = ctx["search"].built_at(conn)
    except (OSError, sqlite3.Error):
        pass
    summary = (f" ({counts['items']:,} items · {counts['quests']:,} quests"
               f" · {counts['npcs']:,} NPCs)" if counts else "")
    print(f"  read model : {ctx['read_db']}{summary}")
    print(f"  built_at   : {built_at or '(not recorded in this read model)'}")
    print(f"  forever db : {ctx['kb_db']}")
    print(f"  characters : {ctx['character_root']} "
          f"({len(ctx['state_folders'])} state folder(s))")

    if ctx["icon_dir"] and ctx["icon_count"]:
        print(f"  icons      : {ctx['icon_dir']} ({ctx['icon_count']:,} PNGs)")
    else:
        _warn("icons_missing",
              f"no icon cache under {ctx['icon_dir'] or ctx['data_root'] / CLIENT_TABLES}"
              " — item pages will draw the named placeholder, not an error")
    slug = ctx["render_slug"]
    render = ctx["render_dir"] / f"{slug}.png" if slug else None
    if render is not None and render.is_file():
        print(f"  renders    : {ctx['render_dir']} ({slug}.png)")
    else:
        _warn("renders_missing",
              f"no cached render at {render or ctx['render_dir']}"
              " — /about will say the portrait is not cached")
    if ctx["avatar_count"]:
        print(f"  avatars    : {ctx['avatar_dir']} ({ctx['avatar_count']:,} PNGs)")
    else:
        _warn("avatars_missing",
              f"no avatar cache at {ctx['avatar_dir']}"
              " — comments will draw the class-coloured disc")
    if not ctx["state_folders"]:
        _warn("no_state_folders",
              f"{ctx['character_root']} holds no readable state folder — "
              "/character routes will 404 until an import runs")
    sys.stdout.flush()


def serve(ctx, host, port):
    server = ctx["server"]
    try:
        httpd = server.make_server(
            host=host, port=port,
            read_db=str(ctx["read_db"]), kb_db=str(ctx["kb_db"]),
            character_dir=str(ctx["character_root"]),
            auction=server.default_auction())
    except OSError as exc:
        raise Refusal(
            "port_in_use", f"{host}:{port} ({exc})",
            "stop the process holding the port, or pass --port <n>") from exc

    bound_host, bound_port = httpd.server_address[:2]
    print(f"Serving http://{bound_host}:{bound_port}")
    print("Stop with Ctrl-C. Every surface: python3 testing/page_gallery.py")
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Serve the Notthott site with its paths resolved from the repo.")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--fixture", default="",
                        help="serve a committed fixture root instead of the live "
                             "databases: DIR/read.db, character folders in "
                             "DIR/../character-state")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        ctx = resolve(args.fixture)
    except Refusal as refusal:
        print(f"REFUSED {refusal.code}: {refusal.detail}", file=sys.stderr)
        if refusal.hint:
            print(f"  {refusal.hint}", file=sys.stderr)
        return 2

    # The site reads these three overrides at request time. Setting them from
    # the resolved paths is what makes a worktree serve the live caches rather
    # than the empty ones beside its own copy of the code.
    if ctx["icon_dir"]:
        os.environ["NOTTHOTT_ICONS"] = str(ctx["icon_dir"])
    os.environ["NOTTHOTT_RENDERS"] = str(ctx["render_dir"])
    os.environ["NOTTHOTT_AVATARS"] = str(ctx["avatar_dir"])

    describe(ctx)
    try:
        return serve(ctx, args.host, args.port)
    except Refusal as refusal:
        print(f"REFUSED {refusal.code}: {refusal.detail}", file=sys.stderr)
        if refusal.hint:
            print(f"  {refusal.hint}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
