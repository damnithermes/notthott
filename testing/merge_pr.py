#!/usr/bin/env python3
"""merge_pr.py — the one way a worker merges: the head must prove itself green.

`gh pr merge` does not read CI, and it skips the duplicate check and the
evidence line. GitHub itself refuses a red merge now: the `main protection`
ruleset requires a pull request and the three checks (`pipeline`,
`portability (static)`, `vendor (no client art in version control)`) green on
the exact head sha. That refusal arrives at the merge attempt and names no
check, so a worker learns "blocked", not which run failed. This script refuses
earlier and with a better reason: it names the check that failed, refuses a
change that already landed, and prints the one evidence line a card quotes. It
It is still the merge path because of those refusals, not because nothing else
would stop a red head. The body gate is local for the same reason: the
pull-request proof step was removed from CI, so `testing/pr_preflight.py` runs
here, before the merge, and a body it refuses is a refusal in this script.

    python3 testing/merge_pr.py 170
python3 testing/merge_pr.py --skip-preflight 170

What it refuses, naming the check and the state it saw:

  * a PR body that `testing/pr_preflight.py` refuses, under the gate's own
    finding codes — the same body a pull-request scope of the gate would
    refuse. It runs before the merge, with `--dry-run`, so a body that needs an
    adjudication answer exits 3 and warns instead of blocking: a dry run is
    never a pass, and the merge must not wait on a local adjudicator. Only
    deterministic findings block. `--skip-preflight` is the owner's override,
    not a worker default;
  * a head that is not OPEN, or is a draft;
  * any check whose latest run on the head is not SUCCESS — pending, queued,
    skipped, cancelled, neutral and failed all count;
  * no checks at all: silence is not proof;
  * `mergeStateStatus` other than CLEAN. UNSTABLE means GitHub is still
    evaluating something, BLOCKED means a required review or check is unmet,
    BEHIND means the base moved, DIRTY means it conflicts. BEHIND is the one
    state this script can clear itself, and only when it is the sole refusal:
    the branch is updated server-side once and the head is re-polled on a
    bounded budget (see below);
  * a change that already landed: the head is an ancestor of `origin/main`, a
    merged PR carries that exact head, or a merged PR has the same file set and
    the same patch (the duplicate-work case, which costs a run and a closed PR);
  * a head that moved between the check read and the merge. The re-read catches
    the slow case; `--match-head-commit` makes GitHub itself refuse the rest.

The latest run per check name is the one GitHub evaluates, so an older red run
of the same name that a re-run turned green does not brick the merge; a red run
that is still the latest does.

It never waits for a check to finish on the first read. A worker that merges is
done working, and a pending run is a refusal, not a reason to sleep. The one
wait is the BEHIND recovery: when BEHIND is the only refusal, the branch is
updated server-side through `PUT pulls/<n>/update-branch` with
`expected_head_sha` pinned to the head just read — the compare-and-swap means a
concurrent push is refused by GitHub instead of being silently rebased — and
the head is re-polled until it is CLEAN or the budget runs out.

The budget is measured, not assumed: `max(200 s, 2 × the last completed
`pipeline` job)`, read from the run API. An update restarts the whole pipeline,
so a budget shorter than one run refuses a healthy head — on 2026-12-05 the job
measured 2 m 32-44 s on three green runs, #154/#160/#166 were refused mid-run at
the old fixed 200 s, and #166 merged on the next invocation untouched.

Two update attempts per invocation is the cap. When the first re-poll spends its
budget with the head still BEHIND — the base moved again while the update ran —
one more update is issued, pinned to the head just read. A base that moves a
third time ends in a refusal, never in a rebase loop.

That refusal says which of the two it was: `base-moved` when the re-poll ended
with the head still BEHIND, `in-progress` when a check was still running when
the budget expired. They are different problems and only one belongs to the
pull request. No other refusal is cleared by the wait: a red, draft, dirty or
already-landed pull request refuses exactly as before. There is no bypass flag:
a merge on a red head is an owner decision made in the open, not a flag a
worker flips.

The merge is a squash pinned to the sha that was checked. The branch is deleted
afterwards through the API, and a deletion failure is a warning, never a failed
merge: a local worktree holding the branch must not turn a merge that happened
into a line that reads as if it did not.

One line of evidence goes to stdout for the completion summary to quote:

    merge_pr: pr=#170 head=abc1234 merge=def8901 checks=pipeline:SUCCESS,...

Exit codes: 0 merged, 1 refused, 2 usage, a gh failure, or a merge whose
outcome the read-back could not confirm.
"""
from __future__ import annotations

import json
import posixpath
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# `gh pr view` needs every field the decision reads. `files` is what the
# duplicate check compares, `mergeCommit` is the evidence after the merge.
VIEW_FIELDS = (
    "number,state,isDraft,headRefOid,headRefName,mergeStateStatus,"
    "statusCheckRollup,files,mergeCommit"
)
# Merged PRs are compared against the candidate. The cap is a judgement: a
# duplicate card re-opens a change its neighbour just landed, so the twin is
# recent. A hundred records is seconds, and the patch comparison only runs for
# the ones whose file set already matches.
MERGED_LIMIT = 100
EVIDENCE = "merge_pr:"
SHORT = 9

# `mergeStateStatus` values and why each is not CLEAN. UNKNOWN is "GitHub has
# not finished computing" — refusing it is the point of the card: the state is
# named rather than assumed.
MERGE_STATE_REASONS = {
    "UNSTABLE": "GitHub is still evaluating some checks",
    "BLOCKED": "a required review or check is unmet",
    "BEHIND": "the base branch moved; rebase before merging",
    "DIRTY": "the head conflicts with the base",
    "DRAFT": "the pull request is a draft",
    "UNKNOWN": "GitHub has not finished computing the merge state",
    "HAS_HOOKS": "a pre-receive hook on the base branch must run",
}

# The BEHIND recovery. One server-side update, then a measured wait: the queue
# lands a sibling every few minutes, so a PR that goes BEHIND mid-queue would
# otherwise need a human hand-rebase at the busiest moment.
#
# The budget is sized by measurement, not by the day it was written. An
# update-branch restarts the whole pipeline, so the wait must outlast one run:
# on 2026-12-05 the `pipeline` job measured 2 m 32 s, 2 m 37 s and 2 m 44 s on
# three green runs, and the old fixed 200 s refused healthy heads mid-run
# (#154, #160, #166 — #166 merged on the next invocation untouched).
# `pipeline_seconds()` reads the last completed run and `behind_budget()`
# doubles it with a floor, so the wait tracks a pipeline that gets slower
# without anyone editing a constant.
BEHIND_FLOOR_SECONDS = 200.0
BEHIND_PIPELINE_FACTOR = 2.0
# Two updates, because a base that moves twice inside one run is a fault to
# report, not a third rebase. Every update is pinned to the head it read.
BEHIND_UPDATE_ATTEMPTS = 2
UPDATE_POLL_SECONDS = 10.0
# A poll cap independent of the clock: a caller that injects a clock which does
# not advance must still terminate.
UPDATE_MAX_POLLS = 64
# A check in one of these is still running, so the wait continues. Every other
# non-SUCCESS state is terminal and refuses immediately.
PENDING_STATES = {
    "QUEUED", "IN_PROGRESS", "WAITING", "PENDING", "REQUESTED", "EXPECTED",
    "NO_STATUS",
}


@dataclass
class Refusal:
    """A reason not to merge, with the code a test can match on."""

    code: str
    detail: str


class GhError(Exception):
    """`gh` failed in a way that is not a refusal (no token, no such PR)."""


def run(argv: list[str], stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, input=stdin)


class Gh:
    """The `gh` calls the decision needs, each one place and each one typed."""

    def __init__(self, cwd: Path):
        self.cwd = cwd

    def _call(self, args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["gh"] + args, cwd=self.cwd, capture_output=True, text=True, input=stdin
        )

    def view(self, pr: int, fields: str = VIEW_FIELDS) -> dict:
        proc = self._call(["pr", "view", str(pr), "--json", fields])
        if proc.returncode:
            raise GhError(proc.stderr.strip() or f"gh pr view {pr} failed")
        return json.loads(proc.stdout)

    def pr_body(self, pr: int) -> str:
        """The intended PR body, read from the pull request, not from a file.

        The preflight judges the body that will be merged. A local file would
        be the worker's copy of it, which can drift from what was pushed.
        """
        proc = self._call(["pr", "view", str(pr), "--json", "body"])
        if proc.returncode:
            raise GhError(proc.stderr.strip() or f"gh pr view {pr} --json body failed")
        return json.loads(proc.stdout).get("body") or ""

    def pr_files(self, pr: int) -> list[str]:
        """The changed paths, as the pull request reports them.

        The preflight decides which capability scripts the body has to prove,
        and that is a property of the diff, not of this checkout.
        """
        proc = self._call(["pr", "view", str(pr), "--json", "files"])
        if proc.returncode:
            raise GhError(proc.stderr.strip() or f"gh pr view {pr} --json files failed")
        data = json.loads(proc.stdout)
        return [str(row["path"]) for row in (data.get("files") or []) if row.get("path")]

    def merged(self) -> list[dict]:
        proc = self._call([
            "pr", "list", "--state", "merged", "--limit", str(MERGED_LIMIT),
            "--json", "number,title,headRefOid,files",
        ])
        if proc.returncode:
            raise GhError(proc.stderr.strip() or "gh pr list --state merged failed")
        return json.loads(proc.stdout)

    def diff(self, pr: int) -> str:
        proc = self._call(["pr", "diff", str(pr)])
        if proc.returncode:
            raise GhError(proc.stderr.strip() or f"gh pr diff {pr} failed")
        return proc.stdout

    def merge(self, pr: int, head: str) -> subprocess.CompletedProcess:
        # `--match-head-commit` is the API's `sha` guard: GitHub answers 409 if
        # the head moved after the checks were read, so the race is closed by
        # the server rather than by the gap between two local reads.
        return self._call([
            "pr", "merge", str(pr), "--squash", "--match-head-commit", head,
        ])

    def update_branch(self, slug: str, pr: int, head: str) -> subprocess.CompletedProcess:
        # `expected_head_sha` is the API's compare-and-swap: a head that moved
        # after it was read makes GitHub answer 422 instead of rebasing a sha
        # the checks never described. `gh pr update-branch` is not used because
        # this CLI version prints its usage instead of running.
        return self._call([
            "api", "-X", "PUT", f"repos/{slug}/pulls/{pr}/update-branch",
            "-f", f"expected_head_sha={head}",
        ])

    def _api_json(self, path: str) -> dict:
        proc = self._call(["api", path])
        if proc.returncode:
            raise GhError(proc.stderr.strip() or f"gh api {path} failed")
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise GhError(f"gh api {path} printed no JSON: {exc}") from exc

    def pipeline_seconds(self) -> float | None:
        """The last completed `pipeline` job's duration, or None.

        The BEHIND budget is a multiple of this, so a pipeline that got slower
        moves the budget with it instead of being refused mid-run. The runs
        endpoint lists newest first; the first completed run carrying a
        `pipeline` job answers. Every failure is a missing measurement, never a
        failed merge: the caller floors it and the refusal says so.
        """
        try:
            slug = self.slug()
            runs = self._api_json(
                f"repos/{slug}/actions/workflows/ci.yml/runs"
                "?per_page=10&status=completed"
            )
        except GhError:
            return None
        for run in runs.get("workflow_runs") or []:
            if str(run.get("conclusion") or "") not in ("success", "failure"):
                continue
            try:
                jobs = self._api_json(
                    f"repos/{slug}/actions/runs/{run.get('id')}/jobs?per_page=50"
                )
            except GhError:
                continue
            for job in jobs.get("jobs") or []:
                if str(job.get("name") or "") != "pipeline":
                    continue
                seconds = _seconds_between(job.get("started_at"), job.get("completed_at"))
                if seconds is not None and seconds > 0:
                    return seconds
        return None

    def delete_branch(self, slug: str, branch: str) -> subprocess.CompletedProcess:
        return self._call([
            "api", "-X", "DELETE", f"repos/{slug}/git/refs/heads/{branch}",
        ])

    def slug(self) -> str:
        proc = self._call(["repo", "view", "--json", "nameWithOwner"])
        if proc.returncode:
            raise GhError(proc.stderr.strip() or "gh repo view failed")
        return json.loads(proc.stdout)["nameWithOwner"]


class Git:
    """The two local git questions: is this head already in main, and what is
    the patch id of a diff. Both answer `None` when the question cannot be
    asked (no origin/main, no commit, no git binary), because a failed probe
    must not be reported as a clean answer."""

    def __init__(self, cwd: Path):
        self.cwd = cwd

    def _git(self, args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                ["git"] + args, cwd=self.cwd, capture_output=True, text=True, input=stdin
            )
        except FileNotFoundError:
            return subprocess.CompletedProcess(["git"] + args, 127, "", "git missing")

    def in_main(self, head: str) -> bool | None:
        if self._git(["cat-file", "-e", f"{head}^{{commit}}"]).returncode:
            # A PR head is often not local: fetch it, then ask again.
            self._git(["fetch", "--quiet", "origin", head])
            if self._git(["cat-file", "-e", f"{head}^{{commit}}"]).returncode:
                return None
        proc = self._git(["merge-base", "--is-ancestor", head, "origin/main"])
        if proc.returncode == 0:
            return True
        if proc.returncode == 1:
            return False
        return None

    def patch_id(self, diff: str) -> str | None:
        if not diff.strip():
            return None
        proc = self._git(["patch-id", "--stable"], stdin=diff)
        line = proc.stdout.strip().splitlines()
        return line[0].split()[0] if line else None

    def refresh_main(self) -> None:
        self._git(["fetch", "--quiet", "origin", "main"])


def latest_conclusions(rollup: list[dict]) -> dict[str, str]:
    """The latest state per check name, which is what GitHub evaluates.

    A head sha can carry several runs of one job (a re-run of the workflow).
    Taking the newest is what the checks page and required-check evaluation do;
    "any run ever red" would refuse a head a re-run already proved green, and
    no worker can fix a run that is no longer the latest.
    """
    states: dict[str, tuple[str, str]] = {}
    for index, item in enumerate(rollup or []):
        if item.get("__typename") == "StatusContext" or (
            "context" in item and "name" not in item
        ):
            name = item.get("context") or "?"
            state = str(item.get("state") or "NO_STATE").upper()
        else:
            name = item.get("name") or "?"
            if str(item.get("status") or "").upper() != "COMPLETED":
                state = str(item.get("status") or "NO_STATUS").upper()
            else:
                state = str(item.get("conclusion") or "NO_CONCLUSION").upper()
        when = str(item.get("startedAt") or item.get("completedAt") or index)
        previous = states.get(name)
        if previous is None or when >= previous[0]:
            states[name] = (when, state)
    return {name: state for name, (_, state) in states.items()}


def check_refusals(view: dict) -> list[Refusal]:
    """The head itself: open, not a draft, every check green, clean merge state."""
    refusals: list[Refusal] = []
    state = str(view.get("state") or "").upper()
    if state != "OPEN":
        refusals.append(Refusal("state", f"the pull request is {state or 'in an unknown state'}, not OPEN"))
        return refusals
    if view.get("isDraft"):
        refusals.append(Refusal("draft", "the pull request is a draft"))
    conclusions = latest_conclusions(view.get("statusCheckRollup") or [])
    if not conclusions:
        refusals.append(Refusal("no-checks", "no check has run on this head; nothing proved it"))
    else:
        for name in sorted(conclusions):
            if conclusions[name] != "SUCCESS":
                refusals.append(Refusal(
                    "check",
                    f"check {name!r} is {conclusions[name]}, not SUCCESS",
                ))
    merge_state = str(view.get("mergeStateStatus") or "UNKNOWN").upper()
    if merge_state != "CLEAN":
        why = MERGE_STATE_REASONS.get(merge_state, "it is not CLEAN")
        refusals.append(Refusal(
            "merge-state", f"mergeStateStatus is {merge_state}: {why}",
        ))
    return refusals


def behind_only(refusals: list[Refusal]) -> bool:
    """BEHIND is recoverable only when nothing else refuses the head."""
    return (
        len(refusals) == 1
        and refusals[0].code == "merge-state"
        and refusals[0].detail.startswith("mergeStateStatus is BEHIND: ")
    )


def _seconds_between(start: str | None, end: str | None) -> float | None:
    """Wall seconds between two GitHub timestamps, or None if either is absent."""
    if not start or not end:
        return None
    try:
        first = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        last = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (last - first).total_seconds()


def behind_budget(measured: float | None) -> float:
    """One update's re-poll budget: twice the observed pipeline, floored.

    `measured` is `Gh.pipeline_seconds()`. None means the run API could not
    answer, and the floor is the old constant rather than a guess about the new
    one. The doubling is one full re-run plus room for the self-hosted queue.
    """
    if measured is None or measured <= 0:
        return BEHIND_FLOOR_SECONDS
    return max(BEHIND_FLOOR_SECONDS, BEHIND_PIPELINE_FACTOR * measured)


def recover_behind(pr: int, view: dict, gh: Gh, *, budget: float | None = None,
                   attempts: int = BEHIND_UPDATE_ATTEMPTS,
                   sleep=time.sleep, clock=time.monotonic) -> tuple[dict | None, list[Refusal]]:
    """Update the branch, wait a measured budget, retry once on a moved base.

    Returns `(clean_view, [])` when the head comes back green and clean, else
    `(None, refusals)`. Every update is pinned to the head just read, so a
    concurrent push is a loud 422 rather than a silent rebase. At most
    `attempts` updates run per invocation: a base that moves again inside the
    budget gets one more attempt, and a third move is a refusal rather than a
    rebase loop.

    The refusal names the failure. `base-moved` is the re-poll ending with the
    head still BEHIND; `in-progress` is a check still running when the budget
    expired. They are different problems, and only one is the PR's fault.
    """
    if budget is None:
        budget = behind_budget(gh.pipeline_seconds())
    last: dict = view
    heads: list[str] = []
    for attempt in range(1, attempts + 1):
        head = str(last.get("headRefOid") or "")
        heads.append(head)
        attempted = f"an update-branch of {head[:SHORT]} was attempted"
        proc = gh.update_branch(gh.slug(), pr, head)
        if proc.returncode:
            lines = (proc.stderr or proc.stdout).strip().splitlines()
            detail = lines[0] if lines else "gh printed nothing"
            return None, [Refusal(
                "update-failed",
                f"mergeStateStatus is BEHIND: {MERGE_STATE_REASONS['BEHIND']}. "
                f"{attempted} and GitHub refused it: {detail}",
            )]

        deadline = clock() + budget
        for _ in range(UPDATE_MAX_POLLS):
            last = gh.view(pr)
            state = str(last.get("state") or "").upper()
            if state != "OPEN":
                return None, [Refusal(
                    "state",
                    f"the pull request is {state}, not OPEN after {attempted}",
                )]
            conclusions = latest_conclusions(last.get("statusCheckRollup") or [])
            terminal = [
                name for name in sorted(conclusions)
                if conclusions[name] != "SUCCESS" and conclusions[name] not in PENDING_STATES
            ]
            if terminal:
                return None, [
                    Refusal("check", f"check {name!r} is {conclusions[name]}, "
                                     f"not SUCCESS after {attempted}")
                    for name in terminal
                ]
            merge_state = str(last.get("mergeStateStatus") or "UNKNOWN").upper()
            if merge_state == "CLEAN" and conclusions:
                return last, []
            if merge_state in ("DIRTY", "DRAFT") or last.get("isDraft"):
                return None, [Refusal(
                    "merge-state",
                    f"mergeStateStatus is {merge_state}: "
                    f"{MERGE_STATE_REASONS.get(merge_state, 'it is not CLEAN')}; "
                    f"{attempted} and the state is not waiting",
                )]
            remaining = deadline - clock()
            if remaining <= 0:
                break
            sleep(min(UPDATE_POLL_SECONDS, remaining))

        # The budget is spent. BEHIND here means the base moved again while the
        # update's run was going, so a fresh head exists to pin a second update
        # to. Anything else — a check still running — is not helped by another
        # update, which would restart the run it is waiting on.
        if str(last.get("mergeStateStatus") or "").upper() == "BEHIND" and attempt < attempts:
            continue
        break

    conclusions = latest_conclusions(last.get("statusCheckRollup") or [])
    merge_state = str(last.get("mergeStateStatus") or "UNKNOWN").upper()
    pending = sorted(
        (name, conclusions[name]) for name in conclusions
        if conclusions[name] in PENDING_STATES
    )
    tried = " then ".join(head[:SHORT] for head in heads)
    note = (f"update-branch was attempted {len(heads)} time(s), pinned to {tried}, "
            f"and the head did not come back CLEAN within {budget:.0f}s per attempt")
    if merge_state == "BEHIND":
        return None, [Refusal(
            "base-moved",
            f"mergeStateStatus is BEHIND: {MERGE_STATE_REASONS['BEHIND']}. {note}; "
            f"the base moved again after the last update, so the head is behind "
            f"the base it would land on",
        )]
    if pending:
        names = ", ".join(f"{name!r} is {state}" for name, state in pending)
        return None, [Refusal(
            "in-progress",
            f"mergeStateStatus is {merge_state} and check {names}. {note}; "
            f"in-progress: the run had not finished when the budget expired",
        )]
    refusals = check_refusals(last)
    if not refusals:
        refusals = [Refusal("merge-state", f"mergeStateStatus is {merge_state}")]
    return None, [Refusal(r.code, f"{note}: {r.detail}") for r in refusals]


def duplicate_refusals(view: dict, gh: Gh, git: Git) -> list[Refusal]:
    """A change that already landed is not a merge, it is a repeat."""
    head = str(view.get("headRefOid") or "")
    number = view.get("number")
    refusals: list[Refusal] = []
    merged = gh.merged()
    for other in merged:
        if other.get("headRefOid") == head:
            refusals.append(Refusal(
                "duplicate-head",
                f"head {head[:SHORT]} is already merged as #{other.get('number')}",
            ))
            break
    if git.in_main(head) is True:
        refusals.append(Refusal(
            "duplicate-ancestor",
            f"head {head[:SHORT]} is already an ancestor of origin/main",
        ))
    paths = sorted(str(f.get("path")) for f in view.get("files") or [])
    if paths:
        ours = None
        for other in merged:
            other_paths = sorted(str(f.get("path")) for f in other.get("files") or [])
            if other_paths != paths or other.get("number") == number:
                continue
            if ours is None:
                ours = git.patch_id(gh.diff(int(number or 0)))
            theirs = git.patch_id(gh.diff(int(other.get("number") or 0)))
            if ours and ours == theirs:
                refusals.append(Refusal(
                    "duplicate-patch",
                    f"the same file set and the same patch as merged "
                    f"#{other.get('number')} ({', '.join(paths)})",
                ))
                break
    return refusals


def evidence_line(view: dict, merge_sha: str, conclusions: dict[str, str]) -> str:
    checks = ",".join(f"{name}:{conclusions[name]}" for name in sorted(conclusions))
    return (
        f"{EVIDENCE} pr=#{view.get('number')} head={str(view.get('headRefOid'))[:SHORT]} "
        f"merge={merge_sha[:SHORT]} checks={checks}"
    )


def report_refusals(pr: int, refusals: list[Refusal]) -> int:
    for refusal in refusals:
        print(f"REFUSED: #{pr} {refusal.detail} [{refusal.code}]", file=sys.stderr)
    print(f"refused: #{pr}: {refusals[0].detail}", file=sys.stderr)
    return 1


# The codes a dry-run preflight can only answer with a judgement: exit 3 says the
# adjudicator would have had to rule. They are not findings and never block.
_ADJUDICATOR_CODES = ("adjudicator-unavailable", "adjudication-refused")


def preflight_refusals(pr: int, gh, root: Path) -> list[Refusal]:
    """Refuse a PR body `testing/pr_preflight.py` would refuse.

    The preflight is the gate's own entry point, not a copy of its rules: it
    calls `process_watchdog.assess`, the same function the pull-request scope
    uses. It runs with `--dry-run`, so a body that needs an adjudication answer
    exits 3 rather than waiting on a model — and exit 3 with no deterministic
    finding is a warning, not a block, because a dry run is never a pass and a
    merge must not hinge on a local adjudicator being up. Exit 1 blocks on the
    deterministic findings by name; exit 2 is a tool failure and refuses.
    """
    body = gh.pr_body(pr)
    paths = ",".join(gh.pr_files(pr))
    # The script is addressed by the module's own location so the check works
    # from any working directory, not only the repository root.
    script = Path(root) / "testing" / "pr_preflight.py"
    cmd = [sys.executable, str(script), "--body", body,
           "--root", str(root), "--json", "--dry-run"]
    if paths:
        cmd.append(f"--changed={paths}")
    proc = run(cmd)
    if proc.returncode == 0:
        return []
    if proc.returncode == 2:
        return [Refusal("preflight-no-body", "PR body is empty")]
    findings = (json.loads(proc.stdout) if proc.stdout.strip() else {}).get("findings") or []
    deterministic = sorted({
        row["code"] for row in findings
        if row.get("code") not in _ADJUDICATOR_CODES
    })
    if proc.returncode == 3 and not deterministic:
        print(f"merge_pr: warning: #{pr} preflight could not adjudicate "
              f"(exit 3, no deterministic finding); proceeding", file=sys.stderr)
        return []
    return [Refusal("preflight",
                    f"pr_preflight findings: {', '.join(deterministic) or f'exit-{proc.returncode}'}")]



# The lane fence. The unattended lane may repair the project; it may not move
# a golden unattended. Ian's ruling (2026-12-07) narrows the trigger to actual
# golden changes only: a root permit is required IFF the diff touches a stored
# golden fixture path below. Routine served-surface edits — wow-site/view.py,
# shape.py, server.py, the render, wow-site/data/roadmap.json,
# docs/design-system.md — are not fenced. site_gates.py fences what those edits
# do to a frozen page: a render change that moves a golden goes red there, and
# blessing the move means touching the golden path, which is this fence. A
# scoped sudoers grant was considered and NOT adopted (Ian, 2026-12-07): the
# boundary stays the root-owned permit file no worker can write.
REPAIR_BRANCH = re.compile(r"^lane/repair-")

# Every stored golden in the tree, enumerated (2026-12-07, from
# site_gates.py's GOLDEN_CASES constants and `git ls-files`):
#
# The nine frozen site pages `--check` compares byte-for-byte, stored under
# testing/fixtures/chat-read-model/golden/ (GOLDEN_DIR in site_gates.py):
#   SEARCH_GOLDEN   search-thunder.html
#   item-<GOLDEN_ITEM>.html   item-868.html
#   SET_GOLDEN      set-1.html
#   SPELL_GOLDEN    spell-1022.html
#   PLAN_GOLDEN     plan-canary.html
#   GOLDEN_LEVELING leveling-48-alliance.html
#   ASK_GOLDEN      ask-thunderfury.html
#   THANKS_GOLDEN   thanks.html
#   TIMELINE_GOLDEN timeline.html
# plus the module goldens other gates compare against:
#   wow-leveling/tests/golden/douglas-falcon/ (evidence.json, pack.json,
#     plan.md and the seven guides under guides/)
#   wow-timeline/tests/golden/ (fixture-timeline.json,
#     ledger-1.60.1.1000.json, ledger-1.60.1.1010.json, server.json)
# The self-test proves every path below matches GOLDEN_FENCE and exists in
# the tree, so the enumeration cannot quietly rot.
GOLDEN_PATHS = (
    "testing/fixtures/chat-read-model/golden/ask-thunderfury.html",
    "testing/fixtures/chat-read-model/golden/item-868.html",
    "testing/fixtures/chat-read-model/golden/leveling-48-alliance.html",
    "testing/fixtures/chat-read-model/golden/plan-canary.html",
    "testing/fixtures/chat-read-model/golden/search-thunder.html",
    "testing/fixtures/chat-read-model/golden/set-1.html",
    "testing/fixtures/chat-read-model/golden/spell-1022.html",
    "testing/fixtures/chat-read-model/golden/thanks.html",
    "testing/fixtures/chat-read-model/golden/timeline.html",
    "wow-leveling/tests/golden/douglas-falcon/evidence.json",
    "wow-leveling/tests/golden/douglas-falcon/guides/00-07-un-goro-crater.guide",
    "wow-leveling/tests/golden/douglas-falcon/guides/01-01-burning-steppes.guide",
    "wow-leveling/tests/golden/douglas-falcon/guides/02-02-felwood.guide",
    "wow-leveling/tests/golden/douglas-falcon/guides/03-03-winterspring.guide",
    "wow-leveling/tests/golden/douglas-falcon/guides/04-04-western-plaguelands.guide",
    "wow-leveling/tests/golden/douglas-falcon/guides/05-mount-hyjal.guide",
    "wow-leveling/tests/golden/douglas-falcon/guides/06-06-silithus.guide",
    "wow-leveling/tests/golden/douglas-falcon/pack.json",
    "wow-leveling/tests/golden/douglas-falcon/plan.md",
    "wow-timeline/tests/golden/fixture-timeline.json",
    "wow-timeline/tests/golden/ledger-1.60.1.1000.json",
    "wow-timeline/tests/golden/ledger-1.60.1.1010.json",
    "wow-timeline/tests/golden/server.json",
)

# The dirs above, as a fence: any golden dir under testing/fixtures/ (a
# `<name>-golden/` today, chat-read-model/golden/ included) and any module's
# tests/golden/. A golden added tomorrow inside one of those dirs is fenced
# without anyone editing this line; a golden added in a brand-new shape
# belongs in GOLDEN_PATHS above and in this regex, in the same change.
GOLDEN_FENCE = re.compile(
    r"^testing/fixtures/(?:[^/]+/)*[^/]*golden[^/]*/"
    r"|^[^/]+/tests/golden/"
)


DESIGN_PERMIT = Path("/etc/notthott/design-permit")

# The CSS_ONLY standing permit is folded into the narrower trigger, not kept
# as a carve-out: a CSS-only diff touches no golden path, so lane_refusals
# returns [] for it at the touched==[] check below, exactly as the standing
# permit passed it. The old flat-file restriction (`wow-site/static/*.css`
# only, no nesting) was the boundary of an exception to the broad wow-site/
# fence; with the fence narrowed to goldens, a nested stylesheet is still not
# a golden, and design_gate/site_gates fence what it does to a frozen page.


def permit_entries(text: str) -> set[tuple[str, str]]:
    """`"<pr> <head>"` pairs from the permit file's whitespace-separated tokens."""
    tokens = text.split()
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def design_permitted(pr: int, head: str, path: Path | None = None,
                     require_root: bool = True) -> bool:
    """True only when a root-owned permit names this PR at this exact head.

    This is the one boundary a worker cannot cross. A branch name, a label or a
    flag would all be reachable by the process the fence exists to stop; a file
    under /etc written by hand under sudo is not. A permit for an older head does
    not carry over, because a rebase is a new head and maybe new content.
    """
    permit = Path(path) if path else DESIGN_PERMIT
    try:
        stat = permit.stat()
    except OSError:
        return False
    if require_root and (stat.st_uid != 0 or (stat.st_mode & 0o222)):
        return False
    try:
        entries = permit_entries(permit.read_text(encoding="utf-8"))
    except OSError:
        return False
    return any(number == str(pr) and sha.startswith(head[:12])
               for number, sha in entries)


def lane_refusals(view: dict, gh, root: Path) -> list[Refusal]:
    """Refuse any PR, on any branch, whose diff moves a stored golden.

    Every branch is fenced. A worker opens its PR on whatever branch its card
    implies, so a branch-name rule was a rule about the author's etiquette rather
    than about the files in the diff. The trigger is the golden path itself
    (Ian, 2026-12-07): only a diff touching a GOLDEN_FENCE path needs the
    root-owned permit naming the exact PR and head, which no unattended
    process can write. A routine view.py/shape.py/server.py/render/
    roadmap.json edit that leaves every golden byte alone passes here and
    merges on green checks — site_gates.py is the red gate that fences its
    render drift, and blessing a moved golden is the touch that needs the
    permit.
    """
    # Paths are normalized before matching: the fence judges the path git will
    # write, not the spelling a caller happened to use. Without this,
    # `wow-site/../testing/fixtures/chat-read-model/golden/item-868.html`, a
    # leading `./` or a doubled slash all read as not-a-golden while naming
    # one (adversarial canaries below; attack recorded in the PR body).
    changed = [posixpath.normpath(path)
               for path in gh.pr_files(view.get("number") or 0)]
    touched = [path for path in changed if GOLDEN_FENCE.match(path)]
    if not touched:
        return []
    number = int(view.get("number") or 0)
    head = str(view.get("headRefOid") or "")
    if design_permitted(number, head):
        return []
    # No CSS-only carve-out below: a stylesheet touches no golden path, so it
    # returned [] above. The old CSS_ONLY standing permit is folded into the
    # narrower trigger (see GOLDEN_FENCE).
    listing = ", ".join(sorted(touched)[:4]) + (" ..." if len(touched) > 4 else "")
    return [Refusal("design-permit-missing",
                    f"#{number} at {head[:9]} moves a golden fixture ({listing}); "
                    f"an unattended merge needs a root permit naming this exact head: "
                    f"sudo python3 testing/trust_root.py --permit-design {number} {head}")]

def merge(pr: int, gh: Gh, git: Git, *, budget: float | None = None,
          sleep=time.sleep, clock=time.monotonic, skip_preflight: bool = False,
          root: Path | None = None) -> int:
    """Read, decide, re-read, merge, read back. The order is the guarantee.

    The body preflight and the `origin/main` refresh live here rather than in
    `main()`, because every caller must get them — `land.py` calls this
    function directly, and a gate that only the attended entry point enforces
    is a hole in the unattended one. `skip_preflight` is the owner's override
    and it travels with the call, so a bypass is visible at the call site
    instead of being read out of argv somewhere below.
    """
    if not skip_preflight:
        try:
            refusals = preflight_refusals(
                pr, gh, Path(root) if root else Path(__file__).resolve().parents[1])
        except GhError as exc:
            print(f"merge_pr: {exc}", file=sys.stderr)
            return 2
        if refusals:
            return report_refusals(pr, refusals)

    # A duplicate is judged against what main holds now: a stale origin/main
    # says a landed change is still open.
    git.refresh_main()

    first = gh.view(pr)
    fenced = lane_refusals(first, gh,
                           Path(root) if root else Path(__file__).resolve().parents[1])
    if fenced:
        return report_refusals(pr, fenced)
    refusals = check_refusals(first)
    if refusals:
        if not behind_only(refusals):
            return report_refusals(pr, refusals)
        # BEHIND is the one state we can clear ourselves, and only if nothing
        # else refuses the head: a landed duplicate, a draft or a red check
        # must not be rebased to buy a green line.
        landed = duplicate_refusals(first, gh, git)
        if landed:
            return report_refusals(pr, refusals + landed)
        recovered, failed = recover_behind(
            pr, first, gh, budget=budget, sleep=sleep, clock=clock,
        )
        if failed:
            return report_refusals(pr, failed)
        assert recovered is not None  # a refusal is the only None return
        first = recovered
        refusals = check_refusals(first)
        if refusals:
            return report_refusals(pr, refusals)

    refusals = duplicate_refusals(first, gh, git)
    if refusals:
        return report_refusals(pr, refusals)

    head = str(first.get("headRefOid") or "")
    conclusions = latest_conclusions(first.get("statusCheckRollup") or [])

    # Re-read immediately before the merge: a head that moved while the checks
    # were being compared carries checks that no longer describe it, and a
    # merge state that stopped being CLEAN is GitHub saying "not now".
    again = gh.view(pr, "headRefOid,mergeStateStatus,state")
    if str(again.get("headRefOid") or "") != head:
        return report_refusals(pr, [Refusal(
            "head-moved",
            f"head moved from {head[:SHORT]} to {str(again.get('headRefOid'))[:SHORT]} "
            f"after the checks were read; the green ones describe the old sha",
        )])
    moved_state = str(again.get("mergeStateStatus") or "UNKNOWN").upper()
    if moved_state != "CLEAN" or str(again.get("state") or "").upper() != "OPEN":
        return report_refusals(pr, [Refusal(
            "merge-state",
            f"mergeStateStatus became {moved_state} on re-read",
        )])

    merged = gh.merge(pr, head)
    if merged.returncode:
        text = f"{merged.stdout}\n{merged.stderr}".strip()
        if re.search(r"(?i)head commit|match-head-commit|409|not mergeable", text):
            return report_refusals(pr, [Refusal(
                "head-moved", f"GitHub refused the pinned head {head[:SHORT]}: {text.splitlines()[0]}",
            )])
        print(f"merge_pr: #{pr} gh pr merge failed: {text}", file=sys.stderr)
        return 2

    branch = str(first.get("headRefName") or "")
    after = gh.view(pr, "number,state,mergeCommit")
    if str(after.get("state") or "").upper() != "MERGED":
        print(
            f"merge_pr: #{pr} gh reported success but the read-back says "
            f"{after.get('state')}; verify on GitHub before claiming this merge",
            file=sys.stderr,
        )
        return 2
    commit = after.get("mergeCommit") or {}
    merge_sha = str(commit.get("oid") or "")
    if not merge_sha:
        print(f"merge_pr: #{pr} is MERGED but carries no merge sha; verify on GitHub", file=sys.stderr)
        return 2

    if branch:
        deleted = gh.delete_branch(gh.slug(), branch)
        if deleted.returncode:
            # Not a failed merge: the merge already happened and is evidenced
            # below. A worktree holding the branch is the usual cause, and the
            # worker can delete it whenever the worktree is gone.
            print(
                f"merge_pr: warning: merged, but deleting branch {branch!r} failed: "
                f"{(deleted.stderr or deleted.stdout).strip().splitlines()[0] if (deleted.stderr or deleted.stdout).strip() else 'no output'}",
                file=sys.stderr,
            )
    print(evidence_line(dict(first, headRefOid=head), merge_sha, conclusions))
    return 0


# --------------------------------------------------------------------------
# Self-test: the canaries the pipeline runs, offline and without a repository.


CLEAN_BODY = (
    "Skill-use: not-applicable — docs only, no capability script touched.\n"
)
BAD_BODY = "Fix the thing.\n"


class FakeGh:
    """A `gh` shaped like the real one, answering from scripted views.

    The three view shapes are told apart by their fields, exactly as the real
    calls are: the first read wants the rollup, the re-read wants only the head
    and merge state, the read-back wants the merge commit.
    """

    def __init__(self, views: list[dict], merged: list[dict] | None = None,
                 diffs: dict[int, str] | None = None, merge_fails: str = "",
                 delete_fails: str = "", update_fails: str = "",
                 pipeline_seconds: float | None = None,
                 body: str = CLEAN_BODY, files: list[str] | None = None):
        self.views = list(views)
        self.merged_list = merged or []
        self.diffs = diffs or {}
        self.merge_fails = merge_fails
        self.delete_fails = delete_fails
        self.update_fails = update_fails
        self.pipeline_measurement = pipeline_seconds
        self.body = body
        self.files = ["README.md"] if files is None else list(files)
        self.pr_body_calls = 0
        self.refreshes = 0
        self.measured = 0
        self.merges: list[tuple[int, str]] = []
        self.updates: list[tuple[str, int, str]] = []

    def pr_body(self, pr: int) -> str:
        self.pr_body_calls += 1
        return self.body

    def pr_files(self, pr: int) -> list[str]:
        return list(self.files)

    def _next(self, kind: str) -> dict:
        for index, view in enumerate(self.views):
            if view.get("__kind") == kind:
                return self.views.pop(index)
        raise AssertionError(f"no {kind} view left: {self.views}")

    def view(self, pr: int, fields: str = VIEW_FIELDS) -> dict:
        if "statusCheckRollup" in fields:
            kind = "first"
        elif "mergeCommit" in fields:
            kind = "after"
        else:
            kind = "again"
        return self._next(kind)

    def pipeline_seconds(self) -> float | None:
        self.measured += 1
        return self.pipeline_measurement

    def merged(self) -> list[dict]:
        return self.merged_list

    def diff(self, pr: int) -> str:
        return self.diffs.get(pr, "")

    def merge(self, pr: int, head: str) -> subprocess.CompletedProcess:
        self.merges.append((pr, head))
        if self.merge_fails:
            return subprocess.CompletedProcess(["gh"], 1, "", self.merge_fails)
        return subprocess.CompletedProcess(["gh"], 0, "", "")

    def update_branch(self, slug: str, pr: int, head: str) -> subprocess.CompletedProcess:
        self.updates.append((slug, pr, head))
        if self.update_fails:
            return subprocess.CompletedProcess(["gh"], 1, "", self.update_fails)
        return subprocess.CompletedProcess(
            ["gh"], 0, '{"message":"Updating pull request branch."}', "",
        )

    def delete_branch(self, slug: str, branch: str) -> subprocess.CompletedProcess:
        if self.delete_fails:
            return subprocess.CompletedProcess(["gh"], 1, "", self.delete_fails)
        return subprocess.CompletedProcess(["gh"], 0, "", "")

    def slug(self) -> str:
        return "owner/repo"


class FakeGit:
    def __init__(self, ancestor: bool | None = False):
        self.ancestor = ancestor
        self.refreshes = 0

    def in_main(self, head: str) -> bool | None:
        return self.ancestor

    def patch_id(self, diff: str) -> str | None:
        if not diff.strip():
            return None
        return str(hash(diff))

    def refresh_main(self) -> None:
        self.refreshes += 1


class FakeClock:
    """Monotonic and advancing on every read, so a bounded budget is testable.

    `budget` counts real seconds in production; here each read moves the clock
    by `step`, which makes "the head never came back CLEAN" a three-poll case
    instead of a three-minute one.
    """

    def __init__(self, step: float = 10.0):
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


class PreflightStub:
    """A gh that answers the two reads the new body gate needs.

    Only the GitHub reads are stubbed: the gate under test is the real
    `testing/pr_preflight.py`, shelled out to by `preflight_refusals`.
    """

    def __init__(self, body: str, files: list[str]):
        self._body, self._files = body, files

    def pr_body(self, pr: int) -> str:
        return self._body

    def pr_files(self, pr: int) -> list[str]:
        return list(self._files)


def _view(kind: str, head: str = "a" * 40, state: str = "OPEN",
          checks: tuple[tuple[str, str], ...] = (
              ("pipeline", "SUCCESS"), ("portability (static)", "SUCCESS")),
          merge_state: str = "CLEAN", files: tuple[str, ...] = ("README.md",),
          draft: bool = False, number: int = 7,
          merge_sha: str = "b" * 40) -> dict:
    rollup = [
        {"__typename": "CheckRun", "name": name, "status": "COMPLETED",
         "conclusion": conclusion, "startedAt": f"2026-01-01T00:00:0{i}Z"}
        for i, (name, conclusion) in enumerate(checks)
    ]
    return {
        "__kind": kind, "number": number,
        "state": "MERGED" if kind == "after" else state, "isDraft": draft,
        "headRefOid": head, "headRefName": "wt/t_test",
        "mergeStateStatus": merge_state,
        "statusCheckRollup": rollup,
        "files": [{"path": path} for path in files],
        "mergeCommit": {"oid": merge_sha} if kind == "after" else None,
    }


def self_test() -> int:

    class LaneStub:
        def __init__(self, branch: str, files: list[str]):
            self.branch, self.files = branch, files

        def view(self, pr: int, fields: str = VIEW_FIELDS) -> dict:
            return {"headRefName": self.branch, "state": "OPEN"}

        def pr_files(self, pr: int) -> list[str]:
            return list(self.files)

    """Every refusal the card names, plus the merge that must still happen.

    Each case drives the real `merge()` through a fake `gh`, so what is tested
    is the decision the worker runs, not a copy of it.
    """
    import contextlib
    import io

    cases: list[tuple[str, dict, bool, bool]] = []

    def green() -> dict:
        return dict(
            views=[_view("first"), _view("again"), _view("after")],
        )

    def run(case: dict) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        gh = case.get("gh") or FakeGh(case["views"], merged=case.get("merged"),
                                      diffs=case.get("diffs"),
                                      merge_fails=case.get("merge_fails", ""),
                                      delete_fails=case.get("delete_fails", ""),
                                      update_fails=case.get("update_fails", ""),
                                      pipeline_seconds=case.get("pipeline_seconds"),
                                      body=case.get("body", CLEAN_BODY),
                                      files=case.get("files"))
        case["_gh"] = gh
        git = FakeGit(ancestor=case.get("ancestor", False))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = merge(7, gh, git, budget=case.get("budget"),
                         sleep=lambda seconds: None,
                         clock=case.get("clock") or FakeClock())
        return code, out.getvalue(), err.getvalue()

    def check(name: str, condition: bool, detail: str = "") -> None:
        if not condition:
            print(f"FAIL check {name}: {detail or 'condition is false'}")
            raise SystemExit(1)
        print(f"ok   check {name}")

    def expect(name: str, case: dict, code: int, needles: tuple[str, ...],
               may_merge: bool = False, may_update: bool = False,
               updates: tuple[tuple[str, int, str], ...] | None = None) -> None:
        try:
            got, out, err = run(case)
        except Exception as exc:  # a decision that outruns its scripted views
            print(f"FAIL canary {name}: raised {type(exc).__name__}: {exc}")
            raise SystemExit(1)
        blob = out + err
        missing = [needle for needle in needles if needle not in blob]
        if got != code or missing:
            print(f"FAIL canary {name}: exit {got} (wanted {code}), "
                  f"missing {missing}\n--- out\n{out}--- err\n{err}")
            raise SystemExit(1)
        gh = case["_gh"]
        if len(gh.updates) > BEHIND_UPDATE_ATTEMPTS:
            print(f"FAIL canary {name}: {len(gh.updates)} update-branch calls; "
                  f"at most {BEHIND_UPDATE_ATTEMPTS} are allowed per invocation")
            raise SystemExit(1)
        if updates is not None and tuple(gh.updates) != tuple(updates):
            print(f"FAIL canary {name}: update-branch calls {gh.updates}, "
                  f"wanted {list(updates)}")
            raise SystemExit(1)
        print(f"ok   canary {name}")
        cases.append((name, case, may_merge, may_update))

    # 0. The BEHIND budget is the measurement, not a constant: twice the last
    #    observed `pipeline`, and the old floor when the run API cannot answer.
    check("the budget is twice the measured pipeline",
          behind_budget(160.0) == 320.0, f"behind_budget(160.0) = {behind_budget(160.0)}")
    check("the budget floors at 200s",
          behind_budget(90.0) == BEHIND_FLOOR_SECONDS,
          f"behind_budget(90.0) = {behind_budget(90.0)}")
    check("a missing measurement floors at 200s",
          behind_budget(None) == BEHIND_FLOOR_SECONDS,
          f"behind_budget(None) = {behind_budget(None)}")

    # 1. A fully green head merges, and the evidence line names the checks.
    expect("green head merges", green(), 0,
           ("merge_pr: pr=#7 head=aaaaaaaaa merge=bbbbbbbbb "
            "checks=pipeline:SUCCESS,portability (static):SUCCESS",))

    # 2. One failing check refuses and names it.
    expect("failing check refuses",
           {"views": [_view("first", checks=(
               ("pipeline", "FAILURE"), ("portability (static)", "SUCCESS")))]},
           1, ("pipeline", "FAILURE"))

    # 3. A pending check refuses and names its status, not a conclusion.
    expect("pending check refuses",
           {"views": [_view("first", checks=(("pipeline", "IN_PROGRESS"),))]},
           1, ("pipeline", "IN_PROGRESS"))

    # 4. All checks green but GitHub has not finished evaluating: still no.
    expect("unstable merge state refuses",
           {"views": [_view("first", merge_state="UNSTABLE")]},
           1, ("UNSTABLE", "still evaluating"))

    # 5. Skipped counts as not proven (the card names it).
    expect("skipped check refuses",
           {"views": [_view("first", checks=(("pipeline", "SKIPPED"),))]},
           1, ("pipeline", "SKIPPED"))

    # 6. No checks at all is silence, not proof.
    expect("no checks refuses",
           {"views": [_view("first", checks=())]},
           1, ("no check has run",))

    # 7. The same head already merged is a duplicate.
    expect("already-merged head refuses",
           {"views": [_view("first")],
            "merged": [{"number": 6, "headRefOid": "a" * 40, "files": []}]},
           1, ("already merged as #6",))

    # 8. A head that is an ancestor of origin/main already landed.
    expect("head in origin/main refuses",
           {"views": [_view("first")], "ancestor": True},
           1, ("ancestor of origin/main",))

    # 9. Same file set and same patch as a merged PR is the duplicate-work case.
    diff = ("diff --git a/README.md b/README.md\n"
            "index 1111111..2222222 100644\n"
            "--- a/README.md\n+++ b/README.md\n"
            "@@ -1 +1 @@\n-old line\n+new line\n")
    expect("same patch as a merged PR refuses",
           {"views": [_view("first")],
            "merged": [{"number": 5, "headRefOid": "c" * 40,
                        "files": [{"path": "README.md"}]}],
            "diffs": {7: diff, 5: diff}},
           1, ("same patch as merged #5",))

    # 10. The head moved between the check read and the re-read.
    expect("moved head refuses",
           {"views": [_view("first", head="a" * 40),
                      _view("again", head="d" * 40)]},
           1, ("head moved", "aaaaaaaaa", "ddddddddd"))

    # 11. GitHub refusing the pinned head is the same refusal, from the server.
    expect("server-side head mismatch refuses",
           {"views": [_view("first"), _view("again")],
            "merge_fails": "X Head commit does not match the pull request head"},
           1, ("head-moved",), may_merge=True)

    # 12. A re-run that turned an old red run green does not brick the head:
    #     the latest run per name is what GitHub evaluates.
    rerun = _view("first")
    rerun["statusCheckRollup"] = [
        {"__typename": "CheckRun", "name": "pipeline", "status": "COMPLETED",
         "conclusion": "FAILURE", "startedAt": "2026-01-01T00:00:00Z"},
        {"__typename": "CheckRun", "name": "pipeline", "status": "COMPLETED",
         "conclusion": "SUCCESS", "startedAt": "2026-01-01T00:10:00Z"},
    ]
    expect("re-run green supersedes an older red run",
           {"views": [rerun, _view("again"), _view("after")]},
           0, ("pipeline:SUCCESS",))

    # 13. A branch a worktree still holds cannot turn the merge into a failure.
    expect("branch deletion failure still merges",
           {"views": [_view("first"), _view("again"), _view("after")],
            "delete_fails": "failed to delete branch: checked out at /tmp/x"},
           0, ("merge_pr: pr=#7",))

    # 14. UNKNOWN is refused by name, never assumed clean.
    expect("unknown merge state refuses",
           {"views": [_view("first", merge_state="UNKNOWN")]},
           1, ("UNKNOWN",))

    # 15. A merged read-back with no sha is not evidence.
    no_sha = _view("after")
    no_sha["mergeCommit"] = None
    expect("merged without a sha is not claimed",
           {"views": [_view("first"), _view("again"), no_sha]},
           2, ("no merge sha",), may_merge=True)

    # 16. BEHIND as the only refusal is recoverable: exactly one update pinned
    #     to the head that was read, a re-poll through a pending check, then
    #     the merge on the new head.
    behind = {
        "views": [
            _view("first", merge_state="BEHIND"),
            _view("first", head="b" * 40, merge_state="UNSTABLE",
                  checks=(("pipeline", "IN_PROGRESS"),)),
            _view("first", head="b" * 40),
            _view("again", head="b" * 40),
            _view("after", head="b" * 40, merge_sha="c" * 40),
        ],
    }
    expect("BEHIND-only head updates once and merges", behind, 0,
           ("merge_pr: pr=#7 head=bbbbbbbbb merge=ccccccccc "
            "checks=pipeline:SUCCESS,portability (static):SUCCESS",),
           updates=(("owner/repo", 7, "a" * 40),))

    # 17. A red check beside BEHIND is not recoverable, and nothing is updated.
    expect("a red check beside BEHIND refuses without updating",
           {"views": [_view("first", merge_state="BEHIND", checks=(
               ("pipeline", "FAILURE"), ("portability (static)", "SUCCESS")))]},
           1, ("pipeline", "FAILURE"), updates=())

    # 18. A landed duplicate beside BEHIND must not be rebased and re-merged.
    expect("a landed duplicate beside BEHIND refuses without updating",
           {"views": [_view("first", merge_state="BEHIND")],
            "merged": [{"number": 6, "headRefOid": "a" * 40, "files": []}]},
           1, ("already merged as #6", "mergeStateStatus is BEHIND"), updates=())

    # 19. The update itself failing is a refusal that says it was attempted, so
    #     the next reader does not think nothing happened. A moved head is this
    #     path: GitHub answers 422 to the pinned sha instead of rebasing it.
    expect("a refused update says it was attempted",
           {"views": [_view("first", merge_state="BEHIND")],
            "update_fails": "HTTP 422: expected_head_sha aaaaaaaaa did not match"},
           1, ("mergeStateStatus is BEHIND", "update-branch of aaaaaaaaa was attempted",
               "HTTP 422"),
           updates=(("owner/repo", 7, "a" * 40),), may_update=True)

    # 20. A check that fails after the update refuses; the update does not buy
    #     a merge on a red head.
    expect("a check that fails after the update refuses",
           {"views": [_view("first", merge_state="BEHIND"),
                      _view("first", head="b" * 40,
                            checks=(("pipeline", "FAILURE"),))]},
           1, ("pipeline", "FAILURE", "was attempted"),
           updates=(("owner/repo", 7, "a" * 40),), may_update=True)

    # 21. The budget is bounded: a head that stays UNSTABLE is refused as
    #     `in-progress` — a check was still running, which is a different
    #     diagnosis from a base that moved — and never with a second update.
    expect("a head that never comes back CLEAN is refused after one update",
           {"views": [_view("first", merge_state="BEHIND"),
                      _view("first", head="b" * 40, merge_state="UNSTABLE",
                            checks=(("pipeline", "IN_PROGRESS"),)),
                      _view("first", head="b" * 40, merge_state="UNSTABLE",
                            checks=(("pipeline", "IN_PROGRESS"),)),
                      _view("first", head="b" * 40, merge_state="UNSTABLE",
                            checks=(("pipeline", "IN_PROGRESS"),))],
            "budget": 25.0, "clock": FakeClock(10.0)},
           1, ("was attempted", "did not come back CLEAN", "IN_PROGRESS",
               "UNSTABLE", "in-progress"),
           updates=(("owner/repo", 7, "a" * 40),), may_update=True)

    # 22. The budget is the measurement doubled, not the floor. A run that stays
    #     UNSTABLE for 26 polls (260 s, past the 200 s floor) then comes back
    #     CLEAN merges only because 160 s measured buys 320 s.
    measured_run = [_view("first", merge_state="BEHIND")]
    measured_run += [
        _view("first", head="b" * 40, merge_state="UNSTABLE",
              checks=(("pipeline", "IN_PROGRESS"),))
        for _ in range(26)
    ]
    measured_run += [
        _view("first", head="b" * 40),
        _view("again", head="b" * 40),
        _view("after", head="b" * 40, merge_sha="c" * 40),
    ]
    expect("a 160s pipeline widens the budget past the floor",
           {"views": measured_run, "pipeline_seconds": 160.0},
           0, ("merge_pr: pr=#7 head=bbbbbbbbb",),
           updates=(("owner/repo", 7, "a" * 40),))

    # 23. The base moved again during the first update's run: the re-poll ends
    #     BEHIND with every check green, and the *second* attempt — pinned to
    #     the head just read — comes back CLEAN and merges.
    moved_again = [_view("first", merge_state="BEHIND")]
    moved_again += [
        _view("first", head="b" * 40, merge_state="BEHIND")
        for _ in range(3)
    ]
    moved_again += [
        _view("first", head="b" * 40),
        _view("again", head="b" * 40),
        _view("after", head="b" * 40, merge_sha="c" * 40),
    ]
    expect("a base that moved again is retried once and merges",
           {"views": moved_again, "budget": 25.0},
           0, ("merge_pr: pr=#7 head=bbbbbbbbb merge=ccccccccc",),
           updates=(("owner/repo", 7, "a" * 40), ("owner/repo", 7, "b" * 40)))

    # 24. A permanently BEHIND head terminates: the second attempt is the cap,
    #     and the refusal says the base moved, not that a check is running.
    always_behind = [_view("first", merge_state="BEHIND")]
    always_behind += [
        _view("first", head="b" * 40, merge_state="BEHIND")
        for _ in range(3)
    ]
    always_behind += [
        _view("first", head="c" * 40, merge_state="BEHIND")
        for _ in range(3)
    ]
    expect("a permanently BEHIND head refuses after two attempts",
           {"views": always_behind, "budget": 25.0},
           1, ("base-moved", "BEHIND", "2 time(s)", "did not come back CLEAN"),
           updates=(("owner/repo", 7, "a" * 40), ("owner/repo", 7, "b" * 40)),
           may_update=True)

    # 25. The new gate. A body the proof gate refuses is a refusal, named by the
    #     gate's own deterministic codes; a clean body passes; a body that only
    #     the adjudicator can settle warns through and does not block. The gate
    #     under test is the real pr_preflight, so this also proves it is wired
    #     in rather than re-implemented here.
    root = Path(__file__).resolve().parents[1]

    # 25a. The lane fence, both directions: a head whose diff moves a golden
    #      is refused by name on any branch, and a head that edits the served
    #      surface without touching a golden needs no permit at all (Ian,
    #      2026-12-07: the trigger is actual golden changes only).
    # Every branch is fenced now, because a worker picks its own branch name.
    for branch in ("lane/repair-x", "feat/design-v2", "wt/t_abc"):
        fenced = lane_refusals({"number": 7, "headRefName": branch, "headRefOid": "a" * 40},
                               LaneStub(branch, ["wow-site/view.py"]), root)
        check(f"a {branch} head that edits view.py without moving a golden needs no permit",
              fenced == [],
              str([r.detail for r in fenced]))
    golden_detail = lane_refusals(
        {"number": 7, "headRefName": "wt/t_abc", "headRefOid": "a" * 40},
        LaneStub("wt/t_abc",
                 ["testing/fixtures/chat-read-model/golden/item-868.html"]), root)
    check("a golden-moving refusal names the golden move and the path",
          [r.code for r in golden_detail] == ["design-permit-missing"]
          and "moves a golden fixture" in golden_detail[0].detail
          and "testing/fixtures/chat-read-model/golden/item-868.html"
          in golden_detail[0].detail,
          str([r.detail for r in golden_detail]))
    # CSS-only lands unattended — the old CSS_ONLY standing permit, folded
    # into the narrower trigger: a stylesheet touches no golden path. Nested
    # CSS is allowed too, a deliberate change from the old canary table: the
    # flat-file restriction bounded an exception to the broad wow-site/
    # fence, and there is no broad fence any more for nesting to breach.
    # The chat-read-model fixture builder is not a golden either; site_gates
    # is the red gate that fences its render drift.
    for files, want in (
        (["testing/fixtures/chat-read-model/golden/item-868.html"], "design-permit-missing"),
        (["wow-site/view.py",
          "testing/fixtures/chat-read-model/golden/plan-canary.html"], "design-permit-missing"),
        (["wow-leveling/tests/golden/douglas-falcon/plan.md"], "design-permit-missing"),
        (["wow-timeline/tests/golden/server.json"], "design-permit-missing"),
        (["wow-site/../testing/fixtures/chat-read-model/golden/item-868.html"], "design-permit-missing"),
        (["./testing/fixtures/chat-read-model/golden/item-868.html"], "design-permit-missing"),
        (["testing/fixtures/chat-read-model//golden/item-868.html"], "design-permit-missing"),
        (["wow-site/static/tooltip.css"], "allowed"),
        (["wow-site/static/tooltip.css", "wow-site/static/theme-2006.css"], "allowed"),
        (["wow-site/static/tooltip.css", "wow-site/static/tooltip.js"], "allowed"),
        (["wow-site/static/tooltip.css", "wow-site/view.py"], "allowed"),
        (["wow-site/static/nested/tooltip.css"], "allowed"),
        (["wow-site/static/style.css", "testing/card_contract.py"], "allowed"),
        (["testing/fixtures/chat-read-model/build.py"], "allowed"),
        (["wow-site/shape.py"], "allowed"),
        (["wow-site/server.py"], "allowed"),
        (["wow-site/data/roadmap.json"], "allowed"),
        (["docs/design-system.md"], "allowed"),
    ):
        codes = [r.code for r in lane_refusals(
            {"number": 8, "headRefName": "wt/t_css", "headRefOid": "c" * 40},
            LaneStub("wt/t_css", files), root)] or ["allowed"]
        check(f"golden fence: {files} -> {want}", codes == [want], str(codes))

    check("every enumerated golden matches GOLDEN_FENCE and exists in the tree",
          all(GOLDEN_FENCE.match(path) and (root / path).is_file()
              for path in GOLDEN_PATHS),
          str([path for path in GOLDEN_PATHS
               if not GOLDEN_FENCE.match(path) or not (root / path).is_file()]))

    check("a head touching no golden passes the fence",
          lane_refusals({"number": 7, "headRefName": "wt/t_abc", "headRefOid": "a" * 40},
                        LaneStub("wt/t_abc", ["testing/card_contract.py"]), root) == [])

    # The permit only counts when root owns it and it names this exact head.
    import tempfile as _tempfile
    with _tempfile.TemporaryDirectory() as _tmp:
        permit = Path(_tmp) / "design-permit"
        permit.write_text("7 " + "a" * 40 + "\n", encoding="utf-8")
        permit.chmod(0o444)
        check("a permit owned by a non-root user is refused",
              design_permitted(7, "a" * 40, permit) is False)
        check("a permit naming this head passes when the owner check is relaxed",
              design_permitted(7, "a" * 40, permit, require_root=False) is True)
        check("a permit for another head does not carry over",
              design_permitted(7, "b" * 40, permit, require_root=False) is False)
        permit.chmod(0o644)
        check("a group- or world-writable permit is refused even when it matches",
              design_permitted(7, "a" * 40, permit) is False)
        permit.chmod(0o444)

    def preflight(body: str, files: list[str]) -> list[Refusal]:
        return preflight_refusals(7, PreflightStub(body, files), root)

    refused = preflight("Fix the thing.\n", ["testing/demo.py"])
    check("a body the proof gate refuses is a preflight refusal",
          [r.code for r in refused] == ["preflight"]
          and "missing-deterministic-proof" in refused[0].detail
          and "missing-adversarial-proof" in refused[0].detail,
          json.dumps([r.detail for r in refused]))
    check("a clean body passes the preflight",
          preflight(
              "Skill-use: not-applicable — this change touches no script.\n",
              ["README.md"]) == [],
          "clean body refused")
    check("an unavailable adjudicator warns and does not block",
          preflight(
              "Skill-use: not-applicable — docs only, no capability script touched.\n",
              ["testing/demo.py"]) == [],
          "adjudicator-unavailable blocked the merge")

    # 26. The gate lives in merge(), so a caller that never touches main() —
    #     land.py is exactly that caller — is still gated. The bad body refuses
    #     before the head is even read: no `gh pr view`, no merge, no update.
    def drive(gh, git, **kwargs) -> int:
        """The real merge(), driven by a fake gh and git: the lane's own call."""
        return merge(7, gh, git, **kwargs)

    def attempt(gh, git, **kwargs):
        """drive(), with a crash folded into the answer: a canary line, not a traceback."""
        try:
            return drive(gh, git, **kwargs)
        except Exception as exc:  # noqa: BLE001 - the test's whole point
            return f"raised {type(exc).__name__}: {exc}"

    bad = FakeGh([_view("first")], body=BAD_BODY, files=["testing/demo.py"])
    with contextlib.redirect_stderr(io.StringIO()) as err:
        refused_direct = attempt(bad, FakeGit())
    check("a merge() call with a bad body is refused without main()",
          refused_direct == 1 and not bad.merges and not bad.updates
          and len(bad.views) == 1 and bad.pr_body_calls == 1
          and "[preflight]" in err.getvalue()
          and "missing-deterministic-proof" in err.getvalue(),
          f"code={refused_direct} merges={bad.merges} views={len(bad.views)} "
          f"stderr={err.getvalue()!r}")

    # 27. The same call with a clean body merges, and the origin/main refresh
    #     happened inside merge() rather than in the entry point above it.
    good = FakeGh([_view("first"), _view("again"), _view("after")],
                  body=CLEAN_BODY)
    clean_git = FakeGit()
    with contextlib.redirect_stdout(io.StringIO()):
        merged_direct = drive(good, clean_git, clock=FakeClock())
    check("a clean body merges through merge() and refreshes main there",
          merged_direct == 0 and clean_git.refreshes == 1
          and good.merges == [(7, "a" * 40)],
          f"code={merged_direct} refreshes={clean_git.refreshes} "
          f"merges={good.merges}")

    # 28. --skip-preflight is a keyword on the call, not argv read below it:
    #     the override travels with the call that asks for it.
    override = FakeGh([_view("first"), _view("again"), _view("after")],
                      body=BAD_BODY, files=["testing/demo.py"])
    with contextlib.redirect_stdout(io.StringIO()):
        overridden = drive(override, FakeGit(), skip_preflight=True,
                           clock=FakeClock())
    check("skip_preflight travels with the call",
          overridden == 0 and override.merges == [(7, "a" * 40)]
          and override.pr_body_calls == 0,
          f"code={overridden} merges={override.merges} "
          f"body_reads={override.pr_body_calls}")

    # A refusal must not have merged. Checked after the fact, once, because a
    # refusal that still calls `gh pr merge` is the defect this script exists
    # to prevent. The same pass holds the update count: no refusal may update
    # the branch unless its case says the update was the thing being refused.
    for name, case, may_merge, may_update in cases:
        gh = FakeGh(list(case["views"]), merged=case.get("merged"),
                    diffs=case.get("diffs"), merge_fails=case.get("merge_fails", ""),
                    delete_fails=case.get("delete_fails", ""),
                    update_fails=case.get("update_fails", ""),
                    pipeline_seconds=case.get("pipeline_seconds"),
                    body=case.get("body", CLEAN_BODY),
                    files=case.get("files"))
        git = FakeGit(ancestor=case.get("ancestor", False))
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                code = merge(7, gh, git, budget=case.get("budget"),
                             sleep=lambda seconds: None,
                             clock=case.get("clock") or FakeClock())
            except Exception as exc:
                print(f"FAIL canary {name}: raised {type(exc).__name__}: {exc}")
                return 1
        if code != 0 and gh.merges and not may_merge:
            print(f"FAIL canary {name}: refused but still called gh pr merge")
            return 1
        if code != 0 and gh.updates and not may_update:
            print(f"FAIL canary {name}: refused but still updated the branch "
                  f"({gh.updates})")
            return 1
        if len(gh.updates) > BEHIND_UPDATE_ATTEMPTS:
            print(f"FAIL canary {name}: {len(gh.updates)} update-branch calls")
            return 1

    print(f"PASS — {len(cases)} canaries, every refusal named")
    return 0


def main(argv: list[str]) -> int:
    if "--self-test" in argv:
        return self_test()
    args = [a for a in argv[1:] if not a.startswith("-")]
    if len(args) != 1 or not args[0].isdigit():
        print(__doc__)
        return 2
    pr = int(args[0])
    root = Path(__file__).resolve().parents[1]
    git = Git(root)
    try:
        return merge(pr, Gh(root), git, root=root,
                     skip_preflight="--skip-preflight" in argv)
    except GhError as exc:
        print(f"merge_pr: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
