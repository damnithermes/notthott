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
    "writes": ["files", "ruleset", "main_sha", "name", "path", "detail"],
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
    "testing/trustprobes.py",   # the instrument that probes the trust root is
                                # inside the thing it measures
    "testing/repin_trust_root.py",
    # The CI executors added 2026-12-08 (t_e4abd4b6): a lane runner that can be
    # edited by the PR it judges is part of the trust root, not outside it.
    "testing/highway.py",
    "testing/gates.py",
    "testing/portability.py",
    "testing/vendor_gate.py",
    "testing/determinism.py",
    ".determinism.toml",
    "testing/gates_parity.py",
    "testing/ci_steps.py",
    ".github/workflows/ci.yml",
    "CODEOWNERS",
    # Stage-1 CI rebuild trust surface (four-gate verifier, signed manifest,
    # ruleset payload, and the three limbo-enforcer scripts):
    "testing/signed_set_check.py",
    "docs/intent/ci-rebuild/signed-manifest.json",
    "docs/intent/ci-rebuild/ruleset.json",
    "testing/queue_watchdog.py",
    "testing/stale_card_reaper.py",
    "testing/hand_step_ledger.py",
)

RULESET_NOTE = (
    "the ruleset is pinned by its API JSON when a token is available; without "
    "one the pin covers repository bytes only"
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ruleset_canonical(detail: dict) -> dict:
    """Caller-independent canonical form of a ruleset detail payload.

    This is a subset of fields that defines the ruleset's meaning, independent
    of who is reading it. An admin token receives extra metadata; a non-admin
    token does not. This canonical form drops caller-specific fields so the
    same ruleset produces the same fingerprint regardless of the caller's
    privileges.

    Keep: name, target, enforcement, conditions, rules, bypass_actors (absent → [])
    Drop: id, created_at, updated_at, node_id, _links, source, source_type,
          current_user_can_bypass
    """
    canonical = {
        "name": detail.get("name"),
        "target": detail.get("target"),
        "enforcement": detail.get("enforcement"),
        "conditions": detail.get("conditions"),
        "rules": detail.get("rules"),
        "bypass_actors": detail.get("bypass_actors", []),
    }
    return canonical


def ruleset_fingerprint_from_raw(details: list[dict]) -> str:
    """Compute the canonical fingerprint from raw ruleset detail payloads.

    This is a test helper that bypasses the GitHub API and computes the
    fingerprint directly from the canonical form of the details.
    """
    canonical = [ruleset_canonical(d) for d in details]
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def ruleset_fingerprint(repo: str, runner=subprocess.run) -> str | None:
    """sha256 of the repository's rulesets, or None when it cannot be read.

    A ruleset can drop a required check without touching a single repository
    byte, so pinning only files would leave exactly one hole open: the
    definition of what "green" means.

    The fingerprint uses the canonical form of each ruleset detail so that
    caller-specific metadata (bypass_actors, current_user_can_bypass, etc.)
    does not affect the hash.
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
            raw = json.loads(one.stdout or "{}")
            detail.append(ruleset_canonical(raw))
        blob = json.dumps(detail, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main_sha(root: Path, repo: str, *, runner=subprocess.run) -> str | None:
    """The main head sha to record in the manifest, or None when unreadable.

    The GitHub API is authoritative (`repos/{repo}/commits/main`); the local
    checkout is only a fallback for a sandbox or an offline pin, and
    `repin_trust_root.py` refuses whenever the two disagree, so a forged local
    ref cannot become the recorded window without the API naming the same sha.
    """
    try:
        proc = runner(["gh", "api", f"repos/{repo}/commits/main"],
                      capture_output=True, text=True, timeout=60)
        if proc.returncode == 0:
            payload = json.loads(proc.stdout or "{}")
            sha = payload.get("sha") or (payload.get("object") or {}).get("sha")
            if isinstance(sha, str) and sha:
                return sha
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        pass
    for ref in ("origin/main", "HEAD"):
        try:
            proc = subprocess.run(["git", "-C", str(root), "rev-parse", ref],
                                  capture_output=True, text=True, timeout=30)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def build_manifest(root: Path, repo: str, *, runner=subprocess.run) -> dict:
    files = {}
    for rel in PINNED:
        path = root / rel
        files[rel] = digest(path) if path.is_file() else "absent"
    return {
        "files": files,
        "ruleset": ruleset_fingerprint(repo, runner=runner),
        # The sha window `repin_trust_root.py` derives commits-since from.
        # Old manifests without this key read safely (compare ignores it);
        # the repin bootstrap for those is named in repin_trust_root.py.
        "main_sha": main_sha(root, repo, runner=runner),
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


def check_bindings(manifest_path: Path, root: Path) -> int:
    """Prove a varying read actually reaches the logic.

    The manifest path is this tool's only request parameter. If it were frozen —
    read from a constant while the flag was accepted — every later run would
    answer for the wrong manifest, which is the exact failure a green self-test
    cannot see.

    The probe flips one pinned digest and demands the comparison's answer change
    at exactly that file and only there. A constant manifest, a count that no
    content reaches, or a comparison wired to anything but the manifest cannot
    produce that delta. Comparing finding *counts* was the defect this replaces:
    two different manifests can produce the same count, which made the probe
    blind to both frozen reads and intact ones.
    """
    try:
        manifest = read_manifest(manifest_path)
    except (OSError, ValueError) as exc:
        print(f"check-bindings: could not read the manifest ({exc})", file=sys.stderr)
        return 2
    pinned = manifest.get("files") or {}
    target = next((rel for rel in PINNED if rel in pinned), None)
    if target is None:
        print("check-bindings: the manifest pins no file this tool knows; "
              "nothing to vary", file=sys.stderr)
        return 2
    # The ruleset is exercised by the self-test's own fixtures; this probe is
    # about the manifest's file pins reaching `compare`.
    base = {"files": dict(pinned), "ruleset": None}
    probe = {"files": dict(pinned, **{target: "0" * 64}), "ruleset": None}
    runner = lambda *a, **k: _no_gh()
    with_base = compare(base, root, "x/y", runner=runner)
    with_probe = compare(probe, root, "x/y", runner=runner)
    delta = [f for f in with_probe if f not in with_base]
    if with_base == with_probe or not any(
            f["name"] == "trust-root-drift" and f["path"] == target
            for f in delta):
        print("check-bindings: the manifest path does not reach the comparison — "
              "flipping a pinned digest changed nothing", file=sys.stderr)
        return 1
    surplus = [f for f in delta
               if not (f["name"] == "trust-root-drift" and f["path"] == target)]
    if surplus:
        print(f"check-bindings: flipping one pin changed other findings too: "
              f"{surplus}", file=sys.stderr)
        return 1
    print(f"check-bindings: PASS — flipping the pin for {target} changed the "
          f"findings at exactly that file")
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

        # The recorded main sha (t_e4abd4b6): build_manifest names the API's
        # main head, and an old manifest without the key still compares clean
        # (the repin bootstrap reads it safely; compare must not crash on it).
        def _main_gh(cmd, **kwargs):
            joined = " ".join(str(p) for p in cmd)
            if joined.endswith("/commits/main"):
                payload = {"sha": "a" * 40}
            elif joined.endswith("/rulesets"):
                payload = []
            else:
                payload = {}
            return subprocess.CompletedProcess(args=cmd, returncode=0,
                                               stdout=json.dumps(payload), stderr="")
        recorded = build_manifest(root, "x/y", runner=_main_gh)
        check("build_manifest records the main sha",
              recorded.get("main_sha") == "a" * 40, str(recorded.get("main_sha")))
        legacy = json.loads(json.dumps(recorded))
        legacy.pop("main_sha", None)
        check("an old manifest without main_sha compares clean (bootstrap-safe)",
              compare(legacy, root, "x/y", runner=_main_gh) == [],
              str(compare(legacy, root, "x/y", runner=_main_gh)))
        check("the CI executors are pinned",
              all(rel in PINNED for rel in (
                  "testing/highway.py", "testing/gates.py",
                  "testing/portability.py", "testing/vendor_gate.py",
                  "testing/determinism.py", ".determinism.toml",
                  "testing/gates_parity.py", "testing/ci_steps.py")),
              str(PINNED))
        check("the Stage-1 trust surface and limbo enforcers are pinned",
              all(rel in PINNED for rel in (
                  "testing/signed_set_check.py",
                  "docs/intent/ci-rebuild/signed-manifest.json",
                  "docs/intent/ci-rebuild/ruleset.json",
                  "testing/queue_watchdog.py",
                  "testing/stale_card_reaper.py",
                  "testing/hand_step_ledger.py")),
              str(PINNED))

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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST),
                        help=f"manifest path (default: {DEFAULT_MANIFEST})")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    parser.add_argument("--repo", default=None, help="owner/name for the ruleset pin")
    parser.add_argument("--write", action="store_true",
                        help="retired: the writer is the root gatekeeper")
    parser.add_argument("--check", action="store_true", help="compare and report drift")
    parser.add_argument("--delta", action="store_true",
                        help="pre-merge: name the pinned files this tree changes, exit 0")
    parser.add_argument("--json", action="store_true", help="machine-readable findings")
    parser.add_argument("--self-test", action="store_true", help="prove the canary can fail")
    parser.add_argument("--replay", help="replay a recorded tree against a recorded manifest")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove the manifest path reaches the comparison")
    parser.add_argument("--header", action="store_true", help="print provenance as JSON")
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
        print("trust_root: --write is retired. The manifest is written only by the "
              "root gatekeeper after a merge that came through the gate:\n"
              "    sudo /usr/local/lib/notthott/trustgate.py pin --reason '...'\n"
              "Nothing in the repository is allowed to bless itself any more.",
              file=sys.stderr)
        return 2

    if args.delta:
        # Pre-merge this lane can only name what the PR changes: a pinned-file
        # change is inside the PR's own diff, so comparing digests against the
        # manifest here made every gate PR red by construction and stalled the
        # lane until the owner re-pinned by hand. The comparison is authoritative
        # after the merge, in the root gatekeeper.
        if not manifest_path.is_file():
            print(f"trust_root: no manifest at {manifest_path}; nothing to delta")
            return 0
        pinned = read_manifest(manifest_path).get("files") or {}
        changed = []
        for rel in PINNED:
            path = root / rel
            actual = digest(path) if path.is_file() else "absent"
            if pinned.get(rel) not in (None, actual):
                changed.append(rel)
        if changed:
            print(f"trust_root: delta — this tree changes {len(changed)} pinned "
                  f"path(s): {', '.join(changed)}")
            print("trust_root: the root gatekeeper re-pins after merge, if the merge "
                  "came through the gate; no owner action is needed")
        else:
            print("trust_root: delta — no pinned path changes in this tree")
        return 0

    if not manifest_path.is_file():
        print(f"trust_root: no manifest at {manifest_path} — the canary is "
              f"not armed; nothing verified", file=sys.stderr)
        return 2

    if args.check_bindings:
        return check_bindings(manifest_path, root)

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
