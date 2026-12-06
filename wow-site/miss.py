#!/usr/bin/env python3
"""miss.py — a named 404 is a classification and one line, never a file write.

`/item`, `/quest`, `/npc` and `/character` all answer an absent id with the same
not-found page and the same status. What none of them says is *why* the id is
absent, and that is the one thing the gap ledger can use: `ledger.py` accepts
five verdicts and refuses a sentence.

Two jobs live here, and nothing else:

- `classify()` asks the store the page did **not** read. The item page reads the
  knowledge base; the NPC and quest pages read the read model; a character page
  reads a state folder no build produces. When the other store has the row the
  page could not serve, a build is behind (`stale_read_model`); when no store
  has it, the sources this build ships do not record the id
  (`recorded_source_gap`); a character slug names a folder only that player's
  upload creates, so it is `dead`.
- `emit()` writes **one line to the server's log**, never to a file:
  `notthott-miss: <space> <id> <verdict>`. `wow-learning/notice.py` reads that
  line out of band and turns it into a candidate for `promote.py`. Keeping the
  classification beside the data is what makes it deterministic; keeping the
  write out of the handler is what keeps the site read-only at request time.

Two of the five verdicts are not reachable from a page miss, and that is stated
rather than faked:

- `bad_shape` — the router drops the id when it cannot parse it (`id: None`),
  and the ledger refuses an empty subject, so no candidate exists to classify.
- `renderer_bug` — every 404 branch re-reads the same store the page read, so a
  drawing fault would answer 500 or draw the wrong page, not this one.

Closure is proposed, never decided: the promoter validates it and a human writes
the case. `stale_read_model` proposes the repair signal the table already names
(`read_model_missing_id`); the other two propose a refusal a human can accept.

Usage:
  python3 wow-site/miss.py --self-test
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
from pathlib import Path

SPACES = ("item", "quest", "npc", "character")
VERDICTS = ("bad_shape", "renderer_bug", "stale_read_model",
            "recorded_source_gap", "dead")
ROUTES = {"item": "/item/{id}", "quest": "/quest/{id}", "npc": "/npc/{id}",
          "character": "/character/{id}"}
LINE = "notthott-miss: {space} {id} {verdict}"
CLOSURES = {
    "stale_read_model": {"action": "repair", "table_entry": "read_model_missing_id"},
    "recorded_source_gap": {"action": "refuse", "reason_code": "SOURCE_NOT_RECORDED"},
    "dead": {"action": "refuse", "reason_code": "CHARACTER_STATE_ABSENT"},
}


def _has(conn, table, ident):
    """Whether one store holds the id. A nameless row still counts: it is a row
    the source records, and the name column is the gap, not the id."""
    try:
        row = conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (ident,)).fetchone()
    except sqlite3.DatabaseError:
        return False
    return row is not None


def classify(space, ident, read_db, kb_db):
    """The verdict for one absent id, from the stores the page did not read.

    The ladder is deliberately short: each rung names a different repair, and a
    rung with no distinguishing action would be a coin flip dressed as a
    judgement. An unreadable store is an exception, not a verdict — `note()`
    records that as an error line so the reader can report it without filing.
    """
    if space not in SPACES:
        raise ValueError(f"{space!r} is not a 404 id space; the ledger owns "
                         f"{SPACES}")
    if space == "character":
        return "dead"
    with sqlite3.connect(f"file:{Path(read_db)}?mode=ro", uri=True) as read_conn, \
            sqlite3.connect(f"file:{Path(kb_db)}?mode=ro", uri=True) as kb_conn:
        if space == "item":
            # `_item_document()` reads the KB alone, so the KB lacking a name is
            # the whole cause: the sources do not record this item. A read-model
            # row the KB lacks never produced the 404 and is not evidence of one.
            return "recorded_source_gap"
        # The NPC and quest pages read the read model alone: a row the KB holds
        # and the read model cannot serve is a build behind its own source.
        if space == "npc":
            return ("stale_read_model" if _has(kb_conn, "npcs", ident)
                    else "recorded_source_gap")
        return ("stale_read_model" if _has(kb_conn, "quests", ident)
                else "recorded_source_gap")


def emit(space, ident, verdict, stream=None):
    """One line to the server's log. No file, no address, no query text."""
    if verdict not in VERDICTS:
        raise ValueError(f"{verdict!r} is not a 404 verdict")
    (stream or sys.stderr).write(LINE.format(space=space, id=ident,
                                             verdict=verdict) + "\n")
    (stream or sys.stderr).flush()


def note(space, ident, read_db, kb_db):
    """Classify and emit; a classification failure is reported, never raised.

    A miss must not turn a 404 into a 500: the page is already the answer the
    visitor gets. The error line carries the exception's name and nothing the
    visitor typed, so `notice.py` can count it and stay silent.
    """
    try:
        verdict = classify(space, ident, read_db, kb_db)
    except (OSError, sqlite3.DatabaseError, ValueError) as exc:
        emit_error(space, ident, type(exc).__name__)
        return None
    emit(space, ident, verdict)
    return verdict


def emit_error(space, ident, name):
    sys.stderr.write(f"notthott-miss-error: {space} {ident} {name}\n")
    sys.stderr.flush()


# ---------------------------------------------------------------- self-test

def _fixture(path):
    """A tiny pair of stores shaped like the real ones, for the four rungs."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE npcs (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE quests (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE r_items (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE r_npcs (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE r_quests (id INTEGER PRIMARY KEY, name TEXT);
        INSERT INTO npcs (id, name) VALUES (500, 'KB only');
        INSERT INTO quests (id, name) VALUES (600, 'KB only');
        INSERT INTO r_npcs (id, name) VALUES (501, '');
        INSERT INTO r_items (id, name) VALUES (700, 'read only');
    """)
    conn.commit()
    conn.close()


def self_test():
    failures = 0

    def check(name, condition, detail=""):
        nonlocal failures
        print(("PASS " if condition else "FAIL ") + name
              + (f" ({detail})" if detail and not condition else ""))
        failures += 0 if condition else 1

    with tempfile.TemporaryDirectory(prefix="miss-selftest-") as tmp:
        read_db = Path(tmp) / "read.db"
        kb_db = Path(tmp) / "kb.db"
        _fixture(read_db)
        _fixture(kb_db)

        check("a character slug is dead, not a data gap",
              classify("character", "somebody", read_db, kb_db) == "dead")
        check("an item the KB does not name is a recorded source gap",
              classify("item", 999999, read_db, kb_db) == "recorded_source_gap")
        check("an NPC only the KB carries means the read model is behind",
              classify("npc", 500, read_db, kb_db) == "stale_read_model")
        check("an NPC neither store names is a recorded source gap",
              classify("npc", 999999, read_db, kb_db) == "recorded_source_gap")
        check("an NPC row the read model holds but cannot name is a gap",
              classify("npc", 501, read_db, kb_db) == "recorded_source_gap")
        check("a quest only the KB carries means the read model is behind",
              classify("quest", 600, read_db, kb_db) == "stale_read_model")
        check("a quest neither store carries is a recorded source gap",
              classify("quest", 999999, read_db, kb_db) == "recorded_source_gap")

        # The line is the contract with `wow-learning/notice.py`: space, id,
        # verdict, nothing else — no address, no path, no query text.
        import io
        buffer = io.StringIO()
        emit("item", 868, "renderer_bug", stream=buffer)
        check("the emitted line is the documented shape",
              buffer.getvalue() == "notthott-miss: item 868 renderer_bug\n",
              repr(buffer.getvalue()))
        try:
            emit("item", 868, "because", stream=io.StringIO())
            refused = False
        except ValueError:
            refused = True
        check("an invented verdict cannot be emitted", refused)

        # A classification failure names itself and still emits nothing that
        # could become a record.
        err = io.StringIO()
        real, sys.stderr = sys.stderr, err
        try:
            note("quest", 1, Path(tmp) / "absent.db", kb_db)
        finally:
            sys.stderr = real
        check("an unreadable store is an error line, not a verdict",
              "notthott-miss-error: quest 1" in err.getvalue()
              and "notthott-miss: " not in err.getvalue(), err.getvalue())

    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
