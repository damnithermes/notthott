#!/usr/bin/env python3
"""land.py — the serialised lander: one PR at a time, a green head or nothing.

The queue this exists for, measured on 2026-12-05: eight PRs open, seven `DIRTY`,
and a 6/6-green PR refused `BEHIND` twice. One card burned its whole
100-iteration budget rebasing and never landed code it finished in the first
half hour. The cost is not CI throughput any more. It is that landing was not
serialised, so every landing moved `main` under the branches waiting on it.

What this does, per tick, oldest open PR first:

  * read its head. A red check is named and skipped, never waited on.
  * a head outside the accepted shapes is skipped by name. The cron lands only
    the automation-owned heads in `ACCEPTED_PREFIXES` — `lane/repair-*`,
    `lane/docs-*` (#429) and `hermes-subagent/*`, the shape Hermes mints for
    every subagent worktree — and a human's `feat/*` or `docs/*` branch is the
    owner's to land by hand, never this lane's.
  * a draft, a `DIRTY` head or a closed PR is named and skipped. A lander does
    not resolve conflicts: `CHANGELOG.md` used to be the conflict in every case,
    and the `changelog.d/` fragments removed it at the source.
  * an up-to-date green head faces the body gate first: `merge_pr`'s own
    `pr_preflight` — reused, never re-implemented — must pass the pull-request
    body, and a body it refuses is skipped here with the finding codes named,
    never merged. `merge()` still runs the same gate at merge time; the lane's
    run is the record, `merge()`'s is the guarantee. A head whose body passes
    goes on to `testing/merge_pr.py` — the same refusal set, the same
    `--match-head-commit` guard, the same evidence line. This file adds ordering
    and patience, not a second merge path.
  * a green head that is `BEHIND` is updated through the API (main merged into
    the branch server-side), then this waits for the required checks on the new
    head and merges the moment they are green.
  * then the next PR, one at a time.

**Do not parallelise this.** The `main protection` ruleset sets
`strict_required_status_checks_policy`, so a PR is mergeable only while its head
contains the current tip of `main`. Two landers working at once each make the
other's head stale, and both then wait for a fresh CI run that the other
invalidates — a race by construction, not a slow runner. The lock file is what
keeps it serial across ticks; a second invocation exits 0 and says so. If this
ever needs to go faster, the answer is a shorter CI cycle, never a second
lander.

The lock is a `flock` on a file outside the tree, so a killed lander releases it
in the kernel and never leaves a stale lock behind. It serialises this host. It
cannot serialise two hosts, and it does not need to: a head that went stale
across hosts is refused by the same ruleset.

    python3 testing/land.py                 # one tick: land what is green
    python3 testing/land.py --dry-run       # print the decisions, touch nothing
    python3 testing/land.py --max-prs 1     # one landing per tick, cron-shaped
    python3 testing/land.py --self-test

No model, no board access, no cards: it lands code and prints lines. A tick with
nothing to do prints one line and exits 0, so a cron entry is safe at any
interval; the lock is what stops a pile-up when the cycle is longer than the
interval.

Exit codes: 0 the tick completed (landings, skips and a held lock all count),
1 a refusal the lander could not route, 2 usage or a `gh` failure.
"""
from __future__ import annotations

import fcntl
import json
import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge_pr  # noqa: E402  - the one merge path, imported not re-implemented

# `gh pr view` fields. The rollup and the merge state are what `merge_pr` reads,
# so the same dict feeds its refusal set instead of a copy of it.
VIEW_FIELDS = (
    "number,state,isDraft,headRefOid,headRefName,createdAt,mergeStateStatus,"
    "mergeable,statusCheckRollup"
)
# A check that has not finished is a reason to wait, not a refusal. Everything
# else that is not SUCCESS is red and is skipped by name: FAILURE, CANCELLED,
# TIMED_OUT, SKIPPED, NEUTRAL, ACTION_REQUIRED, STALE, and any unknown token,
# because a state the lander cannot read is not a green light.
PENDING = frozenset({
    "PENDING", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED", "EXPECTED",
})
# The root-owned gatekeeper. Its presence is not optional: land refuses rather
# than merge while it is missing, because an unguarded lane is the failure this
# mechanism exists to end.
TRUSTGATE = Path("/usr/local/lib/notthott/trustgate.py")

# The repository root, so the body gate can address testing/pr_preflight.py by
# path exactly the way merge_pr does. The gate itself is reused by reference
# (merge_pr.preflight_refusals), never re-implemented here.
ROOT = Path(__file__).resolve().parents[1]

DEFAULT_LOCK = Path(
    os.environ.get("LAND_LOCK")
    or Path.home() / ".cache" / "notthott-land.lock"
)
# The CI cycle measured on this repository is 2-4 minutes once the runner is
# free, and a queued job adds one more. A 15-minute wait covers a queue without
# letting one PR hold the lane for a whole hour.
DEFAULT_WAIT = 900
DEFAULT_POLL = 20
DEFAULT_BUDGET = 3300
DEFAULT_MAX_UPDATES = 3
DEFAULT_MAX_PRS = 10


@dataclass(frozen=True)
class Options:
    wait_seconds: int = DEFAULT_WAIT
    poll_seconds: int = DEFAULT_POLL
    budget_seconds: int = DEFAULT_BUDGET
    max_updates: int = DEFAULT_MAX_UPDATES
    max_prs: int = DEFAULT_MAX_PRS
    dry_run: bool = False
    lock: Path = DEFAULT_LOCK


@dataclass(frozen=True)
class Decision:
    """What to do with one head: merge, update it, wait, or skip and name why."""

    action: str
    detail: str = ""


class Lane:
    """The two streams: `land:` lines are the run's record, and nothing else."""

    def __init__(self, out=None, err=None):
        self.out = out or sys.stdout
        self.err = err or sys.stderr

    def say(self, text: str) -> None:
        print(f"land: {text}", file=self.out, flush=True)

    def skip(self, pr: int, detail: str) -> None:
        self.say(f"skip #{pr} - {detail}")


class Api:
    """The `gh` calls the lane needs, one place each."""

    def __init__(self, cwd: Path):
        self.cwd = cwd

    def _call(self, args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["gh"] + args, cwd=self.cwd, capture_output=True, text=True)

    def open_pulls(self) -> list[dict]:
        proc = self._call([
            "pr", "list", "--state", "open", "--limit", "100",
            "--json", "number,title,isDraft,createdAt",
        ])
        if proc.returncode:
            raise merge_pr.GhError(proc.stderr.strip() or "gh pr list failed")
        return list(json.loads(proc.stdout))

    def view(self, pr: int) -> dict:
        proc = self._call(["pr", "view", str(pr), "--json", VIEW_FIELDS])
        if proc.returncode:
            raise merge_pr.GhError(proc.stderr.strip() or f"gh pr view {pr} failed")
        return json.loads(proc.stdout)

    def update_branch(self, pr: int, head: str) -> None:
        """Update the branch only if its head is still the one that was read.

        `expected_head_sha` turns the update into a compare-and-swap: if the
        head moved between the view and this call, GitHub answers 422 instead
        of rebasing a head nobody evaluated. A blind retry would be the same
        hole with an extra round trip, so the caller skips by name instead.
        """
        proc = self._call([
            "api", "-X", "PUT", f"repos/{merge_pr.Gh(self.cwd).slug()}"
            f"/pulls/{pr}/update-branch",
            "-f", f"expected_head_sha={head}",
        ])
        if proc.returncode:
            raise merge_pr.GhError(
                (proc.stderr or proc.stdout).strip().splitlines()[0]
                if (proc.stderr or proc.stdout).strip()
                else f"update-branch {pr} failed")


def describe(view: dict) -> str:
    """One line of state, for the polling record the card quotes."""
    conclusions = merge_pr.latest_conclusions(view.get("statusCheckRollup") or [])
    checks = ",".join(
        f"{name}:{state}" for name, state in sorted(conclusions.items())) or "none"
    state = str(view.get("mergeStateStatus") or "UNKNOWN").upper()
    return f"mergeStateStatus={state} checks={checks}"


# The head shapes the unattended cron may land. Every other shape is skipped by
# name — this tuple is the only thing keeping the cron from squash-merging an
# arbitrary green branch, so widening it is an owner decision, not a lander one.
#   lane/repair-*       the repair lane's own heads — the original fence.
#   lane/docs-*         docs-lane heads, per the owner ruling of 2026-12-12
#                       (#429, option B). Carried here because this card's
#                       canaries name them; PR #462 is the sibling change and is
#                       unmerged at this base, so the two converge on one tuple.
#   hermes-subagent/*   automation-owned: Hermes mints `hermes-subagent/<id>`
#                       for every subagent worktree (hermes-agent
#                       agent/subagents/worktree.py), so it is a machine head
#                       like the repair lane, not a human's branch.
ACCEPTED_PREFIXES = ("lane/repair-", "lane/docs-", "hermes-subagent/")


def decide(view: dict) -> Decision:
    """The decision, built on `merge_pr`'s own refusals rather than beside them.

    `check_refusals` refuses any check whose latest run is not SUCCESS, which is
    a superset of the three required checks: a fourth job that goes red is a
    reason not to land, even though GitHub would allow the merge.
    """
    # The lane fence, first: the cron lands only the head shapes in
    # ACCEPTED_PREFIXES. A `feat/*` or `docs/*` branch is the owner's to land by
    # hand, not this lane's to merge, and an accepted head is still re-checked by
    # merge_pr for everything a prefix cannot judge.
    branch = str(view.get("headRefName") or "")
    if not branch.startswith(ACCEPTED_PREFIXES):
        accepted = " or ".join(f"{prefix}*" for prefix in ACCEPTED_PREFIXES)
        return Decision(
            "skip", f"{branch or 'the branch'} is not a {accepted} branch")

    refusals = merge_pr.check_refusals(view)
    if not refusals:
        return Decision("merge")
    if view.get("isDraft"):
        return Decision("skip", "the pull request is a draft")
    if str(view.get("state") or "").upper() != "OPEN":
        return Decision(
            "skip", f"the pull request is {view.get('state') or 'in an unknown state'}, not OPEN")
    conclusions = merge_pr.latest_conclusions(view.get("statusCheckRollup") or [])
    red = sorted(
        (name, state) for name, state in conclusions.items()
        if state != "SUCCESS" and state not in PENDING)
    if red:
        name, state = red[0]
        return Decision("skip", f"check {name!r} is {state}, not SUCCESS")
    # Two signals for one fact. GitHub computes mergeability lazily, so
    # `mergeStateStatus` answers UNKNOWN for a few seconds after a push while
    # `mergeable` already says CONFLICTING; naming the conflict from either one
    # keeps a doomed PR from holding the lane through a wait. This is checked
    # before "no check has run", because a conflicting head with no checks is a
    # conflict, not a queue position.
    conflict = (
        "the head conflicts with the base, and the lander never resolves a "
        "conflict (write a changelog.d/ fragment instead of editing CHANGELOG.md)")
    if str(view.get("mergeable") or "").upper() == "CONFLICTING":
        return Decision("skip", f"mergeable is CONFLICTING: {conflict}")
    state = str(view.get("mergeStateStatus") or "UNKNOWN").upper()
    if state == "DIRTY":
        return Decision("skip", f"mergeStateStatus is DIRTY: {conflict}")
    if state == "BEHIND":
        return Decision("update", "mergeStateStatus is BEHIND: the base moved")
    if not conclusions:
        return Decision("wait", "no check has run on this head yet")
    return Decision("wait", "; ".join(refusal.detail for refusal in refusals))


def wait_for(api, pr: int, opts: Options, lane: Lane) -> tuple[dict, Decision]:
    """Poll until the head is not merely pending, or the wait budget runs out.

    Prints a line whenever the state changes, so the run's output is the
    evidence that the merge state never went `DIRTY`: only `BEHIND`, `CLEAN` and
    GitHub's computing states appear between here and the merge.
    """
    deadline = time.monotonic() + max(opts.wait_seconds, 0)
    last = None
    while True:
        view = api.view(pr)
        decision = decide(view)
        line = describe(view)
        if line != last:
            lane.say(f"state #{pr} {line}")
            last = line
        if decision.action != "wait" or time.monotonic() >= deadline:
            return view, decision
        if opts.poll_seconds:
            time.sleep(max(min(opts.poll_seconds,
                               deadline - time.monotonic()), 0))


def land_one(api, pr: int, gh, git, opts: Options, lane: Lane,
             merge=merge_pr.merge, preflight=merge_pr.preflight_refusals) -> str:
    """Land, update-then-land, or skip one PR. Never returns without a reason."""
    updates = 0
    while True:
        view = api.view(pr)
        decision = decide(view)
        lane.say(f"state #{pr} {describe(view)}")
        if decision.action == "skip":
            lane.skip(pr, decision.detail)
            return "skipped"
        if decision.action == "merge":
            if opts.dry_run:
                lane.say(f"would merge #{pr} head={str(view.get('headRefOid'))[:9]}")
                return "planned"
            # The body gate, first: the same refusal merge() would raise, run
            # here so the lane's own record names the finding codes and a body
            # nothing inspected never reaches a merge. This is merge_pr's own
            # preflight_refusals — the gate's entry point, reused by reference,
            # never a second rule — and merge() still runs it at merge time, so
            # a body that changes between the two runs is refused by the second.
            refusals = preflight(pr, gh, ROOT)
            if refusals:
                lane.skip(pr, "; ".join(refusal.detail for refusal in refusals))
                return "skipped"
            code = merge(pr, gh, git)
            if code == 0:
                lane.say(f"landed #{pr}")
                return "merged"
            if code == 1:
                lane.skip(pr, "merge_pr refused; see its REFUSED line")
                return "skipped"
            lane.say(f"error #{pr} merge_pr exited {code}")
            return "error"
        if decision.action == "update":
            if opts.dry_run:
                lane.say(f"would update #{pr} against origin/main")
                return "planned"
            if updates >= opts.max_updates:
                lane.skip(pr, f"still BEHIND after {updates} update(s)")
                return "skipped"
            updates += 1
            head = str(view.get("headRefOid") or "")
            try:
                api.update_branch(pr, head)
            except merge_pr.GhError as exc:
                # The CAS refused: the head is not the one this tick decided
                # on. That is a skip with a reason, never a retry — a retry
                # would rebase a head nobody read.
                lane.skip(
                    pr, f"update-branch refused the compare-and-swap on head "
                        f"{head[:9]}: {exc}; nothing was rebased and the head "
                        f"will be re-read next tick")
                return "skipped"
            lane.say(
                f"update #{pr} {str(view.get('headRefName') or '')}: origin/main "
                f"merged into the head (attempt {updates}); waiting for the checks")
            view, decision = wait_for(api, pr, opts, lane)
            if decision.action == "wait":
                lane.skip(
                    pr, f"checks still {describe(view)} after {opts.wait_seconds}s")
                return "skipped"
            continue
        # decision.action == "wait"
        if opts.dry_run:
            lane.say(f"would wait #{pr} {describe(view)}")
            return "planned"
        view, decision = wait_for(api, pr, opts, lane)
        if decision.action == "wait":
            lane.skip(pr, f"checks still {describe(view)} after {opts.wait_seconds}s")
            return "skipped"


def acquire_lock(path: Path) -> tuple[object | None, str]:
    """`flock` the lane file. Returns (handle, "") or (None, who holds it)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+", encoding="utf-8")  # noqa: SIM115 - held for the run
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.seek(0)
        holder = handle.read().strip()
        handle.close()
        return None, holder
    handle.seek(0)
    handle.truncate()
    handle.write(f"{os.getpid()} {time.time():.0f} {socket.gethostname()}\n")
    handle.flush()
    return handle, ""


def release_lock(handle) -> None:
    if handle is None:
        return
    try:
        fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def holder_line(holder: str) -> str:
    parts = holder.split()
    if len(parts) >= 2 and parts[1].isdigit():
        when = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(int(parts[1])))
        return f"pid {parts[0]} since {when}"
    return "another invocation"


def trust_gate(root: Path) -> tuple[bool, str]:
    """The precondition: the installed root gatekeeper must say the tree is served.

    The gatekeeper is root-owned, so this check cannot be edited by the thing it
    constrains. Its absence is a refusal, not a warning: a lane that lands while
    the gate is uninstalled is the state this whole mechanism exists to end.
    """
    if not TRUSTGATE.is_file():
        return False, (f"the root gatekeeper is not installed at {TRUSTGATE}; "
                       f"landing refuses rather than run unguarded")
    try:
        proc = subprocess.run([sys.executable, str(TRUSTGATE), "verify",
                               "--repo-dir", str(root)],
                              capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"the root gatekeeper could not run ({exc})"
    detail = (proc.stdout + proc.stderr).strip().splitlines()
    return proc.returncode == 0, (detail[0] if detail else f"rc={proc.returncode}")


def tick(root: Path, opts: Options, lane: Lane, api=None, gh=None, git=None,
         merge=merge_pr.merge, preflight=merge_pr.preflight_refusals,
         gate=trust_gate) -> int:
    """One pass over the queue, oldest first, holding the lane for all of it."""
    api = api or Api(root)
    gh = gh or merge_pr.Gh(root)
    git = git or merge_pr.Git(root)
    handle, holder = acquire_lock(Path(opts.lock))
    if handle is None:
        lane.say(f"lock held by {holder_line(holder)}; nothing to do this tick")
        return 0
    try:
        runnable, why = gate(root)
        if not runnable:
            lane.say(f"trust gate refused: {why}")
            return 1
        try:
            pulls = api.open_pulls()
        except merge_pr.GhError as exc:
            lane.say(f"gh failed: {exc}")
            return 2
        queue = sorted(pulls, key=lambda pull: (
            str(pull.get("createdAt") or ""), int(pull.get("number") or 0)))
        lane.say("queue " + " ".join(f"#{pull.get('number')}" for pull in queue)
                 if queue else "queue empty; nothing to land")
        started = time.monotonic()
        merged = skipped = 0
        for pull in queue:
            number = int(pull.get("number") or 0)
            if merged >= opts.max_prs:
                lane.say(f"max-prs {opts.max_prs} reached; the rest wait for the next tick")
                break
            if time.monotonic() - started > opts.budget_seconds:
                lane.say(f"budget {opts.budget_seconds}s spent; the rest wait for "
                         f"the next tick")
                break
            try:
                outcome = land_one(api, number, gh, git, opts, lane, merge=merge,
                                   preflight=preflight)
            except merge_pr.GhError as exc:
                lane.say(f"gh failed on #{number}: {exc}")
                return 2
            if outcome == "merged":
                merged += 1
            elif outcome == "skipped":
                skipped += 1
            elif outcome == "error":
                return 1
        lane.say(f"done merged={merged} skipped={skipped} "
                 f"elapsed={int(time.monotonic() - started)}s")
        return 0
    finally:
        release_lock(handle)


# --------------------------------------------------------------------------
# Self-test: the lane's decisions, driven through fake `gh` views. The merge
# itself is `merge_pr`'s job and its 31 canaries prove it; what is proved here
# is ordering, patience, the lock, the body gate and every skip reason.


class FakeApi:
    def __init__(self, pulls: list[dict], views: dict[int, list[dict]],
                 update_fails: str = "", cas_fails: str = ""):
        self.pulls = pulls
        self.views = {number: list(seq) for number, seq in views.items()}
        self.updates: list[int] = []
        self.update_heads: list[str] = []
        self.reads: list[int] = []
        self.update_fails = update_fails
        self.cas_fails = cas_fails

    def open_pulls(self) -> list[dict]:
        return list(self.pulls)

    def view(self, pr: int) -> dict:
        self.reads.append(pr)
        seq = self.views[pr]
        return seq.pop(0) if len(seq) > 1 else seq[0]

    def update_branch(self, pr: int, head: str) -> None:
        """Mirrors the real CAS: a moved head is refused, not rebased."""
        self.update_heads.append(head)
        if self.cas_fails:
            raise merge_pr.GhError(self.cas_fails)
        if self.update_fails:
            raise merge_pr.GhError(self.update_fails)
        self.updates.append(pr)


class FakeMerger:
    def __init__(self, codes: list[int] | None = None):
        self.codes = list(codes or [])
        self.calls: list[int] = []

    def __call__(self, pr, gh, git) -> int:
        self.calls.append(pr)
        return self.codes.pop(0) if self.codes else 0


def _passing_body(pr, gh, root):
    """The self-test's default body gate: every fixture body passes the proof
    gate, so the ordering canaries are not coupled to pr_preflight's verdicts.
    The real gate is merge_pr.preflight_refusals, and canary 18 proves it is
    land_one's default."""
    return []


def _view(head: str = "a" * 40, checks: tuple[tuple[str, str], ...] = (
        ("pipeline", "SUCCESS"), ("portability (static)", "SUCCESS"),
        ("vendor (no client art in version control)", "SUCCESS")),
        merge_state: str = "CLEAN", draft: bool = False, number: int = 7,
        state: str = "OPEN", mergeable: str = "MERGEABLE",
        branch: str | None = None) -> dict:
    rollup = [
        {"__typename": "CheckRun", "name": name, "status": "COMPLETED",
         "conclusion": conclusion, "startedAt": f"2026-01-01T00:00:0{i}Z"}
        for i, (name, conclusion) in enumerate(checks)
    ]
    return {
        "number": number, "state": state, "isDraft": draft, "headRefOid": head,
        # The fixtures are accepted-lane heads (ACCEPTED_PREFIXES); the shapes
        # the fence refuses are the self-test's, by name.
        "headRefName": branch or f"lane/repair-{number}",
        "mergeStateStatus": merge_state,
        "mergeable": mergeable, "statusCheckRollup": rollup,
    }


def _pulls(*numbers: int) -> list[dict]:
    return [
        {"number": number, "title": f"pr {number}", "isDraft": False,
         "createdAt": f"2026-12-05T00:00:{index:02d}Z"}
        for index, number in enumerate(numbers)
    ]


def self_test() -> int:
    failures = 0
    # The lane fence, every shape the ruling names: the accepted shapes merge on
    # a green head, and every other shape is skipped by name. The check has to
    # be able to fail in both directions: with ACCEPTED_PREFIXES emptied nothing
    # matches and the merge canaries go red; with the fence dropped every shape
    # matches and the skip canaries go red.
    # A complete, mergeable view: if the fence were gone these heads WOULD merge,
    # so the assertion fails saying "merge", not "unknown state". A canary whose
    # failure names the wrong cause sends the next reader down the wrong path.
    def green(head: str) -> dict:
        return {"headRefName": head, "state": "OPEN", "isDraft": False,
                "mergeStateStatus": "CLEAN", "mergeable": "MERGEABLE",
                "statusCheckRollup": [{"__typename": "CheckRun", "name": "pipeline",
                                       "status": "COMPLETED", "conclusion": "SUCCESS",
                                       "startedAt": "2026-01-01T00:00:00Z"}]}

    for head in ("lane/repair-x", "lane/docs-x", "hermes-subagent/subagent-x"):
        accepted = decide(green(head))
        if accepted.action != "merge":
            print(f"SELFTEST FAIL - a clean {head} head does not merge "
                  f"(got {accepted.action}: {accepted.detail!r})")
            failures += 1
    for head in ("feat/x", "docs/x", "lane/other-x"):
        fenced = decide(green(head))
        if not (fenced.action == "skip" and head in fenced.detail
                and "hermes-subagent/*" in fenced.detail):
            print(f"SELFTEST FAIL - {head} is skipped by name, and the skip names "
                  f"the accepted shapes (got {fenced.action}: {fenced.detail!r})")
            failures += 1
    import contextlib
    import io
    import tempfile

    def run(pulls, views, opts: Options | None = None, codes=None,
            lock: Path | None = None, update_fails: str = "",
            cas_fails: str = "", preflight=None):
        out, err = io.StringIO(), io.StringIO()
        api = FakeApi(pulls, views, update_fails=update_fails,
                      cas_fails=cas_fails)
        merger = FakeMerger(codes)
        with tempfile.TemporaryDirectory(prefix="land-selftest-") as tmp:
            options = opts or Options(wait_seconds=0, poll_seconds=0)
            options = Options(
                wait_seconds=options.wait_seconds,
                poll_seconds=options.poll_seconds,
                budget_seconds=options.budget_seconds,
                max_updates=options.max_updates, max_prs=options.max_prs,
                dry_run=options.dry_run,
                lock=lock or Path(tmp) / "lane.lock",
            )
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = tick(Path("."), options, Lane(), api=api, merge=merger,
                            preflight=preflight or _passing_body,
                            gate=lambda root: (True, "self-test: gate open"))
        return code, out.getvalue(), err.getvalue(), api, merger

    def expect(name: str, condition: bool, detail: str = "") -> None:
        nonlocal failures
        if not condition:
            print(f"SELFTEST FAIL - {name}{': ' + detail if detail else ''}")
            failures += 1

    # 1. A green, clean head is merged without touching the branch.
    code, out, _err, api, merger = run(_pulls(7), {7: [_view()]})
    expect("a green clean head merges", code == 0 and merger.calls == [7]
           and api.updates == [] and "landed #7" in out, out)

    # 2. Oldest first: a red oldest PR is named and skipped, the next one lands.
    code, out, _err, api, merger = run(
        _pulls(20, 10),
        {10: [_view(number=10, checks=(("pipeline", "FAILURE"),))],
         20: [_view(number=20)]},
    )
    expect("a red head is skipped and named, never merged",
           merger.calls == [20] and "skip #10" in out and "FAILURE" in out
           and api.updates == [], out)
    expect("the skip names the check, not just the PR",
           "check 'pipeline' is FAILURE, not SUCCESS" in out, out)

    # 3. Green but BEHIND: update the branch, wait, merge on the new head.
    code, out, _err, api, merger = run(
        _pulls(7), {7: [_view(head="b" * 40, merge_state="BEHIND"),
                        _view(head="c" * 40, merge_state="CLEAN")]})
    expect("a BEHIND head is updated, then merged",
           code == 0 and api.updates == [7] and merger.calls == [7]
           and "update #7" in out and "landed #7" in out, out)
    expect("the wait shows BEHIND and never DIRTY",
           "mergeStateStatus=BEHIND" in out and "DIRTY" not in out, out)

    # 4. DIRTY is skipped by name, without an update call or a merge.
    code, out, _err, api, merger = run(
        _pulls(7), {7: [_view(merge_state="DIRTY")]})
    expect("a DIRTY head is skipped and named",
           code == 0 and merger.calls == [] and api.updates == []
           and "DIRTY" in out and "never resolves a conflict" in out, out)

    # 4b. GitHub still says UNKNOWN but `mergeable` already names the conflict.
    code, out, _err, api, merger = run(
        _pulls(7), {7: [_view(merge_state="UNKNOWN", mergeable="CONFLICTING")]})
    expect("a conflict is named from mergeable alone",
           code == 0 and merger.calls == [] and api.updates == []
           and "CONFLICTING" in out, out)

    # 5. A pending check is waited on, then skipped by name when it never lands.
    code, out, _err, _api, merger = run(
        _pulls(7), {7: [_view(checks=(("pipeline", "IN_PROGRESS"),))]})
    expect("an unfinished check times out and is named",
           code == 0 and merger.calls == [] and "skip #7" in out
           and "IN_PROGRESS" in out and "after 0s" in out, out)

    # 6. A branch that cannot catch up is skipped after max_updates, not looped.
    code, out, _err, api, merger = run(
        _pulls(7), {7: [_view(merge_state="BEHIND")]},
        opts=Options(wait_seconds=0, poll_seconds=0, max_updates=2))
    expect("a head that stays BEHIND is skipped after the update cap",
           code == 0 and api.updates == [7, 7] and merger.calls == []
           and "still BEHIND after 2 update(s)" in out, out)

    # 7. A draft is skipped before its green checks are even considered.
    code, out, _err, _api, merger = run(
        _pulls(7), {7: [_view(draft=True)]})
    expect("a draft is skipped and named",
           merger.calls == [] and "draft" in out, out)

    # 8. --max-prs lands one and leaves the rest for the next tick.
    code, out, _err, api, merger = run(
        _pulls(1, 2), {1: [_view(number=1)], 2: [_view(number=2)]},
        opts=Options(wait_seconds=0, poll_seconds=0, max_prs=1))
    expect("max-prs stops after one landing",
           merger.calls == [1] and "max-prs 1 reached" in out, out)

    # 9. An empty budget lands nothing and says so.
    code, out, _err, _api, merger = run(
        _pulls(1), {1: [_view(number=1)]},
        opts=Options(wait_seconds=0, poll_seconds=0, budget_seconds=-1))
    expect("an empty budget is a named no-op",
           code == 0 and merger.calls == [] and "budget" in out, out)

    # 10. --dry-run prints the decisions and touches nothing.
    code, out, _err, api, merger = run(
        _pulls(7), {7: [_view(merge_state="BEHIND")]},
        opts=Options(wait_seconds=0, poll_seconds=0, dry_run=True))
    expect("dry-run merges nothing and updates nothing",
           merger.calls == [] and api.updates == []
           and "would update #7" in out, out)

    # 11. A merge_pr refusal (a duplicate, a moved head) is a skip, not a crash.
    code, out, _err, _api, merger = run(
        _pulls(7), {7: [_view()]}, codes=[1])
    expect("merge_pr's refusal becomes a skip",
           code == 0 and merger.calls == [7] and "merge_pr refused" in out, out)

    # 12. Two invocations, one lock: the second exits 0 and says it is held.
    with tempfile.TemporaryDirectory(prefix="land-lock-") as tmp:
        lane_file = Path(tmp) / "lane.lock"
        handle, holder = acquire_lock(lane_file)
        expect("the first invocation gets the lock", handle is not None and not holder)
        code, out, _err, api, merger = run(
            _pulls(7), {7: [_view()]}, lock=lane_file)
        expect("the second invocation no-ops on a held lock",
               code == 0 and "lock held by pid" in out and merger.calls == []
               and api.reads == [], out)
        release_lock(handle)
        code, out, _err, _api, merger = run(
            _pulls(7), {7: [_view()]}, lock=lane_file)
        expect("the lock is released, not left stale",
               code == 0 and merger.calls == [7], out)

    # 13. The update is a compare-and-swap pinned to the head this tick read.
    #     When GitHub refuses it — the head moved — that is a named skip, not a
    #     retry and not a tick abort: one attempt, no merge, and the sha the
    #     lane decided on is the sha it sent.
    code, out, _err, api, merger = run(
        _pulls(7), {7: [_view(head="b" * 40, merge_state="BEHIND")]},
        cas_fails="HTTP 422: expected_head_sha does not match the current head")
    expect("a refused compare-and-swap is a named skip, never a retry",
           code == 0 and merger.calls == [] and api.updates == []
           and len(api.update_heads) == 1
           and api.update_heads == ["b" * 40]
           and "skip #7" in out and "compare-and-swap" in out
           and "bbbbbbbbb" in out and "HTTP 422" in out, out)

    # 13b. The CAS is in the request, not only in the comment: the sha travels
    #      to `gh api` as expected_head_sha, or the call is a blind rebase.
    recorded: dict = {}

    def _record(args):  # the one seam `Api` shells out through
        recorded["args"] = args
        return subprocess.CompletedProcess(["gh"], 0, "{}", "")

    probe = Api(Path("."))
    probe._call = _record  # type: ignore[method-assign] - a fake gh
    probe.update_branch(7, "d" * 40)
    expect("the update-branch request carries expected_head_sha",
           "expected_head_sha=" + "d" * 40 in recorded.get("args", []),
           repr(recorded.get("args")))

    # 14. The body gate, in the lane's decision: a PR whose body the proof gate
    #     refuses is skipped with the finding codes named, and merge is never
    #     called — the gate runs before the merge, not inside it.
    code, out, _err, _api, merger = run(
        _pulls(7), {7: [_view()]},
        preflight=lambda pr, gh, root: [merge_pr.Refusal(
            "preflight", "pr_preflight findings: missing-deterministic-proof, "
            "missing-adversarial-proof")])
    expect("a body the proof gate refuses is skipped, codes named, never merged",
           code == 0 and merger.calls == [] and "skip #7" in out
           and "missing-deterministic-proof" in out
           and "missing-adversarial-proof" in out, out)

    # 15. A hermes-subagent/* head with green checks merges end to end: Hermes
    #     mints that shape for every subagent worktree, so it is an
    #     automation-owned head like lane/repair-*, and the lane lands it
    #     without a human in the loop.
    code, out, _err, _api, merger = run(
        _pulls(8), {8: [_view(number=8, branch="hermes-subagent/subagent-x")]})
    expect("a hermes-subagent head with green checks merges",
           code == 0 and merger.calls == [8] and "landed #8" in out, out)

    # 16. The docs lane's shape still lands (the ruling of #429, carried from
    #     the sibling change): the fence is one tuple, and every accepted shape
    #     merges the same way.
    code, out, _err, _api, merger = run(
        _pulls(9), {9: [_view(number=9, branch="lane/docs-claims")]})
    expect("a lane/docs head still lands",
           code == 0 and merger.calls == [9] and "landed #9" in out, out)

    # 17. A human's feat/* head is still the owner's to land by hand: skipped by
    #     name, end to end, and merge is never reached.
    code, out, _err, _api, merger = run(
        _pulls(10), {10: [_view(number=10, branch="feat/design-v2")]})
    expect("a feat/* head is skipped by name, never merged",
           code == 0 and merger.calls == [] and "skip #10" in out
           and "feat/design-v2" in out, out)

    # 18. The lane's default body gate is merge_pr's own preflight_refusals —
    #     the real gate, not a copy: a bad body is refused through the lane's
    #     path with the codes pr_preflight actually reports, and merge is never
    #     reached. This runs the real pr_preflight.py, as merge_pr's own
    #     self-test does, so the wiring is proved, not assumed.
    class BodyStub:
        """The two reads preflight_refusals makes: the body and the paths."""

        def __init__(self, body, files):
            self.body = body
            self.files = files

        def pr_body(self, pr):
            return self.body

        def pr_files(self, pr):
            return self.files

    api18 = FakeApi(_pulls(7), {7: [_view()]})
    merger18 = FakeMerger()
    out18, err18 = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out18), contextlib.redirect_stderr(err18):
        outcome18 = land_one(
            api18, 7, BodyStub("Fix the thing.\n", ["testing/demo.py"]),
            None, Options(wait_seconds=0, poll_seconds=0),
            Lane(out=out18, err=err18), merge=merger18)
    expect("the default body gate is the real pr_preflight: a bad body is "
           "skipped with the finding codes named, merge never reached",
           outcome18 == "skipped" and merger18.calls == []
           and "missing-deterministic-proof" in out18.getvalue()
           and "missing-adversarial-proof" in out18.getvalue(),
           f"outcome={outcome18} out={out18.getvalue()!r}")

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print("PASS - one lane, oldest first, every skip named, the lock releases")
    return 0


def main(argv: list[str]) -> int:
    argv = list(argv[1:])
    if "--self-test" in argv:
        return self_test()
    options = {}
    for flag, key, kind in (
        ("--wait", "wait_seconds", int),
        ("--poll", "poll_seconds", int),
        ("--budget", "budget_seconds", int),
        ("--max-updates", "max_updates", int),
        ("--max-prs", "max_prs", int),
        ("--lock", "lock", Path),
    ):
        if flag in argv:
            index = argv.index(flag)
            if index + 1 >= len(argv):
                print(f"land: {flag} needs a value", file=sys.stderr)
                return 2
            options[key] = kind(argv[index + 1])
    if "--dry-run" in argv:
        options["dry_run"] = True
    root = Path(__file__).resolve().parents[1]
    return tick(root, Options(**options), Lane())


if __name__ == "__main__":
    sys.exit(main(sys.argv))
