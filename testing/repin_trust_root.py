#!/usr/bin/env python3
"""repin_trust_root.py — the one blessed write path for the trust-root manifest.

`trust_root.py --write` rewrites the manifest by hand, under sudo, and every
gate-touching merge used to queue behind that act. This script is the same act
with its evidence checked first: it refuses to write unless the drift it would
bless is exactly the work that earned the drift.

    python3 testing/repin_trust_root.py                  # verify, then re-pin
    python3 testing/repin_trust_root.py --self-test      # planted cases, no /etc

It refuses and names the violation unless ALL hold:

    (a) the drift `trust_root.py --check` reports equals exactly the pinned
        files changed by commits in the sha window
        (recorded-manifest main sha..origin/main; see the bootstrap note in
        `_commits_for_repin` for a legacy manifest with no recorded sha),
        the local origin/main tip equals the GitHub API main sha, and
        HEAD is exactly that sha;
    (b) every one of those commits landed through a pull request to main
        whose head carries every required check named by the live ruleset
        API green — an unreadable ruleset refuses, there is no fallback;
    (c) the checkout is clean: HEAD is origin/main and no pinned file carries
        an uncommitted change.

The script verifies first and writes second. The write itself needs root (the
manifest lives under /etc) and the intended caller is the `notthott-repin`
sudoers grant, so the re-pin is an agent-side act that cannot be widened into
anything but this file, this check, this write.

It is pinned by trust_root.py itself: a change to this script is drift, and the
re-pin that would bless it must first pass the same three conditions against
the change that produced it.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import trust_root  # noqa: E402  (sibling module; the pin list lives there)

PINNED = trust_root.PINNED

# Harden every git subprocess this process spawns, including the raw
# `merge-base`/`rev-parse` calls that do not go through `_git` and the
# `trust_root.main_sha` fallback. A replace ref (refs/replace/*) can rewrite
# what `diff-tree`/`rev-list` report for a commit, which lets a rewritten
# commit masquerade as the earned change; GIT_NO_REPLACE_OBJECTS makes git
# ignore replace refs so the repin always sees real objects. Setting it
# process-wide (rather than per call site) means no call site can omit it.
os.environ.setdefault("GIT_NO_REPLACE_OBJECTS", "1")

# What this tool's answer is bound to. `--check-bindings` proves the manifest
# argument actually reaches the verdict: flip one pinned digest and the verdict
# must change, naming that file.
BINDINGS = {
    "reads": {
        "manifest": "the pinned digest set and its write time; varies with the file",
        "repo": "git history and working tree under --root; varies with the checkout",
        "provenance": "pull requests and check runs from the API; varies with the repo",
    },
    "writes": ["files", "ruleset", "main_sha", "violations", "detail"],
}

# Required checks are read live from the ruleset API by `_required_checks`
# and nowhere else: there is deliberately no hardcoded fallback list. An
# earlier draft fell back to the three names ruleset 28806156 required on
# 2026-12-08 whenever the API was unreadable or shaped differently; Amy's
# verification (t_e4abd4b6 amend) showed that silently weakens the pin
# exactly when the API cannot speak, so unreadable now refuses by name.

# BOOTSTRAP_WITHOUT_MAIN_SHA names the one legacy path in
# `_commits_for_repin`: a manifest written before main_sha was recorded has
# no sha window, so that single re-pin derives its window from the manifest
# mtime (the pre-2026-12-08 rule) and the manifest it writes records
# main_sha, retiring the bootstrap. Hand step for Ian: the first re-pin
# after this lands may take that bootstrap; every later one is sha-windowed.
BOOTSTRAP_WITHOUT_MAIN_SHA = "bootstrap-without-main-sha"


def _git(root: Path, *args: str) -> str:
    # Agent gitconfig must never reach this process as code (fsmonitor,
    # hooks): every production git call carries the overrides itself, so the
    # protection holds even without the wrapper's scrubbed environment.
    proc = subprocess.run(["git", "-c", f"safe.directory={root}",
                           "-c", "core.fsmonitor=false",
                           "-c", "core.hooksPath=/dev/null",
                           "-C", str(root), *args],
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RepinError(f"git {' '.join(args)} failed: {proc.stderr.strip()[:200]}")
    return proc.stdout


def _gh(runner, *args: str):
    proc = runner(["gh", "api", *args], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RepinError(f"gh api {' '.join(args)} failed: "
                         f"{(proc.stderr or '').strip()[:200]}")
    return json.loads(proc.stdout or "null")


class RepinError(Exception):
    """A tool failure — the exit is 2, distinct from a refusal."""


def _commits_since(root: Path, epoch: float) -> list[str]:
    """Legacy mtime window — now only the BOOTSTRAP_WITHOUT_MAIN_SHA path."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))
    out = _git(root, "rev-list", "origin/main", f"--since={stamp}")
    return [line.strip() for line in out.splitlines() if line.strip()]


def _manifest_main_sha(manifest: dict) -> str | None:
    for key in ("main_sha", "main_head_sha", "main"):
        value = manifest.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _commits_since_sha(root: Path, base_sha: str) -> list[str]:
    """Commits in (base_sha, origin/main] by ancestry, never by clock.

    A backdated committer date cannot move a commit into or out of this
    window: included iff the recorded sha is an ancestor of origin/main and
    the commit is reachable from origin/main but not from the recorded sha.
    A recorded sha that is not an ancestor earns nothing (the caller names
    that as a violation) — a rewritten history cannot bless its rewrite.
    """
    proc = subprocess.run(
        ["git", "-c", f"safe.directory={root}", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", str(root), "merge-base", "--is-ancestor",
         base_sha, "origin/main"],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        return []
    out = _git(root, "rev-list", f"{base_sha}..origin/main")
    return [line.strip() for line in out.splitlines() if line.strip()]


def _commits_for_repin(root: Path, manifest: dict,
                       pinned_at: float) -> tuple[list[str], str | None]:
    """(commits, violation) for the window this re-pin may bless.

    Normal path: the manifest-recorded main sha window. Legacy bootstrap
    (BOOTSTRAP_WITHOUT_MAIN_SHA): a manifest with no recorded sha falls back
    to the mtime window for that one re-pin; the manifest written records
    main_sha and retires the bootstrap. A recorded sha that is not an
    ancestor of origin/main yields no commits and names the violation.
    """
    recorded = _manifest_main_sha(manifest)
    if recorded is None:
        print(f"repin: BOOTSTRAP_WITHOUT_MAIN_SHA notice: this manifest "
              f"records no main_sha, so commits-since is derived from the "
              f"manifest mtime for this one re-pin only; the manifest it "
              f"writes records main_sha and retires the bootstrap",
              file=sys.stderr)
        return _commits_since(root, pinned_at), None
    commits = _commits_since_sha(root, recorded)
    proc = subprocess.run(
        ["git", "-c", f"safe.directory={root}", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", str(root), "merge-base", "--is-ancestor",
         recorded, "origin/main"],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        return [], (f"recorded main sha ({recorded[:9]}) is not an ancestor "
                    f"of origin/main; the sha window is empty and a rewritten "
                    f"history cannot earn this re-pin")
    return commits, None


def _api_main_sha(repo: str, runner) -> str:
    payload = _gh(runner, f"repos/{repo}/commits/main")
    sha = None
    if isinstance(payload, dict):
        sha = payload.get("sha") or (payload.get("object") or {}).get("sha")
    if not isinstance(sha, str) or not sha:
        raise RepinError(
            f"gh api repos/{repo}/commits/main returned no sha to verify "
            f"origin/main against")
    return sha


def _required_checks(repo: str, runner) -> tuple[str, ...]:
    """Required check names from the live ruleset API. Fail-closed.

    Reads every ruleset's `required_status_checks` contexts (the shape
    ruleset 28806156 returned on 2026-12-08). There is no fallback: an
    unreadable listing, an empty or non-list listing, a detail error, a
    non-dict detail, or a shape naming no contexts all raise RepinError,
    which callers turn into a named refusal. A stale hardcoded list would
    bless exactly the runs a changed ruleset stopped requiring.
    """
    try:
        listing = _gh(runner, f"repos/{repo}/rulesets?per_page=100")
    except RepinError as exc:
        raise RepinError(
            f"ruleset API unreadable while reading required checks "
            f"for {repo}: {exc}") from exc
    if not isinstance(listing, list) or not listing:
        raise RepinError(
            f"ruleset API returned no rulesets for {repo}; required "
            f"checks cannot be verified and there is no fallback")
    def _valid_context(entry, where: str) -> str:
        """The context string of one entry, or a named RepinError.

        Any entry that is not a non-empty string context (''/123/list/dict
        contexts included) refuses here by name — returning it raw would
        crash downstream as an unnamed TypeError instead of a refusal.
        """
        context = entry.get("context") if isinstance(entry, dict) else entry
        if not isinstance(context, str) or not context:
            raise RepinError(
                f"{where} entry for {repo} rule {row['id']} has a "
                f"context that is not a non-empty string (got "
                f"{type(context).__name__}); required checks cannot "
                f"be verified")
        return context

    names: list[str] = []
    for row in listing:
        if not isinstance(row, dict) or not row.get("id"):
            raise RepinError(
                f"ruleset API listing for {repo} holds a row with no id; "
                f"required checks cannot be verified")
        try:
            detail = _gh(runner, f"repos/{repo}/rulesets/{row['id']}")
        except RepinError as exc:
            raise RepinError(
                f"ruleset detail unreadable for {repo} rule "
                f"{row['id']}: {exc}") from exc
        if not isinstance(detail, dict):
            raise RepinError(
                f"ruleset detail for {repo} rule {row['id']} is not an "
                f"object; required checks cannot be verified")
        rules_raw = detail.get("rules")
        if rules_raw is not None and not isinstance(rules_raw, list):
            raise RepinError(
                f"ruleset detail for {repo} rule {row['id']} has a "
                f"non-list 'rules' shape; required checks cannot be "
                f"verified")
        for rule in (rules_raw or []):
            if not isinstance(rule, dict):
                raise RepinError(
                    f"ruleset detail for {repo} rule {row['id']} holds "
                    f"a non-object rule entry; required checks cannot "
                    f"be verified")
            params = rule.get("parameters")
            if params is not None and not isinstance(params, dict):
                raise RepinError(
                    f"ruleset rule parameters for {repo} rule "
                    f"{row['id']} is not an object (got "
                    f"{type(params).__name__}); required checks "
                    f"cannot be verified")
            checks = (params or {}).get("required_status_checks")
            if checks is None:
                checks = rule.get("required_status_checks")
            if checks is not None and not isinstance(checks, list):
                raise RepinError(
                    f"required_status_checks for {repo} rule "
                    f"{row['id']} is not a list; required checks "
                    f"cannot be verified")
            for entry in (checks or []):
                context = _valid_context(entry, "required_status_checks")
                if context not in names:
                    names.append(context)
        top_checks = detail.get("required_status_checks")
        if top_checks is not None and not isinstance(top_checks, list):
            raise RepinError(
                f"top-level required_status_checks for {repo} rule "
                f"{row['id']} is not a list; required checks cannot "
                f"be verified")
        for entry in (top_checks or []):
            context = _valid_context(entry, "top-level required_status_checks")
            if context not in names:
                names.append(context)
    if not names:
        raise RepinError(
            f"ruleset API for {repo} named no required_status_checks "
            f"contexts; required checks cannot be verified and there "
            f"is no fallback")
    return tuple(names)


def _pinned_changed_by(root: Path, sha: str) -> set[str]:
    """Pinned files a commit changed, relative to its first parent.

    For a two-or-more-parent merge, ``diff-tree <sha>`` reports nothing by
    default, which hid conflict resolutions: a merge that resolved a pinned
    file to a third value looked like it changed no pinned file, so the
    resolution was blessed on the strength of each parent's green PR. The
    first-parent diff is what a merge actually contributed to main.
    """
    parents = _git(root, "rev-list", "--parents", "-n", "1", sha).split()[1:]
    if len(parents) >= 2:
        out = _git(root, "diff", "--name-only", parents[0], sha)
    else:
        out = _git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", sha)
    return {line.strip() for line in out.splitlines() if line.strip() in PINNED}


def _merge_commit_green(repo: str, runner, sha: str,
                       required: tuple[str, ...]) -> bool:
    """Whether the merge commit itself carries every required check green.

    A conflict resolution is content that is in neither parent, so no branch
    PR's green checks cover it. Only the merge commit's own run (merge queue)
    can attest the resolved result; a merge with no such run is refused, not
    blessed on the branch's green.
    """
    try:
        runs = (_gh(runner, f"repos/{repo}/commits/{sha}/check-runs?per_page=100")
                .get("check_runs") or [])
    except RepinError:
        return False
    by_name: dict[str, list] = {}
    for r in runs:
        by_name.setdefault(str(r.get("name")), []).append(r)
    for name in required:
        matching = by_name.get(name) or []
        if not any(str(r.get("status") or "").lower() == "completed"
                   and str(r.get("conclusion") or "").lower() == "success"
                   for r in matching):
            return False
    return True


def _merged_pinned_resolutions(root: Path, sha: str) -> set[str]:
    """Pinned files a merge resolved to a value neither parent contains.

    A clean merge takes each file from one of its parents, so every result is
    already covered by a commit whose PR was green-checked. A conflict
    resolution is the one thing that is in neither parent: a third value no
    branch's checks attests. For each pinned file the merge changed against
    its first parent, if the result is not any parent's version, it is a
    resolution and needs the merge commit's own green run (merge queue) —
    the branch's green cannot cover it.
    """
    parents = _git(root, "rev-list", "--parents", "-n", "1", sha).split()[1:]
    if len(parents) < 2:
        return set()
    changed = _git(root, "diff", "--name-only", parents[0], sha)
    resolved: set[str] = set()
    for rel in changed.splitlines():
        rel = rel.strip()
        if rel not in PINNED:
            continue
        merged = _git(root, "rev-parse", f"{sha}:{rel}").strip()
        if not any(merged == _git(root, "rev-parse", f"{p}:{rel}").strip()
                   for p in parents[1:]):
            resolved.add(rel)
    return resolved


def _provenance(root: Path, sha: str, repo: str, runner,
                required: tuple[str, ...] | None = None) -> str | None:
    """None when green, else a plain sentence naming why the commit does not
    count as merged-on-green."""
    try:
        pulls = _gh(runner, f"repos/{repo}/commits/{sha}/pulls?per_page=100")
    except RepinError as exc:
        return str(exc)
    if not pulls:
        return f"{sha[:9]} reached origin/main with no pull request naming it"
    number = pulls[0].get("number")
    pr = _gh(runner, f"repos/{repo}/pulls/{number}")
    base_ref = (pr.get("base") or {}).get("ref")
    if base_ref != "main":
        return (f"#{number} names {sha[:9]} but its base.ref is "
                f"{base_ref!r}, not 'main'; a scratch-branch pull request "
                f"cannot bless the trust root")
    if not pr.get("merged_at"):
        return f"#{number} names {sha[:9]} but is not merged"
    head = (pr.get("head") or {}).get("sha")
    if not head:
        return f"#{number} has no head sha to check runs against"
    runs = (_gh(runner, f"repos/{repo}/commits/{head}/check-runs?per_page=100")
            .get("check_runs") or [])
    if not runs:
        return f"#{number} merged at {head[:9]} with no check runs recorded"
    if required is None:
        try:
            required = _required_checks(repo, runner)
        except RepinError as exc:
            return f"required checks unreadable: {exc}"
    by_name: dict[str, list] = {}
    for r in runs:
        by_name.setdefault(str(r.get("name")), []).append(r)
    for name in required:
        matching = by_name.get(name) or []
        if not matching:
            return (f"#{number} merged at {head[:9]} without required "
                    f"check {name!r}; every required check must be "
                    f"present and successful")
    # The API answers lowercase ("completed"/"success"); compare lowercase so
    # a green run is green — a case-anchored check would refuse every re-pin.
    bad = [r for r in runs
           if str(r.get("status") or "").lower() != "completed"
           or str(r.get("conclusion") or "").lower() != "success"]
    if bad:
        names = ", ".join(f"{r.get('name')}={r.get('conclusion') or r.get('status')}"
                          for r in bad[:3])
        return f"#{number} merged at {head[:9]} without all-green checks ({names})"
    return None


def violations(root: Path, manifest_path: Path, repo: str,
               *, runner=subprocess.run) -> tuple[list[str], dict | None]:
    """Every reason this re-pin must not happen; empty means earned.

    Returns the violations plus the manifest the run would write when the list
    is empty (None when the checks could not complete).
    """
    if not manifest_path.is_file():
        return [f"no manifest at {manifest_path}; nothing to re-pin"], None
    manifest = trust_root.read_manifest(manifest_path)
    return _violations(root, manifest, manifest_path.stat().st_mtime,
                       repo, runner=runner)


def _violations(root: Path, manifest: dict, pinned_at: float, repo: str,
                *, runner=subprocess.run) -> tuple[list[str], dict | None]:
    found: list[str] = []

    # (c) tree clean: the bytes about to be blessed are exactly origin/main's,
    #     with no local edit hiding inside a pinned gate. Recorded, not
    #     short-circuited: every violation is named in one pass, and a frozen
    #     manifest read stays detectable under `--check-bindings` even here.
    head = _git(root, "rev-parse", "HEAD").strip()
    main = _git(root, "rev-parse", "origin/main").strip()
    if head != main:
        found.append(f"HEAD ({head[:9]}) is not origin/main ({main[:9]}); "
                     f"fetch and fast-forward the checkout first")
    # The local origin/main ref is agent-writable; the API main sha is not.
    # A mismatch means the history about to be blessed is not GitHub's main.
    try:
        api_main = _api_main_sha(repo, runner)
    except RepinError as exc:
        found.append(f"origin/main mismatch: local origin/main "
                     f"({main[:9]}) could not be verified against the "
                     f"GitHub API main sha ({exc})")
    else:
        if api_main != main:
            found.append(f"origin/main mismatch: local origin/main "
                         f"({main[:9]}) does not match GitHub main "
                         f"({api_main[:9]}); refusing to trust local history")
    dirty = _git(root, "status", "--porcelain", "--", *PINNED).splitlines()
    if dirty:
        names = ", ".join(line[3:].strip() for line in dirty[:4])
        found.append(f"uncommitted changes inside the trust root: {names}")
    findings = trust_root.compare(manifest, root, repo, runner=runner)
    foreign = [f for f in findings
               if f["name"] not in ("trust-root-drift", "trust-root-unpinned")]
    for f in foreign:
        found.append(f"{f['name']}: {f['detail']}")
    drifted = {f["path"] for f in findings} - {"ruleset"}
    if any(f["path"] == "ruleset" for f in findings):
        found.append("the ruleset itself drifted or is unreadable; a re-pin "
                     "cannot bless a changed definition of green")

    commits, window_violation = _commits_for_repin(root, manifest, pinned_at)
    if window_violation:
        found.append(window_violation)
    earned: set[str] = set()
    for sha in commits:
        earned |= _pinned_changed_by(root, sha)
    if drifted != earned:
        unearned = sorted(drifted - earned)
        unblessed = sorted(earned - drifted)
        if unearned:
            found.append(f"drift with no merged change earning it: "
                         f"{', '.join(unearned)}")
        if unblessed:
            found.append(f"merged since the pin but not drifted here "
                         f"(stale checkout?): {', '.join(unblessed)}")

    # (b) each earning commit came through a PR whose head checks were green.
    try:
        required = _required_checks(repo, runner)
    except RepinError as exc:
        found.append(f"required checks unreadable: {exc}")
        required = None
    if required is not None:
        for sha in commits:
            if not _pinned_changed_by(root, sha):
                continue
            why = _provenance(root, sha, repo, runner, required=required)
            if why:
                found.append(why)
            # A merge that resolved a pinned file to a value neither parent
            # holds is content no branch PR's green checks attest. The merge
            # commit itself must be green-checked (merge queue) or the
            # resolution stays unverified and is refused by name.
            resolved = _merged_pinned_resolutions(root, sha)
            if resolved and not _merge_commit_green(repo, runner, sha, required):
                found.append(
                    f"merge {sha[:9]} resolved pinned file(s) "
                    f"{', '.join(sorted(resolved)[:3])} to a value neither "
                    f"parent holds; the merge commit itself is not "
                    f"green-checked, so the resolution is unverified")

    if found:
        return found, None
    built = trust_root.build_manifest(root, repo, runner=runner)
    return [], built


def repin(root: Path, manifest_path: Path, repo: str,
          *, runner=subprocess.run) -> int:
    try:
        refused, built = violations(root, manifest_path, repo, runner=runner)
    except RepinError as exc:
        print(f"repin: {exc}", file=sys.stderr)
        return 2
    if refused:
        for line in refused:
            print(f"repin: REFUSED — {line}", file=sys.stderr)
        return 1
    assert built is not None  # a violation-free run always carries the manifest
    if os.geteuid() != 0 and not os.access(manifest_path.parent, os.W_OK):
        print(f"repin: writing {manifest_path} needs root; run it under the "
              f"notthott-repin sudoers grant", file=sys.stderr)
        return 2
    try:
        trust_root.write_manifest(manifest_path, built)
    except OSError as exc:
        print(f"repin: could not write {manifest_path} ({exc}); the manifest "
              f"is root-owned, run under the notthott-repin sudoers grant",
              file=sys.stderr)
        return 2
    print(f"repin: re-pinned {len(built['files'])} file(s) and "
          f"{'the ruleset' if built['ruleset'] else 'no ruleset'} "
          f"to {manifest_path}")
    return 0


# --- bindings, header, replay -----------------------------------------------


def check_bindings(manifest_path: Path, root: Path, repo: str,
                   *, runner=subprocess.run) -> int:
    """Prove the manifest argument reaches the verdict.

    Flip one pin that currently matches the tree's bytes; the verdict must
    change, and the change must name that file. A frozen read — a constant
    manifest, or a verdict wired to anything else — cannot produce that delta.
    """
    try:
        manifest = trust_root.read_manifest(manifest_path)
        pinned_at = manifest_path.stat().st_mtime
    except (OSError, ValueError) as exc:
        print(f"check-bindings: could not read the manifest ({exc})",
              file=sys.stderr)
        return 2
    files = manifest.get("files") or {}
    target = next((rel for rel in PINNED
                   if rel in files and (root / rel).is_file()
                   and trust_root.digest(root / rel) == files[rel]), None)
    if target is None:
        print("check-bindings: no intact pin to flip; a verdict cannot be "
              "probed against a manifest that matches nothing", file=sys.stderr)
        return 2
    probe = json.loads(json.dumps(manifest))
    probe["files"][target] = "0" * 64
    with_base = _violations(root, manifest, pinned_at, repo, runner=runner)[0]
    with_probe = _violations(root, probe, pinned_at, repo, runner=runner)[0]
    delta = [v for v in with_probe if v not in with_base]
    if not delta or not any(target in line for line in delta):
        print("check-bindings: the manifest path does not reach the verdict — "
              "flipping a pinned digest changed nothing", file=sys.stderr)
        return 1
    print(f"check-bindings: PASS — flipping the pin for {target} changed the "
          f"verdict and names that file")
    return 0


def header(root: Path, manifest_path: Path) -> dict:
    """Provenance for the JSON header the determinism contract asks for."""
    try:
        build = subprocess.run(["git", "-c", f"safe.directory={root}",
                                "-C", str(root), "rev-parse", "--short",
                                "HEAD"], capture_output=True, text=True,
                               timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = "unknown"
    checked = "never"
    if manifest_path.is_file():
        checked = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                time.gmtime(manifest_path.stat().st_mtime))
    return {
        "source": "testing/repin_trust_root.py",
        "build": build or "unknown",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "content_checked_at": checked,
        "manifest": str(manifest_path),
        "bindings": BINDINGS,
    }


def replay(fixture_path: Path) -> int:
    """Replay recorded scenarios against recorded verdicts.

    The fixture holds a recorded tree, the commit each case adds, the gh stub
    each case gets and the outcome a human checked by hand. It never holds this
    program's own output: a verdict dumped from the tool under test passes by
    construction and would keep passing through the very refusal the verifier
    exists to catch.
    """
    doc = json.loads(fixture_path.read_text(encoding="utf-8"))
    stubs = {"green": lambda main_sha: _green_gh(main_sha),
             "failing": lambda main_sha: _failing_gh(main_sha),
             "prless": lambda main_sha: _prless_gh(main_sha),
             "headless": lambda main_sha: _headless_gh(main_sha),
             "scratch": lambda main_sha: _green_gh(
                 main_sha, base_ref="scratch/example"),
             "missingrequired": lambda main_sha: _green_gh(
                 main_sha, check_names=("pipeline",)),
             "detailerror": lambda main_sha: _detail_error_gh(main_sha),
             "emptyrulesets": lambda main_sha: _empty_rulesets_gh(main_sha),
             "paramslist": lambda main_sha: _params_list_gh(main_sha),
             "listingerror": lambda main_sha: _listing_error_gh(main_sha),
             "intcontext": lambda main_sha: _int_context_gh(main_sha),
             "listcontext": lambda main_sha: _list_context_gh(main_sha)}
    base_at = doc.get("base_commit_at") or "2026-01-01T00:00:00Z"
    pins_at = doc.get("pins_at") or "2026-01-02T00:00:00Z"
    failures = 0
    with tempfile.TemporaryDirectory(prefix="repin-replay-") as tmp:
        tmp = Path(tmp)
        for index, case in enumerate(doc.get("cases") or []):
            root, manifest = _sandbox(tmp / f"replay{index}",
                                      tree=doc.get("tree"), base_at=base_at,
                                      pins_at=pins_at)
            added = case["commit"]
            _commit(root, added["path"], added["body"], added["at"],
                    f"replay: {case['name']}")
            _exec(["git", "push", "-q", "-f", "origin", "main"], cwd=root)
            runner = stubs[case["gh"]](
                _git(root, "rev-parse", "origin/main").strip())
            ok = True
            if case["expect"]["exit"] == 0:
                capture = io.StringIO()
                with contextlib.redirect_stdout(capture):
                    got = repin(root, manifest, "x/y", runner=runner)
                ok = got == 0 and trust_root.compare(
                    trust_root.read_manifest(manifest),
                    root, "x/y", runner=runner) == []
                verdict = f"exit {got}"
            else:
                refused, _ = violations(root, manifest, "x/y", runner=runner)
                named = next((r for r in refused
                              if case["expect"]["names"] in r), None)
                ok = named is not None
                verdict = (f"REFUSED — {named}" if named
                           else f"unexpected verdict: {refused!r}")
            status = "PASS" if ok else "FAIL"
            failures += 0 if ok else 1
            print(f"{status} case {case['name']}: {verdict}")
    total = len(doc.get("cases") or [])
    print(f"replay: {total - failures}/{total} recorded case(s), "
          f"{'all reproduced' if not failures else 'MISMATCH'}")
    return 1 if failures else 0


# --- self-test ---------------------------------------------------------------


def _exec(args: list[str], cwd: Path | None = None, env: dict | None = None) -> None:
    full_env = dict(os.environ, **(env or {}))
    proc = subprocess.run(args, cwd=cwd, env=full_env,
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise AssertionError(f"{args[:2]} failed: {proc.stderr.strip()[:300]}")


def _commit(root: Path, rel: str, body: str, when: str, message: str) -> str:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    _exec(["git", "add", "--", rel], cwd=root)
    _exec(["git", "commit", "-q", "-m", message], cwd=root,
          env={"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})
    return _git(root, "rev-parse", "HEAD").strip()


def _sandbox(tmp: Path, tree: dict | None = None,
             base_at: str = "2026-01-01T00:00:00Z",
             pins_at: str = "2026-01-02T00:00:00Z") -> tuple[Path, Path]:
    """A repo with every pinned file committed and mirrored to a bare origin,
    plus a manifest pinned to those bytes and dated `pins_at`."""
    origin = tmp / "origin.git"
    _exec(["git", "init", "-q", "--bare", str(origin)])
    root = tmp / "repo"
    _exec(["git", "init", "-q", "-b", "main", str(root)])
    _exec(["git", "remote", "add", "origin", str(origin)], cwd=root)
    _exec(["git", "config", "user.email", "selftest@example.invalid"], cwd=root)
    _exec(["git", "config", "user.name", "selftest"], cwd=root)
    bodies = tree or {rel: f"# {rel}\n" for rel in PINNED}
    for rel, body in bodies.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    _exec(["git", "add", "-A"], cwd=root)
    _exec(["git", "commit", "-q", "-m", "base"], cwd=root,
          env={"GIT_AUTHOR_DATE": base_at, "GIT_COMMITTER_DATE": base_at})
    _exec(["git", "push", "-q", "origin", "main"], cwd=root)
    manifest = trust_root.build_manifest(root, "x/y", runner=lambda *a, **k: _no_gh())
    path = tmp / "manifest.json"
    trust_root.write_manifest(path, manifest)
    path.chmod(0o644)  # the sandbox's user rewrites it; the real one is root's
    stamp = time.mktime(time.strptime(pins_at, "%Y-%m-%dT%H:%M:%SZ"))
    os.utime(path, (stamp, stamp))
    return root, path


def _no_gh():
    return subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="")


# What the fake GitHubs below require by default: the three contexts
# ruleset 28806156 carried on 2026-12-08, now answered through the live
# ruleset shape (there is no production fallback to mirror).
TEST_REQUIRED_CHECKS = (
    "pipeline",
    "portability (static)",
    "vendor (no client art in version control)",
)


def _cmd_path(cmd) -> str:
    """Fake-runner path matching with any ?per_page=100 query stripped."""
    return " ".join(str(part) for part in cmd).split("?", 1)[0]


def _green_gh(main_sha=None, *, base_ref="main", check_names=None,
              rules=None):
    """A green GitHub: API main is `main_sha`, PR #7 merged to `base_ref`
    with every name in `check_names` successful. `rules` is the live
    ruleset's required contexts; it defaults to TEST_REQUIRED_CHECKS
    regardless of `check_names` so a missing-run canary stays honest."""
    names = tuple(check_names) if check_names is not None \
        else TEST_REQUIRED_CHECKS
    rule_names = tuple(rules) if rules is not None \
        else TEST_REQUIRED_CHECKS

    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if joined.endswith("/commits/main"):
            payload = {"sha": main_sha or "m" * 40}
        elif joined.endswith("/pulls") and "/commits/" in joined:
            payload = [{"number": 7}]
        elif "/pulls/7" in joined:
            payload = {"number": 7, "merged_at": "2026-01-03T00:00:00Z",
                       "base": {"ref": base_ref},
                       "head": {"sha": "h" * 40}}
        elif joined.endswith("/check-runs"):
            payload = {"check_runs": [
                {"name": n, "status": "completed", "conclusion": "success"}
                for n in names]}
        elif joined.endswith("/rulesets"):
            payload = [{"id": 28806156}]
        elif "/rulesets/" in joined:
            payload = {"rules": [{
                "type": "required_status_checks",
                "parameters": {"required_status_checks": [
                    {"context": n} for n in rule_names]}}]}
        else:
            payload = {}
        return subprocess.CompletedProcess(args=cmd, returncode=0,
                                           stdout=json.dumps(payload), stderr="")
    return runner


def _failing_gh(main_sha=None):
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if joined.endswith("/check-runs"):
            runs = [{"name": n, "status": "completed",
                     "conclusion": "success"}
                    for n in TEST_REQUIRED_CHECKS]
            runs[0] = {"name": "pipeline", "status": "completed",
                       "conclusion": "failure"}
            return subprocess.CompletedProcess(
                args=cmd, returncode=0,
                stdout=json.dumps({"check_runs": runs}), stderr="")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _prless_gh(main_sha=None):
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if joined.endswith("/pulls") and "/commits/" in joined:
            return subprocess.CompletedProcess(args=cmd, returncode=0,
                                               stdout="[]", stderr="")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _headless_gh(main_sha=None):
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if "/pulls/7" in joined:
            return subprocess.CompletedProcess(
                args=cmd, returncode=0,
                stdout=json.dumps({"number": 7, "merged_at": "2026-01-03T00:00:00Z",
                                   "base": {"ref": "main"}, "head": {}}), stderr="")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _detail_error_gh(main_sha=None):
    """Ruleset listing answers; the detail call fails (fail-closed canary)."""
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if "/rulesets/" in joined:
            return subprocess.CompletedProcess(args=cmd, returncode=1,
                                               stdout="", stderr="boom")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _empty_rulesets_gh(main_sha=None):
    """Ruleset listing answers empty (fail-closed canary, no fallback)."""
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if joined.endswith("/rulesets"):
            return subprocess.CompletedProcess(args=cmd, returncode=0,
                                               stdout="[]", stderr="")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _params_list_gh(main_sha=None):
    """Ruleset detail answers with parameters as a LIST (shape deviation)."""
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if "/rulesets/" in joined:
            payload = {"rules": [{
                "type": "required_status_checks",
                "parameters": [{"context": "pipeline"}]}]}
            return subprocess.CompletedProcess(
                args=cmd, returncode=0,
                stdout=json.dumps(payload), stderr="")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _listing_error_gh(main_sha=None):
    """Ruleset listing call itself fails (fail-closed canary)."""
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if joined.endswith("/rulesets"):
            return subprocess.CompletedProcess(args=cmd, returncode=1,
                                               stdout="", stderr="boom")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _int_context_gh(main_sha=None):
    """Rule-level required check with an INT context (shape deviation)."""
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if "/rulesets/" in joined:
            payload = {"rules": [{
                "type": "required_status_checks",
                "required_status_checks": [{"context": 123}]}]}
            return subprocess.CompletedProcess(
                args=cmd, returncode=0,
                stdout=json.dumps(payload), stderr="")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _list_context_gh(main_sha=None):
    """Top-level required check with a LIST context (shape deviation)."""
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if "/rulesets/" in joined:
            payload = {"rules": [],
                       "required_status_checks": [{"context": ["pipeline"]}]}
            return subprocess.CompletedProcess(
                args=cmd, returncode=0,
                stdout=json.dumps(payload), stderr="")
        return _green_gh(main_sha)(cmd, **kwargs)
    return runner


def _green_gh_except(main_sha, exclude_shas=()):
    """Green GitHub, but empty check-runs for the listed commit shas.

    Used to model a merge commit that has no run of its own (no merge queue)
    while the branch PR is still green — the state the resolution guard must
    refuse on.
    """
    base = _green_gh(main_sha)
    def runner(cmd, **kwargs):
        joined = _cmd_path(cmd)
        if joined.endswith("/check-runs") and any(
                f"/commits/{s}/check-runs" in joined for s in exclude_shas):
            return subprocess.CompletedProcess(
                args=cmd, returncode=0, stdout=json.dumps({"check_runs": []}),
                stderr="")
        return base(cmd, **kwargs)
    return runner


def _replace_attack(tmp: Path):
    """The replace-ref attack in a sandbox: real tip B changes only a
    non-pinned file; a replace ref maps B -> C, where C carries the pinned
    change; the index/worktree hold C's bytes while HEAD stays B.

    With GIT_NO_REPLACE_OBJECTS set, git must see B's real content: the
    pinned file is then both dirty vs HEAD and drifted with nothing earning
    it, so the repin refuses. Without the guard the same tree is clean and
    would bless C's bytes. Returns (root, manifest, B, C, fake_digest).
    """
    root, manifest = _sandbox(tmp)
    a = _git(root, "rev-parse", "HEAD").strip()
    dates = {"GIT_AUTHOR_DATE": "2026-01-03T00:00:00Z",
             "GIT_COMMITTER_DATE": "2026-01-03T00:00:00Z"}
    (root / "README.md").write_text("real change\n", encoding="utf-8")
    _exec(["git", "add", "--", "README.md"], cwd=root)
    _exec(["git", "commit", "-q", "-m", "real B"], cwd=root, env=dates)
    _exec(["git", "push", "-q", "origin", "main"], cwd=root)
    b = _git(root, "rev-parse", "HEAD").strip()
    _exec(["git", "checkout", "-q", "-b", "fake", a], cwd=root)
    (root / "testing/merge_pr.py").write_text("# FAKE PINNED CONTENT\n",
                                             encoding="utf-8")
    _exec(["git", "add", "--", "testing/merge_pr.py"], cwd=root)
    _exec(["git", "commit", "-q", "-m", "fake C"], cwd=root, env=dates)
    c = _git(root, "rev-parse", "HEAD").strip()
    _exec(["git", "checkout", "-q", "main"], cwd=root)
    _exec(["git", "replace", b, c], cwd=root)   # B now reads as C
    _exec(["git", "read-tree", c], cwd=root)     # index = C
    _exec(["git", "checkout-index", "-a", "-f"], cwd=root)  # worktree = C
    fake_digest = hashlib.sha256(
        (root / "testing/merge_pr.py").read_bytes()).hexdigest()
    return root, manifest, b, c, fake_digest


def _merge_repo(tmp: Path, *, branch_body: str, main_body: str | None,
                resolution: str | None):
    """Build a sandbox whose origin/main tip is a merge of `feature` into
    main, made on the main branch. If main_body is given, main diverges on
    the pinned file so the merge conflicts and is resolved to `resolution`
    (a third value neither parent holds); otherwise the merge is clean and
    takes the branch's version. Returns (root, manifest, merge_sha)."""
    root, manifest = _sandbox(tmp)
    _exec(["git", "checkout", "-q", "-b", "feature"], cwd=root)
    _commit(root, "testing/merge_pr.py", branch_body,
            "2026-01-03T00:00:00Z", "branch change")
    _exec(["git", "checkout", "-q", "main"], cwd=root)
    if main_body is not None:
        _commit(root, "testing/merge_pr.py", main_body,
                "2026-01-03T01:00:00Z", "main change")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
    # A divergent main makes this merge conflict (exit 1); that is expected
    # when we resolve it, so tolerate the conflict only when resolving.
    merge = subprocess.run(["git", "merge", "--no-ff", "feature",
                            "-m", "merge #7"], cwd=root,
                           capture_output=True, text=True)
    if resolution is None:
        if merge.returncode != 0:
            raise AssertionError(f"clean merge failed: {merge.stderr[:300]}")
    else:
        if merge.returncode == 0:
            raise AssertionError("expected a conflicted merge, got clean")
    if resolution is not None:
        (root / "testing/merge_pr.py").write_text(resolution, encoding="utf-8")
        _exec(["git", "add", "--", "testing/merge_pr.py"], cwd=root)
        _exec(["git", "commit", "-q", "-m", "merge #7 resolved"], cwd=root)
    _exec(["git", "push", "-q", "origin", "main"], cwd=root)
    m = _git(root, "rev-parse", "origin/main").strip()
    return root, manifest, m


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))

    with tempfile.TemporaryDirectory(prefix="repin-selftest-") as tmp:
        tmp = Path(tmp)

        def fresh() -> tuple[Path, Path]:
            idx = len(checks)
            return _sandbox(tmp / f"case{idx}")

        def gh_for(root: Path, **kwargs):
            return _green_gh(
                _git(root, "rev-parse", "origin/main").strip(), **kwargs)

        # The earned re-pin: a pinned gate changed through a green PR after the
        # pin — the exact shape of every ordinary gate-touching batch.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        code = repin(root, manifest, "x/y", runner=gh_for(root))
        intact = trust_root.compare(trust_root.read_manifest(manifest),
                                    root, "x/y", runner=gh_for(root)) == []
        check("an earned drift re-pins and reads intact",
              code == 0 and intact, f"exit={code}")

        # The planted bad case the acceptance asks for: a pinned byte moved and
        # no change on origin/main earns it (a local-only commit never merged).
        root, manifest = fresh()
        _commit(root, "testing/triage.py", "# triage.py tampered\n",
                "2026-01-03T00:00:00Z", "a local-only change")
        refused, _ = violations(root, manifest, "x/y", runner=gh_for(root))
        check("drift with no merged change earning it is refused by name",
              any("drift with no merged change" in r
                  and "testing/triage.py" in r for r in refused), str(refused))

        # A change that came through a red pull request is not a blessing.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_failing_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("a merged-but-red change is refused naming the check",
              any("without all-green checks" in r for r in refused), str(refused))

        # A commit that bypassed the PR path has no provenance to bless.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "direct push")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_prless_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("a change with no pull request is refused by name",
              any("no pull request" in r for r in refused), str(refused))

        # An uncommitted edit inside the trust root stops the re-pin first.
        root, manifest = fresh()
        (root / "testing" / "land.py").write_text("# land.py local tweak\n",
                                                  encoding="utf-8")
        refused, _ = violations(root, manifest, "x/y", runner=gh_for(root))
        check("an uncommitted pinned change is refused by name",
              any("uncommitted changes inside the trust root" in r
                  and "testing/land.py" in r for r in refused), str(refused))

        # A checkout behind origin/main cannot bless bytes it does not hold.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        _exec(["git", "reset", "-q", "--hard", "HEAD~1"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=gh_for(root))
        check("a checkout that is not origin/main is refused",
              any("is not origin/main" in r for r in refused), str(refused))

        # A new gate file blessed by its adding PR: the unpinned finding is
        # earned drift, not a stop — this is the batch's own first re-pin.
        root, manifest = _sandbox(tmp / "case6")
        mdoc = trust_root.read_manifest(manifest)
        mdoc["files"].pop("testing/repin_trust_root.py", None)
        manifest.write_text(json.dumps(mdoc, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8")
        pinned_at = time.mktime(time.strptime("2026-01-02T00:00:00Z",
                                              "%Y-%m-%dT%H:%M:%SZ"))
        os.utime(manifest, (pinned_at, pinned_at))
        (root / "testing" / "repin_trust_root.py").write_text(
            "# testing/repin_trust_root.py v2\n", encoding="utf-8")
        _exec(["git", "add", "--", "testing/repin_trust_root.py"], cwd=root)
        _exec(["git", "commit", "-q", "-m", "add the repin script (#7)"], cwd=root,
              env={"GIT_AUTHOR_DATE": "2026-01-03T00:00:00Z",
                   "GIT_COMMITTER_DATE": "2026-01-03T00:00:00Z"})
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        code = repin(root, manifest, "x/y", runner=gh_for(root))
        intact = trust_root.compare(trust_root.read_manifest(manifest),
                                    root, "x/y", runner=gh_for(root)) == []
        check("a new pinned file blessed by its adding PR re-pins intact",
              code == 0 and intact, f"exit={code}")

        # t_e4abd4b6 canaries -------------------------------------------------
        # A pull request to a scratch branch is not a merge to main.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y",
                                runner=gh_for(root, base_ref="scratch/example"))
        check("a scratch-branch pull request is refused by name",
              any("base.ref" in r and "scratch/example" in r
                  and "scratch-branch" in r for r in refused), str(refused))

        # A required check name absent from the head's runs is not green,
        # even when every run that did report succeeded.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(
            root, manifest, "x/y",
            runner=gh_for(root, check_names=("pipeline",)))
        check("a missing required check name is refused by name",
              any("without required check 'portability (static)'" in r
                  for r in refused), str(refused))

        # The live ruleset shape wins on its own terms: an extra required
        # context beyond the three 2026-12-08 names is still required.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        live = TEST_REQUIRED_CHECKS + ("extra-required",)
        refused, _ = violations(root, manifest, "x/y",
                                runner=gh_for(root, rules=live))
        check("a live-ruleset required check beyond the 2026-12-08 names is refused",
              any("without required check 'extra-required'" in r
                  for r in refused), str(refused))

        # Fail-closed (t_e4abd4b6 amend): a ruleset detail error refuses by
        # name — no silent hardcoded fallback may bless the change.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_detail_error_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("a ruleset detail error refuses fail-closed (no fallback)",
              any("required checks unreadable" in r
                  and "ruleset detail unreadable" in r for r in refused),
              str(refused))

        # Fail-closed: an empty ruleset listing refuses the same way.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_empty_rulesets_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("an empty ruleset listing refuses fail-closed (no fallback)",
              any("required checks unreadable" in r
                  and "no rulesets" in r and "no fallback" in r
                  for r in refused), str(refused))

        # Fail-closed (t_e4abd4b6 micro-amend, Amy): parameters-as-list is a
        # shape deviation — a named RepinError refusal, never an uncaught
        # AttributeError crash, and never a write.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_params_list_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("parameters-as-list refuses by name (no crash, no fallback)",
              any("required checks unreadable" in r
                  and "parameters" in r and "is not an object" in r
                  for r in refused), str(refused))

        # Fail-closed: the ruleset listing call itself erroring refuses too.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_listing_error_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("a ruleset listing error refuses fail-closed (no fallback)",
              any("required checks unreadable" in r
                  and "ruleset API unreadable" in r for r in refused),
              str(refused))

        # Fail-closed (t_e4abd4b6 final micro-amend, Amy): a non-string
        # context on any extraction path refuses by name — never returned
        # raw to crash downstream as an unnamed TypeError.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_int_context_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("an int context refuses by name (no crash, no fallback)",
              any("required checks unreadable" in r
                  and "is not a non-empty string (got int)" in r
                  for r in refused), str(refused))

        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_list_context_gh(
            _git(root, "rev-parse", "origin/main").strip()))
        check("a list context refuses by name (no crash, no fallback)",
              any("required checks unreadable" in r
                  and "top-level required_status_checks" in r
                  and "is not a non-empty string (got list)" in r
                  for r in refused), str(refused))

        # Local origin/main that the API does not name is forged history.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y",
                                runner=_green_gh("0" * 40))
        check("an origin/main mismatch with the API is refused by name",
              any("origin/main mismatch" in r for r in refused), str(refused))

        # Backdated committer date, descendant of the recorded sha: the sha
        # window includes it (the clock no longer governs), so a green PR
        # earns the re-pin exactly as an undated one would.
        root, manifest = fresh()
        _commit(root, "testing/triage.py", "# triage.py v2\n",
                "2025-12-01T00:00:00Z", "a backdated change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        code = repin(root, manifest, "x/y", runner=gh_for(root))
        intact = trust_root.compare(trust_root.read_manifest(manifest),
                                    root, "x/y", runner=gh_for(root)) == []
        check("a backdated commit on main is included by the sha window",
              code == 0 and intact, f"exit={code}")

        # Backdated, but the recorded sha is not an ancestor (rewritten
        # history): the sha window excludes it and names why.
        root, manifest = fresh()
        recorded = trust_root.read_manifest(manifest)["main_sha"]
        _commit(root, "testing/triage.py", "# triage.py rewritten\n",
                "2025-12-01T00:00:00Z", "a rewritten change")
        tree = _git(root, "rev-parse", "HEAD^{tree}").strip()
        proc = subprocess.run(
            ["git", "-C", str(root), "commit-tree", tree, "-m", "rewritten root"],
            capture_output=True, text=True, timeout=60,
            env={**os.environ, "GIT_AUTHOR_DATE": "2025-12-01T00:00:00Z",
                 "GIT_COMMITTER_DATE": "2025-12-01T00:00:00Z"})
        rewritten = proc.stdout.strip()
        _exec(["git", "push", "-q", "-f", "origin", f"{rewritten}:main"], cwd=root)
        _exec(["git", "reset", "-q", "--hard", rewritten], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=gh_for(root))
        check("a rewritten history outside the sha window is refused",
              _commits_since_sha(root, recorded) == []
              and any("is not an ancestor of origin/main" in r
                      for r in refused), str(refused))

        # Legacy manifest with no recorded sha: the named bootstrap reads it
        # safely (mtime window, one re-pin) and writes main_sha thereafter.
        root, manifest = fresh()
        mdoc = trust_root.read_manifest(manifest)
        mdoc.pop("main_sha", None)
        manifest.write_text(json.dumps(mdoc, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8")
        pinned_at = time.mktime(time.strptime("2026-01-02T00:00:00Z",
                                              "%Y-%m-%dT%H:%M:%SZ"))
        os.utime(manifest, (pinned_at, pinned_at))
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = repin(root, manifest, "x/y", runner=gh_for(root))
        written = trust_root.read_manifest(manifest)
        check("a legacy manifest bootstraps once, loudly, and records main_sha",
              code == 0 and "BOOTSTRAP_WITHOUT_MAIN_SHA" in err.getvalue()
              and written.get("main_sha")
              == _git(root, "rev-parse", "origin/main").strip(),
              f"exit={code} main_sha={written.get('main_sha')} "
              f"stderr={err.getvalue()[:200]}")

    # Replace-ref attack (t_e4abd4b6): a replace ref rewrites the real tip B
        # (which changed only a non-pinned file) into C, which carries the
        # pinned change; the index/worktree hold C's bytes. With the
        # GIT_NO_REPLACE_OBJECTS guard the repin must refuse; without the
        # guard the same tree is clean and would bless C's bytes. Both
        # assertions together prove the canary is real, not vacuous.
        root, manifest, _b, _c, _fake = _replace_attack(tmp / "replace")
        refused, _ = violations(root, manifest, "x/y", runner=gh_for(root))
        check("a replace ref cannot rewrite the earned history (refused)",
              any(("uncommitted changes inside the trust root" in r
                   or "drift with no merged change" in r)
                  and "testing/merge_pr.py" in r for r in refused),
              str(refused))
        saved = os.environ.pop("GIT_NO_REPLACE_OBJECTS", None)
        try:
            would_refuse, _ = violations(root, manifest, "x/y",
                                         runner=gh_for(root))
            control_blessed = not would_refuse
        finally:
            if saved is None:
                os.environ.pop("GIT_NO_REPLACE_OBJECTS", None)
            else:
                os.environ["GIT_NO_REPLACE_OBJECTS"] = saved
        check("control: the same replace-ref tree blesses without the guard",
              control_blessed, f"refused_without_guard={would_refuse}")

        # Merge-conflict resolution is a third value neither parent holds, so
        # no branch PR's green covers it. With the merge commit itself
        # un-green (no merge queue) it must be refused by name; with the merge
        # commit green (merge queue attested the result) it is a valid re-pin.
        root, manifest, m = _merge_repo(
            tmp / "merge_resolve",
            branch_body="# merge_pr.py branch\n",
            main_body="# merge_pr.py main\n",
            resolution="# merge_pr.py resolved\n")
        msha = _git(root, "rev-parse", "origin/main").strip()
        refused, _ = violations(root, manifest, "x/y",
                                runner=_green_gh_except(
                                    msha, exclude_shas=(msha,)))
        check("a merge resolving a pinned file is refused without a green "
              "merge commit",
              any("resolved pinned file" in r and "not green-checked" in r
                  for r in refused), str(refused))
        code = repin(root, manifest, "x/y", runner=_green_gh_except(
            msha, exclude_shas=(msha,)))
        check("a merge resolution is not re-pinned without merge-queue green",
              code != 0, f"exit={code}")

        # Same tree, merge commit green: the resolution is attested and the
        # re-pin must succeed (guards against over-refusing clean/queued merges).
        code_ok = repin(root, manifest, "x/y", runner=gh_for(root))
        check("a merge resolution re-pins when the merge commit is green",
              code_ok == 0, f"exit={code_ok}")

        # A clean merge (no conflict, takes the branch's version) is not a
        # resolution and must still re-pin — the guard must not over-refuse.
        root, manifest, m = _merge_repo(
            tmp / "merge_clean",
            branch_body="# merge_pr.py clean\n",
            main_body=None, resolution=None)
        code_clean = repin(root, manifest, "x/y", runner=gh_for(root))
        check("a clean merge re-pins (not over-refused as a resolution)",
              code_clean == 0, f"exit={code_clean}")

    failed = [(n, d) for n, ok, d in checks if not ok]
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}"
              + (f" ({detail[:200]})" if detail and not ok else ""))
    print(f"\nself-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", default=str(trust_root.DEFAULT_MANIFEST),
                        help=f"manifest path (default: {trust_root.DEFAULT_MANIFEST})")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    parser.add_argument("--repo", default=None, help="owner/name for the PR checks")
    parser.add_argument("--self-test", action="store_true",
                        help="planted earned/refused cases against a throwaway repo")
    parser.add_argument("--replay", help="replay recorded scenarios against recorded verdicts")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove the manifest path reaches the verdict")
    parser.add_argument("--header", action="store_true",
                        help="print provenance as JSON")
    parser.add_argument("--check", action="store_true",
                        help="verify and report; never write")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    repo = args.repo or trust_root._repo_slug(root)
    manifest_path = Path(args.manifest)
    if args.replay:
        return replay(Path(args.replay))
    if args.header:
        print(json.dumps(header(root, manifest_path), indent=2))
        return 0
    if args.check_bindings:
        return check_bindings(manifest_path, root, repo)
    if args.check:
        try:
            refused, _ = violations(root, manifest_path, repo)
        except RepinError as exc:
            print(f"repin: {exc}", file=sys.stderr)
            return 2
        if refused:
            for line in refused:
                print(f"repin: REFUSED — {line}", file=sys.stderr)
            return 1
        print("repin: drift is earned, provenance green, tree clean — "
              "safe to re-pin")
        return 0
    return repin(root, manifest_path, repo)


if __name__ == "__main__":
    raise SystemExit(main())
