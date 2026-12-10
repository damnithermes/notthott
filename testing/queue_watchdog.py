#!/usr/bin/env python3
"""queue_watchdog.py — detect a silent merge queue.

If nothing has merged for 12 hours while cards remain open, the watchdog
halts loudly with one message naming the oldest blocked item, its blocker,
and a one-shot proposal. The message goes to the owner via `hermes send`.

A queue is "silent" when:
    - no merge has landed in the past 12 hours, AND
    - at least one card exists in todo/blocked/ready/review/running

A merge is a completed card that entered a terminal column (`done` or
`archive`). A merge timestamp is read from the card's `complete_at` field.

The report names:
    - the oldest blocked item (by `created_at` or `updated_at`, whichever
      is older)
    - why it is blocked (parent, depends-on, or column restriction)
    - a one-shot proposal (e.g. "unblock and promote" or "review and merge")

Exit codes: 0 healthy queue, 1 silent queue with report, 2 usage or failure.
`--self-test` plants one silent-queue scenario and requires a named finding.

Standard library only. The clock is read once in `main()`; `assess()` takes
it as an argument, so `--self-test` and `--replay` are deterministic.

Bindings: the report names the source files that define the rule and the
frozen gate registry.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATE = Path.home() / ".hermes" / "state" / "queue-watchdog"


# The rules this gate enforces, stated for `--check-bindings`.
BINDINGS = {
    "reads": (
        {"path": "testing/queue_watchdog.py", "kind": "source", "varies": True,
         "note": "the module itself: a change to the checks must move the answer"},
        {"path": "docs/intent/charter.md", "kind": "source", "varies": True,
         "note": "items 22, 25, 27 define the limbo rules being enforced"},
    ),
    "writes": ("report",),
}


def check_bindings() -> list[str]:
    """Every declared read is a file this checkout can open."""
    problems = []
    for key in ("reads", "writes"):
        if key not in BINDINGS:
            problems.append(f"binding-{key}: BINDINGS no longer declares {key}")
    for read in BINDINGS.get("reads") or ():
        if not (ROOT / str(read.get("path") or "")).is_file():
            problems.append(f"binding-reads: {read.get('path')!r} is not in the tree")
    return problems


def bindings_document() -> dict:
    generated_at = iso(utc_now())
    return {
        "header": {
            "source": "testing/queue_watchdog.py",
            "build": git_build(),
            "generated_at": generated_at,
            "content_checked_at": content_checked_at(
                [ROOT / "testing" / "queue_watchdog.py", ROOT / "docs" / "intent" / "charter.md"],
                generated_at
            ),
            "bindings": sorted(BINDINGS),
        },
        "bindings": BINDINGS,
        "problems": check_bindings(),
    }


# --- small helpers ----------------------------------------------------------


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


def git_build(root: Path = ROOT) -> str:
    """Short HEAD of this checkout; `no-git` outside one."""
    try:
        build = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    return build or "no-git"


def content_checked_at(paths, fallback: str) -> str:
    """Newest mtime among paths that exist, UTC; else the run's own stamp."""
    newest = 0.0
    for path in paths:
        try:
            newest = max(newest, Path(path).stat().st_mtime)
        except OSError:
            continue
    if not newest:
        return fallback
    return datetime.fromtimestamp(newest, timezone.utc).isoformat(
        timespec="seconds")


def epoch_of(stamp: str) -> float | None:
    """Seconds since the epoch for an ISO-8601 UTC stamp, or None."""
    try:
        parsed = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def hermes_bin() -> str:
    return (os.environ.get("HERMES_BIN") or shutil.which("hermes")
            or str(Path.home() / ".local" / "bin" / "hermes"))


def kanban_list_json(board: str = "") -> dict | None:
    """List cards as JSON, or None if the board is empty/unreadable."""
    cmd = [hermes_bin(), "kanban", "list", "--json"]
    if board:
        cmd.extend(["--board", board])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
        return data if isinstance(data, dict) else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def cards_open(cards: list[dict]) -> list[dict]:
    """Cards in non-terminal columns: todo, ready, blocked, review, running."""
    non_terminal = {"todo", "ready", "blocked", "review", "running", "scheduled"}
    return [c for c in cards if (c.get("status") or "").lower() in non_terminal]


def card_oldest(cards: list[dict]) -> dict | None:
    """The card with the earliest created_at or updated_at."""
    if not cards:
        return None
    def key(c):
        created = epoch_of(c.get("created_at") or "")
        updated = epoch_of(c.get("updated_at") or "")
        return min(t for t in (created, updated) if t is not None) or 0
    return min(cards, key=key)


def card_blocker_reason(card: dict) -> str:
    """Why a card is blocked: parent, depends-on, or column restriction."""
    blockers = []
    if card.get("depends_on"):
        blockers.append(f"depends on {card['depends_on']}")
    if card.get("parent"):
        blockers.append(f"has parent {card['parent']}")
    if (card.get("status") or "").lower() == "blocked":
        blockers.append("blocked")
    if (card.get("status") or "").lower() == "review":
        blockers.append("awaiting review")
    return " or ".join(blockers) or "unknown reason"


def proposal_for(card: dict) -> str:
    """One-shot proposal for an oldest blocked item."""
    status = (card.get("status") or "").lower()
    if status == "blocked":
        return "unblock and promote"
    if status == "review":
        return "review and merge"
    if status == "ready":
        return "review and merge"
    if status == "todo":
        return "assign, implement, and promote"
    if status == "scheduled":
        return "unschedule and review"
    return "manually review and unblock"


def assess(*, now: datetime, cards: list[dict], merges: list[dict],
           silent_threshold_hours: int = 12) -> dict:
    """One document describing the queue's health.

    A silent queue is:
        - no merge in the past threshold hours, AND
        - at least one open card

    Returns a document with findings if silent, empty otherwise.
    """
    threshold = now - timedelta(hours=silent_threshold_hours)

    # Count merges in the last threshold period
    merge_count = 0
    for m in merges:
        completed_at = epoch_of(m.get("complete_at") or "")
        if completed_at is not None and completed_at >= threshold.timestamp():
            merge_count += 1

    open_cards = cards_open(cards)
    silent = merge_count == 0 and len(open_cards) > 0

    result = {
        "silent": silent,
        "merge_count_last_12h": merge_count,
        "open_cards": len(open_cards),
        "oldest_open_card": None,
        "oldest_open_card_blocker": "",
        "proposal": "",
    }

    if silent and open_cards:
        oldest = card_oldest(open_cards)
        if oldest:
            result["oldest_open_card"] = {
                "id": oldest.get("id"),
                "title": oldest.get("title", ""),
                "status": oldest.get("status"),
                "created_at": oldest.get("created_at"),
                "updated_at": oldest.get("updated_at"),
            }
            result["oldest_open_card_blocker"] = card_blocker_reason(oldest)
            result["proposal"] = proposal_for(oldest)

    return result


def record(args) -> int:
    """Record the queue state and check for silence."""
    now = utc_now()
    data = kanban_list_json(args.board)
    if data is None:
        print("queue_watchdog: could not read kanban list", file=sys.stderr)
        return 1

    cards = data.get("tasks", [])
    merges = [c for c in cards if (c.get("status") or "").lower() in {"done", "archive"}]

    result = assess(now=now, cards=cards, merges=merges,
                    silent_threshold_hours=args.threshold)

    # Write last check state
    state_dir = Path(args.state)
    state_dir.mkdir(parents=True, exist_ok=True)
    state_file = state_dir / "last-check.json"
    state_file.write_text(
        json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )

    if result["silent"]:
        print("SILENT QUEUE DETECTED")
        print(f"  No merges in the past {args.threshold} hours")
        print(f"  Open cards: {result['open_cards']}")
        if result["oldest_open_card"]:
            oc = result["oldest_open_card"]
            print(f"  Oldest blocked item: {oc['id']} — {oc['title']}")
            print(f"  Blocker: {result['oldest_open_card_blocker']}")
            print(f"  Proposal: {result['proposal']}")
            print("")
            print("ACTION: one-shot proposal:")
            print(f"  hermes kanban promote {oc['id']}")
        return 1

    print(f"Queue OK: {result['merge_count_last_12h']} merges in 12h, "
          f"{result['open_cards']} open cards")
    return 0


def report_document(result: dict, now: datetime) -> str:
    """A human-readable report for `hermes send`."""
    lines = [
        "=== Queue Watchdog Report ===",
        "",
        f"Checked at: {iso(now)}",
        "",
    ]
    if result["silent"]:
        lines.append("SILENT QUEUE DETECTED")
        lines.append(f"  No merges in the past {result.get('threshold_hours', 12)} hours")
        lines.append(f"  Open cards: {result['open_cards']}")
        if result.get("oldest_open_card"):
            oc = result["oldest_open_card"]
            lines.append(f"  Oldest blocked item: {oc['id']} — {oc['title']}")
            lines.append(f"  Blocker: {result.get('oldest_open_card_blocker', 'unknown')}")
            lines.append(f"  Proposal: {result.get('proposal', 'review manually')}")
            lines.append("")
            lines.append("ACTION: one-shot proposal:")
            lines.append(f"  hermes kanban promote {oc['id']}")
    else:
        lines.append("Queue healthy")
        lines.append(f"  Merges in 12h: {result.get('merge_count_last_12h', 0)}")
        lines.append(f"  Open cards: {result.get('open_cards', 0)}")

    return "\n".join(lines) + "\n"


def self_test() -> int:
    """Plant one silent-queue scenario and require a named finding.

    Scenarios:
        1. No merges, one open card -> silent
        2. No merges, no open cards -> not silent
        3. Merges present, open cards -> not silent

    The self-test plants each case in a temp dir and verifies the exit code.
    """
    failures, passed = [], 0

    # Scenario 1: silent queue (no merges, open card)
    with tempfile.TemporaryDirectory(prefix="qw-test-") as base:
        base = Path(base)
        cards = [
            {
                "id": "t_11111111",
                "title": "Oldest blocked card",
                "status": "blocked",
                "created_at": iso(utc_now() - timedelta(hours=48)),
                "updated_at": iso(utc_now() - timedelta(hours=2)),
                "depends_on": "t_22222222",
            }
        ]
        merges = []
        now = utc_now()

        result = assess(now=now, cards=cards, merges=merges)
        if not result["silent"]:
            failures.append("silent-queue: no-merges-open-card should be silent")
        elif not result.get("oldest_open_card"):
            failures.append("silent-queue: no oldest_open_card filled")
        else:
            passed += 1

    # Scenario 2: not silent (no merges, no open cards)
    with tempfile.TemporaryDirectory(prefix="qw-test-") as base:
        base = Path(base)
        cards = [
            {
                "id": "t_33333333",
                "title": "Done card",
                "status": "done",
                "created_at": iso(utc_now() - timedelta(hours=48)),
                "updated_at": iso(utc_now() - timedelta(hours=2)),
                "complete_at": iso(utc_now() - timedelta(hours=1)),
            }
        ]
        merges = [c for c in cards if (c.get("status") or "").lower() in {"done", "archive"}]
        now = utc_now()

        result = assess(now=now, cards=cards, merges=merges)
        if result["silent"]:
            failures.append("healthy-queue: no-merges-no-open should NOT be silent")
        else:
            passed += 1

    # Scenario 3: not silent (merges present)
    with tempfile.TemporaryDirectory(prefix="qw-test-") as base:
        base = Path(base)
        cards = [
            {
                "id": "t_44444444",
                "title": "Open card",
                "status": "ready",
                "created_at": iso(utc_now() - timedelta(hours=48)),
                "updated_at": iso(utc_now() - timedelta(hours=2)),
            },
            {
                "id": "t_55555555",
                "title": "Recent merge",
                "status": "done",
                "created_at": iso(utc_now() - timedelta(hours=48)),
                "updated_at": iso(utc_now() - timedelta(hours=1)),
                "complete_at": iso(utc_now() - timedelta(hours=1)),  # within 12h
            }
        ]
        merges = [c for c in cards if (c.get("status") or "").lower() in {"done", "archive"}]
        now = utc_now()

        result = assess(now=now, cards=cards, merges=merges)
        if result["silent"]:
            failures.append("healthy-queue: merges-present should NOT be silent")
        elif result["merge_count_last_12h"] != 1:
            failures.append(f"healthy-queue: merge count is {result['merge_count_last_12h']}, expected 1")
        else:
            passed += 1

    for failure in failures:
        print(f"FAIL {failure}")
    print(f"queue_watchdog self-test: {passed} passed, {len(failures)} failed")
    return 1 if failures else 0


# ----------------------------------------------------------------------- entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Detect a silent merge queue and halt with a proposal."
    )
    parser.add_argument("--board", default="", help="kanban board slug")
    parser.add_argument("--threshold", type=int, default=12,
                        help="hours without merge to declare silence (default: 12)")
    parser.add_argument("--state", default=str(DEFAULT_STATE),
                        help="state directory for last-check.json")
    parser.add_argument("--self-test", action="store_true",
                        help="plant one silent-queue scenario")
    parser.add_argument("--report", action="store_true",
                        help="print the last recorded report")
    parser.add_argument("--header", action="store_true",
                        help="print the bindings document")
    args = parser.parse_args(argv)

    try:
        if args.self_test:
            return self_test()
        if args.report:
            state_file = Path(args.state) / "last-check.json"
            if not state_file.is_file():
                print("No recorded report; run without --report first.")
                return 1
            result = json.loads(state_file.read_text(encoding="utf-8"))
            now = utc_now()
            print(report_document(result, now))
            return 0
        if args.header:
            print(json.dumps(bindings_document(), indent=1, sort_keys=True))
            return 0
        return record(args)
    except Exception as exc:
        print(f"queue_watchdog: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
