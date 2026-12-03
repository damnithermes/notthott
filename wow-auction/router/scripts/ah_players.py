#!/usr/bin/env python3
"""ah_players.py — per-player profession cache inside ah_cache.db.

The DB tooling under `wow-sync/databases/recipes/` is not version controlled, so
the player scope lives here, in tracked wow-auction code. One row per character
slug:

  player_professions(character PRIMARY KEY, payload, retrieved_at, url)

`character_professions` (the legacy id=1 row) keeps the last snapshot for
readers that have not moved. Two accounts can be cached side by side; a second
player never overwrites the first.

CLI (diagnostics only): `player_professions.py --self-test` runs a temp-DB
round trip; `--list` prints the cached slugs.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

import ah_settings

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS player_professions ("
    " character TEXT PRIMARY KEY,"
    " payload TEXT NOT NULL,"
    " retrieved_at TEXT NOT NULL,"
    " url TEXT)"
)


def _db(db=None):
    return Path(db) if db else ah_settings.ah_db()


def connect(db=None, write=False):
    con = sqlite3.connect(str(_db(db)), timeout=30)
    if write:
        con.execute("PRAGMA journal_mode=WAL")
    return con


def init(db=None):
    con = connect(db, write=True)
    try:
        con.execute(SCHEMA)
        con.commit()
    finally:
        con.close()


def put(character, payload, retrieved_at, url="", db=None):
    """Upsert one player's profession snapshot. Returns the slug written."""
    if not character:
        raise ah_settings.Refusal("bad_character", "cannot cache a snapshot without a slug")
    init(db)
    con = connect(db, write=True)
    try:
        con.execute(
            "INSERT OR REPLACE INTO player_professions "
            "(character, payload, retrieved_at, url) VALUES (?, ?, ?, ?)",
            (character, payload, retrieved_at, url),
        )
        con.commit()
    finally:
        con.close()
    return character


def get(character, db=None):
    """(payload, retrieved_at, url) for one slug, or None."""
    init(db)
    con = connect(db)
    try:
        return con.execute(
            "SELECT payload, retrieved_at, url FROM player_professions "
            "WHERE character = ?", (character,)).fetchone()
    finally:
        con.close()


def players(db=None):
    init(db)
    con = connect(db)
    try:
        return [row[0] for row in con.execute(
            "SELECT character FROM player_professions ORDER BY character")]
    finally:
        con.close()


def self_test():
    import tempfile

    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "ah.db"
        put("canary-player", '{"p":1}', "20261203T000000Z", "u1", db=db)
        put("second-player", '{"p":2}', "20261203T000001Z", "u2", db=db)
        check("two players coexist", players(db=db) == ["canary-player", "second-player"],
              str(players(db=db)))
        check("first player is not overwritten",
              get("canary-player", db=db) == ('{"p":1}', "20261203T000000Z", "u1"))
        check("second player reads back",
              get("second-player", db=db)[0] == '{"p":2}')
        put("canary-player", '{"p":3}', "20261203T000002Z", "u3", db=db)
        check("same slug upserts", get("canary-player", db=db)[0] == '{"p":3}')
        check("unknown slug is None", get("nobody", db=db) is None)
        check("empty slug refuses", _refusal(
            "bad_character", lambda: put("", "{}", "x", db=db)))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def _refusal(code, fn):
    try:
        fn()
    except ah_settings.Refusal as exc:
        return exc.code == code
    except Exception:  # noqa: BLE001 - any other error is a failure
        return False
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "ah_players").splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--list", action="store_true", help="print cached player slugs")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.list:
        print("\n".join(players()))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
