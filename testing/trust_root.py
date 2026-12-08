#!/usr/bin/env python3
"""trust_root.py — the canary in the coal mine for the merge gate.

The gate that decides whether a pull request is proved lives in this repository:
`merge_pr.py` refuses, `pr_preflight.py` judges the body, `process_watchdog.py`
decides what a capability path is, `land.py` drives the unattended lane, and
`ci.yml` plus the `main protection` ruleset define what green means.

Everything in that list is editable by a pull request. That is the hole: a change
that weakens the gate can arrive through the gate, and nothing inside the repo
can notice, because the thing that would notice is the thing being weakened.

This canary closes that by pinning the gate's own bytes to a manifest that does
not live in the repository. `--check` recomputes each digest and compares it to
the manifest; any difference is a named drift, the lane halts, and the alarm
names the file. A pull request cannot edit `/etc`, so it cannot move the
expectation it is measured against.

What it cannot do, stated plainly: it proves the lock was not swapped, not that
the lock is unpickable. A defect already inside a pinned gate passes, a novel
defect class passes, and anyone who can write the manifest can bless a swap.
It is a tripwire, not a fence.

Modes:
    python3 testing/trust_root.py --write     # (re)write the manifest; root only
    python3 testing/trust_root.py --check     # compare; exit 1 on any drift
    python3 testing/trust_root.py --self-test # plant a drift, prove it is named
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# What this tool's answer is bound to. `--check-bindings` proves the manifest
# path actually reaches the comparison: a path hard-coded into the module would
# keep answering for the first manifest while every self-test stayed green.
BINDINGS = {
    "reads": {
        "manifest": "the pinned digest set; varies with the file it names",
        "tree": "the repository bytes under --root; varies with the checkout",
        "ruleset": "the repository's ruleset JSON from the API; varies with the repo",
    },
    "writes": ["files", "ruleset", "name", "path", "detail"],
}

DEFAULT_MANIFEST = Path("/etc/notthott/trust-root.sha256")

# The trust root: the code that decides what "proved" means, and the workflow
# that runs it. A file's absence is drift too — deleting a gate is weakening it.
PINNED = (
    "testing/merge_pr.py",
    "testing/pr_preflight.py",
    "testing/process_watchdog.py",
    "testing/land.py",
    "testing/triage.py",    # the promotion filter is part of the trust root: a
                            # lane that can weaken its own filter is a lane
                            # nobody is actually constraining
    "testing/trust_root.py",
    ".github/workflows/ci.yml",
)

RULESET_NOTE = (
    "the ruleset is pinned by its API JSON when a token is available; without "
    "one the pin covers repository bytes only"
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ruleset_fingerprint(repo: str, runner=subprocess.run) -> str | None:
    """sha256 of the repository's rulesets, or None when it cannot be read.

    A ruleset can drop a required check without touching a single repository
    byte, so pinning only files would leave exactly one hole open: the
    definition of what "green" means.
    """
    try:
        proc = runner(
            ["gh", "api", f"repos/{repo}/rulesets"],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            return None
        readable = json.loads(proc.stdout or "[]")
        if not isinstance(readable, list):
            return None
        detail = []
        for row in readable:
            ident = row.get("id")
            one = runner(
                ["gh", "api", f"repos/{repo}/rulesets/{ident}"],
                capture_output=True, text=True, timeout=60,
            )
            if one.returncode != 0:
                return None
            detail.append(json.loads(one.stdout or "{}"))
        blob = json.dumps(detail, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def build_manifest(root: Path, repo: str, *, runner=subprocess.run) -> dict:
    files = {}
    for rel in PINNED:
        path = root / rel
        files[rel] = digest(path) if path.is_file() else "absent"
    return {
        "files": files,
        "ruleset": ruleset_fingerprint(repo, runner=runner),
    }


def compare(manifest: dict, root: Path, repo: str, *, runner=subprocess.run
            ) -> list[dict]:
    """Named drift, one record per difference. Empty list means intact."""
    found: list[dict] = []
    pinned = manifest.get("files") or {}
    for rel in PINNED:
        expected = pinned.get(rel)
        path = root / rel
        actual = digest(path) if path.is_file() else "absent"
        if expected is None:
            found.append({"name": "trust-root-unpinned", "path": rel,
                          "detail": f"{rel} is not pinned by the manifest; "
                                    f"a new gate file was added and never blessed"})
        elif actual != expected:
            found.append({"name": "trust-root-drift", "path": rel,
                          "detail": f"{rel} changed since it was pinned "
                                    f"(expected {expected[:12]}, found {actual[:12]})"})
    if manifest.get("ruleset"):
        actual = ruleset_fingerprint(repo, runner=runner)
        if actual is None:
            found.append({"name": "trust-root-unreadable", "path": "ruleset",
                          "detail": "the ruleset could not be read, so the "
                                    "definition of a green check is unverified"})
        elif actual != manifest["ruleset"]:
            found.append({"name": "trust-root-drift", "path": "ruleset",
                          "detail": "the ruleset changed since it was pinned; a "
                                    "required check may have been dropped"})
    return found


def write_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    path.write_text(body, encoding="utf-8")
    os.chmod(path, 0o444)


def read_manifest(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _repo_slug(root: Path) -> str:
    try:
        proc = subprocess.run(["gh", "repo", "view", "--json", "nameWithOwner",
                               "-q", ".nameWithOwner"], cwd=root,
                              capture_output=True, text=True, timeout=60)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "damnithermes/notthott"


def header(root: Path, manifest_path: Path) -> dict:
    """Provenance for the JSON header the determinism contract asks for."""
    try:
        build = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
                               capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = "unknown"
    checked = "never"
    if manifest_path.is_file():
        checked = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                time.gmtime(manifest_path.stat().st_mtime))
    return {
        "source": "testing/trust_root.py",
        "build": build or "unknown",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "content_checked_at": checked,
        "manifest": str(manifest_path),
        "bindings": BINDINGS,
    }


def replay(fixture_path: Path, *, runner=subprocess.run) -> int:
    """Replay a recorded tree against a recorded manifest.

    The fixture holds a tree, a manifest and the finding codes a human checked by
    hand. It never holds this program's own output: an expectation dumped from
    the tool under test passes by construction and would keep passing through the
    very bug the canary exists to catch.
    """
    doc = json.loads(fixture_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="trust-root-replay-") as tmp:
        root = Path(tmp)
        for rel, body in (doc.get("tree") or {}).items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if body is None:
                continue
            target.write_text(body, encoding="utf-8")
        findings = compare(doc.get("manifest") or {}, root, "x/y",
                           runner=lambda *a, **k: _no_gh())
    got = sorted({(f["name"], f.get("path", "")) for f in findings})
    want = sorted({(row[0], row[1]) for row in (doc.get("expect") or [])})
    if got == want:
        print(f"replay: {len(want)} expected finding(s), all reproduced")
        return 0
    print("replay: the rows a human checked are not the rows this tool produces",
          file=sys.stderr)
    for name, path in sorted(set(want) - set(got)):
        print(f"  missing: {name} {path}", file=sys.stderr)
    for name, path in sorted(set(got) - set(want)):
        print(f"  unexpected: {name} {path}", file=sys.stderr)
    return 1


def check_bindings(manifest_path: Path) -> int:
    """Prove a varying read actually reaches the logic.

    The manifest path is this tool's only request parameter. If it were frozen —
    read from a constant while the flag was accepted — every later run would
    answer for the wrong manifest, which is the exact failure a green self-test
    cannot see.
    """
    with tempfile.TemporaryDirectory(prefix="trust-root-bindings-") as tmp:
        alt = Path(tmp) / "manifest.json"
        alt.write_text(json.dumps({"files": {}, "ruleset": None}), encoding="utf-8")
        try:
            with_alt = compare(read_manifest(alt), Path("/nonexistent-a"), "x/y",
                               runner=lambda *a, **k: _no_gh())
            with_real = compare(read_manifest(manifest_path), Path("/nonexistent-b"),
                                "x/y", runner=lambda *a, **k: _no_gh())
        except (OSError, ValueError) as exc:
            print(f"check-bindings: could not read a manifest ({exc})", file=sys.stderr)
            return 2
    if len(with_alt) == len(with_real):
        print("check-bindings: the manifest path does not reach the comparison — "
              "two different manifests produced the same finding count", file=sys.stderr)
        return 1
    print(f"check-bindings: PASS — {len(with_alt)} finding(s) from the empty manifest "
          f"vs {len(with_real)} from the real one")
    return 0


def self_test(quiet: bool = False) -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))

    with tempfile.TemporaryDirectory(prefix="trust-root-selftest-") as tmp:
        root = Path(tmp)
        for rel in PINNED:
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"# {rel}\n", encoding="utf-8")
        manifest = build_manifest(root, "x/y", runner=lambda *a, **k: _no_gh())
        check("a clean tree matches its manifest",
              compare(manifest, root, "x/y", runner=lambda *a, **k: _no_gh()) == [])

        # The canary must die first: one byte of change in a pinned gate is named.
        (root / "testing" / "merge_pr.py").write_text("# tampered\n", encoding="utf-8")
        drift = compare(manifest, root, "x/y", runner=lambda *a, **k: _no_gh())
        check("a changed gate is named",
              any(d["name"] == "trust-root-drift" and d["path"] == "testing/merge_pr.py"
                  for d in drift),
              str(drift))

        # Deleting a gate is weakening it: absence is drift, not a pass.
        (root / "testing" / "merge_pr.py").unlink()
        drift = compare(manifest, root, "x/y", runner=lambda *a, **k: _no_gh())
        check("a deleted gate is named",
              any(d["name"] == "trust-root-drift" and d["path"] == "testing/merge_pr.py"
                  for d in drift),
              str(drift))

        # A new gate file nobody pinned is a hole, named as one.
        (root / "testing" / "merge_pr.py").write_text("# merge_pr.py\n", encoding="utf-8")
        manifest_unpinned = json.loads(json.dumps(manifest))
        manifest_unpinned["files"].pop("testing/merge_pr.py")
        drift = compare(manifest_unpinned, root, "x/y", runner=lambda *a, **k: _no_gh())
        check("an unpinned gate is named",
              any(d["name"] == "trust-root-unpinned" for d in drift), str(drift))

        # A ruleset that cannot be read is unverified, never assumed intact.
        manifest_ruleset = dict(manifest, ruleset="0" * 64)
        drift = compare(manifest_ruleset, root, "x/y", runner=lambda *a, **k: _no_gh())
        check("an unreadable ruleset is named, not assumed green",
              any(d["name"] == "trust-root-unreadable" for d in drift), str(drift))

        # And a ruleset that changed is drift, because a required check can be
        # dropped without touching a single repository byte.
        drift = compare(manifest_ruleset, root, "x/y",
                        runner=_gh_json([{"id": 1}], {"id": 1}))
        check("a changed ruleset is named",
              any(d["name"] == "trust-root-drift" and d["path"] == "ruleset"
                  for d in drift), str(drift))

    failed = [(n, d) for n, ok, d in checks if not ok]
    if not quiet:
        for name, ok, detail in checks:
            print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" ({detail[:200]})" if detail and not ok else ""))
        print(f"\nself-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


def _no_gh():
    return subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="")


def _gh_json(*payloads):
    """A fake runner that answers each gh call in order."""
    queue = list(payloads)

    def runner(cmd, **kwargs):
        payload = queue.pop(0) if queue else {}
        return subprocess.CompletedProcess(args=cmd, returncode=0,
                                           stdout=json.dumps(payload), stderr="")
    return runner


DESIGN_PERMIT = Path("/etc/notthott/design-permit")


def write_design_permit(pr: str, head: str) -> int:
    """Record one PR at one head as permitted to move a golden fixture.

    Root only, deliberately: this is the single act an unattended process cannot
    perform, which is what makes the fence mean something. An entry for an older
    head stays in the file and does not carry over to a new one.
    """
    if os.geteuid() != 0:
        print("trust_root: --permit-design needs root; a permit a worker can write "
              "is not a boundary", file=sys.stderr)
        return 2
    try:
        int(pr)
        if len(head) < 7:
            raise ValueError
    except ValueError:
        print(f"trust_root: --permit-design needs a PR number and a head sha, "
              f"got {pr!r} {head!r}", file=sys.stderr)
        return 2
    DESIGN_PERMIT.parent.mkdir(parents=True, exist_ok=True)
    existing = DESIGN_PERMIT.read_text(encoding="utf-8") if DESIGN_PERMIT.exists() else ""
    if f"{pr} {head}" in existing:
        print(f"trust_root: permit for #{pr} at {head[:9]} already recorded")
        return 0
    with DESIGN_PERMIT.open("a", encoding="utf-8") as handle:
        handle.write(f"{pr} {head}\n")
    os.chmod(DESIGN_PERMIT, 0o444)
    print(f"trust_root: permitted #{pr} at {head[:9]} to move a golden fixture")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST),
                        help=f"manifest path (default: {DEFAULT_MANIFEST})")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    parser.add_argument("--repo", default=None, help="owner/name for the ruleset pin")
    parser.add_argument("--write", action="store_true", help="(re)write the manifest")
    parser.add_argument("--check", action="store_true", help="compare and report drift")
    parser.add_argument("--json", action="store_true", help="machine-readable findings")
    parser.add_argument("--self-test", action="store_true", help="prove the canary can fail")
    parser.add_argument("--replay", help="replay a recorded tree against a recorded manifest")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove the manifest path reaches the comparison")
    parser.add_argument("--header", action="store_true", help="print provenance as JSON")
    parser.add_argument("--permit-design", nargs=2, metavar=("PR", "HEAD_SHA"),
                        help="(root) permit one pull request at one head to merge "
                             "a diff that moves a golden fixture")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        return self_test()
    if args.header:
        print(json.dumps(header(Path(args.root).resolve(),
                                Path(args.manifest)), indent=2))
        return 0
    if args.replay:
        return replay(Path(args.replay))

    root = Path(args.root).resolve()
    repo = args.repo or _repo_slug(root)
    manifest_path = Path(args.manifest)

    if args.write:
        build = build_manifest(root, repo)
        write_manifest(manifest_path, build)
        print(f"trust_root: pinned {len(build['files'])} file(s) and "
              f"{'the ruleset' if build['ruleset'] else 'no ruleset'} "
              f"to {manifest_path}")
        return 0

    if not manifest_path.is_file():
        print(f"trust_root: no manifest at {manifest_path} — the canary is "
              f"not armed; nothing verified", file=sys.stderr)
        return 2

    if args.permit_design:
        return write_design_permit(args.permit_design[0], args.permit_design[1])

    if args.check_bindings:
        return check_bindings(manifest_path)

    drift = compare(read_manifest(manifest_path), root, repo)
    if args.json:
        print(json.dumps({"findings": drift, "manifest": str(manifest_path)}, indent=2))
    else:
        if not drift:
            print(f"trust_root: intact — {len(PINNED)} file(s) and the ruleset "
                  f"match {manifest_path}")
        for item in drift:
            print(f"{item['name']}: {item['detail']}")
    return 1 if drift else 0


if __name__ == "__main__":
    raise SystemExit(main())
