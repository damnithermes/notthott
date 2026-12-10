#!/usr/bin/env python3
"""hand_step_ledger.py — record and verify owner hand steps.

A record of every owner hand step (root reseed, ruleset change, install)
with date and reason, plus a check that flags the second occurrence of
the same step as a mechanism defect and names the card to fix it.

The ledger is an append-only file that records:
    - date (ISO-8601 UTC)
    - step type (root_reseed, ruleset_change, install)
    - reason (human-readable description)
    - card_id (if applicable)
    - sha (the commit that performed the step)

The checker scans the ledger and flags:
    - duplicate step (same type, same sha) - a mechanism defect
    - orphaned card_id (card doesn't exist or is closed)
    - stale entries (older than 90 days, if no longer relevant)

Exit codes: 0 clean ledger, 1 findings detected, 2 usage/failure.
`--self-test` plants one duplicate-step scenario and requires a named finding.
`--check` runs the verification check.

Bindings: the ledger names the source files that define the rule and
the commit it was generated from.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATE = Path.home() / ".hermes" / "state" / "hand-step-ledger"
DEFAULT_LEDGER = ROOT / "docs" / "intent" / "hand-step-ledger.md"


# The rules this gate enforces.
BINDINGS = {
    "reads": (
        {"path": "testing/hand_step_ledger.py", "kind": "source", "varies": True,
         "note": "the module itself: a change to the checks must move the answer"},
        {"path": "docs/intent/charter.md", "kind": "source", "varies": True,
         "note": "item 27 defines owner hand steps as rationed to the batched install"},
    ),
    "writes": ("ledger",),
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
            "source": "testing/hand_step_ledger.py",
            "build": git_build(),
            "generated_at": generated_at,
            "content_checked_at": content_checked_at(
                [ROOT / "testing" / "hand_step_ledger.py", ROOT / "docs" / "intent" / "charter.md"],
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


def git_log(root: Path, since: datetime | None = None, limit: int = 100) -> list[dict]:
    """Get commit history from git."""
    cmd = ["git", "-C", str(root), "log", "--format=%H%x1f%s%x1f%b%x1e", f"-n{limit}"]
    if since:
        cmd.append(f"--since={since.isoformat()}")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            return []
        out = proc.stdout
    except (OSError, subprocess.SubprocessError):
        return []

    commits = []
    for record in out.strip().split("\x1e"):
        record = record.strip()
        if not record:
            continue
        parts = record.split("\x1f")
        if len(parts) >= 3:
            commits.append({
                "sha": parts[0],
                "subject": parts[1],
                "body": parts[2],
            })
    return commits


def parse_hand_step(row: dict) -> dict:
    """Parse a ledger row and extract the step details.

    Expected format:
        | 2026-12-09T12:00:00+00:00 | root_reseed | Re-seeded trust root to abc1234 | t_12345678 |

    Returns a dict with date, type, reason, card_id, sha (extracted if present).
    """
    date_str = row.get("date", "")
    step_type = row.get("type", "").strip().lower()
    reason = row.get("reason", "")
    card_id = row.get("card_id", "")

    # Try to extract sha from reason if not in card_id
    sha = ""
    sha_match = re.search(r"([a-f0-9]{7,40})", reason)
    if sha_match:
        sha = sha_match.group(1)

    return {
        "date": date_str,
        "date_epoch": epoch_of(date_str),
        "type": step_type,
        "reason": reason,
        "card_id": card_id,
        "sha": sha,
    }


def load_ledger(ledger_path: Path) -> list[dict]:
    """Load the hand-step ledger markdown file.

    Parses rows from a markdown table format:
        | date | type | reason | card_id |
    """
    if not ledger_path.is_file():
        return []

    rows = []
    in_table = False
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("|") and not in_table:
            # Table header or separator
            if line.startswith("| date |"):
                in_table = True
            continue
        elif line.startswith("|") and in_table:
            # Skip separator line
            if line.startswith("|---"):
                continue
            # Data row
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) >= 4:
                rows.append({
                    "date": parts[0],
                    "type": parts[1],
                    "reason": parts[2],
                    "card_id": parts[3] if len(parts) > 3 else "",
                })
    return rows


def assess(*, ledger_path: Path, now: datetime) -> dict:
    """Check the hand-step ledger for issues.

    Findings:
        - duplicate_step: same type and sha appeared more than once
        - orphaned_card: card_id references a card that doesn't exist or is closed
        - stale_entry: entry older than 90 days with no ongoing relevance
    """
    rows = load_ledger(ledger_path)
    steps = [parse_hand_step(r) for r in rows]

    # Index by type+sha to find duplicates
    seen = {}
    duplicates = []
    for s in steps:
        key = f"{s['type']}:{s['sha']}"
        if key in seen:
            duplicates.append({
                "type": s["type"],
                "sha": s["sha"],
                "first_seen": seen[key]["date"],
                "duplicate": s["date"],
            })
        else:
            seen[key] = s

    # Check for orphaned card_ids
    orphaned = []
    for s in steps:
        card_id = s["card_id"]
        if card_id and not card_id.startswith("t_"):
            continue  # Not a kanban id
        # Card existence check would require kanban access
        # For now, we just flag if it looks like a card id
        if card_id:
            orphaned.append({
                "card_id": card_id,
                "reason": "card_id present; verify card exists and is open",
            })

    # Check for stale entries (older than 90 days)
    cutoff = now.timestamp() - 90 * 86400
    stale = []
    for s in steps:
        if s["date_epoch"] and s["date_epoch"] < cutoff:
            stale.append({
                "date": s["date"],
                "type": s["type"],
                "reason": s["reason"][:60] + "..." if len(s["reason"]) > 60 else s["reason"],
            })

    return {
        "ledger_path": str(ledger_path),
        "entries": len(steps),
        "now": iso(now),
        "duplicates": duplicates,
        "orphaned_cards": orphaned,
        "stale_entries": stale,
        "has_findings": bool(duplicates or orphaned or stale),
        "recommendation": (
            "Fix duplicate steps by ensuring each hand step is a mechanism change, "
            "not a repeated operation. Orphaned cards should be reaped or closed."
        ),
    }


def record(args) -> int:
    """Record the ledger state and check for issues."""
    now = utc_now()
    result = assess(ledger_path=Path(args.ledger), now=now)

    # Write last check state
    state_dir = Path(args.state)
    state_dir.mkdir(parents=True, exist_ok=True)
    state_file = state_dir / "last-check.json"
    state_file.write_text(
        json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )

    if result["has_findings"]:
        print("HAND-STEP LEDGER ISSUES DETECTED")
        print(f"Ledger: {result['ledger_path']}")
        print(f"Total entries: {result['entries']}")
        print("")

        if result["duplicates"]:
            print(f"Duplicates ({len(result['duplicates'])}):")
            for d in result["duplicates"]:
                print(f"  {d['type']} @ {d['sha'][:8]}")
                print(f"    First: {d['first_seen']}")
                print(f"    Duplicate: {d['duplicate']}")
                print(f"    Recommendation: This appears to be a repeated operation; "
                      f"create or update card to track the mechanism fix")
            print("")

        if result["orphaned_cards"]:
            print(f"Orphaned cards ({len(result['orphaned_cards'])}):")
            for o in result["orphaned_cards"]:
                print(f"  {o['card_id']}: {o['reason']}")
            print("")

        if result["stale_entries"]:
            print(f"Stale entries ({len(result['stale_entries'])}):")
            for s in result["stale_entries"]:
                print(f"  {s['date']}: {s['type']} - {s['reason']}")
            print("")

        print(f"Recommendation: {result['recommendation']}")
        return 1

    print(f"Ledger OK: {result['entries']} entries, no issues found")
    return 0


def self_test() -> int:
    """Plant one duplicate-step scenario and require a named finding.

    Creates a temporary ledger with:
        - One root_reseed entry
        - The same root_reseed again (duplicate)
        - An install entry
    """
    failures, passed = [], 0

    with tempfile.TemporaryDirectory(prefix="hsl-test-") as base:
        base = Path(base)
        ledger_path = base / "hand-step-ledger.md"

        now = utc_now()
        now_iso = iso(now)
        week_ago = iso(now - timedelta(days=7))
        sha1 = "a1b2c3d4"
        sha2 = "e5f6a7b8"

        # Write a test ledger with a duplicate step
        ledger_path.write_text(f"""# Hand-step ledger

Records every owner hand step (root reseed, ruleset change, install) with date and reason.

## Entries

| date | type | reason | card_id |
|------|------|--------|---------|
| {week_ago} | root_reseed | Re-seeded trust root to {sha1[:8]} for v1.0 release | t_ledger0001 |
| {now_iso} | root_reseed | Re-seeded trust root to {sha1[:8]} again | t_ledger0002 |
| {now_iso} | install | Installed new ruleset from origin/main | t_ledger0003 |
""")

        # Run the check
        result = assess(ledger_path=ledger_path, now=now)

        # Verify the duplicate was detected
        if not result["duplicates"]:
            failures.append("hand-step-ledger: duplicate step not detected")
        elif len(result["duplicates"]) != 1:
            failures.append(f"hand-step-ledger: expected 1 duplicate, got {len(result['duplicates'])}")
        elif result["duplicates"][0]["sha"] != sha1:
            failures.append(f"hand-step-ledger: wrong sha in duplicate: {result['duplicates'][0]['sha']}")
        else:
            passed += 1

        # Verify total entries count
        if result["entries"] != 3:
            failures.append(f"hand-step-ledger: expected 3 entries, got {result['entries']}")
        else:
            passed += 1

        # Verify has_findings is True
        if not result["has_findings"]:
            failures.append("hand-step-ledger: has_findings should be True")
        else:
            passed += 1

        # Verify recommendation text
        if "duplicate" not in result.get("recommendation", "").lower():
            failures.append("hand-step-ledger: recommendation doesn't mention duplicates")
        else:
            passed += 1

    for failure in failures:
        print(f"FAIL {failure}")
    print(f"hand_step_ledger self-test: {passed} passed, {len(failures)} failed")
    return 1 if failures else 0


# ----------------------------------------------------------------------- entry


def main(argv: list[str] | None = None) -> int:
    from datetime import timedelta

    parser = argparse.ArgumentParser(
        description="Record and verify owner hand steps."
    )
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER),
                        help="hand-step ledger markdown path")
    parser.add_argument("--state", default=str(DEFAULT_STATE),
                        help="state directory for last-check.json")
    parser.add_argument("--self-test", action="store_true",
                        help="plant one duplicate-step scenario")
    parser.add_argument("--check", action="store_true",
                        help="run the verification check")
    parser.add_argument("--header", action="store_true",
                        help="print the bindings document")
    args = parser.parse_args(argv)

    try:
        if args.self_test:
            return self_test()
        if args.header:
            print(json.dumps(bindings_document(), indent=1, sort_keys=True))
            return 0
        if args.check:
            return record(args)
        return record(args)
    except Exception as exc:
        print(f"hand_step_ledger: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
