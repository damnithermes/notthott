#!/usr/bin/env python3
"""issue_links.py — the tracker and the history must agree about what shipped.

An issue is the record of a change; a pull request is the change. Two shapes are
the same failure, the record stopping where the tree kept going:

  unlinked-merge   a merged pull request whose title and body carry no issue
                   reference at all — no `Closes #N`, no `Refs #N`, no
                   `No issue: <why>`. The change has no home in the backlog, so
                   nobody reading the tracker can find it.
  unmarked-issue   an open issue that a merged pull request or a commit on the
                   default branch references, when nothing has been recorded on
                   the issue since that merge. This is the fix that landed while
                   the issue went on describing the world before it: #65 was
                   fixed by #63 with no closing keyword, #74 shipped with no
                   comment, and both looked fine until a person read them.

Offline is the default and needs no network. Every case under
`testing/fixtures/issue-links/` is a recorded `gh` shape — open issues, merged
pull requests, commit subjects and bodies — carrying the defect it plants and
the verdict it must draw; the run fails when a case stops drawing its own
verdict, so a check that silently stopped looking cannot pass by finding
nothing. `--self-test` adds the in-memory canaries: it plants each defect in the
clean case and requires the run to go red, including the blank `Closes #` line
the pull-request template asks for.

`--live` reads the open issues, the merged pull requests and the commits on the
default branch with `gh`. It SKIPS with a stated reason and exit 0 when `gh` has
no token, the way `learning_gate.py --live` does: a gate that needs network on
a tokenless host is a gate that gets switched off after its second red.

Merges made before this rule existed cannot be asked to link after the fact, so
`baseline.json` records exactly which ones predate it. They are counted and
printed on every live run — recorded debt, never a silent pass.

It reports; it never closes or edits an issue. Closing is a person's act, or a
`Closes #N` doing its job in the merge.

Exit codes: 0 clean (a tokenless host skips with a stated line and exit 0, so a
disabled gate is visible rather than red), 1 failure, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "testing" / "fixtures" / "issue-links"
BASELINE = FIXTURES / "baseline.json"

Problem = namedtuple("Problem", "code subject detail")

# A reference is a keyword and a number on one line, the shape GitHub itself
# reads: `Closes #12`, `Refs: #34`, `fixes owner/repo#5`. Deliberately not "any
# #N": prose mentions an issue to explain context, and flagging those would make
# the second check fire on every follow-up.
REFERENCE = re.compile(
    r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?|references?)\b"
    r"\s*:?\s*(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#(\d+)")
# The explicit "this change has no issue" marker the template now asks for.
NO_ISSUE = re.compile(r"(?i)\bno[\s_-]*issue\b")

CHECK_NAMES = ("unlinked-merge", "unmarked-issue")


class Skip(Exception):
    """No token, no gh, no repository: a stated skip, not a failure."""


# ---------------------------------------------------------------- small pieces

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def stamp(value):
    """An ISO-8601 stamp from gh, comparable across the three sources."""
    if not value:
        raise ValueError("missing timestamp")
    text = str(value).strip().replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def edited(value):
    return stamp(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def references(text):
    """The issue numbers a title or body claims, in order of appearance."""
    seen, out = set(), []
    for number in REFERENCE.findall(text or ""):
        if number not in seen:
            seen.add(number)
            out.append(int(number))
    return out


# ---------------------------------------------------------------- the checks

def check_merges(document):
    """A merge with no reference is a change the backlog cannot see."""
    grandfathered = set(document.get("grandfathered") or [])
    problems = []
    for pull in document.get("merged_pulls") or []:
        number = pull.get("number")
        if number in grandfathered:
            continue
        text = f"{pull.get('title') or ''}\n{pull.get('body') or ''}"
        if references(text) or NO_ISSUE.search(text):
            continue
        problems.append(Problem(
            "unlinked-merge", f"#{number}",
            f"merged {edited(pull.get('merged_at'))} with no `Closes #N`, no "
            f"`Refs #N` and no `No issue:` line — {pull.get('title') or '(no title)'}"))
    return problems


def check_issues(document):
    """A referenced issue with nothing recorded since the merge is unmarked."""
    found = {}
    for pull in document.get("merged_pulls") or []:
        text = f"{pull.get('title') or ''}\n{pull.get('body') or ''}"
        for number in references(text):
            found.setdefault(number, []).append(
                (f"PR #{pull.get('number')}", stamp(pull.get("merged_at"))))
    for commit in document.get("commits") or []:
        sha = str(commit.get("sha") or "?")[:7]
        for number in references(commit.get("message")):
            found.setdefault(number, []).append(
                (f"commit {sha}", stamp(commit.get("date"))))

    problems = []
    for issue in document.get("issues") or []:
        if (issue.get("state") or "open").lower() != "open":
            continue
        number = issue.get("number")
        hits = found.get(number)
        if not hits:
            continue
        label, merged = max(hits, key=lambda hit: hit[1])
        touched = stamp(issue.get("updated_at"))
        if touched > merged:
            continue
        problems.append(Problem(
            "unmarked-issue", f"#{number}",
            f"open, referenced by {label} at {edited(merged)}, and nothing "
            f"recorded on it since — comment what landed, or close it with a "
            f"closing keyword: {issue.get('title') or '(no title)'}"))
    return problems


def evaluate(document):
    return check_merges(document) + check_issues(document)


# ---------------------------------------------------------------- fixtures

def baseline():
    """The merges that predate the rule. Kept as numbers, not a date: a date
    would exempt whatever merged yesterday, and each exemption here is a merge
    somebody chose to leave alone."""
    document = load(BASELINE)
    numbers = document.get("grandfathered")
    problems = []
    if not isinstance(numbers, list) or not numbers:
        return [], ["baseline: `grandfathered` must be a non-empty list of merge numbers"]
    if not all(isinstance(number, int) and number > 0 for number in numbers):
        problems.append("baseline: every entry must be a positive pull-request number")
    if numbers != sorted(set(numbers)):
        problems.append("baseline: the list must be sorted and carry no duplicate")
    if not str(document.get("why") or "").strip():
        problems.append("baseline: `why` must say what the exemption is for")
    return [number for number in numbers if isinstance(number, int)], problems


def cases(directory=None):
    """Every recorded case, with the verdict it declares for itself."""
    directory = Path(directory or FIXTURES)
    out = []
    for path in sorted(directory.glob("*.json")):
        if path.name == BASELINE.name:
            continue
        document = load(path)
        out.append((path.name, document))
    return out


def check_cases(directory=None):
    """Each case must still draw exactly the verdict it was recorded with."""
    problems, covered, planted = [], set(), 0
    recorded = cases(directory)
    if not recorded:
        return (["fixtures: no case under testing/fixtures/issue-links/ — the "
                 "checks are unexercised"], covered, planted)
    for name, document in recorded:
        declared = document.get("expect")
        if not isinstance(declared, list):
            problems.append(f"{name}: `expect` must be a list of verdicts")
            continue
        expected = sorted((row.get("code"), row.get("subject")) for row in declared)
        got = sorted((problem.code, problem.subject) for problem in evaluate(document))
        if got != expected:
            problems.append(
                f"{name}: the planted defect no longer draws its verdict — "
                f"recorded {expected}, saw {got}")
        for code, _subject in expected:
            covered.add(code)
        planted += len(expected)
        if expected and not str(document.get("defect") or "").strip():
            problems.append(f"{name}: a case with a planted defect must say "
                            f"in `defect` what it plants and why")
    missing = [code for code in CHECK_NAMES if code not in covered]
    if missing:
        problems.append(f"fixtures: no case plants {', '.join(missing)}; a "
                        f"check nothing exercises is a check nobody has run")
    return problems, covered, planted


# ---------------------------------------------------------------- live

def _gh(*args):
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise Skip(f"gh {' '.join(args)} failed: {result.stderr.strip()[:400]}")
    return result.stdout


def gh_ready(repo=None):
    """The repository slug, or a stated skip. Never reads a token aloud."""
    if shutil.which("gh") is None:
        raise Skip("gh is not installed; the fixtures ran instead")
    probe = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
    if probe.returncode != 0 or not probe.stdout.strip():
        raise Skip("gh has no token (`gh auth login`); the fixtures ran instead")
    if repo:
        return repo
    try:
        slug = _gh("repo", "view", "--json", "nameWithOwner",
                   "--jq", ".nameWithOwner").strip()
    except Skip as exc:
        raise Skip(f"cannot resolve the repository ({exc}); pass --repo OWNER/REPO") from None
    if not slug:
        raise Skip("cannot resolve the repository; pass --repo OWNER/REPO")
    return slug


def live_document(repo, pr_limit=500, since=None):
    """The open issues, the merged pulls and the default branch's commits."""
    issues = json.loads(_gh(
        "issue", "list", "-R", repo, "--state", "open", "--limit", "1000",
        "--json", "number,title,body,state,createdAt,updatedAt"))
    pulls = json.loads(_gh(
        "pr", "list", "-R", repo, "--state", "merged", "--limit", str(pr_limit),
        "--json", "number,title,body,mergedAt"))
    query = f"repos/{repo}/commits?per_page=100"
    if since:
        query += f"&since={since}"
    raw = json.loads(_gh("api", "--paginate", query))

    document = {
        "repo": repo,
        "issues": [{"number": row["number"], "title": row.get("title"),
                    "body": row.get("body"), "state": row.get("state"),
                    "created_at": row.get("createdAt"),
                    "updated_at": row.get("updatedAt")} for row in issues],
        "merged_pulls": [{"number": row["number"], "title": row.get("title"),
                          "body": row.get("body"),
                          "merged_at": row.get("mergedAt")} for row in pulls],
        "commits": [],
        "truncated": None,
    }
    for entry in raw:
        commit = entry.get("commit") or {}
        who = commit.get("committer") or commit.get("author") or {}
        document["commits"].append({"sha": entry.get("sha"),
                                    "date": who.get("date"),
                                    "message": commit.get("message") or ""})
    if len(pulls) >= pr_limit:
        document["truncated"] = pr_limit
    return document


# ---------------------------------------------------------------- self-test

def _planted(document, mutate):
    import copy
    planted = copy.deepcopy(document)
    mutate(planted)
    return planted


def _codes(document):
    return {(problem.code, problem.subject) for problem in evaluate(document)}


def self_test(directory=None):
    fixture_problems, _covered, _plants = check_cases(directory)
    failures = 0

    def verdict(name, ok, detail=""):
        nonlocal failures
        print(("PASS " if ok else "FAIL ") + name)
        if not ok:
            failures += 1
            for line in str(detail).splitlines()[:4]:
                print(f"       saw: {line}")

    verdict("every recorded case draws its own verdict", not fixture_problems,
            "\n".join(fixture_problems))

    clean = next((document for name, document in cases(directory)
                  if name == "clean.json"), None)
    if clean is None:
        verdict("a clean case exists to plant into", False,
                "testing/fixtures/issue-links/clean.json is missing")
        return 1
    verdict("the clean case is green", not evaluate(clean),
            "\n".join(str(problem) for problem in evaluate(clean)))

    def unlinked(document):
        document["merged_pulls"].append({
            "number": 118, "title": "fix(chat): the thanks page link",
            "body": "## What changed\n\nThe footer link pointed at the wrong path.\n",
            "merged_at": "2026-12-04T20:00:00Z"})

    verdict("a merge with no reference is refused",
            ("unlinked-merge", "#118") in _codes(_planted(clean, unlinked)))

    def blank(document):
        document["merged_pulls"].append({
            "number": 119, "title": "docs: one line",
            "body": "## What changed\n\nA line.\n\nCloses #\n",
            "merged_at": "2026-12-04T20:00:00Z"})

    verdict("a blank `Closes #` is a blank reference",
            ("unlinked-merge", "#119") in _codes(_planted(clean, blank)))

    def grandfathered(document):
        document["merged_pulls"].append({
            "number": 8, "title": "feat: settings layer",
            "body": "## What changed\n\nNo reference on this one.\n",
            "merged_at": "2026-12-03T04:00:00Z"})
        document["grandfathered"] = [8]

    verdict("a recorded pre-rule merge is counted, not refused",
            not _codes(_planted(clean, grandfathered)))

    def no_issue(document):
        document["merged_pulls"].append({
            "number": 120, "title": "chore: rename a variable",
            "body": "No issue: a rename with no behaviour change.\n",
            "merged_at": "2026-12-04T20:00:00Z"})

    verdict("an explicit `No issue:` line passes",
            not _codes(_planted(clean, no_issue)))

    def unmarked(document):
        document["merged_pulls"].append({
            "number": 121, "title": "fix(chat): the counts are JSON again",
            "body": "Closes #65.\n", "merged_at": "2026-12-04T20:00:00Z"})
        document["issues"].append({
            "number": 65, "title": "wow-site: counts were stored as a repr",
            "state": "open", "created_at": "2026-12-04T01:00:00Z",
            "updated_at": "2026-12-04T02:50:18Z"})

    verdict("an open issue a merge closes and nothing touches is refused",
            ("unmarked-issue", "#65") in _codes(_planted(clean, unmarked)))

    def marked(document):
        unmarked(document)
        document["issues"][-1]["updated_at"] = "2026-12-04T21:00:00Z"

    verdict("one comment after the merge clears it",
            not _codes(_planted(clean, marked)))

    def commit_reference(document):
        document["commits"].append({
            "sha": "d7cf981000000000000000000000000000000000",
            "date": "2026-12-04T07:31:30Z",
            "message": "feat: land the lineage\n\nRefs #70\n"})
        document["issues"].append({
            "number": 70, "title": "wow-sync: effect-54 crafts have no recipe rows",
            "state": "open", "created_at": "2026-12-04T06:23:48Z",
            "updated_at": "2026-12-04T06:23:48Z"})

    verdict("a commit reference marks an issue too",
            ("unmarked-issue", "#70") in _codes(_planted(clean, commit_reference)))

    def closed_issue(document):
        unmarked(document)
        document["issues"][-1]["state"] = "closed"

    verdict("a closed issue is not waiting to be marked",
            not _codes(_planted(clean, closed_issue)))

    def title_reference(document):
        document["merged_pulls"].append({
            "number": 122, "title": "fix: the cut (#41)",
            "body": "No details.\n", "merged_at": "2026-12-04T20:00:00Z"})

    verdict("a bare `#41` in a title is prose, not a reference",
            ("unlinked-merge", "#122") in _codes(_planted(clean, title_reference)))

    def refs_only(document):
        document["merged_pulls"].append({
            "number": 123, "title": "feat: half of the ledger",
            "body": "Refs #40\n", "merged_at": "2026-12-03T06:00:00Z"})

    verdict("`Refs #N` alone is a home in the backlog",
            not _codes(_planted(clean, refs_only)))

    for text, expected in (
            ("Closes #12", [12]),
            ("closes: #12.", [12]),
            ("Fixes #7\nand Refs #8", [7, 8]),
            ("resolved owner/repo#9", [9]),
            ("prefixes #5", []),
            ("the fix landed in #63", []),
            ("No issue: the diff is a typo", []),
            ("Closes #, Refs #", [])):
        got = references(text)
        verdict(f"reference parse: {text.splitlines()[0]!r} -> {expected}",
                got == expected, repr(got))

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print("PASS - clean case green, every planted defect caught")
    return 0


# ---------------------------------------------------------------- main

def report_live(document, numbers):
    failures = []
    print(f"issue-links --live: {document.get('repo')} — "
          f"{len(document['issues'])} open issue(s), "
          f"{len(document['merged_pulls'])} merged pull request(s), "
          f"{len(document['commits'])} commit(s); "
          f"{len(numbers)} merge(s) predate the rule and are recorded debt")
    if document.get("truncated"):
        failures.append(Problem(
            "history-truncated", f"{document['truncated']}",
            "the merged-pull request list hit its limit, so older merges were "
            "not read; raise --pr-limit"))
    for code in CHECK_NAMES:
        problems = [problem for problem in evaluate(document) if problem.code == code]
        print(f"{'FAIL' if problems else 'PASS'} {code}")
        failures += problems
    if failures:
        print(f"FAIL — {len(failures)} problem(s)")
        for problem in failures[:40]:
            print(f"  - {problem.code}: {problem.subject} — {problem.detail}")
        return 1
    print("PASS — every merge has a home, and every issue a merge touches "
          "has been recorded since")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--live", action="store_true",
                        help="read the open issues and merged pulls through gh")
    parser.add_argument("--repo", help="OWNER/REPO; defaults to the checkout's origin")
    parser.add_argument("--pr-limit", type=int, default=500,
                        help="merged pull requests to read (default 500)")
    parser.add_argument("--since",
                        help="with --live, only commits after this ISO stamp")
    parser.add_argument("--fixtures", default=str(FIXTURES))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    numbers, baseline_problems = baseline()
    if baseline_problems:
        print(f"FAIL — {len(baseline_problems)} baseline problem(s)")
        for line in baseline_problems:
            print(f"  - {line}")
        return 1

    if args.self_test:
        return self_test(args.fixtures)

    fixture_problems, covered, planted = check_cases(args.fixtures)
    print(f"issue-links: {len(cases(args.fixtures))} fixture(s), {planted} planted "
          f"defect(s) across {len(covered)} check(s), "
          f"{len(numbers)} merge(s) recorded as pre-rule debt")
    if fixture_problems:
        print(f"FAIL — {len(fixture_problems)} fixture problem(s)")
        for line in fixture_problems:
            print(f"  - {line}")
        return 1
    print("PASS — every fixture draws its own verdict")

    if not args.live:
        return 0

    try:
        slug = gh_ready(args.repo)
    except Skip as exc:
        print(f"SKIP live — {exc}")
        return 0
    try:
        document = live_document(slug, pr_limit=args.pr_limit, since=args.since)
    except Skip as exc:
        print(f"SKIP live — {exc}")
        return 0
    document["grandfathered"] = numbers
    return report_live(document, numbers)


if __name__ == "__main__":
    raise SystemExit(main())
