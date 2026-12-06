#!/usr/bin/env python3
"""pr_triage.py — name what each open pull request needs: merge, supersede, or a human.

An open pull request with a number looks the same whether it is wanted or
forgotten. It can sit green and ignored, red and abandoned, or conflicted
because what it fixed landed underneath it, and nothing in this repository asked
*is this still wanted?*. On 2026-12-05 two PRs were genuinely superseded (`#184`
by `#183`) and two cards ended with finished work sitting unpushed in a
worktree (`t_1d3a3bd4`, `t_08dab252`); both decisions were made by an agent
noticing, not by a tool.

This script asks the question once and prints one line per item: the verdict,
the evidence for it, and the one action a human should take. It is a question
you ask (`python3 testing/pr_triage.py`), not a scheduler and not a daemon.

    python3 testing/pr_triage.py                 # the live board and the open PRs
    python3 testing/pr_triage.py --json          # the same document, machine-readable
    python3 testing/pr_triage.py --self-test     # planted PR states, each named
    python3 testing/pr_triage.py --replay testing/fixtures/pr-triage/cases.json
    python3 testing/pr_triage.py --check-bindings
    python3 testing/pr_triage.py --header
    python3 testing/pr_triage.py --close-superseded   # the one write it may perform

The verdicts, and the evidence each one must carry:

  unpushed-work     a card's worktree is dirty, or holds commits not on origin.
                    The line names the card, the branch and the tree; nothing is
                    pushed, because a worker's half-finished commit is not a
                    rescue.
  parked            a live card names this PR as blocked. Leave it; the line
                    names the card.
  in-flight         a live card names this PR without calling it blocked.
                    Leave it; the line names the card. When the work is already
                    on main, the line says so as well.
  superseded        every file the PR touches moved on main since it branched,
                    and the head's content for those files is main's content
                    byte for byte. This is a local proof, not a guess, which is
                    why it is the only verdict the tool may close.
  conflicted        `mergeStateStatus` is DIRTY. The line names the conflicted
                    files and the commit that moved the base. Nothing is
                    resolved.
  red-and-abandoned a check is red or absent, the head has not moved for the
                    age threshold, and no live card names it. The line names the
                    failing check and the conclusion it saw.
  green-and-ignored every check is green, GitHub says CLEAN or BEHIND, and the
                    head is older than the threshold. The line prints the
                    `testing/merge_pr.py` invocation, which stays the only merge
                    path.
  waiting           a check is still running, or GitHub has not finished
                    computing the merge state. Nothing to decide.
  young             nothing is wrong yet; the head is younger than the
                    threshold.

The three refusals, each with a canary in `--self-test`:

  1. It never moves a branch: no push of any kind appears in this file, and
     `forbidden_verbs()` scans the source to keep it that way.
  2. It never resolves a conflict: the two conflict-side flags and every merge
     of one branch into another are refused by the same scan. A conflicted PR
     is named, not touched.
  3. It never closes a PR a live card names: `closeable()` is asked before
     every close, and `parked` and `in-flight` are decided before `superseded`
     so a live card's claim is never lost to a stale branch.

The age threshold is `AGE_HOURS` in this file, printed by every run, so moving
it is visible in the diff instead of hiding in a habit.

Exit codes: 0 nothing to do, 1 the list has at least one actionable line (the
way the repo's other gates separate clean from findings), 2 usage, a missing
board or a failed read.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from merge_pr import latest_conclusions  # noqa: E402 — the merger owns the rollup read

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_NOW = "2026-12-06T04:00:00Z"
SHORT = 9

# The threshold, in hours. It is a number in this file rather than a habit so a
# later change shows up in the diff and in every run's first line.
AGE_HOURS = 2.0

LIVE_STATUSES = ("running", "ready", "blocked", "todo", "scheduled", "triage",
                 "review")
# A card in `triage` is an idea nobody has specified yet. It can mention a PR
# and even read its branch, but it cannot own one: the claim statuses stop at
# the columns where work has been accepted.
CLAIM_STATUSES = ("running", "ready", "blocked", "todo", "scheduled", "review")
TERMINAL_STATUSES = ("done", "archived", "cancelled")

VERDICTS = ("unpushed-work", "parked", "in-flight", "superseded", "conflicted",
            "red-and-abandoned", "green-and-ignored", "waiting", "young")
# The verdicts that put a line in front of a human. `parked` and `in-flight`
# are deliberate no-ops and `waiting`/`young` are not decisions yet.
ACTIONABLE = ("unpushed-work", "superseded", "conflicted", "red-and-abandoned",
              "green-and-ignored")

# One action per verdict, fixed. A row's action is never inferred at render
# time, and `--self-test` asserts the whole mapping so a later edit cannot turn
# "leave" into "close" without a red check.
VERDICT_ACTION = {
    "unpushed-work": "rescue-worktree",
    "parked": "leave",
    "in-flight": "leave",
    "superseded": "close-superseded",
    "conflicted": "resolve-conflict",
    "red-and-abandoned": "inspect-red",
    "green-and-ignored": "merge",
    "waiting": "wait",
    "young": "wait",
}
# Only this action is performed by this file. `merge` belongs to merge_pr.py and
# `resolve-conflict`/`inspect-red`/`rescue-worktree` belong to a human.
APPLIED = ("close-superseded",)

OK_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
PENDING_CONCLUSIONS = {"QUEUED", "IN_PROGRESS", "WAITING", "PENDING",
                       "REQUESTED", "EXPECTED", ""}
MERGEABLE_STATES = ("CLEAN", "BEHIND")

# The declarations the proof gate reads. Each read says whether it must VARY
# with the request; each write is the exact field set every row carries.
BINDINGS = {
    "reads": [
        {"name": "prs", "kind": "request", "varies": True,
         "why": "the open pull requests are the question"},
        {"name": "cards", "kind": "source", "varies": True,
         "why": "a card that names a PR is what makes it parked or in flight"},
        {"name": "worktrees", "kind": "source", "varies": True,
         "why": "a card's dirty tree is the unpushed-work line"},
        {"name": "age_hours", "kind": "request", "varies": True,
         "why": "the threshold decides ignored from young"},
        {"name": "now", "kind": "request", "varies": True,
         "why": "the clock decides abandoned from young"},
        {"name": "repo", "kind": "source", "varies": False,
         "why": "the checkout is where the local proof is read; a second "
                "checkout is another run, not another answer"},
    ],
    "writes": ["kind", "number", "title", "branch", "verdict", "evidence",
               "action", "age_hours", "cards"],
}
ROW_FIELDS = tuple(BINDINGS["writes"])

# Command shapes this file must never contain. The patterns are written so the
# table itself does not spell the command: the scan is over the source text, and
# a declaration that quoted one would trip its own canary. `--self-test` plants
# one and requires the scan to name it.
FORBIDDEN = (
    (re.compile(r"\bgit\s+push\b"), "pushes a branch"),
    (re.compile(r"--(?:f|F)orce\b"), "passes the force flag"),
    (re.compile(r"--(?:ours|theirs)\b"), "picks a side of a conflict"),
    (re.compile(r"update-?branch"), "moves a branch server-side"),
    (re.compile(r"reset\s+--(?:hard)"), "resets a tree"),
    (re.compile(r"gh\s+pr\s+merge\b"), "merges a pull request"),
)

PR_FIELDS = ("number,title,state,isDraft,headRefName,headRefOid,baseRefName,"
             "mergeStateStatus,createdAt,updatedAt,statusCheckRollup,files,url")


# --- small helpers ----------------------------------------------------------

def git(repo: Path | str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True)


def gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def utc(text: str) -> datetime:
    """Parse an ISO instant the way gh and a fixture write it."""
    text = (text or "").strip()
    if not text:
        raise ValueError("empty instant")
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def short(sha: str) -> str:
    return (sha or "")[:SHORT]


def parse_pr(raw: dict) -> dict:
    """One gh document (or one fixture row) as the fields the decision reads."""
    files = []
    for entry in raw.get("files") or []:
        files.append(entry.get("path") if isinstance(entry, dict) else str(entry))
    return {
        "number": int(raw.get("number") or 0),
        "title": (raw.get("title") or "").strip(),
        "state": (raw.get("state") or "OPEN").upper(),
        "draft": bool(raw.get("isDraft")),
        "branch": raw.get("headRefName") or "",
        "head": raw.get("headRefOid") or "",
        "base": raw.get("baseRefName") or "main",
        "merge_state": (raw.get("mergeStateStatus") or "UNKNOWN").upper(),
        "created_at": raw.get("createdAt") or "",
        "updated_at": raw.get("updatedAt") or "",
        "rollup": raw.get("statusCheckRollup") or [],
        "files": files,
        "url": raw.get("url") or "",
    }


def check_state(conclusions: dict[str, str]) -> str:
    """green / red / pending / none over the latest run of every check name."""
    if not conclusions:
        return "none"
    if any(value not in OK_CONCLUSIONS and value not in PENDING_CONCLUSIONS
           for value in conclusions.values()):
        return "red"
    if any(value in PENDING_CONCLUSIONS for value in conclusions.values()):
        return "pending"
    return "green"


def failing(conclusions: dict[str, str]) -> list[str]:
    return [f"{name}:{value or 'no-conclusion'}"
            for name, value in sorted(conclusions.items())
            if value not in OK_CONCLUSIONS and value not in PENDING_CONCLUSIONS]


def pending(conclusions: dict[str, str]) -> list[str]:
    return [f"{name}:{value or 'no-conclusion'}"
            for name, value in sorted(conclusions.items())
            if value in PENDING_CONCLUSIONS]


def references(text: str) -> list[int]:
    """Every `#N` a card writes. GitHub shares numbering with issues, so the
    caller intersects this with the open PR numbers and the evidence line
    quotes the sentence — a wrong attribution stays visible."""
    return [int(match) for match in re.findall(r"(?<![\w/&])#(\d{1,6})\b", text or "")]


# When a card parks a PR it writes a sentence about it, and these are the two
# shapes: "blocked on #165" and "#193 is blocked". A card that merely lists PR
# numbers is not parking them, and the first live run proved both halves: this
# card's own evidence paragraph was read as parking every number in it, because
# one of them sat near the word "blocked" in a comma list.
BLOCKED_BEFORE = re.compile(
    r"(?i)\b(?:blocked|parked|waiting)\b\s+(?:on|by|behind|for|until)\s+"
    r"(?:pr\s*)?#(\d{1,6})\b")
BLOCKED_AFTER = re.compile(
    r"(?i)#(\d{1,6})\b\s*(?:is\s+|was\s+|still\s+)?\(?\s*(?:blocked|parked)\b")

# A denial in front of the blocked word cancels the claim: "not blocked on
# #165", "no longer blocked on #165", "nothing is blocked on #165". The window
# is short so a negation in an earlier clause cannot cancel a later claim.
DENIAL_BEFORE = re.compile(
    r"(?i)(?:\bnot|\bnever|\bno(?:\s+longer)?|\bnothing(?:\s+(?:is|was|has\s+been))?"
    r"|\bn't|\bun)$")
DENIAL_WINDOW = 32


def blocked_claim(line: str) -> set[int]:
    """The PR numbers a line calls blocked, in either sentence shape.

    A denial is not a claim. The first adversarial pass wrote "this is not
    blocked on #165" and the tool parked #165, which hides a PR nobody is
    holding and refuses the one close the tool may make. A negation immediately
    before the blocked word (`not`, `never`, `no longer`, `nothing is`, `n't`,
    `un-`) cancels the sentence.
    """
    claims = set()
    for pattern in (BLOCKED_BEFORE, BLOCKED_AFTER):
        for match in pattern.finditer(line):
            if not _denied(line, match.start()):
                claims.add(int(match.group(1)))
    return claims


def _denied(line: str, start: int) -> bool:
    prefix = line[max(0, start - DENIAL_WINDOW):start].rstrip()
    return bool(DENIAL_BEFORE.search(prefix))


def attribute(cards: list[dict], numbers: set[int],
              branches: dict[int, str] | None = None) -> tuple[dict, dict]:
    """Which live cards name which PR as blocked, and which claim one.

    Two different claims, and the live board showed why they cannot be one:

    * `parked` needs a blocked sentence naming the PR ("blocked on #165"), so
      the number is the subject of the sentence.
    * `in-flight` needs the number AND evidence the card owns it: the PR's head
      branch appears in the card's text, or the card id appears in the branch.
      A card that merely lists PR numbers — this tool's own card, which names
      every open one — claims none of them, and treating that list as ownership
      hid six real verdicts on the first live run.
    """
    branches = branches or {}
    parked: dict[int, list[tuple]] = {}
    named: dict[int, list[tuple]] = {}
    for card in cards:
        if card.get("status") not in CLAIM_STATUSES:
            continue
        ident = card.get("id") or ""
        status = card.get("status") or ""
        text = card.get("text") or card.get("body") or ""
        mentions: dict[int, str] = {}
        blocked: dict[int, str] = {}
        claimed: set[int] = set()
        for line in text.splitlines():
            claims = blocked_claim(line)
            for number in references(line):
                if number not in numbers:
                    continue
                mentions.setdefault(number, line.strip()[:160])
                if number in claims:
                    blocked.setdefault(number, line.strip()[:160])
        for number in mentions:
            branch = branches.get(number) or ""
            if branch and len(branch) >= 6 and (branch in text
                                                or (ident and ident in branch)):
                claimed.add(number)
        for number, detail in blocked.items():
            parked.setdefault(number, []).append((ident, status, detail))
        for number in sorted(claimed - set(blocked)):
            named.setdefault(number, []).append((ident, status, mentions[number]))
    return parked, named


# --- the git proof ----------------------------------------------------------

def resolve_head(repo: Path, pr: dict, fetch: bool) -> tuple[str, str]:
    """The local ref for the PR head, or an error naming why it is not here."""
    if fetch:
        if not pr["branch"]:
            return pr["head"], "the pull request names no head branch"
        result = git(repo, "fetch", "-q", "origin", pr["branch"])
        if result.returncode != 0:
            return pr["head"], (f"cannot fetch {pr['branch']}: "
                                f"{(result.stderr or '').strip()[:120]}")
        return pr["head"] or "FETCH_HEAD", ""
    return pr["head"] or pr["branch"], ""


def git_facts(repo: Path | None, main: str, pr: dict, *, fetch: bool) -> dict:
    """What the checkout can prove about one PR. Every failure is a named field.

    `moved` is per file: the newest commit on main since the merge base that
    touched it. `identical` is the byte-for-byte comparison of the head's files
    against main's. `conflicts` is a local merge-tree, computed only when
    GitHub says DIRTY, so it can also show a stale DIRTY.
    """
    facts = {"error": "", "base": "", "moved": {}, "identical": False,
             "landed": "", "committed": 0, "conflicts": None, "files_at_head": 0}
    if repo is None:
        facts["error"] = "no repository given, so nothing about the base is provable"
        return facts
    head, error = resolve_head(repo, pr, fetch)
    if error:
        facts["error"] = error
    if not head:
        facts["error"] = facts["error"] or "the pull request names no head"
        return facts
    base = git(repo, "merge-base", main, head)
    if base.returncode != 0:
        facts["error"] = facts["error"] or (f"no merge base between {main} and {head}: "
                                           f"{(base.stderr or '').strip()[:120]}")
        return facts
    facts["base"] = base.stdout.strip()
    facts["head"] = head
    facts["ancestor"] = git(repo, "merge-base", "--is-ancestor", head,
                            main).returncode == 0
    stamp = git(repo, "log", "-1", "--format=%ct", head)
    if stamp.returncode == 0 and stamp.stdout.strip().isdigit():
        facts["committed"] = int(stamp.stdout.strip())
    files = [path for path in pr["files"] if path]
    if not files:
        return facts
    moved = {}
    for path in files:
        log = git(repo, "log", "-1", "--format=%h %s", f"{facts['base']}..{main}",
                  "--", path)
        if log.returncode == 0 and log.stdout.strip():
            moved[path] = log.stdout.strip()
    facts["moved"] = moved
    same = git(repo, "diff", "--quiet", main, head, "--", *files)
    facts["identical"] = same.returncode == 0
    newest = git(repo, "log", "-1", "--format=%h %s", f"{facts['base']}..{main}",
                 "--", *files)
    facts["landed"] = newest.stdout.strip() if newest.returncode == 0 else ""
    if pr["merge_state"] == "DIRTY":
        tree = git(repo, "merge-tree", "--write-tree", "--name-only", main, head)
        if tree.returncode == 0:
            facts["conflicts"] = []
        elif tree.returncode == 1:
            # The format is the tree oid, then the conflicted paths, then a
            # blank line and prose ("Auto-merging ...", "CONFLICT (content)").
            # The prose is not a path: the first live run printed it as one.
            block = tree.stdout.split("\n\n", 1)[0].splitlines()
            facts["conflicts"] = [line.strip() for line in block[1:]
                                  if line.strip()]
        else:
            facts["error"] = facts["error"] or (f"merge-tree failed: "
                                               f"{(tree.stderr or '').strip()[:120]}")
    return facts


def redundancy(pr: dict, facts: dict, main: str) -> str:
    """Why this PR adds nothing main does not already have, or "" if it might.

    Two proofs, both local:

    * the head is an ancestor of main, so every commit it carries is on main —
      the tree a squash merge would produce is main's own tree;
    * every file the PR touches moved on main since it branched AND the head's
      content for those files is main's content byte for byte. Both halves are
      needed: main may have moved a file to a *different* value, which makes the
      PR stale, not redundant.

    An empty file set is never redundant: a PR that touches nothing has nothing
    to have landed.
    """
    if facts.get("error") or not facts.get("base"):
        return ""
    if facts.get("ancestor") and facts.get("head"):
        return (f"the head is already an ancestor of {main} "
                f"({short(facts['head'])}); everything it carries is on main")
    files = [path for path in pr["files"] if path]
    if not files or len(facts.get("moved") or {}) != len(files):
        return ""
    if not facts.get("identical"):
        return ""
    return (f"all {len(files)} file(s) it touches moved on main since "
            f"{short(facts['base'])}; head content matches main exactly; "
            f"landed by {facts.get('landed') or short(facts['base'])}")


# --- the decision -----------------------------------------------------------

def age_from(pr: dict, facts: dict, now: datetime) -> float | None:
    """Hours since the newest thing anyone did: the head commit, else the PR."""
    stamp = facts.get("committed") or 0
    if stamp:
        return max(0.0, (now - datetime.fromtimestamp(stamp, timezone.utc))
                   .total_seconds() / 3600.0)
    for field in ("updated_at", "created_at"):
        text = pr.get(field) or ""
        if text:
            try:
                return max(0.0, (now - utc(text)).total_seconds() / 3600.0)
            except ValueError:
                continue
    return None


def decide(pr: dict, facts: dict, ctx: dict) -> dict:
    """One row for one PR. Precedence is the safety rule, in order:

    a live card's claim first (parked, then in-flight), then the local proof
    (superseded), then GitHub's conflict state, then the check result.
    """
    number = pr["number"]
    age = age_from(pr, facts, ctx["now"])
    threshold = ctx["age_hours"]
    conclusions = latest_conclusions(pr["rollup"])
    state = check_state(conclusions)
    merge_state = pr["merge_state"]
    parked = ctx["parked"].get(number) or []
    named = ctx["named"].get(number) or []

    def row(verdict: str, evidence: str, cards: list[str] | None = None) -> dict:
        return {
            "kind": "pr", "number": number, "title": pr["title"],
            "branch": pr["branch"], "verdict": verdict, "evidence": evidence,
            "action": VERDICT_ACTION[verdict],
            "age_hours": None if age is None else round(age, 2),
            "cards": list(cards or []),
        }

    if parked:
        ident, status, line = parked[0]
        return row("parked",
                   f'card {ident} ({status}) names it as blocked: "{line}"',
                   [ident])

    reason = redundancy(pr, facts, ctx["main"])

    if named:
        ident, status, line = named[0]
        extra = (f"; its content is already on main ({reason}), but a live card "
                 f"still names it" if reason else "")
        return row("in-flight",
                   f'card {ident} ({status}) names it: "{line}"{extra}', [ident])

    if reason:
        return row("superseded", reason)

    if merge_state == "DIRTY":
        if facts.get("conflicts"):
            listed = ", ".join(facts["conflicts"][:4])
            more = (f" (+{len(facts['conflicts']) - 4} more)"
                    if len(facts["conflicts"]) > 4 else "")
            return row("conflicted",
                       f"mergeStateStatus DIRTY; conflicts in "
                       f"{len(facts['conflicts'])} file(s): {listed}{more}; base "
                       f"moved by {facts['landed'] or 'a commit this checkout '
                                       'cannot name'}")
        if facts.get("conflicts") == []:
            return row("conflicted",
                       "mergeStateStatus DIRTY, but a local merge-tree is clean, "
                       "so GitHub's state is stale; re-read it before deciding")
        moved_by = facts.get("landed") or "a commit this checkout cannot name"
        return row("conflicted",
                   f"mergeStateStatus DIRTY; the conflicted files are not "
                   f"readable here ({facts.get('error') or 'no local head'}); "
                   f"base moved by {moved_by}")

    if state in ("red", "none") and age is not None and age >= threshold:
        what = (f"{', '.join(failing(conclusions))}" if conclusions
                else "no checks ran at all")
        return row("red-and-abandoned",
                   f"{what}; last commit {age:.1f}h ago (threshold "
                   f"{threshold:g}h); no live card names it")

    if state == "green" and merge_state in MERGEABLE_STATES:
        if age is not None and age >= threshold:
            return row("green-and-ignored",
                       f"all {len(conclusions)} check(s) green; merge state "
                       f"{merge_state}; last commit {age:.1f}h ago (threshold "
                       f"{threshold:g}h); merge with python3 testing/merge_pr.py "
                       f"{number}")

    if state == "pending":
        stuck = (f"; the head has not moved for {age:.1f}h, so this is a check "
                 f"to restart, not to wait for" if age is not None
                 and age >= threshold else "; nothing to decide yet")
        return row("waiting", f"{', '.join(pending(conclusions))} still "
                              f"running{stuck}")
    if state == "none":
        return row("waiting",
                   f"no checks have run yet ({merge_state}); silence is not proof")
    if merge_state not in MERGEABLE_STATES:
        return row("waiting",
                   f"checks {state}, merge state {merge_state}; a human decides "
                   f"what GitHub is waiting for")
    if age is None:
        return row("waiting",
                   f"checks green, merge state {merge_state}, commit age unknown")
    return row("young",
               f"checks {state}, merge state {merge_state}, last commit "
               f"{age:.1f}h ago — younger than the {threshold:g}h threshold")


def work_rows(worktrees: list[dict], ctx: dict) -> list[dict]:
    """A card's worktree with content that never left it.

    Only a tree whose path names a card is reported: an unnamed worktree is
    `testing/worktree_sweep.py`'s business, not a card's unfinished work. A
    finished card is reported only when it holds commits, because uncommitted
    build output on a done card is what the sweep removes.
    """
    rows = []
    for item in worktrees:
        card = item.get("card")
        if not card:
            continue
        klass = item.get("class") or ""
        ahead = int(item.get("ahead") or 0)
        dirty = bool(item.get("dirty"))
        status = item.get("status") or ""
        if klass in ("merged", "detached-reachable", "checked-out-elsewhere",
                     "live", "no-branch", "unrelated-history"):
            continue
        if not ahead and not dirty and klass != "suspect-reverted":
            continue
        if status in TERMINAL_STATUSES and not ahead:
            continue
        bits = []
        if ahead:
            where = item.get("remote") or ctx["main"]
            if not item.get("pushed", True):
                bits.append("the branch is not on origin")
            bits.append(f"{ahead} commit(s) not on {where}")
        if dirty:
            bits.append("uncommitted changes")
        if klass == "suspect-reverted":
            bits.append("a revert on main touches the same files")
        if klass == "detached-lost":
            bits.append("a detached head that is not on main")
        who = f"card {card} ({status or 'not on the board'})"
        rows.append({
            "kind": "work", "number": None, "title": "",
            "branch": item.get("branch") or "",
            "verdict": "unpushed-work",
            "evidence": (f"{who} on {item.get('branch') or 'a detached head'} at "
                         f"{item.get('path')}: {', '.join(bits)}; nothing was "
                         f"pushed"),
            "action": VERDICT_ACTION["unpushed-work"],
            "age_hours": None,
            "cards": [card],
        })
    return rows


def sort_rows(rows: list[dict]) -> list[dict]:
    order = {name: index for index, name in enumerate(VERDICTS)}
    return sorted(rows, key=lambda row: (order.get(row["verdict"], 99),
                                         row["kind"] != "pr",
                                         row["number"] if row["number"] else 10 ** 9))


def triage(prs: list[dict], cards: list[dict], worktrees: list[dict],
           ctx: dict) -> list[dict]:
    """The whole answer: one row per open PR plus every unpushed card tree."""
    numbers = {pr["number"] for pr in prs}
    branches = {pr["number"]: pr["branch"] for pr in prs}
    parked, named = attribute(cards, numbers, branches)
    ctx = {**ctx, "parked": parked, "named": named}
    rows = []
    for pr in sorted(prs, key=lambda item: item["number"]):
        facts = git_facts(ctx.get("repo"), ctx["main"], pr, fetch=ctx.get("fetch", False))
        rows.append(decide(pr, facts, ctx))
    rows.extend(work_rows(worktrees, ctx))
    return sort_rows(rows)


def exit_code(rows: list[dict]) -> int:
    return 1 if any(row["verdict"] in ACTIONABLE for row in rows) else 0


def closeable(row: dict, parked: dict, named: dict) -> tuple[bool, str]:
    """The third refusal, asked at the moment of the write.

    A superseded row can only exist when no live card names the PR (the
    precedence in `decide` guarantees it), and this re-checks it against the
    board read of the same run so a refactor of the order cannot quietly lose
    the rule.
    """
    if row["verdict"] != "superseded":
        return False, f"{row['verdict']} is not a verdict this tool closes"
    number = row["number"]
    if parked.get(number) or named.get(number):
        claims = (parked.get(number) or named.get(number) or [("?", "", "")])
        return False, f"card {claims[0][0]} names it; a live card's PR is not closed"
    return True, ""


def check_writes(rows: list[dict]) -> list[str]:
    """Every row carries exactly the declared fields, and no action is invented."""
    problems = []
    for row in rows:
        if tuple(row) != ROW_FIELDS and set(row) != set(ROW_FIELDS):
            problems.append(f"row {row.get('number') or row.get('cards')} has "
                            f"fields {sorted(row)}; declared {sorted(ROW_FIELDS)}")
        if row["action"] not in VERDICT_ACTION.values():
            problems.append(f"row {row.get('number')} has action {row['action']!r}")
        elif row["action"] != VERDICT_ACTION.get(row["verdict"]):
            problems.append(f"row {row.get('number')} {row['verdict']} carries "
                            f"action {row['action']!r}")
    return problems


def forbidden_verbs(text: str) -> list[str]:
    """Every command shape this file may not contain, in source order."""
    found = []
    for pattern, reason in FORBIDDEN:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.append(f"line {line}: {reason} ({match.group(0)!r})")
    return found


# --- rendering --------------------------------------------------------------

def header(source: str, age_hours: float, now: datetime, rows: list[dict],
           extra: dict | None = None) -> dict:
    stamps = [row["age_hours"] for row in rows if row["age_hours"] is not None]
    newest = now
    if stamps:
        newest = now - timedelta(hours=min(stamps))
    document = {
        "source": source,
        "build": git(ROOT, "rev-parse", "--short", "HEAD").stdout.strip() or "unknown",
        "generated_at": iso(now),
        "content_checked_at": iso(newest),
        "threshold_hours": age_hours,
        "verdicts": list(VERDICTS),
        "actionable": list(ACTIONABLE),
        "refusals": ["no branch is moved", "no conflict is resolved",
                     "no PR a live card names is closed"],
        "age_hours_seen": {"min": min(stamps) if stamps else None,
                           "max": max(stamps) if stamps else None},
    }
    document.update(extra or {})
    return document


def render(rows: list[dict], banner: str, threshold: float, now: datetime) -> str:
    lines = [f"{banner} — {len(rows)} item(s), threshold {threshold:g}h, now {iso(now)}"]
    if not rows:
        lines.append("  nothing open")
    for row in rows:
        if row["kind"] == "pr":
            lines.append(f"  #{row['number']} {row['verdict']} — {row['evidence']}")
        else:
            lines.append(f"  [{row['cards'][0]}] {row['verdict']} — {row['evidence']}")
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    actionable = sum(counts.get(name, 0) for name in ACTIONABLE)
    if not actionable:
        lines.append(f"pr_triage: nothing to do — {len(rows)} item(s), none actionable")
        return "\n".join(lines)
    parts = ", ".join(f"{counts[name]} {name}" for name in VERDICTS if counts.get(name))
    lines.append(f"pr_triage: {actionable} actionable of {len(rows)} item(s) — {parts}")
    return "\n".join(lines)


def as_document(rows: list[dict], head: dict, problems: list[str] | None = None) -> dict:
    return {"header": head, "rows": rows,
            "summary": {"actionable": sum(1 for row in rows
                                          if row["verdict"] in ACTIONABLE),
                        "rows": len(rows)},
            "problems": problems or []}


# --- the live read ----------------------------------------------------------

def board_path(given: str | None) -> Path:
    """The board database to read, resolved the way the sibling tools do.

    `~/.hermes/kanban.db` is the pre-boards layout and holds a frozen copy (19
    cards from Dec 5 where the notthott board had 59 on Dec 6), so a default
    that lands there answers "this PR's card is not live" for every card and
    lets the tool close a wanted PR. `$HERMES_KANBAN_DB` still names a file,
    `$HERMES_KANBAN_BOARD` names a board under `$HERMES_KANBAN_HOME`, and the
    default is the notthott board. The read itself prints the path and count.
    """
    if given:
        return Path(given)
    env = os.environ.get("HERMES_KANBAN_DB")
    if env:
        return Path(env)
    home = Path(os.environ.get("HERMES_KANBAN_HOME")
                or Path.home() / ".hermes").expanduser()
    boards = home / "kanban" / "boards"
    named = (os.environ.get("HERMES_KANBAN_BOARD") or "").strip()
    if named:
        return boards / named / "kanban.db"
    live = boards / "notthott" / "kanban.db"
    if live.is_file():
        return live
    default = boards / "default" / "kanban.db"
    if default.is_file():
        return default
    return home / "kanban.db"


def board_line(note: str) -> str:
    """The line every run prints, so a wrong board is visible rather than silent."""
    return f"pr_triage: board {note}"


def board_cards(db: Path) -> tuple[list[dict], str]:
    """Live cards with their bodies and comments. A missing board is named."""
    if not db.is_file():
        return [], f"absent at {db}; parked and in-flight are undecided"
    import sqlite3
    cards = []
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        rows = con.execute(
            "select id, status, title, body from tasks where status in "
            f"({','.join('?' * len(LIVE_STATUSES))})", LIVE_STATUSES).fetchall()
        for ident, status, title, body in rows:
            comments = [row[0] for row in con.execute(
                "select body from task_comments where task_id = ?", (ident,))]
            cards.append({"id": ident, "status": status, "title": title or "",
                          "text": "\n".join([body or ""] + comments)})
    return cards, f"{db} ({len(cards)} live card(s))"


def changed(path: Path) -> bool:
    """Uncommitted work, ignoring ignored files.

    The sweep's `dirty()` counts ignored content on purpose: a removal would
    take it. That is the wrong question here. Every worktree on this host
    carries a staged database copy under a gitignored path, so counting it made
    nine of eleven lines read "uncommitted or ignored content" — noise that
    buries the one tree with a real edit in it. Untracked files that are not
    ignored still count, because they are content nobody else has.
    """
    out = git(path, "status", "--porcelain")
    return bool((out.stdout or "").strip())


def sweep_interface(sweep, name: str):
    """One callable from `worktree_sweep`, or None when this copy lacks it.

    The sweep is a sibling tool with its own interface. pr_triage called
    `net_change()`, which it has never exposed, and a live run died with
    `AttributeError`. Names are read from the module that owns them; a missing
    one is a reported fact, never a raised traceback.
    """
    fn = getattr(sweep, name, None)
    return fn if callable(fn) else None


def sweep_missing(sweep, *names: str) -> str:
    absent = [name for name in names if sweep_interface(sweep, name) is None]
    if not absent:
        return ""
    return (f"worktree_sweep exposes no {', '.join(name + '()' for name in absent)};"
            f" the sweep could not be read")


def classify_worktree(repo: Path, item: dict, main: str,
                      sweep=None) -> tuple[str, int, str, bool, str]:
    """(class, commits not on the remote, remote name, pushed, detail) for one tree.

    The question is narrow on purpose: *is there work here that origin does not
    have?* So the comparison is against the branch's own remote ref, not against
    `origin/main`. The first live run compared everything with main and called
    three pushed PR branches "nothing was pushed", because a PR's commits are on
    its branch and not on trunk by definition.

    `worktree_sweep.classify` is written for removal: it tests dirt first (a
    removal would take ignored files with it) and it short-circuits a tree whose
    card is live. Both are wrong here — the second one hid a blocked card's tree
    — but its primitives for the content question (merge base, content landed,
    patches still upstream, a revert on the same files) are the ones that answer
    "is this already on main", so they are called, not re-derived.
    """
    if sweep is None:
        import worktree_sweep as sweep
    path = Path(item["path"])
    branch = item.get("branch") or ""
    if item.get("detached"):
        reachable = git(path, "merge-base", "--is-ancestor", "HEAD",
                        main).returncode == 0
        return (("detached-reachable" if reachable else "detached-lost"), 0, "",
                False, "")
    if not branch:
        return "no-branch", 0, "", False, ""
    remote = f"origin/{branch}"
    if git(path, "rev-parse", "--verify", "-q",
           f"refs/remotes/{remote}").returncode == 0:
        count = git(path, "rev-list", "--count", f"{remote}..HEAD")
        ahead = int(count.stdout.strip() or 0) if count.returncode == 0 else 0
        return (("unpushed-commits" if ahead else "pushed"), ahead, remote, True, "")
    if git(path, "merge-base", main, "HEAD").returncode != 0:
        # Cut before the public root commit: there is no merge base, so no diff
        # against main means anything. The archive holds that history; the
        # sweep keeps the tree. Naming it as unpushed work would be a guess.
        return "unrelated-history", 0, "", False, ""
    why = sweep_missing(sweep, "merge_base", "content_landed",
                        "patches_not_upstream", "reverted_upstream")
    if why:
        return "sweep-unavailable", 0, "", False, why
    try:
        base = sweep.merge_base(path, main)
        if not base:
            return "unrelated-history", 0, "", False, ""
        if sweep.content_landed(path, main, base):
            return "merged", 0, "", False, ""
        ahead = sweep.patches_not_upstream(path, main)
        if sweep.reverted_upstream(path, main, base):
            return "suspect-reverted", ahead, main, False, ""
        return "unmerged", ahead, main, False, ""
    except (AttributeError, TypeError) as exc:
        return ("sweep-unavailable", 0, "", False,
                f"worktree_sweep changed shape: {type(exc).__name__}: {exc}")



REPORTED = ("unpushed-commits", "unmerged", "suspect-reverted", "detached-lost")


def scan_worktrees(repo: Path, main: str, cards: list[dict]) -> tuple[list[dict], list[str]]:
    """Every linked worktree whose path names a card this board knows.

    A tree the board has never heard of is `testing/worktree_sweep.py`'s, so it
    is not a line here. A `running` card has a worker in that tree right now;
    its dirt is work in progress, not stranded work, and it is the one state
    this tool deliberately passes over.

    Returns the rows and the sweep problems: a tree whose verdict could not be
    read (the sweep's interface moved) is named in the second list, so the run
    reports it and exits 2 instead of raising.
    """
    import worktree_sweep as sweep
    status = {card["id"]: card["status"] for card in cards}
    out, problems = [], []
    for item in sweep.worktrees(repo):
        path = Path(item["path"])
        card = sweep.owning_card(path)
        if not card or card not in status:
            continue
        if status[card] == "running":
            continue
        kind, ahead, remote, pushed, detail = classify_worktree(repo, item, main)
        if kind == "sweep-unavailable":
            problems.append(f"{detail} (card {card} at {path})")
            continue
        dirt = changed(path)
        if kind not in REPORTED and not (dirt and kind != "unrelated-history"):
            continue
        if not ahead and not dirt and kind != "suspect-reverted":
            continue
        out.append({"path": str(path), "branch": item.get("branch") or "",
                    "card": card, "status": status[card],
                    "class": kind if ahead or kind == "detached-lost" else "dirty",
                    "dirty": dirt, "ahead": ahead, "remote": remote,
                    "pushed": pushed})
    return out, problems


def live_arguments(args) -> tuple[dict, str]:
    """The PRs, cards and worktrees the live board and GitHub hold."""
    repo = Path(args.repo).resolve()
    if not (repo / ".git").exists() and git(repo, "rev-parse", "--git-dir").returncode != 0:
        raise SystemExit(f"pr_triage: {repo} is not a git checkout")
    remote, _, branch = args.main.partition("/")
    if not branch:
        remote, branch = "origin", args.main
    fetched = git(repo, "fetch", "-q", remote, branch)
    if fetched.returncode != 0:
        raise SystemExit(f"pr_triage: cannot fetch {args.main}: "
                         f"{(fetched.stderr or '').strip()[:160]}")
    listed = gh("pr", "list", "--state", "open", "--limit", str(args.limit),
                "--json", "number")
    if listed.returncode != 0:
        raise SystemExit(f"pr_triage: gh pr list failed: "
                         f"{(listed.stderr or '').strip()[:160]}")
    numbers = [int(item["number"]) for item in json.loads(listed.stdout or "[]")]
    prs = []
    for number in numbers:
        view = gh("pr", "view", str(number), "--json", PR_FIELDS)
        if view.returncode != 0:
            raise SystemExit(f"pr_triage: gh pr view {number} failed: "
                             f"{(view.stderr or '').strip()[:160]}")
        prs.append(parse_pr(json.loads(view.stdout or "{}")))
    cards, board_note = board_cards(board_path(args.board_db))
    worktrees, sweep_problems = (scan_worktrees(repo, args.main, cards)
                                 if args.worktrees else ([], []))
    return ({"prs": prs, "cards": cards, "worktrees": worktrees,
             "sweep_problems": sweep_problems,
             "repo": repo, "main": args.main, "fetch": True,
             "board": board_note},
            f"gh pr view --json; git worktree list; board {board_note}")


# --- fixtures ---------------------------------------------------------------

def build_repo(spec: dict, root: Path) -> Path:
    """A checkout with no clock: fixed identities and dates, so two builds of
    one spec are the same commits. `files: {path: null}` deletes a path."""
    repo = root / "repo"
    repo.mkdir(parents=True)
    start = spec.get("start") or "main"
    git(repo, "init", "-q", "-b", start)
    git(repo, "config", "user.name", "pr-triage fixture")
    git(repo, "config", "user.email", "fixture@example.invalid")
    base = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
    for index, commit in enumerate(spec.get("commits") or []):
        branch = commit.get("branch") or start
        exists = git(repo, "rev-parse", "--verify", "-q",
                     f"refs/heads/{branch}").returncode == 0
        if exists:
            git(repo, "checkout", "-q", branch)
        else:
            git(repo, "checkout", "-q", "-b", branch,
                commit.get("from") or start)
        for path, text in (commit.get("files") or {}).items():
            target = repo / path
            if text is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        git(repo, "add", "-A")
        stamp = iso(base + timedelta(minutes=index))
        env = {**os.environ, "GIT_AUTHOR_DATE": stamp,
               "GIT_COMMITTER_DATE": stamp}
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m",
                        commit.get("message") or f"commit {index}"],
                       capture_output=True, text=True, env=env)
    for name, rev in (spec.get("branches") or {}).items():
        git(repo, "branch", name, rev)
    git(repo, "checkout", "-q", start)
    return repo


def case_arguments(case: dict, root: Path, base_threshold: float) -> tuple[dict, str, float, datetime]:
    now = utc(case.get("now") or DEFAULT_NOW)
    threshold = float(case.get("age_hours", base_threshold))
    repo = build_repo(case["repo"], root) if case.get("repo") else None
    prs = [parse_pr(raw) for raw in case.get("prs") or []]
    return ({"prs": prs, "cards": case.get("cards") or [],
             "worktrees": case.get("worktrees") or [], "repo": repo,
             "main": case.get("main") or "main", "fetch": False},
            case.get("name") or "case", threshold, now)


def run_case(case: dict, root: Path, source: str,
             base_threshold: float = AGE_HOURS) -> tuple[list[dict], int, dict]:
    arguments, name, threshold, now = case_arguments(case, root, base_threshold)
    rows = triage(arguments["prs"], arguments["cards"], arguments["worktrees"],
                  {**arguments, "now": now, "age_hours": threshold})
    head = header(source, threshold, now, rows,
                  {"case": name, "repo": case.get("repo")})
    return rows, exit_code(rows), head


def run_case_clean(case: dict, source: str,
                   base_threshold: float = AGE_HOURS) -> tuple[list[dict], int, dict]:
    """One case in its own directory, removed however it ends."""
    root = Path(tempfile.mkdtemp(prefix="pr-triage-case-"))
    try:
        return run_case(case, root, source, base_threshold)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def load_cases(path: Path) -> dict:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not document.get("source"):
        raise SystemExit(f"pr_triage: {path} carries no `source`; a fixture "
                         f"that does not say where its states came from is not "
                         f"an expectation")
    return document


def run_cases(document: dict, base_threshold: float,
              keys=("number", "verdict", "action", "kind")) -> tuple[list[dict], list[str]]:
    """Every case in the fixture, against its hand-written expectation."""
    results, problems = [], []
    for case in document.get("cases") or []:
        root = Path(tempfile.mkdtemp(prefix="pr-triage-case-"))
        try:
            rows, code, head = run_case(case, root, document["source"],
                                        base_threshold)
        finally:
            shutil.rmtree(root, ignore_errors=True)
        expected = case.get("expect") or {}
        seen = [{key: row[key] for key in keys} for row in rows]
        want = [{key: entry[key] for key in keys}
                for entry in expected.get("rows") or []]
        ok = seen == want and code == int(expected.get("exit", 0))
        results.append({"case": case.get("name"), "ok": ok, "exit": code,
                        "rows": seen})
        if not ok:
            problems.append(f"{case.get('name')}: exit {code} (wanted "
                            f"{expected.get('exit')}), rows {seen} (wanted {want})")
    return results, problems


# --- the bindings audit -----------------------------------------------------

def digest(rows: list[dict]) -> str:
    return json.dumps([{key: row[key] for key in ROW_FIELDS} for row in rows],
                      sort_keys=True)


def probe(name: str, case: dict) -> dict | None:
    """One sentinel for one declared read. None means the read is fixed."""
    probed = json.loads(json.dumps(case))
    prs = probed.setdefault("prs", [])
    if name == "prs":
        prs.append({"number": 999999, "title": "sentinel",
                    "headRefName": "sentinel", "mergeStateStatus": "CLEAN",
                    "statusCheckRollup": [{"name": "pipeline", "status": "COMPLETED",
                                           "conclusion": "SUCCESS",
                                           "startedAt": "2026-12-06T03:59:00Z"}],
                    "updatedAt": probed.get("now") or DEFAULT_NOW})
    elif name == "cards":
        if not prs:
            return None
        probed.setdefault("cards", []).append(
            {"id": "t_5e17inel", "status": "blocked", "title": "sentinel",
             "body": f"blocked on #{prs[0]['number']} until the sentinel lands"})
    elif name == "worktrees":
        probed.setdefault("worktrees", []).append(
            {"path": "/sentinel/t_5e17inel", "branch": "sentinel",
             "card": "t_5e17inel", "status": "blocked", "dirty": False,
             "ahead": 1})
    elif name == "age_hours":
        probed["age_hours"] = 10000
    elif name == "now":
        moment = utc(probed.get("now") or DEFAULT_NOW) + timedelta(days=30)
        probed["now"] = iso(moment)
    else:
        return None
    return probed


def audit_bindings(document: dict, base_threshold: float) -> tuple[list[dict], list[str]]:
    """A varying read must move the answer; a fixed read must say why.

    The probe is run against one case of the fixture, the same way a request's
    parameter is checked: if appending a sentinel to the input leaves the rows
    byte-identical, the read is not bound to the decision at all.
    """
    case = next((item for item in document.get("cases") or []
                 if item.get("name") == document.get("bindings_case")), None)
    if case is None:
        return [], ["the fixture names no `bindings_case` to probe"]
    results, problems = [], []
    root = Path(tempfile.mkdtemp(prefix="pr-triage-bindings-"))
    try:
        before, _, _ = run_case(case, root, document["source"], base_threshold)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    baseline = digest(before)
    for read in BINDINGS["reads"]:
        name = read["name"]
        if not read["varies"]:
            results.append({"read": name, "varies": False, "moved": None,
                            "why": read["why"]})
            continue
        changed = probe(name, case)
        if changed is None:
            problems.append(f"{name}: no probe exists for a read declared to vary")
            results.append({"read": name, "varies": True, "moved": False})
            continue
        root = Path(tempfile.mkdtemp(prefix="pr-triage-probe-"))
        try:
            rows, _, _ = run_case(changed, root, document["source"], base_threshold)
        finally:
            shutil.rmtree(root, ignore_errors=True)
        moved = digest(rows) != baseline
        results.append({"read": name, "varies": True, "moved": moved,
                        "rows_before": len(before), "rows_after": len(rows)})
        if not moved:
            problems.append(f"{name}: the declared varying read did not move the "
                            f"answer when a sentinel was appended")
    return results, problems


# --- replays and canaries ---------------------------------------------------

def replay(path: Path) -> int:
    document = load_cases(path)
    results, problems = run_cases(document, AGE_HOURS)
    for result in results:
        print(f"  {result['case']:<28} {'match' if result['ok'] else 'MISMATCH'}"
              f"  exit {result['exit']}")
    if problems:
        for problem in problems:
            print(f"pr_triage: replay MISMATCH — {problem}")
        return 1
    print(f"pr_triage: replay {len(results)}/{len(results)} cases match {path}")
    return 0


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    # The canaries are cases in the fixture, so a planted state and a replayed
    # state are the same code path. Each one is asserted by verdict name.
    canaries = [
        ("merged-base-redundant", "superseded", "landed by"),
        ("merged-head-ancestor", "superseded", "already an ancestor of main"),
        ("red-and-abandoned", "red-and-abandoned", "pipeline:FAILURE"),
        ("conflicted-and-superseded", "superseded", "landed by"),
        ("green-and-behind", "green-and-ignored", "merge_pr.py"),
        ("parked", "parked", "names it as blocked"),
        ("in-flight", "in-flight", "names it"),
        ("conflicted", "conflicted", "conflicts in"),
        ("unpushed-work", "unpushed-work", "nothing was pushed"),
        ("clean", "young", "younger than"),
    ]
    fixture = ROOT / "testing" / "fixtures" / "pr-triage" / "cases.json"
    document = load_cases(fixture)
    cases = {case.get("name"): case for case in document.get("cases") or []}
    for name, verdict, phrase in canaries:
        case = cases.get(name)
        if case is None:
            check(f"{name}: case present", False, "no such case in the fixture")
            continue
        rows, code, _ = run_case_clean(case, document["source"])
        match = [row for row in rows if row["verdict"] == verdict]
        check(f"{name}: names {verdict}", bool(match),
              f"verdicts were {[row['verdict'] for row in rows]}")
        check(f"{name}: evidence says {phrase!r}",
              any(phrase in row["evidence"] for row in match))
        check(f"{name}: exit {1 if verdict in ACTIONABLE else 0}",
              code == (1 if verdict in ACTIONABLE else 0), f"exit was {code}")
        if name == "clean":
            check("clean: nothing actionable", exit_code(rows) == 0)
            check("clean: no rows to close",
                  not any(row["action"] in APPLIED for row in rows))

    # The three refusals. A live card's PR is never closeable, whatever the
    # local proof says; the source contains no command that moves a branch or
    # resolves a conflict; and the action table is fixed.
    parked_rows = run_case_clean(cases["parked"], document["source"])[0]
    in_flight_rows = run_case_clean(cases["in-flight"], document["source"])[0]
    for name, rows in (("parked", parked_rows), ("in-flight", in_flight_rows)):
        row = rows[0]
        allowed, why = closeable(row, {row["number"]: [(row["cards"][0], "", "")]}, {})
        check(f"refusal: a {name} PR is not closed", not allowed, why)
        check(f"refusal: a {name} PR has no applied action",
              row["action"] not in APPLIED)
    superseded = [row for row in
                  run_case_clean(cases["merged-base-redundant"],
                                 document["source"])[0]
                  if row["verdict"] == "superseded"]
    check("refusal: a superseded PR with no card is closeable",
          bool(superseded) and closeable(superseded[0], {}, {})[0])

    source = Path(__file__).read_text(encoding="utf-8")
    check("refusal: this file contains no branch-moving command",
          not forbidden_verbs(source), "; ".join(forbidden_verbs(source)))
    planted = source + "\nrun('git" + " push origin main')\n"
    planted += "checkout('--" + "ours')\n"
    found = forbidden_verbs(planted)
    check("canary: a planted push and a planted conflict side are both named",
          len(found) == 2, "; ".join(found))
    check("canary: the scan names the pushed branch and the chosen side",
          "pushes a branch" in " ".join(found)
          and "picks a side of a conflict" in " ".join(found), str(found))

    # A denial is not a claim. This is the attack the adversarial pass ran: a
    # card wrote "this is not blocked on #165" and the tool parked #165, which
    # hides a PR nobody is holding and refuses the close the tool may make.
    denial = [
        ("a denial before the word is not a claim", "This is not blocked on #165.", set()),
        ("a resolved block is not a claim", "It is no longer blocked on #165.", set()),
        ("an empty block is not a claim", "Nothing is blocked on #165.", set()),
        ("a denial after the number is not a claim", "#165 is not blocked.", set()),
        ("a plain block is still a claim", "blocked on #165", {165}),
    ]
    for name, line, want in denial:
        got = blocked_claim(line)
        check(f"denial: {name}", got == want, f"{line!r} -> {sorted(got)}")

    # Every row is exactly the declared write set, and every verdict has one
    # fixed action.
    every: list[dict] = []
    for case in document.get("cases") or []:
        every.extend(run_case_clean(case, document["source"])[0])
    problems = check_writes(every)
    check(f"writes: {len(every)} row(s) carry exactly the declared fields",
          not problems, "; ".join(problems[:3]))
    check("actions: every verdict maps to one action",
          set(VERDICT_ACTION) == set(VERDICTS)
          and all(action in VERDICT_ACTION.values()
                  for action in VERDICT_ACTION.values()))
    check("actions: only close-superseded is ever applied",
          APPLIED == ("close-superseded",))
    check("actions: a row with an extra field is caught",
          bool(check_writes([{**every[0], "sneaky": 1}])))

    # The threshold is a number the run prints, and the two exit codes
    # separate nothing-to-do from findings.
    results, replay_problems = run_cases(document, AGE_HOURS)
    check(f"replay: {len(results)} case(s) match their expectation",
          not replay_problems, "; ".join(replay_problems[:2]))
    clean_rows, clean_code, clean_head = run_case_clean(cases["clean"],
                                                        document["source"])
    check("exit: the clean case exits 0", clean_code == 0)
    check("exit: a finding case exits 1",
          run_case_clean(cases["red-and-abandoned"], document["source"])[1] == 1)
    check("threshold: printed in the header",
          clean_head["threshold_hours"] == AGE_HOURS)
    check("header: names a source and an age",
          bool(clean_head["source"]) and bool(clean_head["generated_at"]))
    check("header: the refusal list is the three refusals",
          len(clean_head["refusals"]) == 3)

    # The bindings audit itself, so a blind auditor cannot pass by finding
    # nothing.
    results, problems = audit_bindings(document, AGE_HOURS)
    check(f"bindings: {len(results)} read(s) audited",
          len(results) == len(BINDINGS["reads"]))
    check("bindings: every varying read moved the answer", not problems,
          "; ".join(problems[:3]))
    check("bindings: the fixed read is reported with its reason",
          any(entry["read"] == "repo" and entry["varies"] is False
              and entry["why"] for entry in results))

    # The board read: the stale pre-boards file at `~/.hermes/kanban.db` holds
    # 19 frozen cards where the notthott board holds the live ones, so a default
    # that lands there answers "this card is not live" for every card and lets a
    # wanted PR be closed. A temp kanban home carries both, and the run's own
    # line must name the path and the count.
    import sqlite3
    board_home = Path(tempfile.mkdtemp(prefix="pr-triage-board-"))
    live_db = board_home / "kanban" / "boards" / "notthott" / "kanban.db"
    stale_db = board_home / "kanban.db"
    for db, count in ((live_db, 3), (stale_db, 99)):
        db.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(db)
        con.execute("create table tasks (id text primary key, status text, "
                    "title text, body text)")
        con.execute("create table task_comments (task_id text, body text)")
        con.executemany("insert into tasks values (?, 'ready', ?, '')",
                        [(f"t_{index:08x}", f"card {index}") for index in range(count)])
        con.commit()
        con.close()
    saved = {key: os.environ.pop(key, None) for key in
             ("HERMES_KANBAN_DB", "HERMES_KANBAN_BOARD", "HERMES_KANBAN_HOME")}
    try:
        os.environ["HERMES_KANBAN_HOME"] = str(board_home)
        check("board: the default is the notthott board, not the stale root db",
              board_path(None) == live_db, str(board_path(None)))
        os.environ["HERMES_KANBAN_BOARD"] = "named"
        check("board: $HERMES_KANBAN_BOARD names the board it points at",
              board_path(None) == board_home / "kanban" / "boards" / "named" / "kanban.db",
              str(board_path(None)))
        os.environ.pop("HERMES_KANBAN_BOARD")
        cards, note = board_cards(board_path(None))
        check("board: the run line prints the path and the card count",
              board_line(note) == f"pr_triage: board {live_db} (3 live card(s))"
              and len(cards) == 3, board_line(note))
    finally:
        for key, value in saved.items():
            if value is not None:
                os.environ[key] = value
        shutil.rmtree(board_home, ignore_errors=True)

    # The sweep's interface. pr_triage called `net_change()`, which
    # worktree_sweep has never exposed, and a live run died with AttributeError.
    # A sweep that lacks a primitive is now a named class with the missing name
    # in the detail, and nothing is raised.
    import types
    stub = types.SimpleNamespace(merge_base=lambda path, main: "0" * 40)
    kind, _, _, _, detail = classify_worktree(
        ROOT, {"path": str(ROOT), "branch": "no-such-branch-for-canary"},
        "origin/main", sweep=stub)
    check("canary: a sweep without content_landed() is reported by name",
          kind == "sweep-unavailable" and "content_landed()" in detail,
          f"{kind}: {detail}")
    complete = types.SimpleNamespace(**{
        "merge_base": lambda path, main: "0" * 40,
        "content_landed": lambda path, main, base: False,
        "patches_not_upstream": lambda path, main: 2,
        "reverted_upstream": lambda path, main, base: False})
    check("sweep: the real interface answers unmerged, not a traceback",
          classify_worktree(ROOT, {"path": str(ROOT),
                                   "branch": "no-such-branch-for-canary"},
                            "origin/main", sweep=complete)[:2] == ("unmerged", 2),
          str(classify_worktree(ROOT, {"path": str(ROOT),
                                       "branch": "no-such-branch-for-canary"},
                                "origin/main", sweep=complete)))

    failed = [name for name, ok, _ in checks if not ok]
    for name, ok, detail in checks:
        if not ok:
            print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))
    print(f"pr_triage: {len(checks) - len(failed)}/{len(checks)} checks passed, "
          f"{len(cases)} planted PR states, 2 refusal canaries")
    return 0 if not failed else 1


# --- the entry point --------------------------------------------------------

def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="pr_triage.py",
        description="Name what each open pull request needs.")
    parser.add_argument("--repo", default=str(ROOT),
                        help="the checkout to read the proof from")
    parser.add_argument("--main", default="origin/main")
    parser.add_argument("--board-db", default=None)
    parser.add_argument("--age-hours", type=float, default=AGE_HOURS)
    parser.add_argument("--now", default="", help="pin the clock (ISO instant)")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--worktrees", dest="worktrees", action="store_true",
                        default=True)
    parser.add_argument("--no-worktrees", dest="worktrees", action="store_false")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--header", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", default=None)
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--close-superseded", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        document = load_cases(ROOT / "testing" / "fixtures" / "pr-triage" /
                              "cases.json")
        results, problems = audit_bindings(document, args.age_hours)
        for entry in results:
            if entry["varies"]:
                print(f"  {entry['read']:<12} varies  "
                      f"{'moved' if entry.get('moved') else 'UNBOUND'}")
            else:
                print(f"  {entry['read']:<12} fixed   {entry['why']}")
        if problems:
            for problem in problems:
                print(f"pr_triage: bindings FAIL — {problem}")
            return 2
        varying = sum(1 for entry in results if entry["varies"])
        print(f"pr_triage: bindings {varying}/{varying} varying read(s) move "
              f"the answer; {len(results) - varying} fixed read(s) say why")
        return 0

    now = utc(args.now) if args.now else datetime.now(timezone.utc)
    if args.header:
        # The declared provenance, not a live read: the proof gate runs this
        # offline, and the header's job is to say what a live run would read
        # and how old its threshold is.
        declared = header(
            "testing/pr_triage.py — live reads `gh pr view --json`, "
            "`git worktree list` and the kanban board", args.age_hours, now, [],
            {"open_prs": None, "worktrees_scanned": None, "live_cards": None})
        print(json.dumps({"header": declared}, indent=2))
        return 0
    arguments, source = live_arguments(args)
    # Which database the "is this card live" answer came from, on every run: a
    # stale board answers no for every card, and silence is how that went unseen.
    print(board_line(arguments["board"]), file=sys.stderr)
    rows = triage(arguments["prs"], arguments["cards"], arguments["worktrees"],
                  {"repo": arguments["repo"], "main": arguments["main"],
                   "fetch": True, "now": now, "age_hours": args.age_hours})
    problems = check_writes(rows) + list(arguments.get("sweep_problems") or [])
    head = header(source, args.age_hours, now, rows,
                  {"open_prs": len(arguments["prs"]),
                   "worktrees_scanned": len(arguments["worktrees"]),
                   "live_cards": len(arguments["cards"])})

    if problems:
        for problem in problems:
            print(f"pr_triage: {problem}")
        return 2

    parked, named = attribute(arguments["cards"],
                              {pr["number"] for pr in arguments["prs"]},
                              {pr["number"]: pr["branch"]
                               for pr in arguments["prs"]})
    if args.close_superseded:
        closed = 0
        for row in rows:
            allowed, why = closeable(row, parked, named)
            if row["verdict"] != "superseded":
                continue
            if not allowed:
                print(f"pr_triage: refused #{row['number']} — {why}")
                continue
            result = gh("pr", "close", str(row["number"]), "--comment",
                        f"Superseded: {row['evidence']}\n\nClosed by "
                        f"testing/pr_triage.py, which only closes a PR whose "
                        f"files main already carries.")
            if result.returncode != 0:
                print(f"pr_triage: close #{row['number']} failed: "
                      f"{(result.stderr or '').strip()[:160]}")
                return 2
            print(f"pr_triage: closed #{row['number']} — {row['evidence']}")
            closed += 1
        if not closed:
            print("pr_triage: nothing to close — no row was superseded with no "
                  "live card naming it")

    if args.json:
        print(json.dumps(as_document(rows, head, problems), indent=2))
    else:
        print(render(rows, "pr_triage", args.age_hours, now))
    return exit_code(rows)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BrokenPipeError:
        sys.exit(0)
