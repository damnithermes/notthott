#!/usr/bin/env python3
"""board_health.py — the three ways a board lies about itself.

The kanban board is the loop's memory of what is in flight. It lies in three
distinct ways, and on 2026-12-11 all three were live at once:

    board-unassignable  a card names an assignee that is not a profile on this
                        host. `hermes kanban dispatch` skips it as a "terminal
                        lane, OK" and nothing else ever mentions it. Nine cards
                        sat this way under the plugin's default lane name
                        `teammates`.
    board-stranded      a card sits in todo/ready with no run that is still
                        alive. The dispatcher never picked it up, or its worker
                        died, and the column looks like a queue.
    board-done-unlanded a card closed citing work that is not on origin/main.
                        A commit can exist locally and never be pushed; a later
                        branch can delete a file another card added. `done` in
                        the board is a claim about the repository, and this is
                        the check that makes the claim mean it. Two states are
                        not claims: a card that a landed commit names by id
                        (the squash merge is the landing), and a card whose
                        summary says `no code change` (it landed nothing).

Read-only, always. This module starts nothing, dispatches nothing and writes
nothing but its own output: it is the reading half of the watchdog, not a second
control plane for the work.

    python3 testing/board_health.py            # findings, one per line; exit 1 if any
    python3 testing/board_health.py --json
    python3 testing/board_health.py --self-test

The evidence is injected, so the checks are testable without a board or a git
remote: `find()` takes already-gathered rows.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

BOARD_DB = Path.home() / ".hermes" / "kanban" / "boards" / "notthott" / "kanban.db"
PROFILES = Path.home() / ".hermes" / "profiles"
REPO = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parent.parent)
STRAND_SECONDS = 1800
UNLANDED_WINDOW_SECONDS = 3 * 24 * 3600
TERMINAL = {"done", "archived"}


def profiles_on_disk(root: Path = PROFILES) -> set[str]:
    """Every assignee the dispatcher can actually spawn.

    `default` is the profile this host always has; the rest are directories under
    the profiles root. Anything else is a name the board invented.
    """
    found = {"default"}
    if root.is_dir():
        found |= {p.name for p in root.iterdir() if p.is_dir()}
    return found


def gather(db: Path, now: float) -> dict:
    """Read the board and the repository. No writes, no dispatch."""
    if not db.is_file():
        return {"db_present": False, "cards": [], "profiles": profiles_on_disk()}
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            """select t.id, t.title, t.status, t.assignee, t.created_at, t.completed_at,
                      (select max(r.id) from task_runs r where r.task_id = t.id) as run_id,
                      (select r.status from task_runs r where r.task_id = t.id
                        order by r.id desc limit 1) as run_status,
                      (select r.summary from task_runs r where r.task_id = t.id
                        order by r.id desc limit 1) as summary
                 from tasks t""").fetchall()
    finally:
        conn.close()
    cards = [{"id": r[0], "title": r[1], "status": r[2], "assignee": r[3],
              "created_at": r[4], "completed_at": r[5], "run_id": r[6],
              "run_status": r[7], "summary": r[8] or ""} for r in rows]
    return {"db_present": True, "cards": cards, "profiles": profiles_on_disk(),
            "now": now, "commits": commit_claims(cards),
            "open_parents": open_parents(sqlite3.connect(f"file:{db}?mode=ro", uri=True)),
            "limits": dispatch_limits()}


def dispatch_limits(config: Path | None = None) -> dict:
    """The dispatcher's concurrency caps, read from the operator's config.

    A queue that is full is not a lie. Without these numbers the reader cannot
    tell "the dispatcher never picked it up" from "every slot is busy", and it
    paged on the second case. An unreadable config yields no limits, which keeps
    the finding rather than hiding it.
    """
    path = config or Path.home() / ".hermes" / "config.yaml"
    limits: dict = {}
    try:
        in_kanban = False
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("kanban:"):
                in_kanban = True
                continue
            if in_kanban and line and not line[0].isspace():
                break
            if in_kanban:
                key, _, value = line.strip().partition(":")
                if key == "max_in_progress":
                    limits["total"] = int(value.strip())
                elif key == "max_in_progress_per_profile":
                    limits["per_profile"] = int(value.strip())
    except (OSError, ValueError):
        return {}
    return limits


def open_parents(connection: sqlite3.Connection) -> dict[str, list[str]]:
    """Child id -> open parent ids.

    A todo card waiting on an unfinished parent is a dependency queue doing its
    job, not a stranding: the dispatcher will promote it when the parent closes.
    """
    try:
        rows = connection.execute(
            """select l.child_id, l.parent_id, p.status
                 from task_links l join tasks p on p.id = l.parent_id""").fetchall()
    finally:
        connection.close()
    blocked: dict[str, list[str]] = {}
    for child_id, parent_id, status in rows:
        if status not in TERMINAL:
            blocked.setdefault(child_id, []).append(parent_id)
    return blocked


def landed_card_ids() -> set[str]:
    """Card ids named in a commit subject on origin/main.

    This repo squash-merges, so the merge commit carries the card id and the
    branch commit is not an ancestor. A card named on main has landed even when
    the summary also cites the branch head that the squash replaced.
    """
    text = subprocess.run(["git", "-C", str(REPO), "log", "origin/main", "--format=%s"],
                          capture_output=True, text=True).stdout
    return set(re.findall(r"\bt_[0-9a-f]{8}\b", text))


def commit_claims(cards: list[dict]) -> dict[str, str]:
    """Map each sha a summary cites to 'on-main', 'landed-elsewhere' or 'local-only'.

    This repo squash-merges, so a branch commit is never an ancestor of main even
    when its work landed. Exact subject equality against main's history is what
    separates "squashed in" from "never pushed"; merge commits are skipped
    because a sync merge says nothing about where the work went.
    """
    shas = set()
    for card in cards:
        shas |= set(re.findall(r"\b([0-9a-f]{8,40})\b", card.get("summary") or ""))
    if not shas:
        return {}
    main_subjects = {re.sub(r"\s*\(#\d+\)$", "", s) for s in subprocess.run(
        ["git", "-C", str(REPO), "log", "origin/main", "--format=%s"],
        capture_output=True, text=True).stdout.splitlines()}
    verdict = {}
    for sha in shas:
        if subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", sha + "^{commit}"],
                          capture_output=True).returncode != 0:
            verdict[sha] = "absent"
            continue
        parents = subprocess.run(["git", "-C", str(REPO), "rev-list", "--parents", "-n", "1", sha],
                                 capture_output=True, text=True).stdout.split()
        if len(parents) > 2:  # a merge; its subject says nothing about this card
            verdict[sha] = "merge"
            continue
        if subprocess.run(["git", "-C", str(REPO), "merge-base", "--is-ancestor", sha, "origin/main"],
                          capture_output=True).returncode == 0:
            verdict[sha] = "on-main"
            continue
        subject = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%s", sha],
                                 capture_output=True, text=True).stdout.strip()
        verdict[sha] = "landed-elsewhere" if subject and subject in main_subjects else "local-only"
    return verdict


def find(evidence: dict) -> list[dict]:
    """The findings `evidence` supports, in a fixed order.

    Pure: every fact arrives as an argument. A finding that survives a planted
    scenario in --self-test is a finding that fires on a field, not on prose.
    """
    if not evidence.get("db_present", True):
        return [{"name": "board-unreadable", "key": "board-unreadable",
                 "detail": "the board database is not on disk; the queue is unknown"}]
    now = evidence.get("now") or 0.0
    profiles = evidence.get("profiles") or {"default"}
    commits = evidence.get("commits") or {}
    open_parents = evidence.get("open_parents") or {}
    limits = evidence.get("limits") or {}
    landed_ids = evidence.get("landed_ids")
    if landed_ids is None:
        landed_ids = landed_card_ids()
    running = [c for c in evidence.get("cards", []) if c.get("status") == "running"]

    def queue_full(assignee: str) -> bool:
        if limits.get("total") and len(running) >= limits["total"]:
            return True
        cap = limits.get("per_profile")
        return bool(cap) and sum(1 for c in running if c.get("assignee") == assignee) >= cap

    found: list[dict] = []

    for card in evidence.get("cards", []):
        status = card.get("status")
        if status == "archived":
            continue
        # The first two checks are about work still in flight; a closed card can
        # no longer be stranded or dispatched, so only the unlanded check applies.
        if status != "done":
            assignee = (card.get("assignee") or "").strip()
            if assignee and assignee not in profiles:
                found.append({
                    "name": "board-unassignable", "key": f"board-unassignable|{card['id']}",
                    "detail": f"{card['id']} ({status}) is assigned to {assignee!r}, which is not a "
                              f"profile on this host; the dispatcher skips it as a terminal lane"})

            if (status in {"todo", "ready"} and card.get("run_status") != "running"
                    and not open_parents.get(card["id"])
                    and not queue_full(card.get("assignee") or "")):
                age = now - float(card.get("created_at") or now)
                if age > STRAND_SECONDS:
                    found.append({
                        "name": "board-stranded", "key": f"board-stranded|{card['id']}",
                        "detail": f"{card['id']} has sat in {status} for {age / 60:.0f} min with no "
                                  f"live run"})

        if status == "done" and card.get("completed_at"):
            summary = card.get("summary") or ""
            if card["id"] in landed_ids:
                continue  # a commit on main names this card: the squash merge is the landing
            if re.search(r"\bno code change\b", summary, re.IGNORECASE):
                continue  # a card that landed nothing makes no landing claim
            age = now - float(card["completed_at"])
            if age <= UNLANDED_WINDOW_SECONDS:
                for sha, verdict in commits.items():
                    if verdict != "local-only" or sha not in summary:
                        continue
                    found.append({
                        "name": "board-done-unlanded", "key": f"board-done-unlanded|{card['id']}|{sha}",
                        "detail": f"{card['id']} closed citing {sha}, which exists locally but is "
                                  f"not on origin/main"})
    return found


def self_test() -> int:
    failures = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        if not ok:
            failures += 1
            print(f"SELFTEST FAIL - {name}" + (f": {detail}" if detail else ""))

    base = {"db_present": True, "profiles": {"default"}, "now": 100_000.0,
            "commits": {}, "cards": [], "open_parents": {}, "landed_ids": set(),
            "limits": {}}

    def run(cards, **over):
        evidence = dict(base, cards=cards, **over)
        return [f["name"] for f in find(evidence)]

    check("a clean board is silent", run([]) == [], str(run([])))
    check("an assignee that is not a profile is named",
          run([{"id": "t_a", "status": "ready", "assignee": "teammates",
                "created_at": 99_000.0, "run_status": None}]) == ["board-unassignable"])
    check("a real profile assignee is silent",
          run([{"id": "t_a", "status": "ready", "assignee": "default",
                "created_at": 99_000.0, "run_status": None}]) == [])
    check("a card stranded past the limit with no live run is named",
          run([{"id": "t_b", "status": "ready", "assignee": "default",
                "created_at": 90_000.0, "run_status": None}]) == ["board-stranded"])
    check("a card waiting on an open parent is not stranded",
          run([{"id": "t_b", "status": "todo", "assignee": "default",
                "created_at": 90_000.0, "run_status": None}],
              open_parents={"t_b": ["t_parent"]}) == [])
    check("a card waiting behind a full queue is not stranded",
          run([{"id": "t_b", "status": "ready", "assignee": "default",
                "created_at": 90_000.0, "run_status": None},
               {"id": "t_r1", "status": "running", "assignee": "default"},
               {"id": "t_r2", "status": "running", "assignee": "default"}],
              limits={"total": 2, "per_profile": 2}) == [])
    check("a card with a live run is not stranded",
          run([{"id": "t_b", "status": "ready", "assignee": "default",
                "created_at": 90_000.0, "run_status": "running"}]) == [])
    check("a young ready card is not stranded",
          run([{"id": "t_b", "status": "ready", "assignee": "default",
                "created_at": 99_500.0, "run_status": None}]) == [])
    check("a done card citing a local-only commit is named",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "landed as abc12345 on main"}],
              commits={"abc12345": "local-only"}) == ["board-done-unlanded"])
    check("a done card citing a landed commit is silent",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "landed as abc12345 on main"}],
              commits={"abc12345": "on-main"}) == [])
    check("a done card named by a commit on main is silent even when it cites its branch head",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "head=abc12345 merge=def67890"}],
              commits={"abc12345": "local-only"}, landed_ids={"t_c"}) == [])
    check("a done card that declares no code change makes no landing claim",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "Closed as superseded, no code change; def67890 removed the row"}],
              commits={"def67890": "local-only"}) == [])
    check("a done card outside the window is not re-litigated",
          run([{"id": "t_c", "status": "done", "assignee": "default",
                "completed_at": -300_000.0, "summary": "abc12345"}],
              commits={"abc12345": "local-only"}) == [])
    check("an absent database is named, not assumed empty",
          find({"db_present": False})[0]["name"] == "board-unreadable")

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print("PASS - clean board silent, all three lies named, and the near-misses "
          "stay quiet: real profile, live run, young card, dependency-gated card, "
          "landed commit, card named on main, declared no code change, "
          "out-of-window card, absent database")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="the three ways the board lies about itself")
    parser.add_argument("--db", default=str(BOARD_DB))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    import time
    findings = find(gather(Path(args.db), time.time()))
    if args.json:
        print(json.dumps(findings, indent=1, sort_keys=True))
    else:
        for f in findings:
            print(f"{f['name']}: {f['detail']}")
        if not findings:
            print("PASS - no card names a phantom assignee, strands in a queue, "
                  "or claims unlanded work")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
