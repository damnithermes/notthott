#!/usr/bin/env python3
"""fill_budget.py — how many cards a filer may add, from a measured drain.

`testing/board_load.py` measures how fast a throwaway board actually finishes
cards and writes `docs/qa/autonomy/BUDGET.json`. This module is the one reader of
that file: the census, the permit generator and anything else that files cards
ask it for a slot first, so the fill rate is bounded by a number that was
measured instead of assumed.

Two bounds, because arrival rate alone does not bound a queue:

  * `budget_cards_per_hour` — 75% of the measured throughput. Cards filed in the
    trailing hour may not exceed it.
  * `max_in_flight` — 75% of the concurrency the board was measured to drain at.
    Filing a hundred cards into a board that finishes four at a time does not
    make it faster; it makes the queue longer, which is what the tail in the
    measurement is for.

The answer is `min(rate_remaining, depth_remaining)`, and a refusal says which
bound stopped it, with the field names and the values it read. A budget that is
missing, malformed, or older than `MAX_AGE_HOURS` is a named gap, not a wide-open
gate: a stale measurement is not a licence to fill.

Exit codes: 0 a slot exists, 1 no slot (the refusal is the answer), 2 usage or a
named gap, 3 the gate failed its self-test.

    python3 testing/fill_budget.py --board notthott --marker "enrol:"
    python3 testing/fill_budget.py --board notthott --marker "census:" --json
    python3 testing/fill_budget.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUDGET_PATH = ROOT / "docs" / "qa" / "autonomy" / "BUDGET.json"
SCHEMA = "autonomy-budget/1"
WINDOW_SECONDS = 3600
MAX_AGE_HOURS = 168
# What this reader takes from outside and the fields its answer carries. Every
# varying read is exercised by --check-bindings: a marker or instant hard-coded
# into the query would pass a self-test and answer every later board wrongly.
BINDINGS = {
    "reads": {
        "board": {"kind": "source", "varies": False, "step": "usage"},
        "marker": {"kind": "request", "varies": True, "step": "usage"},
        "now": {"kind": "request", "varies": True, "step": "usage"},
        "budget": {"kind": "source", "varies": False, "step": "allowance"},
    },
    "writes": ["allowed", "binding", "rate_remaining", "depth_remaining",
               "budget_cards_per_hour", "budget_cards_per_window",
               "max_in_flight", "throughput_cards_per_hour", "measured_at",
               "age_hours", "next_slot_at", "why"],
}
# A card in one of these states is still in the board's queue. Anything else
# (done, archived, blocked) has left it: a blocked card is waiting on a human,
# so counting it against the fill budget would freeze every filer.
IN_FLIGHT_STATES = ("triage", "todo", "ready", "scheduled", "running", "review")


class BudgetGap(Exception):
    """The budget cannot be read, or is too old to govern a fill."""


def _now(stamp=None):
    if stamp:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def budget_path():
    """The budget file, overridable so a hermetic test never reads the live one."""
    return Path(os.environ.get("NOTTHOTT_BUDGET") or BUDGET_PATH)


def load(path=None):
    """Read and validate the budget. A broken budget is a gap, never a default."""
    path = Path(path or budget_path())
    if not path.is_file():
        raise BudgetGap(
            f"no budget at {path}: run `python3 testing/board_load.py --fill 8 "
            f"--write-budget` on a throwaway board first")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BudgetGap(f"{path} is not JSON: {exc}") from exc
    if doc.get("schema") != SCHEMA:
        raise BudgetGap(f"{path} schema {doc.get('schema')!r} != {SCHEMA!r}")
    missing = [key for key in ("measured_at", "budget_cards_per_hour",
                               "max_in_flight", "throughput_cards_per_hour",
                               "window_seconds") if key not in doc]
    if missing:
        raise BudgetGap(f"{path} is missing {missing}")
    return doc


def board_db(board, home=None):
    """The board's sqlite file, resolved the way the CLI resolves it."""
    if not board:
        raise BudgetGap("no board named; the budget is per board")
    base = Path(home or os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    path = base / "kanban" / "boards" / board / "kanban.db"
    if not path.is_file():
        raise BudgetGap(f"no board database at {path}")
    return path


def open_readonly(path):
    conn = sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")
    conn.row_factory = sqlite3.Row
    return conn


def usage(conn, marker, now, window=WINDOW_SECONDS):
    """Cards this marker filed inside the window, and the ones still queued.

    Ordering is exact: the counts come from one query each, and the earliest
    filing is carried so a refusal can name the moment a slot opens.
    """
    since = int(now.timestamp()) - window
    like = f"{marker}%"
    filed = conn.execute(
        "SELECT count(*) AS n, min(created_at) AS first FROM tasks "
        "WHERE title LIKE ? AND created_at >= ?", (like, since)).fetchone()
    placeholders = ",".join("?" for _ in IN_FLIGHT_STATES)
    open_now = conn.execute(
        f"SELECT count(*) AS n FROM tasks WHERE title LIKE ? "
        f"AND status IN ({placeholders})", (like, *IN_FLIGHT_STATES)).fetchone()
    return {
        "marker": marker,
        "window_seconds": window,
        "filed_in_window": int(filed["n"]),
        "first_filed_at": (datetime.fromtimestamp(filed["first"], timezone.utc)
                           .strftime("%Y-%m-%dT%H:%M:%SZ")
                           if filed["first"] else None),
        "in_flight": int(open_now["n"]),
    }


def allowance(budget, use, now):
    """The slots left, and which bound is binding.

    `allowed` is a count of cards a filer may still add right now. 0 is a
    refusal with a reason and a time, never a silent pass.
    """
    rate_cap = budget.get("budget_cards_per_window")
    if rate_cap is None:
        rate_cap = int(budget["budget_cards_per_hour"]
                       * use["window_seconds"] / 3600.0)
    rate_cap = max(0, int(rate_cap))
    depth_cap = max(1, int(budget["max_in_flight"]))
    rate_left = max(0, rate_cap - use["filed_in_window"])
    depth_left = max(0, depth_cap - use["in_flight"])
    allowed = min(rate_left, depth_left)
    measured_at = _now(budget["measured_at"])
    age_hours = round((now - measured_at).total_seconds() / 3600.0, 1)
    next_slot = None
    if allowed == 0 and rate_left == 0 and use["first_filed_at"]:
        oldest = _now(use["first_filed_at"])
        next_slot = (oldest + timedelta(seconds=use["window_seconds"])
                     ).strftime("%Y-%m-%dT%H:%M:%SZ")
    why = (f"budget {rate_cap} card(s) per {use['window_seconds']}s "
           f"(budget_cards_per_window, 75% of the measured "
           f"{budget['throughput_cards_per_hour']}/h), depth {depth_cap} "
           f"(max_in_flight, 75% of measured concurrency)")
    if allowed == 0:
        if depth_left == 0:
            why += (f"; refusing: {use['in_flight']} in flight of {depth_cap} "
                    f"({use['marker']} cards not finished)")
        else:
            why += (f"; refusing: {use['filed_in_window']} filed in the trailing "
                    f"{use['window_seconds']}s of {rate_cap}")
        if next_slot:
            why += f"; next slot at {next_slot}"
    return {
        "allowed": allowed,
        "binding": ("depth" if depth_left <= rate_left else "rate"),
        "rate_remaining": rate_left,
        "depth_remaining": depth_left,
        # The hourly figure the budget declares, and the slice it is enforced
        # over. Reporting the per-window count under the per-hour name made a
        # 3-per-minute cap read as "3 per hour" in the JSON.
        "budget_cards_per_hour": budget["budget_cards_per_hour"],
        "budget_cards_per_window": rate_cap,
        "max_in_flight": depth_cap,
        "throughput_cards_per_hour": budget["throughput_cards_per_hour"],
        "measured_at": budget["measured_at"],
        "age_hours": age_hours,
        "next_slot_at": next_slot,
        "why": why,
    }


def gate(board, marker, now=None, budget=None, need=1, path=None, db=None):
    """The whole answer in one call: a slot count, or a gap that says why not.

    Raises BudgetGap for a missing or stale measurement; returns an allowance
    dict otherwise. `need` only affects the human verdict, never `allowed`.
    """
    now = now or _now()
    budget = budget or load(path)
    max_age = budget.get("max_age_hours", MAX_AGE_HOURS)
    measured = _now(budget["measured_at"])
    if (now - measured) > timedelta(hours=max_age):
        raise BudgetGap(
            f"budget measured at {budget['measured_at']} is "
            f"{(now - measured).total_seconds() / 3600:.1f}h old (limit "
            f"{max_age}h): re-measure on a throwaway board")
    conn = open_readonly(db or board_db(board))
    try:
        use = usage(conn, marker, now, int(budget.get("window_seconds",
                                                      WINDOW_SECONDS)))
    finally:
        conn.close()
    out = allowance(budget, use, now)
    out.update(use)
    out.update({"board": board, "need": need, "granted": min(need, out["allowed"])})
    return out


# --- self-test --------------------------------------------------------------


def _fixture_db(path):
    """A board with four cards: two filed, one finished, one in flight."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE tasks (id TEXT, title TEXT, status TEXT, "
                 "created_at INTEGER, completed_at INTEGER)")
    now = int(_now("2026-12-05T12:00:00Z").timestamp())
    rows = [
        ("t1", "enrol: old", "done", now - 7200, now - 7100),
        ("t2", "enrol: recent", "running", now - 60, None),
        ("t3", "census: other", "done", now - 60, None),
        ("t4", "enrol: done", "done", now - 120, None),
    ]
    conn.executemany("INSERT INTO tasks VALUES (?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def self_test():
    failures = []
    count = []

    def check(name, condition, detail=""):
        count.append(name)
        if not condition:
            failures.append(f"{name}: {detail}")
        return condition

    now = _now("2026-12-05T12:00:00Z")
    budget = {"schema": SCHEMA, "measured_at": "2026-12-05T11:00:00Z",
              "throughput_cards_per_hour": 40, "budget_cards_per_hour": 30,
              "max_in_flight": 2, "window_seconds": 3600}

    with tempfile.TemporaryDirectory(prefix="fill-budget-") as tmp:
        db = Path(tmp) / "kanban.db"
        _fixture_db(db)
        conn = open_readonly(db)
        try:
            use = usage(conn, "enrol:", now)
        finally:
            conn.close()
        check("counts only this marker inside the window",
              use["filed_in_window"] == 2, str(use))
        check("t2 is the only card in flight", use["in_flight"] == 1, str(use))

        out = allowance(budget, use, now)
        check("depth binds before rate", out["binding"] == "depth", str(out))
        check("one slot left with one of two in flight",
              out["allowed"] == 1, str(out))
        tight_window = dict(budget, budget_cards_per_window=3,
                            window_seconds=60)
        out = allowance(tight_window, use, now)
        check("the hourly figure is not reported as the per-window cap",
              out["budget_cards_per_hour"] == 30
              and out["budget_cards_per_window"] == 3, str(out))

        tight = dict(budget, max_in_flight=1)
        out = allowance(tight, use, now)
        check("full depth refuses with a named field",
              out["allowed"] == 0 and "max_in_flight" in out["why"], str(out))

        hot = dict(use, filed_in_window=30, in_flight=0)
        out = allowance(budget, hot, now)
        check("full rate refuses and names the next slot",
              out["allowed"] == 0 and out["next_slot_at"] == "2026-12-05T12:58:00Z",
              str(out))

        stale = dict(budget, measured_at="2026-11-01T00:00:00Z")
        try:
            gate("b", "enrol:", now=now, budget=stale)
            check("a stale budget is a gap", False, "no refusal")
        except BudgetGap as exc:
            check("a stale budget is a gap", "old" in str(exc), str(exc))

        try:
            load(Path(tmp) / "absent.json")
            check("a missing budget is a gap", False, "no refusal")
        except BudgetGap as exc:
            check("a missing budget is a gap", "no budget" in str(exc), str(exc))

    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    if failures:
        return 3
    print(f"PASS self-test: {len(count)} checks on a known board sequence")
    return 0


def replay_fixture(path):
    """Replay one allowance against a checked-in expectation, field by field."""
    p = Path(path)
    if not p.is_file():
        print(f"gap: no expectation at {p}", file=sys.stderr)
        return 2
    exp = json.loads(p.read_text(encoding="utf-8"))
    got = allowance(exp["budget"], exp["usage"], _now(exp["now"]))
    failures = [f"{field}: expected {want!r}, got {got.get(field)!r}"
                for field, want in sorted(exp.get("expected", {}).items())
                if got.get(field) != want]
    for line in failures:
        print(f"FAIL replay {line}", file=sys.stderr)
    if failures:
        return 2
    print(f"PASS replay: {p}")
    return 0


def audit_bindings():
    """Each declared read must move the answer it claims to change."""
    now = _now("2026-12-05T12:00:00Z")
    budget = {"schema": SCHEMA, "measured_at": "2026-12-05T11:00:00Z",
              "throughput_cards_per_hour": 40, "budget_cards_per_hour": 30,
              "max_in_flight": 2, "window_seconds": 3600}
    with tempfile.TemporaryDirectory(prefix="fill-budget-bind-") as tmp:
        db = Path(tmp) / "kanban.db"
        _fixture_db(db)
        conn = open_readonly(db)
        try:
            base_use = usage(conn, "enrol:", now)
            other_marker = usage(conn, "census:", now)
            later = usage(conn, "enrol:", now + timedelta(seconds=4000))
        finally:
            conn.close()
        empty = Path(tmp) / "empty.db"
        conn = sqlite3.connect(empty)
        conn.execute("CREATE TABLE tasks (id TEXT, title TEXT, status TEXT, "
                     "created_at INTEGER, completed_at INTEGER)")
        conn.commit()
        conn.close()
        conn = open_readonly(empty)
        try:
            other_board = usage(conn, "enrol:", now)
        finally:
            conn.close()
        base = allowance(budget, base_use, now)
        probes = {
            "marker": other_marker,
            "now": later,
            "board": other_board,
        }
        moved = {}
        for name, use in probes.items():
            moved[name] = json.dumps(allowance(budget, use, now),
                                     sort_keys=True) != json.dumps(base,
                                                                   sort_keys=True)
        moved["budget"] = json.dumps(
            allowance(dict(budget, max_in_flight=5), base_use, now),
            sort_keys=True) != json.dumps(base, sort_keys=True)
    for name in sorted(BINDINGS["reads"]):
        if not moved.get(name):
            print(f"FAIL binding {name}: a different value produces the same "
                  f"answer", file=sys.stderr)
            return 2
        print(f"PASS binding {name}: a different value moves the answer")
    return 0


def render(doc):
    out = [f"fill budget — board {doc['board']}, mark {doc['marker']!r}",
           f"  measured {doc['measured_at']} ({doc['age_hours']}h old)",
           f"  filed in the trailing hour: {doc['filed_in_window']} of rate "
           f"{doc['budget_cards_per_hour']}",
           f"  in flight: {doc['in_flight']} of depth {doc['max_in_flight']}",
           f"  allowed now: {doc['allowed']}"]
    if doc["allowed"] == 0:
        out.append(f"  {doc['why']}")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description="fill slots from a measured drain")
    parser.add_argument("--board")
    parser.add_argument("--marker", default="enrol:")
    parser.add_argument("--now", help="ISO instant; keeps the clock out of a run")
    parser.add_argument("--need", type=int, default=1)
    parser.add_argument("--budget", help="path to BUDGET.json")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true", dest="self_test")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    parser.add_argument("--replay", metavar="EXPECTED.json")
    parser.add_argument("--check-bindings", action="store_true",
                        dest="check_bindings")
    args = parser.parse_args(argv)

    if args.replay:
        return replay_fixture(args.replay)
    if args.check_bindings:
        return audit_bindings()
    if args.header:
        try:
            doc = load(args.budget)
            checked = doc.get("measured_at")
        except BudgetGap:
            checked = None
        print(json.dumps({"header": {
            "capability": "fill-budget", "source": str(budget_path()),
            "build": None,
            "generated_at": datetime.now(timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "content_checked_at": checked}}, indent=2, sort_keys=True))
        return 0
    if args.self_test:
        return self_test()
    if not args.board:
        parser.error("--board is required")

    try:
        doc = gate(args.board, args.marker, now=_now(args.now), need=args.need,
                   path=args.budget)
    except BudgetGap as exc:
        if args.json:
            print(json.dumps({"gap": str(exc)}, indent=2, sort_keys=True))
        else:
            print(f"gap: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"header": {"capability": "fill-budget",
                                     "source": str(BUDGET_PATH),
                                     "build": None,
                                     "generated_at": None,
                                     "content_checked_at": doc["measured_at"]},
                          "body": doc}, indent=2, sort_keys=True))
    else:
        print(render(doc))
    return 0 if doc["allowed"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
