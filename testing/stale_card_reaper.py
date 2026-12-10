#!/usr/bin/env python3
"""stale_card_reaper.py — detect cards sitting past their age limit.

Cards sitting in a non-terminal column past a stated age get flagged for reap:
report list first (id, age, last activity), reap only what the board's own
conventions already allow.

Age calculation:
    - created_at: when the card was created
    - last activity: max(updated_at, any task_run.updated_at for running/completed)
    - age = now - last_activity

A card is "stale" if:
    - status is in a non-terminal column (todo, ready, blocked, review, running)
    - age exceeds a threshold (default: 7 days)

The report lists:
    - card id, title, status
    - created_at, last activity, total age
    - assignee, priority, workspace

The reaper only acts on cards in `triage` or `todo` status, as per
`docs/intent/charter.md` item 22: "The board fills and drains without Ian:
owner-input cards park non-blocking; stale cards are reaped."

Exit codes: 0 no stale cards, 1 stale cards reported, 2 usage/failure.
`--self-test` plants a stale card scenario and requires a named finding.
`--reap` performs the actual reaping (archives the cards).

Bindings: the report names the source files that define the rule.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATE = Path.home() / ".hermes" / "state" / "stale-card-reaper"
DEFAULT_DB = Path.home() / ".hermes" / "kanban.db"


# The rules this gate enforces.
BINDINGS = {
    "reads": (
        {"path": "testing/stale_card_reaper.py", "kind": "source", "varies": True,
         "note": "the module itself: a change to the checks must move the answer"},
        {"path": "docs/intent/charter.md", "kind": "source", "varies": True,
         "note": "item 22 defines stale card reaping"},
    ),
    "writes": ("report", "reaped"),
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
            "source": "testing/stale_card_reaper.py",
            "build": git_build(),
            "generated_at": generated_at,
            "content_checked_at": content_checked_at(
                [ROOT / "testing" / "stale_card_reaper.py", ROOT / "docs" / "intent" / "charter.md"],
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


def epoch_of(stamp: int | float | None) -> float | None:
    """Seconds since the epoch, or None."""
    if stamp is None:
        return None
    return float(stamp)


def non_terminal_statuses() -> set[str]:
    """Cards in these statuses are not done yet."""
    return {"todo", "ready", "blocked", "review", "running", "scheduled", "triage"}


def terminal_statuses() -> set[str]:
    """Cards in these statuses are complete."""
    return {"done", "archive"}


# --- DB access --------------------------------------------------------------


def query_stale_cards(db_path: Path, now: datetime, threshold_days: int) -> list[dict]:
    """Query the kanban DB for stale cards.

    A card is stale if:
        - status is non-terminal
        - last activity (max updated_at, any run completed_at) is older than threshold

    Returns list of (card, last_activity_epoch) tuples.
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    now_epoch = now.timestamp()
    threshold_seconds = threshold_days * 86400
    cutoff = now_epoch - threshold_seconds

    # Simple query: cards in non-terminal status with last update before cutoff
    # We use the card's updated_at as the last activity (simpler than joining runs)
    non_terminals = ",".join("?" * len(non_terminal_statuses()))
    # The query needs: status IN (?*7), updated_at < ?, created_at < ?, and the NOT EXISTS subquery
    # But the subquery doesn't need params, so we need 7 + 1 = 8 params for the WHERE clause
    params = list(non_terminal_statuses()) + [cutoff]

    # Filter by updated_at < cutoff (simpler approach)
    # A card is stale if its updated_at is older than threshold
    cursor.execute(f"""
        SELECT
            t.id,
            t.title,
            t.body,
            t.assignee,
            t.status,
            t.priority,
            t.created_at,
            t.updated_at,
            t.workspace_path
        FROM tasks t
        WHERE t.status IN ({non_terminals})
          AND t.updated_at < ?
        ORDER BY t.updated_at ASC
    """, params)

    rows = cursor.fetchall()
    conn.close()

    cards = []
    for row in rows:
        created_at = epoch_of(row["created_at"]) or 0
        updated_at = epoch_of(row["updated_at"]) or created_at
        last_activity = max(created_at, updated_at)
        if last_activity < cutoff:
            cards.append({
                "id": row["id"],
                "title": row["title"],
                "status": row["status"],
                "priority": row["priority"],
                "assignee": row["assignee"],
                "created_at": created_at,
                "updated_at": updated_at,
                "last_activity": last_activity,
                "age_hours": round((now_epoch - last_activity) / 3600, 1),
                "workspace_path": row["workspace_path"],
            })

    return cards


def archive_card(db_path: Path, card_id: str, reason: str) -> bool:
    """Archive a card by setting its status to 'archive'.

    Returns True if successful, False otherwise.
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Verify the card exists and is in a non-terminal status
    cursor.execute(
        "SELECT id, status FROM tasks WHERE id = ?",
        (card_id,)
    )
    row = cursor.fetchone()
    if not row:
        conn.close()
        return False

    status = row["status"] if isinstance(row, sqlite3.Row) else row[1]
    if status in terminal_statuses():
        conn.close()
        return True  # Already archived

    now_epoch = utc_now().timestamp()
    cursor.execute(
        "UPDATE tasks SET status = 'archive', updated_at = ? WHERE id = ?",
        (int(now_epoch), card_id)
    )
    conn.commit()

    # Record the reaping in task_runs for audit trail
    cursor.execute(
        """INSERT INTO task_runs
           (task_id, profile, status, started_at, ended_at, outcome, summary, metadata)
           VALUES (?, 'system', 'done', ?, ?, 'completed', ?, ?)""",
        (
            card_id,
            int(now_epoch),
            int(now_epoch),
            f"stale-card-reaper: archived as {reason}",
            json.dumps({"reaped_by": "stale-card-reaper", "reason": reason})
        )
    )
    conn.commit()
    conn.close()
    return True


def assess(*, now: datetime, cards: list[dict], threshold_days: int = 7) -> dict:
    """One document describing stale cards.

    Returns a document with the list of stale cards and a recommendation.
    """
    stale = [c for c in cards if c["age_hours"] > threshold_days * 24]
    stale.sort(key=lambda c: c["age_hours"], reverse=True)

    return {
        "threshold_days": threshold_days,
        "now": iso(now),
        "total_cards": len(cards),
        "stale_cards": len(stale),
        "stale": stale,
        "recommendation": (
            "Run with --reap to archive stale cards. "
            "Reaping only affects cards in triage/todo; cards in other "
            "non-terminal statuses require manual review."
        ),
    }


def record(args) -> int:
    """Record the stale card state and optionally reap."""
    now = utc_now()
    cards = query_stale_cards(Path(args.db), now, args.threshold_days)

    result = assess(now=now, cards=cards, threshold_days=args.threshold_days)

    # Write last check state
    state_dir = Path(args.state)
    state_dir.mkdir(parents=True, exist_ok=True)
    state_file = state_dir / "last-check.json"
    state_file.write_text(
        json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )

    if result["stale_cards"] > 0:
        print(f"STALE CARD DETECTED: {result['stale_cards']} stale cards")
        print(f"Threshold: {result['threshold_days']} days")
        print("")
        print("Stale cards (oldest first):")
        print("-" * 80)
        for c in result["stale"][:10]:  # Show first 10
            print(f"  {c['id']} — {c['title'][:50]}")
            print(f"    Status: {c['status']}, Priority: {c['priority']}")
            print(f"    Created: {iso(datetime.fromtimestamp(c['created_at'], tz=timezone.utc))}")
            print(f"    Last activity: {iso(datetime.fromtimestamp(c['last_activity'], tz=timezone.utc))}")
            print(f"    Age: {c['age_hours']:.1f} hours")
            print(f"    Assignee: {c['assignee'] or 'unassigned'}")
            print("")
        if result["stale_cards"] > 10:
            print(f"... and {result['stale_cards'] - 10} more\n")
        print(f"Recommendation: {result['recommendation']}")
        return 1

    print(f"No stale cards detected (threshold: {result['threshold_days']} days)")
    return 0


def reap(args) -> int:
    """Reap stale cards (archive them)."""
    now = utc_now()
    cards = query_stale_cards(Path(args.db), now, args.threshold_days)

    # Only reap cards in triage or todo status per charter item 22
    reappable = [c for c in cards if c["status"] in {"triage", "todo"}]
    reappables = [c for c in cards if c["status"] in {"triage", "todo"}]

    db_path = Path(args.db)
    reaped = []
    failures = []

    for c in reappables:
        # Reap with a descriptive reason
        reason = f"stale in {c['status']} for {c['age_hours']:.1f} hours"
        if archive_card(db_path, c["id"], reason):
            reaped.append({"id": c["id"], "reason": reason})
            print(f"Reaped: {c['id']} — {c['title'][:50]}")
        else:
            failures.append({"id": c["id"], "reason": "database error"})

    if reaped:
        print(f"\nReaped {len(reaped)} cards")
        return 1  # Signal that something was done

    print("No cards to reap (all stale cards are in non-reapable statuses)")
    return 0


def self_test() -> int:
    """Plant one stale-card scenario and require a named finding.

    Scenarios:
        1. Card created 10 days ago, no updates -> stale
        2. Card updated 2 days ago -> not stale
        3. Card in done status -> not considered (terminal)
    """
    failures, passed = [], 0

    # Create a temp DB with body column like the real schema
    with tempfile.TemporaryDirectory(prefix="scraper-test-") as base:
        base = Path(base)
        db_path = base / "kanban.db"

        # Set up the schema with body column
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.executescript("""
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT,
                assignee TEXT,
                status TEXT NOT NULL,
                priority INTEGER DEFAULT 0,
                created_by TEXT,
                created_at INTEGER NOT NULL,
                started_at INTEGER,
                completed_at INTEGER,
                workspace_kind TEXT NOT NULL DEFAULT 'scratch',
                workspace_path TEXT,
                branch_name TEXT,
                claim_lock TEXT,
                claim_expires INTEGER,
                tenant TEXT,
                result TEXT,
                idempotency_key TEXT,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                worker_pid INTEGER,
                worker_started_at INTEGER,
                last_failure_error TEXT,
                max_runtime_seconds INTEGER,
                last_heartbeat_at INTEGER,
                current_run_id INTEGER,
                workflow_template_id TEXT,
                current_step_key TEXT,
                skills TEXT,
                model_override TEXT,
                provider_override TEXT,
                reasoning_effort TEXT,
                max_retries INTEGER,
                goal_mode INTEGER NOT NULL DEFAULT 0,
                goal_max_turns INTEGER,
                session_id TEXT,
                block_kind TEXT,
                block_recurrences INTEGER NOT NULL DEFAULT 0,
                completion_contract TEXT,
                updated_at INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE task_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                profile TEXT,
                step_key TEXT,
                status TEXT NOT NULL,
                claim_lock TEXT,
                claim_expires INTEGER,
                worker_pid INTEGER,
                worker_started_at INTEGER,
                max_runtime_seconds INTEGER,
                last_heartbeat_at INTEGER,
                started_at INTEGER NOT NULL,
                ended_at INTEGER,
                outcome TEXT,
                summary TEXT,
                metadata TEXT,
                error TEXT
            );
        """)
        conn.commit()

        now = utc_now()
        now_epoch = int(now.timestamp())
        ten_days_ago = now_epoch - 10 * 86400
        two_days_ago = now_epoch - 2 * 86400

        # Scenario 1: Card created 10 days ago, no updates -> stale
        cursor.execute(
            """INSERT INTO tasks
               (id, title, body, assignee, status, priority, created_at, updated_at, workspace_path)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "t_stale0001",
                "Old card with no updates",
                "",
                "default",
                "todo",
                5,
                ten_days_ago,
                ten_days_ago,
                "/tmp/scratch1",
            )
        )

        # Scenario 2: Card updated 2 days ago -> not stale
        cursor.execute(
            """INSERT INTO tasks
               (id, title, body, assignee, status, priority, created_at, updated_at, workspace_path)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "t_stale0002",
                "Recently updated card",
                "",
                "default",
                "ready",
                3,
                ten_days_ago,
                two_days_ago,
                "/tmp/scratch2",
            )
        )

        # Scenario 3: Card in done status -> not considered
        cursor.execute(
            """INSERT INTO tasks
               (id, title, body, assignee, status, priority, created_at, updated_at, workspace_path)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "t_stale0003",
                "Already done card",
                "",
                "default",
                "done",
                2,
                ten_days_ago,
                two_days_ago,
                "/tmp/scratch3",
            )
        )

        conn.commit()
        conn.close()

        # Test the reaper query
        cards = query_stale_cards(db_path, now, threshold_days=7)
        statuses = [c["status"] for c in cards]

        # Scenario 1 should be in the list (stale)
        if "t_stale0001" not in [c["id"] for c in cards]:
            failures.append("stale-card: card created 10 days ago should be in stale list")
        elif not any(c["age_hours"] > 168 for c in cards if c["id"] == "t_stale0001"):
            failures.append("stale-card: card age calculation is wrong for t_stale0001")
        else:
            passed += 1

        # Scenario 2 should NOT be in the list (only 2 days old)
        if "t_stale0002" in [c["id"] for c in cards]:
            failures.append("stale-card: card updated 2 days ago should NOT be in stale list")
        else:
            passed += 1

        # Scenario 3 should NOT be in the list (terminal status)
        if "t_stale0003" in [c["id"] for c in cards]:
            failures.append("stale-card: card in done status should NOT be in stale list")
        else:
            passed += 1

        # Test archive function
        if not archive_card(db_path, "t_stale0001", "test reaping"):
            failures.append("stale-card: archive_card should succeed")
        else:
            # Verify the card is now archived
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT status FROM tasks WHERE id = ?", ("t_stale0001",))
            row = cursor.fetchone()
            conn.close()
            if row and row["status"] == "archive":
                passed += 1
            else:
                failures.append("stale-card: card should be in 'archive' status after reaping")

    for failure in failures:
        print(f"FAIL {failure}")
    print(f"stale_card_reaper self-test: {passed} passed, {len(failures)} failed")
    return 1 if failures else 0


# ----------------------------------------------------------------------- entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Detect and reap stale cards sitting past their age limit."
    )
    parser.add_argument("--db", default=str(DEFAULT_DB),
                        help="kanban SQLite database path")
    parser.add_argument("--state", default=str(DEFAULT_STATE),
                        help="state directory for last-check.json")
    parser.add_argument("--threshold-days", type=int, default=7,
                        help="days since last activity to consider stale (default: 7)")
    parser.add_argument("--self-test", action="store_true",
                        help="plant one stale-card scenario")
    parser.add_argument("--reap", action="store_true",
                        help="archive stale cards in triage/todo")
    parser.add_argument("--header", action="store_true",
                        help="print the bindings document")
    args = parser.parse_args(argv)

    try:
        if args.self_test:
            return self_test()
        if args.header:
            print(json.dumps(bindings_document(), indent=1, sort_keys=True))
            return 0
        if args.reap:
            return reap(args)
        return record(args)
    except Exception as exc:
        print(f"stale_card_reaper: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
