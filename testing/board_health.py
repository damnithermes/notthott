#!/usr/bin/env python3
"""board_health.py — the four ways a board lies about itself.

The kanban board is the loop's memory of what is in flight. It lies in four
distinct ways, and on 2026-12-11 all four were live at once:

    board-unassignable  a card names an assignee that is not a profile on this
                        host. `hermes kanban dispatch` skips it as a "terminal
                        lane, OK" and nothing else ever mentions it. Nine cards
                        sat this way under the plugin's default lane name
                        `teammates`.
    board-stranded      a card sits in todo/ready with no run that is still
                        alive. The dispatcher never picked it up, or its worker
                        died, and the column looks like a queue. All stranded
                        cards are one finding, not one page per card: nine
                        identical lines for one cause is how a page gets
                        ignored. A paused loop is not stranded — while
                        `hermes pause` writes `~/.hermes/ESTOP`, while the loop
                        carries `docs/qa/autonomy/KILL-SWITCH`, or while
                        `kanban.max_spawn: 0` holds the dispatcher, nothing is
                        supposed to move and the check says so by staying
                        quiet.
    board-done-unlanded a card closed citing work that is not on origin/main.
                        A commit can exist locally and never be pushed; a later
                        branch can delete a file another card added. `done` in
                        the board is a claim about the repository, and this is
                        the check that makes the claim mean it. Three states are
                        not claims: a card that a landed commit names by id
                        (the squash merge is the landing), a card whose
                        summary says `no code change` (it landed nothing), and a
                        card whose `merge=<sha>` is on main — a squash rewrites
                        the branch head, so citing the pre-squash head beside
                        the merge is provenance, not an unlanded claim.
    board-done-silent   a card closed with no result at all. The board then
                        cannot tell finished work from a give-up: both arrive as
                        a bare "completed" or "gave up" notice, and the next
                        reader has to re-derive the outcome from git.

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
ESTOP = Path.home() / ".hermes" / "ESTOP"
KILL_SWITCH = REPO / "docs" / "qa" / "autonomy" / "KILL-SWITCH"
CONFIG = Path.home() / ".hermes" / "config.yaml"
STRAND_SECONDS = 1800
UNLANDED_WINDOW_SECONDS = 3 * 24 * 3600
SILENT_WINDOW_SECONDS = 24 * 3600
TERMINAL = {"done", "archived"}
# The verdicts `commit_claims` returns for a commit whose work is on origin/main
# by some route: the merge itself, an identical subject, or an identical tree.
LANDED_VERDICTS = {"on-main", "landed-elsewhere", "landed-on-main-tree"}
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "board-health" / "cases.json"
CONTENT_CHECKED = "2026-12-11"
BUILD = "board-health/1"

BINDINGS = {
    "reads": {
        "cards": ("the board database's tasks and task_runs rows — varies with the "
                  "board: a card's status, assignee, age, result and cited commits "
                  "are the findings' only material"),
        "profiles": ("the profile directories under ~/.hermes/profiles — varies "
                     "with the host: an assignee is spawnable or it is a name the "
                     "board invented"),
        "limits": ("the kanban section of ~/.hermes/config.yaml — varies with the "
                   "operator's concurrency caps; a full queue is not a stranding"),
        "pause": ("the operator's pause switches — `~/.hermes/ESTOP` (hermes pause), "
                  "the loop's KILL-SWITCH file and `kanban.max_spawn: 0` — vary "
                  "with the operator's intent: nothing is stranded while the loop "
                  "is deliberately not moving"),
        "open_parents": ("the task_links rows joined to their parents' status — "
                         "varies with the graph; a card waiting on an unfinished "
                         "parent is a dependency queue doing its job"),
        "landed_ids": ("the card ids named in commit subjects on origin/main — "
                       "varies with the repository; a squash merge names its card"),
        "commits": ("each cited sha's existence, ancestry and subject against "
                    "origin/main — varies with the repository"),
    },
    "writes": ["name", "key", "detail"],
}


def replay(fixture: Path | None = None) -> int:
    """The findings against a hand-written case table, name by name.

    The table is authored in `testing/fixtures/board-health/cases.json` and its
    `source` says so; it is not dumped from this tool's output. Each case carries
    the evidence it asserts over and the findings a human expects, in order.
    """
    path = Path(fixture or FIXTURE)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"FAIL replay: {path}: {error}")
        return 1
    cases = document.get("cases") or []
    failures = 0
    for index, case in enumerate(cases, 1):
        evidence = _evidence_for_replay(case.get("evidence") or {})
        got = [f["name"] for f in find(evidence)]
        want = list(case.get("expected") or [])
        if got != want:
            failures += 1
            print(f"FAIL replay case {index} ({case.get('name', '?')}): "
                  f"expected {want}, got {got}")
    if failures:
        print(f"FAIL replay: {failures}/{len(cases)} case(s) disagree with "
              f"{document.get('source', path)}")
        return 1
    print(f"PASS replay: {len(cases)} hand-written cases, every finding name matches "
          f"({document.get('source', path)})")
    return 0


def _evidence_for_replay(raw: dict) -> dict:
    """A fixture's JSON evidence, with the sets the reader expects restored."""
    evidence = {
        "db_present": raw.get("db_present", True),
        "now": raw.get("now", 0.0),
        "profiles": set(raw.get("profiles") or ["default"]),
        "cards": list(raw.get("cards") or []),
        "commits": dict(raw.get("commits") or {}),
        "open_parents": dict(raw.get("open_parents") or {}),
        "limits": dict(raw.get("limits") or {}),
    }
    if "landed_ids" in raw:
        evidence["landed_ids"] = set(raw.get("landed_ids") or [])
    else:
        evidence["landed_ids"] = set()
    evidence["paused"] = dict(raw.get("paused") or {})
    return evidence


def check_bindings() -> int:
    """Every varying read must reach a finding by name.

    Seven flips, one per declared read: the assignee becomes a real profile, the
    card gets young or gets a live run, the queue fills, the parent stays open,
    the cited commit lands on main, the merge the card cites lands, the operator
    pauses the loop. A read whose movement changes no finding is decorative, and
    a BINDINGS entry that claims it would be worse than none.
    """
    base_card = {"id": "t_a", "status": "ready", "assignee": "default",
                 "created_at": 99_000.0, "run_status": None, "summary": ""}
    base = {"db_present": True, "now": 100_000.0, "profiles": {"default"},
            "cards": [dict(base_card)], "commits": {}, "open_parents": {},
            "limits": {}, "landed_ids": set()}

    def names(**over):
        evidence = dict(base, **over)
        return [f["name"] for f in find(evidence)]

    flips = {
        "cards (age)": (names(cards=[dict(base_card, created_at=90_000.0)]),
                        names(cards=[dict(base_card, created_at=99_500.0)])),
        "profiles": (
            names(cards=[dict(base_card, assignee="teammates", created_at=99_500.0)]),
            names(cards=[dict(base_card, assignee="teammates", created_at=99_500.0)],
                  profiles={"default", "teammates"})),
        "limits": (
            names(cards=[dict(base_card, created_at=90_000.0)]),
            names(cards=[dict(base_card, created_at=90_000.0),
                         {"id": "t_r1", "status": "running", "assignee": "default"}],
                  limits={"total": 1})),
        "open_parents": (names(cards=[dict(base_card, status="todo",
                                           created_at=90_000.0)]),
                         names(cards=[dict(base_card, status="todo",
                                           created_at=90_000.0)],
                               open_parents={"t_a": ["t_parent"]})),
        "commits": (
            names(cards=[dict(base_card, status="done", completed_at=99_000.0,
                              summary="landed as abc12345")],
                  commits={"abc12345": "local-only"}),
            names(cards=[dict(base_card, status="done", completed_at=99_000.0,
                              summary="landed as abc12345")],
                  commits={"abc12345": "on-main"})),
        "landed_ids": (
            names(cards=[dict(base_card, status="done", completed_at=99_000.0,
                              summary="head=abc12345")],
                  commits={"abc12345": "local-only"}),
            names(cards=[dict(base_card, status="done", completed_at=99_000.0,
                              summary="head=abc12345")],
                  commits={"abc12345": "local-only"}, landed_ids={"t_a"})),
        "pause": (
            names(cards=[dict(base_card, created_at=90_000.0)]),
            names(cards=[dict(base_card, created_at=90_000.0)],
                  paused={"paused": True, "because": "hermes pause (ESTOP)"})),
    }
    # The limits flip: a stranded card, then the same card behind a full queue.
    flips["limits"] = (
        names(cards=[dict(base_card, created_at=90_000.0)]),
        names(cards=[dict(base_card, created_at=90_000.0),
                     {"id": "t_r1", "status": "running", "assignee": "default"}],
              limits={"total": 1}))
    moved = [read for read, (before, after) in flips.items() if before != after]
    stuck = sorted(set(flips) - set(moved))
    if stuck:
        print(f"FAIL check-bindings: these reads changed nothing: {', '.join(stuck)}")
        return 1
    print(f"PASS check-bindings: {len(moved)} varying reads each moved the findings "
          f"by name ({', '.join(moved)}); {len(BINDINGS['writes'])} declared output fields")
    return 0


def header() -> int:
    """The provenance of this reader's answer, as a JSON document."""
    git = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%cI",
                          "--", "testing/board_health.py"],
                         capture_output=True, text=True)
    document = {
        "header": {
            "source": [str(BOARD_DB), str(PROFILES),
                       str(Path.home() / ".hermes" / "config.yaml"),
                       "git log origin/main --format=%s"],
            "build": BUILD,
            "generated_at": "input-derived; no clock read",
            "content_checked_at": CONTENT_CHECKED,
            "source_commit_date": git.stdout.strip() or "unrecorded",
            "bindings": BINDINGS,
        }
    }
    print(json.dumps(document, sort_keys=True, indent=2))
    return 0


def profiles_on_disk(root: Path = PROFILES) -> set[str]:
    """Every assignee the dispatcher can actually spawn.

    `default` is the profile this host always has; the rest are directories under
    the profiles root. `teammates` used to be accepted here as the teammate
    plugin's lane; the plugin is uninstalled and the crew seats are profiles now,
    so a card still assigned to it is a card nothing can spawn — the same
    finding as any invented name. `hermes kanban assignees` keeps listing it
    only because closed rows carry it.
    """
    found = {"default"}
    if root.is_dir():
        found |= {p.name for p in root.iterdir() if p.is_dir()}
    return found


def open_since(conn) -> dict:
    """When each card last entered an open column, by the board's own events.

    `created_at` is the wrong clock for stranding: a card opened hours ago and
    reclaimed, reopened or un-parked a minute ago has just come back to the
    queue, and reading its age from creation calls a fresh stall an old one.
    The transition events are the record of when it last needed a worker:
    `reclaimed` (a worker died and the card went back to ready), `promoted`,
    `unblocked`, `reopened`, `request_changes` and `review_reopened`.
    """
    entered: dict[str, float] = {}
    for task_id, kind, at in conn.execute(
            "select task_id, kind, created_at from task_events order by id"):
        if kind in {"reclaimed", "promoted", "unblocked", "reopened",
                    "request_changes", "review_reopened"}:
            entered[task_id] = float(at)
        elif kind in {"claimed", "review_requested", "completed", "blocked"}:
            entered.pop(task_id, None)
    return entered


def gather(db: Path, now: float) -> dict:
    """Read the board and the repository. No writes, no dispatch."""
    if not db.is_file():
        return {"db_present": False, "cards": [], "profiles": profiles_on_disk(),
                "paused": pause_state()}
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            """select t.id, t.title, t.status, t.assignee, t.created_at, t.completed_at,
                      (select max(r.id) from task_runs r where r.task_id = t.id) as run_id,
                      (select r.status from task_runs r where r.task_id = t.id
                        order by r.id desc limit 1) as run_status,
                      (select r.summary from task_runs r where r.task_id = t.id
                        order by r.id desc limit 1) as summary,
                      t.result
                 from tasks t""").fetchall()
        since = open_since(conn)
        parents = open_parents(conn)
    finally:
        conn.close()
    cards = [{"id": r[0], "title": r[1], "status": r[2], "assignee": r[3],
              "created_at": r[4], "completed_at": r[5], "run_id": r[6],
              "run_status": r[7], "summary": r[8] or "", "result": r[9] or ""}
             for r in rows]
    for card in cards:
        card["open_since"] = max(float(card.get("created_at") or 0.0),
                                 since.get(card["id"], 0.0))
    return {"db_present": True, "cards": cards, "profiles": profiles_on_disk(),
            "now": now, "commits": commit_claims(cards),
            "open_parents": parents,
            "limits": dispatch_limits(), "paused": pause_state()}


def pause_state(config: Path | None = None, estop: Path | None = None,
                kill_switch: Path | None = None) -> dict:
    """Why the loop is not supposed to be moving, if it is not.

    Three switches, each an operator's deliberate act, and each one makes a card
    sitting in `ready` the intended state rather than a lie: `hermes pause`
    writes `~/.hermes/ESTOP` and the dispatcher spawns nothing new, the loop's
    own KILL-SWITCH stops the queue watchdog before its dispatch pass, and
    `kanban.max_spawn: 0` is the same pause expressed as config. First one found
    wins and its name is the reason, so a wart in one switch cannot hide another.
    """
    for path, why in ((estop or ESTOP, "hermes pause (ESTOP)"),
                      (kill_switch or KILL_SWITCH, "the loop's KILL-SWITCH")):
        try:
            if path.exists():
                return {"paused": True, "because": why}
        except OSError:
            continue
    if dispatch_limits(config).get("spawn") == 0:
        return {"paused": True, "because": "kanban.max_spawn: 0"}
    return {"paused": False, "because": ""}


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
                elif key == "max_spawn":
                    limits["spawn"] = int(value.strip())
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


def main_trees() -> set[str]:
    """Every tree commit reachable from origin/main.

    A squash or a merge rewrites the branch commit, so the hash never survives to
    main; the tree does. Content identical to something main carries has landed
    whatever its commit hash says.
    """
    out = subprocess.run(["git", "-C", str(REPO), "log", "origin/main", "--format=%T"],
                         capture_output=True, text=True).stdout
    return set(out.split())


def commit_claims(cards: list[dict]) -> dict[str, str]:
    """Map each sha a summary cites to 'on-main', 'landed-elsewhere',
    'landed-on-main-tree' or 'local-only'.

    This repo squash-merges, so a branch commit is never an ancestor of main even
    when its work landed. Exact subject equality against main's history is one
    way to see "squashed in"; tree equality is the other, and the only one that
    catches a merge that kept the gated head's tree byte-for-byte. Merge commits
    are skipped because a sync merge says nothing about where the work went.

    Residual: a local revert whose tree matches an older main tree reads as
    landed, though the work it reverts is gone at main's head.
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
    trees = None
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
        if subject and subject in main_subjects:
            verdict[sha] = "landed-elsewhere"
            continue
        tree = subprocess.run(["git", "-C", str(REPO), "rev-parse", sha + "^{tree}"],
                              capture_output=True, text=True).stdout.strip()
        if trees is None:
            trees = main_trees()
        verdict[sha] = "landed-on-main-tree" if tree and tree in trees else "local-only"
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
    # One finding per cause, not per card. Nine stranded cards are nine lines of
    # the same sentence, and a page nobody reads is a page that did not work.
    stranding: list[dict] = []
    paused = bool((evidence.get("paused") or {}).get("paused"))
    done_findings: list[dict] = []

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
                age = now - float(card.get("open_since") or card.get("created_at") or now)
                if age > STRAND_SECONDS:
                    stranding.append({"id": card["id"], "status": status, "age": age})

        if status == "done" and card.get("completed_at"):
            summary = card.get("summary") or ""
            result = card.get("result") or ""
            if not (summary.strip() or result.strip()) and \
                    now - float(card["completed_at"]) <= SILENT_WINDOW_SECONDS:
                done_findings.append({
                    "name": "board-done-silent", "key": f"board-done-silent|{card['id']}",
                    "detail": f"{card['id']} closed {int((now - float(card['completed_at'])) / 60)} min "
                              f"ago with no result; a silent close reads exactly like a give-up in the "
                              f"notification stream"})
            if card["id"] in landed_ids:
                continue  # a commit on main names this card: the squash merge is the landing
            if re.search(r"\bno code change\b", summary, re.IGNORECASE):
                continue  # a card that landed nothing makes no landing claim
            age = now - float(card["completed_at"])
            if age > UNLANDED_WINDOW_SECONDS:
                continue
            # A squash merge rewrites the branch head, so a completion that cites
            # `merge=<sha>` beside the pre-squash `head=` is telling provenance,
            # not doubting the landing. If the merge is on main the card is on
            # main, and the head that became it is history: read the claim, not
            # every sha in the prose.
            landed = {sha for sha, verdict in commits.items() if verdict in LANDED_VERDICTS}
            if landed & landing_shas(summary):
                continue
            local_only = sorted(sha for sha, verdict in commits.items()
                                if verdict == "local-only" and sha in summary)
            if local_only:
                found_names = ", ".join(local_only)
                done_findings.append({
                    "name": "board-done-unlanded", "key": f"board-done-unlanded|{card['id']}",
                    "detail": f"{card['id']} closed citing {found_names}, which "
                              f"{'exist' if len(local_only) > 1 else 'exists'} locally but "
                              f"{'are' if len(local_only) > 1 else 'is'} not on origin/main"})
    # Fixed order: an assignee the host cannot spawn, then the one stranding
    # finding, then the closed-card findings. A pause silences the stranding and
    # nothing else: a paused loop still cannot close a card on work that never
    # reached main.
    if stranding and not paused:
        found.append(stranded_finding(stranding))
    return found + done_findings


def landing_shas(summary: str) -> set[str]:
    """The shas a summary names as the landing: merged, squashed or landed.

    A completion reads `merge=<sha>`, "merged by the owner as squash commit
    <sha>", "landed as <sha>". Those are claims about `origin/main`. A sha
    introduced as `head=<sha>`, "base <sha>" or "pre-squash" is provenance: a
    squash rewrites the branch head, so its absence from main is expected and
    must not read as an unlanded claim. The gap between the word and the sha is
    capped and may not cross sentence punctuation, so "merged it; see abc12345"
    is not a landing claim for abc12345.

    Residual: a completion that cites an earlier, landed merge as context beside
    its own head that never landed reads as landed. The rule cannot tell a card's
    own merge from one it merely references. The alternative — paging on every
    sha in the prose — is the false positive that made the alert untrustworthy,
    and a card that says "this card's own head is still local" is rare enough to
    read as the claim it is not.
    """
    claims: set[str] = set()
    for word in (r"merge\w*", r"squash\w*(?:\s+commit)?",
                 r"landed\s+(?:as|in)", r"fast-forwarded\s+to"):
        claims |= set(re.findall(rf"\b(?:{word})\b[^.;()\n]{{0,40}}?\b([0-9a-f]{{8,40}})\b",
                                 summary or "", re.IGNORECASE))
    return claims


def stranded_finding(stranding: list[dict]) -> dict:
    """Every stranded card in one finding, oldest first, with a stable key.

    The key is the condition, not the card set: a board that stays stuck must not
    re-page on every tick because a card was added to it, and the cooldown in
    `loop_watchdog` is what decides when a lasting stall speaks again.
    """
    ordered = sorted(stranding, key=lambda item: item["age"], reverse=True)
    oldest, newest = ordered[0]["age"] / 60, ordered[-1]["age"] / 60
    columns = "/".join(sorted({item["status"] for item in ordered}))
    shown = ", ".join(f"{item['id']} ({item['age'] / 60:.0f} min)" for item in ordered[:5])
    more = f", +{len(ordered) - 5} more" if len(ordered) > 5 else ""
    span = f"{oldest:.0f}" if len(ordered) == 1 else f"{newest:.0f}–{oldest:.0f}"
    return {
        "name": "board-stranded", "key": "board-stranded",
        "detail": f"{len(ordered)} card(s) have sat in {columns} with no live run for "
                  f"{span} min: {shown}{more}"}


def self_test() -> int:
    failures = 0
    checks = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures, checks
        checks += 1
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
    check("stranded cards are one finding that counts them",
          [f["detail"] for f in find(dict(base, cards=[
              {"id": "t_b", "status": "ready", "assignee": "default",
               "created_at": 90_000.0, "run_status": None},
              {"id": "t_c", "status": "ready", "assignee": "default",
               "created_at": 95_000.0, "run_status": None},
              {"id": "t_d", "status": "todo", "assignee": "default",
               "created_at": 93_000.0, "run_status": None}]))][0].startswith(
              "3 card(s) have sat in ready/todo with no live run"))
    check("one stranding page, not one per card",
          [f["name"] for f in find(dict(base, cards=[
              {"id": "t_b", "status": "ready", "assignee": "default",
               "created_at": 90_000.0, "run_status": None},
              {"id": "t_c", "status": "ready", "assignee": "default",
               "created_at": 95_000.0, "run_status": None}]))] == ["board-stranded"])
    check("the stranding finding's key is the condition, so a new card does not re-page",
          find(dict(base, cards=[
              {"id": "t_b", "status": "ready", "assignee": "default",
               "created_at": 90_000.0, "run_status": None}]))[0]["key"] == "board-stranded")
    check("a paused loop does not page about stranding",
          run([{"id": "t_b", "status": "ready", "assignee": "default",
                "created_at": 90_000.0, "run_status": None}],
              paused={"paused": True, "because": "hermes pause (ESTOP)"}) == [])
    check("a paused loop still names a close citing unlanded work",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "landed as abc12345 on main"}],
              commits={"abc12345": "local-only"},
              paused={"paused": True, "because": "kanban.max_spawn: 0"}) == ["board-done-unlanded"])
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
    check("a reclaimed card's clock starts when it came back, not when it was created",
          run([{"id": "t_b", "status": "ready", "assignee": "default",
                "created_at": 1.0, "open_since": 99_500.0, "run_status": None}]) == [])
    check("a card that came back a while ago is stranded again",
          run([{"id": "t_b", "status": "ready", "assignee": "default",
                "created_at": 1.0, "open_since": 90_000.0, "run_status": None}])
          == ["board-stranded"])
    check("a done card citing a local-only commit is named",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "landed as abc12345 on main"}],
              commits={"abc12345": "local-only"}) == ["board-done-unlanded"])
    check("a done card citing a landed commit is silent",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "landed as abc12345 on main"}],
              commits={"abc12345": "on-main"}) == [])
    check("a done card citing a head whose tree landed keeps quiet",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "head=abc12345, tree identical to the merge on main"}],
              commits={"abc12345": "landed-on-main-tree"}) == [])
    check("a done card named by a commit on main is silent even when it cites its branch head",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "head=abc12345 merge=def67890"}],
              commits={"abc12345": "local-only"}, landed_ids={"t_c"}) == [])
    check("a card citing a pre-squash head beside the merge that landed is quiet",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "merged by the owner as squash f09f406e on origin/main "
                           "(the PR branch head 62a0061c was the pre-squash sha)"}],
              commits={"62a0061c": "local-only", "f09f406e": "on-main"}) == [])
    mixed = find(dict(base, cards=[
        {"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
         "summary": "head=abc12345 merge=def67890"}],
        commits={"abc12345": "local-only", "def67890": "local-only"}))
    check("a card citing a pre-squash head and a merge that did not land is named, once",
          [f["name"] for f in mixed] == ["board-done-unlanded"]
          and mixed[0]["key"] == "board-done-unlanded|t_c"
          and "abc12345, def67890" in mixed[0]["detail"], str(mixed))
    check("only `merge=` counts as the landing claim, not every sha in the prose",
          landing_shas("head=abc12345 merge=def67890") == {"def67890"}
          and landing_shas("merging the PR") == set()
          and landing_shas("merge: f09f406e") == {"f09f406e"})

    check("a done card that declares no code change makes no landing claim",
          run([{"id": "t_c", "status": "done", "assignee": "default", "completed_at": 99_000.0,
                "summary": "Closed as superseded, no code change; def67890 removed the row"}],
              commits={"def67890": "local-only"}) == [])
    check("a done card outside the window is not re-litigated",
          run([{"id": "t_c", "status": "done", "assignee": "default",
                "completed_at": -300_000.0, "summary": "abc12345"}],
              commits={"abc12345": "local-only"}) == [])
    check("a done card that closed with no result is named",
          run([{"id": "t_c", "status": "done", "assignee": "default",
                "completed_at": 99_000.0, "summary": "", "result": ""}]) == ["board-done-silent"])
    check("a done card whose result is on the task but not the run is silent",
          run([{"id": "t_c", "status": "done", "assignee": "default",
                "completed_at": 99_000.0, "summary": "", "result": "landed as abc12345"}]) == [])
    check("a silent close is named even when main names the card",
          run([{"id": "t_c", "status": "done", "assignee": "default",
                "completed_at": 99_000.0, "summary": "", "result": ""}],
              landed_ids={"t_c"}) == ["board-done-silent"])
    check("a silent close older than a day is not re-litigated",
          run([{"id": "t_c", "status": "done", "assignee": "default",
                "completed_at": -200_000.0, "summary": "", "result": ""}]) == [])
    check("an absent database is named, not assumed empty",
          find({"db_present": False})[0]["name"] == "board-unreadable")

    # The pause reader, against real files: the three operator switches each say
    # "not moving on purpose", and an untouched host says nothing.
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        estop, kill, cfg = root / "ESTOP", root / "KILL-SWITCH", root / "config.yaml"
        check("no pause file and no max_spawn cap is not paused",
              pause_state(cfg, estop, kill) == {"paused": False, "because": ""})
        estop.write_text("", encoding="utf-8")
        check("hermes pause (ESTOP) pauses the board",
              pause_state(cfg, estop, kill)["because"] == "hermes pause (ESTOP)")
        estop.unlink()
        kill.write_text("", encoding="utf-8")
        check("the loop's KILL-SWITCH pauses the board",
              pause_state(cfg, estop, kill)["because"] == "the loop's KILL-SWITCH")
        kill.unlink()
        cfg.write_text("kanban:\n  max_spawn: 0\n  max_in_progress: 2\n", encoding="utf-8")
        check("kanban.max_spawn: 0 pauses the dispatcher",
              pause_state(cfg, estop, kill) == {"paused": True, "because": "kanban.max_spawn: 0"})
        cfg.write_text("kanban:\n  max_spawn: 1\n", encoding="utf-8")
        check("a spawn cap above zero is not a pause",
              pause_state(cfg, estop, kill)["paused"] is False)
        cfg.write_text("kanban:\n  max_spawn: zero\n", encoding="utf-8")
        check("an unparsable cap keeps the finding rather than inventing a pause",
              pause_state(cfg, estop, kill)["paused"] is False)

    if failures:
        print(f"FAIL - {failures} of {checks} self-test checks failed")
        return 1
    print(f"PASS - {checks}/{checks} checks: clean board silent, all four lies named, "
          f"and the near-misses stay quiet: real profile, live run, young card, "
          f"dependency-gated card, full queue, landed commit, card named on main, "
          f"pre-squash head beside a landed merge, declared no code change, "
          f"out-of-window card, absent database, paused loop")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="the four ways the board lies about itself")
    parser.add_argument("--db", default=str(BOARD_DB))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", nargs="?", metavar="CASES",
                        const=str(FIXTURE), default=None,
                        help="the findings against a hand-written case table "
                             "(default: the fixture's cases.json)")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove every declared read reaches a finding by name")
    parser.add_argument("--header", action="store_true",
                        help="print this reader's provenance as JSON")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        return header()
    import time
    findings = find(gather(Path(args.db), time.time()))
    if args.json:
        print(json.dumps(findings, indent=1, sort_keys=True))
    else:
        for f in findings:
            print(f"{f['name']}: {f['detail']}")
        if not findings:
            print("PASS - no card names a phantom assignee, strands in a queue, "
                  "claims unlanded work, or closes without a word")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
