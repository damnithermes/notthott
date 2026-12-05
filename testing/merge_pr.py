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
is still the merge path because of those refusals, not because nothing else
would stop a red head.

    python3 testing/merge_pr.py 170

What it refuses, naming the check and the state it saw:

  * a head that is not OPEN, or is a draft;
  * any check whose latest run on the head is not SUCCESS — pending, queued,
    skipped, cancelled, neutral and failed all count;
  * no checks at all: silence is not proof;
  * `mergeStateStatus` other than CLEAN. UNSTABLE means GitHub is still
    evaluating something, BLOCKED means a required review or check is unmet,
    BEHIND means the base moved, DIRTY means it conflicts;
  * a change that already landed: the head is an ancestor of `origin/main`, a
    merged PR carries that exact head, or a merged PR has the same file set and
    the same patch (the duplicate-work case, which costs a run and a closed PR);
  * a head that moved between the check read and the merge. The re-read catches
    the slow case; `--match-head-commit` makes GitHub itself refuse the rest.

The latest run per check name is the one GitHub evaluates, so an older red run
of the same name that a re-run turned green does not brick the merge; a red run
that is still the latest does.

It never waits for a check to finish. A worker that merges is done working, and
a pending run is a refusal, not a reason to sleep. There is no bypass flag: a
merge on a red head is an owner decision made in the open, not a flag a worker
flips.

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
import re
import subprocess
import sys
from dataclasses import dataclass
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


def merge(pr: int, gh: Gh, git: Git) -> int:
    """Read, decide, re-read, merge, read back. The order is the guarantee."""
    first = gh.view(pr)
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


class FakeGh:
    """A `gh` shaped like the real one, answering from scripted views.

    The three view shapes are told apart by their fields, exactly as the real
    calls are: the first read wants the rollup, the re-read wants only the head
    and merge state, the read-back wants the merge commit.
    """

    def __init__(self, views: list[dict], merged: list[dict] | None = None,
                 diffs: dict[int, str] | None = None, merge_fails: str = "",
                 delete_fails: str = ""):
        self.views = list(views)
        self.merged_list = merged or []
        self.diffs = diffs or {}
        self.merge_fails = merge_fails
        self.delete_fails = delete_fails
        self.merges: list[tuple[int, str]] = []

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

    def merged(self) -> list[dict]:
        return self.merged_list

    def diff(self, pr: int) -> str:
        return self.diffs.get(pr, "")

    def merge(self, pr: int, head: str) -> subprocess.CompletedProcess:
        self.merges.append((pr, head))
        if self.merge_fails:
            return subprocess.CompletedProcess(["gh"], 1, "", self.merge_fails)
        return subprocess.CompletedProcess(["gh"], 0, "", "")

    def delete_branch(self, slug: str, branch: str) -> subprocess.CompletedProcess:
        if self.delete_fails:
            return subprocess.CompletedProcess(["gh"], 1, "", self.delete_fails)
        return subprocess.CompletedProcess(["gh"], 0, "", "")

    def slug(self) -> str:
        return "owner/repo"


class FakeGit:
    def __init__(self, ancestor: bool | None = False):
        self.ancestor = ancestor

    def in_main(self, head: str) -> bool | None:
        return self.ancestor

    def patch_id(self, diff: str) -> str | None:
        if not diff.strip():
            return None
        return str(hash(diff))

    def refresh_main(self) -> None:
        return None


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
    """Every refusal the card names, plus the merge that must still happen.

    Each case drives the real `merge()` through a fake `gh`, so what is tested
    is the decision the worker runs, not a copy of it.
    """
    import contextlib
    import io

    cases: list[tuple[str, dict, callable]] = []

    def green() -> dict:
        return dict(
            views=[_view("first"), _view("again"), _view("after")],
        )

    def run(case: dict) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        gh = case.get("gh") or FakeGh(case["views"], merged=case.get("merged"),
                                      diffs=case.get("diffs"),
                                      merge_fails=case.get("merge_fails", ""),
                                      delete_fails=case.get("delete_fails", ""))
        git = FakeGit(ancestor=case.get("ancestor", False))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = merge(7, gh, git)
        return code, out.getvalue(), err.getvalue()

    def expect(name: str, case: dict, code: int, needles: tuple[str, ...],
               may_merge: bool = False) -> None:
        got, out, err = run(case)
        blob = out + err
        missing = [needle for needle in needles if needle not in blob]
        if got != code or missing:
            print(f"FAIL canary {name}: exit {got} (wanted {code}), "
                  f"missing {missing}\n--- out\n{out}--- err\n{err}")
            raise SystemExit(1)
        print(f"ok   canary {name}")
        cases.append((name, case, may_merge))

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

    # A refusal must not have merged. Checked after the fact, once, because a
    # refusal that still calls `gh pr merge` is the defect this script exists
    # to prevent.
    for name, case, may_merge in cases:
        gh = FakeGh(list(case["views"]), merged=case.get("merged"),
                    diffs=case.get("diffs"), merge_fails=case.get("merge_fails", ""),
                    delete_fails=case.get("delete_fails", ""))
        git = FakeGit(ancestor=case.get("ancestor", False))
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = merge(7, gh, git)
        if code != 0 and gh.merges and not may_merge:
            print(f"FAIL canary {name}: refused but still called gh pr merge")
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
    root = Path(__file__).resolve().parents[1]
    git = Git(root)
    git.refresh_main()
    try:
        return merge(int(args[0]), Gh(root), git)
    except GhError as exc:
        print(f"merge_pr: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
