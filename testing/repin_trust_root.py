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
        files changed by commits that reached origin/main after the manifest
        was written;
    (b) every one of those commits landed through a pull request whose check
        runs on the PR head were all green;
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

# What this tool's answer is bound to. `--check-bindings` proves the manifest
# argument actually reaches the verdict: flip one pinned digest and the verdict
# must change, naming that file.
BINDINGS = {
    "reads": {
        "manifest": "the pinned digest set and its write time; varies with the file",
        "repo": "git history and working tree under --root; varies with the checkout",
        "provenance": "pull requests and check runs from the API; varies with the repo",
    },
    "writes": ["files", "ruleset", "violations", "detail"],
}


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(root), *args],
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
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))
    out = _git(root, "rev-list", "origin/main", f"--since={stamp}")
    return [line.strip() for line in out.splitlines() if line.strip()]


def _pinned_changed_by(root: Path, sha: str) -> set[str]:
    out = _git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", sha)
    return {line.strip() for line in out.splitlines() if line.strip() in PINNED}


def _provenance(root: Path, sha: str, repo: str, runner) -> str | None:
    """None when green, else a plain sentence naming why the commit does not
    count as merged-on-green."""
    try:
        pulls = _gh(runner, f"repos/{repo}/commits/{sha}/pulls")
    except RepinError as exc:
        return str(exc)
    if not pulls:
        return f"{sha[:9]} reached origin/main with no pull request naming it"
    number = pulls[0].get("number")
    pr = _gh(runner, f"repos/{repo}/pulls/{number}")
    if not pr.get("merged_at"):
        return f"#{number} names {sha[:9]} but is not merged"
    head = (pr.get("head") or {}).get("sha")
    if not head:
        return f"#{number} has no head sha to check runs against"
    runs = (_gh(runner, f"repos/{repo}/commits/{head}/check-runs")
            .get("check_runs") or [])
    if not runs:
        return f"#{number} merged at {head[:9]} with no check runs recorded"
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

    commits = _commits_since(root, pinned_at)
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
    for sha in commits:
        if not _pinned_changed_by(root, sha):
            continue
        why = _provenance(root, sha, repo, runner)
        if why:
            found.append(why)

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
        build = subprocess.run(["git", "-C", str(root), "rev-parse", "--short",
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
    stubs = {"green": _green_gh, "failing": _failing_gh, "prless": _prless_gh,
             "headless": _headless_gh}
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
            runner = stubs[case["gh"]]()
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


def _green_gh():
    def runner(cmd, **kwargs):
        joined = " ".join(str(part) for part in cmd)
        if joined.endswith("/pulls") and "/commits/" in joined:
            payload = [{"number": 7}]
        elif "/pulls/7" in joined:
            payload = {"number": 7, "merged_at": "2026-01-03T00:00:00Z",
                       "head": {"sha": "h" * 40}}
        elif joined.endswith("/check-runs"):
            payload = {"check_runs": [
                {"name": "pipeline", "status": "completed", "conclusion": "success"}]}
        elif joined.endswith("/rulesets"):
            payload = []
        else:
            payload = {}
        return subprocess.CompletedProcess(args=cmd, returncode=0,
                                           stdout=json.dumps(payload), stderr="")
    return runner


def _failing_gh():
    def runner(cmd, **kwargs):
        joined = " ".join(str(part) for part in cmd)
        if joined.endswith("/check-runs"):
            return subprocess.CompletedProcess(
                args=cmd, returncode=0,
                stdout=json.dumps({"check_runs": [
                    {"name": "pipeline", "status": "completed",
                     "conclusion": "failure"}]}), stderr="")
        return _green_gh()(cmd, **kwargs)
    return runner


def _prless_gh():
    def runner(cmd, **kwargs):
        joined = " ".join(str(part) for part in cmd)
        if joined.endswith("/pulls") and "/commits/" in joined:
            return subprocess.CompletedProcess(args=cmd, returncode=0,
                                               stdout="[]", stderr="")
        return _green_gh()(cmd, **kwargs)
    return runner


def _headless_gh():
    def runner(cmd, **kwargs):
        joined = " ".join(str(part) for part in cmd)
        if "/pulls/7" in joined:
            return subprocess.CompletedProcess(
                args=cmd, returncode=0,
                stdout=json.dumps({"number": 7, "merged_at": "2026-01-03T00:00:00Z",
                                   "head": {}}), stderr="")
        return _green_gh()(cmd, **kwargs)
    return runner


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))

    with tempfile.TemporaryDirectory(prefix="repin-selftest-") as tmp:
        tmp = Path(tmp)

        def fresh() -> tuple[Path, Path]:
            idx = len(checks)
            return _sandbox(tmp / f"case{idx}")

        # The earned re-pin: a pinned gate changed through a green PR after the
        # pin — the exact shape of every ordinary gate-touching batch.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        code = repin(root, manifest, "x/y", runner=_green_gh())
        intact = trust_root.compare(trust_root.read_manifest(manifest),
                                    root, "x/y", runner=_green_gh()) == []
        check("an earned drift re-pins and reads intact",
              code == 0 and intact, f"exit={code}")

        # The planted bad case the acceptance asks for: a pinned byte moved and
        # no merged change earns it — the commit predates the pin.
        root, manifest = fresh()
        _commit(root, "testing/triage.py", "# triage.py tampered\n",
                "2025-12-01T00:00:00Z", "an old change")
        _exec(["git", "push", "-q", "-f", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_green_gh())
        check("drift with no merged change earning it is refused by name",
              any("drift with no merged change" in r
                  and "testing/triage.py" in r for r in refused), str(refused))

        # A change that came through a red pull request is not a blessing.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_failing_gh())
        check("a merged-but-red change is refused naming the check",
              any("without all-green checks" in r for r in refused), str(refused))

        # A commit that bypassed the PR path has no provenance to bless.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "direct push")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_prless_gh())
        check("a change with no pull request is refused by name",
              any("no pull request" in r for r in refused), str(refused))

        # An uncommitted edit inside the trust root stops the re-pin first.
        root, manifest = fresh()
        (root / "testing" / "land.py").write_text("# land.py local tweak\n",
                                                  encoding="utf-8")
        refused, _ = violations(root, manifest, "x/y", runner=_green_gh())
        check("an uncommitted pinned change is refused by name",
              any("uncommitted changes inside the trust root" in r
                  and "testing/land.py" in r for r in refused), str(refused))

        # A checkout behind origin/main cannot bless bytes it does not hold.
        root, manifest = fresh()
        _commit(root, "testing/merge_pr.py", "# merge_pr.py v2\n",
                "2026-01-03T00:00:00Z", "gate change (#7)")
        _exec(["git", "push", "-q", "origin", "main"], cwd=root)
        _exec(["git", "reset", "-q", "--hard", "HEAD~1"], cwd=root)
        refused, _ = violations(root, manifest, "x/y", runner=_green_gh())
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
        code = repin(root, manifest, "x/y", runner=_green_gh())
        intact = trust_root.compare(trust_root.read_manifest(manifest),
                                    root, "x/y", runner=_green_gh()) == []
        check("a new pinned file blessed by its adding PR re-pins intact",
              code == 0 and intact, f"exit={code}")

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
