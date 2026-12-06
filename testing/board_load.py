#!/usr/bin/env python3
"""board_load.py — measure how fast a board actually drains, then budget for it.

The fill question is not "can we file more cards" but "how many cards leave per
hour, and how wide is the tail". A board that finishes eight trivial probes in
ninety seconds does not finish eight real ones in ninety seconds, so this tool
reports three things and refuses to compress them into one:

  * throughput — cards finished per hour over the measured span, from the
    board's own timestamps (created -> completed), never from a local stopwatch
  * tail — fastest, median and slowest turnaround, plus their ratio. A wide tail
    means the cap is card size, not arrival rate
  * stalls — cards blocked, or still unfinished at the deadline. A stall is not
    a slow card; it is a card the board stopped working on

`--write-budget` writes 75% of the measured throughput and 75% of the measured
peak concurrency to `docs/qa/autonomy/BUDGET.json`. That file is what
`testing/fill_budget.py` reads, which is what every filer asks before adding a
card, so the fill rate is bounded by a measurement instead of an intention.

Probes are only ever filed on a throwaway board, and the tool refuses
`--fill` on `notthott` and `default`. `loadtest` is the shared throwaway board:
its own description says it never holds real work.

    python3 testing/board_load.py --board loadtest-x --fill 8 --dispatch
    python3 testing/board_load.py --board loadtest-x --measure --write-budget
    python3 testing/board_load.py --self-test
    python3 testing/board_load.py --replay testing/fixtures/board_load/known.json
    python3 testing/board_load.py --board loadtest-x --check-bindings

Exit codes: 0 measured, 1 nothing measured (no cards), 2 usage or a failed gate.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
BUDGET_PATH = ROOT / "docs" / "qa" / "autonomy" / "BUDGET.json"
CAPABILITY = "board-load"
SOURCE = "kanban board task rows: id, title, status, created_at, completed_at"
SCHEMA = "autonomy-budget/1"
BUDGET_FRACTION = 0.75
# Boards that must never carry probe cards. `loadtest*` boards are throwaway by
# design (see their board.json description); these two carry real work.
PROTECTED_BOARDS = ("notthott", "default")
REAL_BOARDS = PROTECTED_BOARDS[0]
STEPS = ["open", "cards", "measure", "replay", "bindings", "emit"]

# The values this program takes from outside and the fields it writes. `marker`
# and `deadline` must reach the measurement: a sentinel marker that returns the
# same cards would mean the filter is not applied, and a deadline that never
# moves the stall list means the deadline is decorative.
BINDINGS = {
    "reads": {
        "board": {"kind": "source", "varies": False, "step": "open"},
        "marker": {"kind": "request", "varies": True, "step": "cards"},
        "deadline": {"kind": "request", "varies": True, "step": "measure"},
        "probes": {"kind": "request", "varies": False, "step": "cards"},
    },
    "writes": ["throughput_cards_per_hour", "budget_cards_per_hour",
               "peak_in_flight", "max_in_flight", "tail", "stalls",
               "finished", "blocked", "unfinished", "span_seconds"],
}


class StepFailed(Exception):
    def __init__(self, step, bindings, diagnostic, done, kind="fail"):
        super().__init__(diagnostic)
        self.step, self.bindings, self.diagnostic = step, bindings, diagnostic
        self.done, self.kind = list(done), kind

    def doc(self):
        return {"deopt": {"capability": CAPABILITY, "kind": self.kind,
                          "step": self.step, "diagnostic": self.diagnostic,
                          "bindings": self.bindings, "proven": self.done}}


def _stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_stamp(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())


def measure(cards, deadline):
    """The statistics, from card timestamps alone.

    `cards` are dicts with created_at (epoch int), completed_at (epoch int or
    None) and status. `deadline` is the epoch int that ends the window: a card
    filed after it is out of scope, and one still open at it is a stall.
    Ordering everywhere is by value, never by dict order.
    """
    deadline = int(deadline)
    window = [card for card in cards if int(card["created_at"]) <= deadline]
    finished = [c for c in window
                if c.get("completed_at") is not None and c.get("status") == "done"]
    blocked = [c for c in window if c.get("status") in ("blocked", "review")]
    unfinished = [c for c in window
                  if c.get("completed_at") is None and c not in blocked]

    durations = sorted(int(c["completed_at"]) - int(c["created_at"])
                       for c in finished)
    span = 0
    if finished:
        span = max(int(c["completed_at"]) for c in finished) - min(
            int(c["created_at"]) for c in window)

    # Peak concurrency: a completion frees a slot at its own second, so -1 sorts
    # before +1 on a tie. Without that, two cards crossing at t count as three.
    events = []
    for card in window:
        events.append((int(card["created_at"]), 1))
        if card.get("completed_at") is not None:
            events.append((int(card["completed_at"]), -1))
    live = peak = 0
    for _, delta in sorted(events):
        live += delta
        peak = max(peak, live)

    throughput = 0.0
    if span > 0:
        throughput = round(len(finished) * 3600.0 / span, 1)
    budget = int(throughput * BUDGET_FRACTION)
    max_in_flight = max(1, int(peak * BUDGET_FRACTION))

    tail = {"fastest_seconds": durations[0] if durations else None,
            "median_seconds": round(statistics.median(durations), 1)
            if durations else None,
            "slowest_seconds": durations[-1] if durations else None,
            "ratio": round(durations[-1] / durations[0], 2)
            if durations and durations[0] else None}

    stalls = [{"id": c.get("id"), "title": c.get("title"), "state": "blocked"}
              for c in sorted(blocked, key=lambda c: str(c.get("id")))]
    stalls += [{"id": c.get("id"), "title": c.get("title"),
                "state": "unfinished-at-deadline", "at": _stamp(deadline)}
               for c in sorted(unfinished, key=lambda c: str(c.get("id")))]

    return {
        "finished": len(finished),
        "blocked": len(blocked),
        "unfinished": len(unfinished),
        "span_seconds": span,
        "throughput_cards_per_hour": throughput,
        "budget_cards_per_hour": budget,
        "peak_in_flight": peak,
        "max_in_flight": max_in_flight,
        "tail": tail,
        "stalls": stalls,
    }


def read_cards(db, marker, since=None):
    """Cards whose title starts with the marker, as the board's rows."""
    import fill_budget  # sibling module, loaded by path
    conn = fill_budget.open_readonly(db)
    try:
        query = ("SELECT id, title, status, created_at, completed_at FROM tasks "
                 "WHERE title LIKE ?")
        params = [f"{marker}%"]
        if since is not None:
            query += " AND created_at >= ?"
            params.append(since)
        query += " ORDER BY created_at, id"
        return [dict(row) for row in conn.execute(query, params)]
    finally:
        conn.close()


def build(db, args, ctx):
    """Run the plan up to a measurement document."""
    use(ctx, "board", args.board)
    use(ctx, "marker", args.marker)
    use(ctx, "probes", args.probes)
    with step(ctx, "cards"):
        cards = read_cards(db, args.marker)
        if not cards:
            raise StepFailed("cards", dict(ctx["bindings"]),
                             f"no cards on {args.board} titled {args.marker!r}*",
                             ctx["done"], kind="gap")
    use(ctx, "deadline", args.deadline)
    with step(ctx, "measure"):
        body = measure(cards, _parse_stamp(args.deadline) if args.deadline
                       else int(datetime.now(timezone.utc).timestamp()))
    with step(ctx, "writes"):
        missing = sorted(set(BINDINGS["writes"]) - set(body))
        if missing:
            raise ValueError(f"declared writes never produced: {missing}")
    doc = {
        "header": {
            "capability": CAPABILITY,
            "source": f"{SOURCE} ({args.board})",
            "build": build_sha(),
            "generated_at": _stamp(int(datetime.now(timezone.utc).timestamp())),
            "content_checked_at": (_stamp(max(int(c["completed_at"])
                                               for c in cards
                                               if c.get("completed_at") is not None))
                                   if any(c.get("completed_at") for c in cards)
                                   else None),
            "bindings": {"read": ctx["bindings"], "writes": BINDINGS["writes"]},
        },
        "body": body,
    }
    return doc


def build_sha():
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True,
                              check=False).stdout.strip() or None
    except OSError:
        return None


def budget_document(doc, board, now_stamp):
    """BUDGET.json: what the measurement says a filer may add.

    The rate is 75% of measured throughput per hour. It is enforced over a
    window that can actually express it: a one-minute window cannot state a
    budget below 60/h, so a 30/h budget enforced per minute would round up to
    one card a minute — 60/h, twice the measured 75%. The window is instead the
    time the board needs to drain one card at the budgeted rate, floored at a
    minute, and the per-window count is the floor of what fits in it. The
    product therefore never exceeds the hourly budget.
    """
    body = doc["body"]
    if body["finished"] == 0:
        raise StepFailed("emit", {}, "no card finished; a budget of 0 would stop "
                         "every filer", [], kind="gap")
    per_hour = body["budget_cards_per_hour"]
    window = max(60, math.ceil(3600.0 / per_hour)) if per_hour > 0 else 60
    per_window = max(1, int(per_hour * window / 3600.0))
    floor = int(per_window * 3600.0 / window)
    while per_window > 1 and floor > per_hour:
        per_window -= 1
        floor = int(per_window * 3600.0 / window)
    return {
        "schema": SCHEMA,
        "measured_at": now_stamp,
        "board": board,
        "probes": body["finished"] + body["blocked"] + body["unfinished"],
        "window_seconds": window,
        "max_age_hours": 168,
        "measurement_span_seconds": body["span_seconds"],
        "throughput_cards_per_hour": body["throughput_cards_per_hour"],
        "budget_cards_per_hour": body["budget_cards_per_hour"],
        "budget_cards_per_window": per_window,
        "budget_fraction": BUDGET_FRACTION,
        "peak_in_flight": body["peak_in_flight"],
        "max_in_flight": body["max_in_flight"],
        "tail": body["tail"],
        "stalls": body["stalls"],
        "source": doc["header"]["source"],
        "build": doc["header"]["build"],
        "note": ("probes were trivial cards on a throwaway board; the budget is "
                 "75% of what that board drained, enforced per one-minute "
                 "window, and re-measurement is required when max_age_hours "
                 "passes"),
    }


# --- step context -----------------------------------------------------------


def new_ctx():
    return {"bindings": {}, "done": []}


def use(ctx, name, value):
    if name not in BINDINGS["reads"]:
        raise RuntimeError(f"read {name!r} used but not declared in BINDINGS")
    ctx["bindings"][name] = value


class step:  # noqa: N801  (a context manager, lowercase like the template)
    def __init__(self, ctx, name):
        self.ctx, self.name = ctx, name

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.ctx["done"].append(self.name)
            return False
        if isinstance(exc, StepFailed):
            return False
        raise StepFailed(self.name, dict(self.ctx["bindings"]),
                         f"{exc_type.__name__}: {exc}", self.ctx["done"]) from exc


# --- gates ------------------------------------------------------------------


def replay(doc, path, ctx):
    """Compare the measurement to a checked-in expectation, field by field."""
    p = Path(path)
    if not p.is_file():
        raise StepFailed("replay", dict(ctx["bindings"]),
                         f"no expectation file at {p}", ctx["done"], kind="gap")
    expected = json.loads(p.read_text(encoding="utf-8"))
    got = doc["body"]
    for field, want in sorted(expected.get("body", {}).items()):
        if got.get(field) != want:
            raise StepFailed("replay", dict(ctx["bindings"]),
                             f"body {field!r}: expected {want!r}, got "
                             f"{got.get(field)!r}", ctx["done"])
    for field, want in sorted(expected.get("header", {}).items()):
        if want == "*":
            continue
        if doc["header"].get(field) != want:
            raise StepFailed("replay", dict(ctx["bindings"]),
                             f"header {field!r}: expected {want!r}, got "
                             f"{doc['header'].get(field)!r}", ctx["done"])


def audit_bindings(db, args, doc, ctx):
    """Prove each varying read reaches the measurement."""
    for name, spec in sorted(BINDINGS["reads"].items()):
        if not spec.get("varies"):
            continue
        base = ctx["bindings"].get(name)
        with step(ctx, "bindings"):
            if name == "marker":
                alt = argparse.Namespace(**{**vars(args), "marker":
                                            f"{base}-unbound"})
                if read_cards(db, alt.marker) == read_cards(db, base):
                    raise ValueError(f"marker is unbound: {base!r} and "
                                     f"{alt.marker!r} select the same cards")
            elif name == "deadline":
                alt_ts = _parse_stamp(base) if base else None
                if alt_ts is None:
                    raise ValueError("deadline is unbound: no deadline given")
                moved = measure(read_cards(db, args.marker), alt_ts - 3600)
                if moved["stalls"] == doc["body"]["stalls"] and \
                        moved["unfinished"] == doc["body"]["unfinished"]:
                    raise ValueError(
                        "deadline is unbound: freezing it an hour early leaves "
                        "the stall list identical, so nothing is measured against it")
            print(f"PASS binding {name}: {base!r} reaches the measurement")


# --- self-test --------------------------------------------------------------


def known_sequence():
    """Four probes: two finished, one blocked, one still running (3 minutes)."""
    t0 = _parse_stamp("2026-12-05T12:00:00Z")
    return [
        {"id": "p1", "title": "load-probe 1", "status": "done",
         "created_at": t0, "completed_at": t0 + 60},
        {"id": "p2", "title": "load-probe 2", "status": "done",
         "created_at": t0 + 10, "completed_at": t0 + 180},
        {"id": "p3", "title": "load-probe 3", "status": "blocked",
         "created_at": t0 + 20, "completed_at": None},
        {"id": "p4", "title": "load-probe 4", "status": "running",
         "created_at": t0 + 30, "completed_at": None},
    ], t0 + 180


def self_test():
    failures, count = [], []

    def check(name, condition, detail=""):
        count.append(name)
        if not condition:
            failures.append(f"{name}: {detail}")
        return condition

    cards, deadline = known_sequence()
    got = measure(cards, deadline)
    check("two finished", got["finished"] == 2, str(got))
    check("one blocked", got["blocked"] == 1, str(got))
    check("one still running", got["unfinished"] == 1, str(got))
    check("throughput is 40/h over three minutes",
          got["throughput_cards_per_hour"] == 40.0, str(got))
    check("budget is 30/h", got["budget_cards_per_hour"] == 30, str(got))
    check("three minutes of span", got["span_seconds"] == 180, str(got))
    check("tail is 60s fastest, 170s slowest",
          got["tail"]["fastest_seconds"] == 60
          and got["tail"]["slowest_seconds"] == 170, str(got["tail"]))
    check("stalls name the blocked and the unfinished card",
          sorted(row["state"] for row in got["stalls"])
          == ["blocked", "unfinished-at-deadline"], str(got["stalls"]))
    check("peak concurrency counts the blocked card too",
          got["peak_in_flight"] == 4, str(got))
    check("max_in_flight is 75% of peak, at least one",
          got["max_in_flight"] == 3, str(got))

    # A planted defect: drop the completion of p2 and the throughput must move.
    broken = [dict(card) for card in cards]
    broken[1]["completed_at"] = None
    broken[1]["status"] = "running"
    worse = measure(broken, deadline)
    check("a missing completion changes the answer",
          worse["throughput_cards_per_hour"] != got["throughput_cards_per_hour"],
          str(worse))

    budget = budget_document({"header": {"source": "fixture", "build": "x"},
                              "body": got}, "loadtest-x",
                             "2026-12-05T12:03:00Z")
    check("the measurement owns every declared write",
          set(BINDINGS["writes"]) <= set(got), str(sorted(got)))
    check("the budget is 75% of measured throughput",
          budget["budget_cards_per_hour"] == 30
          and budget["budget_fraction"] == 0.75, str(budget))
    check("a 30/h budget is one card per two minutes, not one per minute",
          budget["window_seconds"] == 120
          and budget["budget_cards_per_window"] == 1, str(budget))

    # A board with nothing finished must refuse to emit a budget.
    try:
        budget_document({"header": {"source": "fixture", "build": "x"},
                         "body": measure([cards[2]], deadline)}, "loadtest-x",
                        "2026-12-05T12:03:00Z")
        check("a board that finished nothing writes no budget", False, "emitted")
    except StepFailed as exc:
        check("a board that finished nothing writes no budget",
              exc.kind == "gap", str(exc))

    try:
        fill_probe_board("notthott", 8)
        check("a protected board is refused", False, "no refusal")
    except SystemExit as exc:
        check("a protected board is refused", exc.code == 2, str(exc))

    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    if failures:
        return 2
    print(f"PASS self-test: {len(count)} checks on the known sequence")
    return 0


# --- live mode --------------------------------------------------------------


def hermes_cli():
    return "hermes"


def fill_probe_board(board, probes, marker="load-probe", assignee="default"):
    """File trivial probes on a throwaway board. Never on a real one."""
    if board in PROTECTED_BOARDS:
        print(f"refused: {board!r} is a protected board; probes go on a "
              f"throwaway board only", file=sys.stderr)
        raise SystemExit(2)
    body = ("Trivial drain probe. Reply with one line and complete this card: "
            "call kanban_complete with summary 'probe'. Do not read files, run "
            "commands, or open anything else.\n")
    made = []
    for index in range(1, probes + 1):
        command = [hermes_cli(), "kanban", "--board", board, "create",
                   "--assignee", assignee, "--priority", "0",
                   "--idempotency-key", f"board-load:{marker}:{index}",
                   "--body-file", "-", "--json", f"{marker} {index}"]
        done = subprocess.run(command, input=body, capture_output=True, text=True)
        if done.returncode != 0:
            raise SystemExit(f"create failed: "
                             f"{(done.stderr or done.stdout).strip()[:300]}")
        try:
            made.append(json.loads(done.stdout).get("id", ""))
        except ValueError:
            made.append("")
    return made


def dispatch(board, maximum=None):
    command = [hermes_cli(), "kanban", "--board", board, "dispatch"]
    if maximum:
        command += ["--max", str(maximum)]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"dispatch failed: "
                         f"{(done.stderr or done.stdout).strip()[:300]}")
    return done.stdout.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description="measure a board's drain")
    parser.add_argument("--board")
    parser.add_argument("--db", help="board database path (fixtures, replay)")
    parser.add_argument("--marker", default="load-probe")
    parser.add_argument("--probes", type=int, default=8)
    parser.add_argument("--deadline", help="ISO instant; omitted means now")
    parser.add_argument("--fill", nargs="?", const=8, type=int, default=None,
                        help="file N trivial cards (default 8) on a throwaway board")
    parser.add_argument("--dispatch", action="store_true",
                        help="run one dispatcher pass on the board")
    parser.add_argument("--write-budget", action="store_true", dest="write_budget")
    parser.add_argument("--archive", action="store_true",
                        help="archive the throwaway board after measuring")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true", dest="self_test")
    parser.add_argument("--replay", metavar="EXPECTED.json")
    parser.add_argument("--check-bindings", action="store_true",
                        dest="check_bindings")
    parser.add_argument("--deopt", action="store_true")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    args = parser.parse_args(argv)

    if args.header:
        print(json.dumps({"header": {
            "capability": CAPABILITY, "source": SOURCE,
            "build": build_sha(), "generated_at": _stamp(
                int(datetime.now(timezone.utc).timestamp())),
            "content_checked_at": None}}, indent=2, sort_keys=True))
        return 0
    if args.self_test:
        return self_test()
    if args.deopt and not args.board:
        print(json.dumps({"plan": STEPS, "capability": CAPABILITY,
                          "bindings": BINDINGS}, indent=2, sort_keys=True))
        return 0
    if not args.board:
        parser.error("--board is required")

    if args.fill:
        made = fill_probe_board(args.board, args.fill, args.marker)
        print(f"filed {len(made)} probes on {args.board}: {', '.join(made)}")
        if not (args.dispatch or args.deadline):
            return 0
    if args.dispatch:
        print(dispatch(args.board, args.probes))

    import fill_budget
    ctx = new_ctx()
    try:
        db = args.db or fill_budget.board_db(args.board)
        doc = build(db, args, ctx)
        if args.replay:
            replay(doc, args.replay, ctx)
        if args.check_bindings:
            audit_bindings(db, args, doc, ctx)
    except StepFailed as exc:
        if args.deopt:
            print(json.dumps(exc.doc(), indent=2, sort_keys=True))
        else:
            print(f"FAIL {exc.kind} at step {exc.step!r}: {exc.diagnostic}",
                  file=sys.stderr)
            print(f"  proven: {exc.done or ['(nothing)']}", file=sys.stderr)
        return 2

    if args.write_budget:
        if args.board in PROTECTED_BOARDS:
            print(f"refused: no budget from the protected board {args.board!r}",
                  file=sys.stderr)
            return 2
        try:
            budget = budget_document(doc, args.board, doc["header"]["generated_at"])
        except StepFailed as exc:
            print(f"FAIL {exc.kind} at step emit: {exc.diagnostic}", file=sys.stderr)
            return 2
        BUDGET_PATH.parent.mkdir(parents=True, exist_ok=True)
        BUDGET_PATH.write_text(json.dumps(budget, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        print(f"wrote {BUDGET_PATH.relative_to(ROOT)}: "
              f"{budget['budget_cards_per_hour']}/h, "
              f"{budget['max_in_flight']} in flight, "
              f"measured {budget['measured_at']}")

    if args.json:
        print(json.dumps(doc, indent=2, sort_keys=True))
    else:
        body = doc["body"]
        print(f"board {args.board} — {doc['header']['source']}")
        print(f"  finished {body['finished']}, blocked {body['blocked']}, "
              f"unfinished {body['unfinished']} over {body['span_seconds']}s")
        print(f"  throughput {body['throughput_cards_per_hour']}/h -> "
              f"budget {body['budget_cards_per_hour']}/h")
        print(f"  tail fastest {body['tail']['fastest_seconds']}s, median "
              f"{body['tail']['median_seconds']}s, slowest "
              f"{body['tail']['slowest_seconds']}s (x{body['tail']['ratio']})")
        print(f"  peak in flight {body['peak_in_flight']} -> cap "
              f"{body['max_in_flight']}")
        for stall in body["stalls"]:
            print(f"  stall {stall['state']}: {stall['id']} {stall['title']}")

    if args.archive:
        done = subprocess.run([hermes_cli(), "kanban", "boards", "rm", args.board],
                              capture_output=True, text=True)
        print((done.stdout or done.stderr).strip())
    return 0 if doc["body"]["finished"] else 1


if __name__ == "__main__":
    sys.exit(main())
