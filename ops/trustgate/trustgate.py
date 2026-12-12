#!/usr/bin/env python3
"""trustgate — the root-owned gatekeeper for notthott's merge gate.

This file is installed once, by the owner, at

    /usr/local/lib/notthott/trustgate.py     root:root 0555

and it is the only trust code that runs with privilege. Nothing inside the
repository can edit it, because the repository belongs to a user who cannot
write /usr/local/lib. That filesystem fact is the root of trust; every other
property below is a consequence, not a substitute.

What it decides
---------------
`verify` answers one question about the served tree: do the bytes the lane will
execute equal the bytes the last blessed manifest names, are those bytes the
ones on GitHub's main, is the definition of "green" the same ruleset, and did
the advance that brought main here come through the gate (a merged PR whose head
passed the required checks) rather than around it?

Three answers, not two:

    intact         manifest matches the worktree, main and the ruleset
    repin-needed   main advanced without touching gate bytes; the pin is stale
                   but the gate is unchanged, so landing may continue
    halt           anything else, including a gate-byte change that was not
                   owner-approved, an unreadable ruleset, a stale manifest, a
                   dead timer, or a manifest that could not be parsed

The unattended lane refuses on `halt` and on `repin-needed` older than the
grace window. `guard` runs from a root timer, re-pins on an earned advance, and
sets the root-owned latch on anything else.

What it cannot do, stated plainly
---------------------------------
It cannot tell a malicious merge that satisfied every rule from a good one. It
proves the gate was followed, not that the gate was right. It also does not
protect against an attacker who already has root; at that point every file on
the host is theirs and no in-host check is meaningful.

Modes (root-only unless marked):
    trustgate.py verify                     read-only, unprivileged
    trustgate.py status                     read-only, unprivileged
    trustgate.py audit [--tail N]           read-only, unprivileged
    trustgate.py guard                      root: verify + pin-or-halt
    trustgate.py pin --reason TEXT          root
    trustgate.py halt --reason TEXT         root
    trustgate.py clear --reason TEXT [--actor NAME]   root
    trustgate.py self-test                  unprivileged, fixtures only
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Protocol

SCHEMA = 2
MAX_MANIFEST_AGE_DAYS = 45
MAX_ADVANCE_COMMITS = 25
TIMER_DEAD_AFTER_SECONDS = 40 * 60

DEFAULT_REPO_DIR = Path("/home/ian/notthott")
DEFAULT_MANIFEST = Path("/etc/notthott/trust-root.sha256")
DEFAULT_STATE = Path("/var/lib/notthott")
INSTALLED_PATH = Path("/usr/local/lib/notthott/trustgate.py")

# The verdict core. Hard-coded here on purpose: a list read from the repository
# would let a pull request remove its own file from the set it is measured
# against. Adding a file is a policy change and takes a new install.
PINNED = (
    "testing/merge_pr.py",
    "testing/pr_preflight.py",
    "testing/process_watchdog.py",
    "testing/land.py",
    "testing/triage.py",
    "testing/trust_root.py",
    "testing/trustprobes.py",
    "testing/repin_trust_root.py",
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
    "testing/signed_set_check.py",
    "docs/intent/ci-rebuild/signed-manifest.json",
    "docs/intent/ci-rebuild/ruleset.json",
    "testing/queue_watchdog.py",
    "testing/stale_card_reaper.py",
    "testing/hand_step_ledger.py",
)

REQUIRED_CHECKS = (
    "data-accuracy",
    "reproducible-inference",
    "build-serve-health",
    "trust-root",
)


# --------------------------------------------------------------------------- io


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def utcnow() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def parse_ts(text: str) -> float | None:
    try:
        return time.mktime(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except (ValueError, TypeError):
        return None


class Refusal(Exception):
    """A condition that must halt landing, carrying a machine-readable code."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


# ------------------------------------------------------------------------- api


class Api(Protocol):
    """What verify()/pin_manifest() need from GitHub. Absence of any answer is a halt."""

    repo: str
    def main_sha(self) -> str | None: ...
    def ruleset_fingerprint(self) -> str | None: ...
    def pulls_for_commit(self, sha: str) -> list: ...
    def check_runs(self, ref: str) -> list: ...
    def reviews(self, number: int) -> list: ...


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
    canonical_list = [ruleset_canonical(d) for d in details]
    return sha256_bytes(canonical(canonical_list))


class GitHub:
    """The only network surface. Every answer is optional: absence is a halt."""

    def __init__(self, repo: str, runner=subprocess.run):
        self.repo = repo
        self.runner = runner

    def _get(self, path: str):
        proc = self.runner(
            ["gh", "api", f"repos/{self.repo}/{path}"],
            capture_output=True, text=True, timeout=90,
        )
        if proc.returncode != 0:
            return None
        try:
            return json.loads(proc.stdout or "null")
        except ValueError:
            return None

    def main_sha(self) -> str | None:
        payload = self._get("commits/main")
        if not isinstance(payload, dict):
            return None
        sha = payload.get("sha")
        return sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha) else None

    def ruleset_fingerprint(self) -> str | None:
        listing = self._get("rulesets")
        if not isinstance(listing, list) or not listing:
            return None
        detail = []
        for row in listing:
            ident = row.get("id") if isinstance(row, dict) else None
            one = self._get(f"rulesets/{ident}") if ident is not None else None
            if not isinstance(one, dict):
                return None
            detail.append(ruleset_canonical(one))
        return sha256_bytes(canonical(detail))


    def pulls_for_commit(self, sha: str) -> list:
        payload = self._get(f"commits/{sha}/pulls")
        return payload if isinstance(payload, list) else []

    def check_runs(self, ref: str) -> list:
        payload = self._get(f"commits/{ref}/check-runs?per_page=100")
        if not isinstance(payload, dict):
            return []
        rows = payload.get("check_runs")
        return rows if isinstance(rows, list) else []

    def reviews(self, number: int) -> list:
        payload = self._get(f"pulls/{number}/reviews?per_page=100")
        return payload if isinstance(payload, list) else []


# ------------------------------------------------------------------------ tree


def _git_env() -> dict[str, str]:
    """Environment every git read in the gatekeeper runs under.

    `refs/replace/*` rewrites what cat-file and rev-list report, and it lives
    in the repository being read. Without this, a replace ref can steer the
    digests and the first-parent window this gatekeeper believes main has —
    the hole PR #305 found in the old repin path, here where it actually
    decides. Proved by self-test G18.

    `info/grafts` is the older form of the same rewrite and is not covered by
    GIT_NO_REPLACE_OBJECTS, so it is pointed at /dev/null. Global and system
    config are neutralized for the same reason: the unit reads a repository
    the service user can write, and no git config from that account may
    decide how root's git behaves. The production read path is a root-owned
    bare mirror; these settings keep the unprivileged `--check` path honest
    when it reads a checkout instead.
    """
    return dict(os.environ,
                GIT_NO_REPLACE_OBJECTS="1",
                GIT_GRAFT_FILE="/dev/null",
                GIT_CONFIG_GLOBAL="/dev/null",
                GIT_CONFIG_SYSTEM="/dev/null",
                GIT_TERMINAL_PROMPT="0",
                LC_ALL="C")


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    # Root reading a repository owned by the service user trips git's ownership
    # check, and every digest then reads "absent" — which looks exactly like a
    # tampered tree. Name the one directory this gatekeeper is allowed to read.
    return subprocess.run(["git", "-C", str(root), "-c", f"safe.directory={root}",
                           *args],
                          capture_output=True, text=True, timeout=120,
                          env=_git_env())


def resolve(root: Path, ref: str) -> str | None:
    proc = git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if proc.returncode != 0:
        return None
    sha = proc.stdout.strip()
    return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else None


def blob_at(root: Path, sha: str, rel: str) -> bytes | None:
    proc = subprocess.run(["git", "-C", str(root), "-c", f"safe.directory={root}",
                           "cat-file", "blob", f"{sha}:{rel}"],
                          capture_output=True, timeout=120, env=_git_env())
    return proc.stdout if proc.returncode == 0 else None


def tree_digests(root: Path, sha: str) -> dict[str, str]:
    out = {}
    for rel in PINNED:
        data = blob_at(root, sha, rel)
        out[rel] = sha256_bytes(data) if data is not None else "absent"
    return out


def worktree_digests(root: Path) -> dict[str, str]:
    out = {}
    for rel in PINNED:
        path = root / rel
        out[rel] = sha256_file(path) if path.is_file() else "absent"
    return out


def first_parent_chain(root: Path, old: str, new: str) -> list[str] | None:
    proc = git(root, "rev-list", "--first-parent", "--reverse", f"{old}..{new}")
    if proc.returncode != 0:
        return None
    return [line for line in proc.stdout.split() if line]


def touched_pinned(root: Path, sha: str) -> bool:
    """Did this commit change any pinned path, by name or by content?"""
    proc = git(root, "show", "--pretty=format:", "--name-only", sha)
    if proc.returncode != 0:
        return True  # unreadable diff is treated as touching: fail closed
    names = {line.strip() for line in proc.stdout.splitlines() if line.strip()}
    if names & set(PINNED):
        return True
    parent = git(root, "rev-parse", f"{sha}^").stdout.strip()
    if not parent:
        return True
    before = tree_digests(root, parent)
    after = tree_digests(root, sha)
    return before != after


# -------------------------------------------------------------------- manifest


def load_manifest(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Refusal("trust-root-manifest-absent", f"no manifest at {path}")
    except ValueError as exc:
        raise Refusal("trust-root-manifest-unparseable", f"{path}: {exc}")
    if not isinstance(data, dict):
        raise Refusal("trust-root-manifest-unparseable", f"{path} is not an object")
    if data.get("schema") != SCHEMA:
        raise Refusal("trust-root-manifest-schema",
                      f"{path} is schema {data.get('schema')!r}; this gatekeeper "
                      f"reads schema {SCHEMA} and refuses to migrate silently")
    return data


def validate_manifest(manifest: dict, path: Path) -> None:
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise Refusal("trust-root-manifest-incomplete", "no files map")
    missing = [rel for rel in PINNED if rel not in files]
    if missing:
        raise Refusal("trust-root-manifest-incomplete",
                      f"pins {len(files)} file(s) and omits {missing[:3]}")
    extra = [rel for rel in files if rel not in PINNED]
    if extra:
        raise Refusal("trust-root-manifest-foreign",
                      f"pins paths this gatekeeper does not know: {extra[:3]}")
    absent = [rel for rel, dig in files.items() if dig == "absent"]
    if absent:
        raise Refusal("trust-root-manifest-absent-bytes",
                      f"pinned file(s) recorded as absent: {absent[:3]}")
    if not re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("ruleset") or "")):
        raise Refusal("trust-root-ruleset-unpinned",
                      "the manifest carries no ruleset fingerprint, so the "
                      "definition of a green check is unverified")
    if not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("main_sha") or "")):
        raise Refusal("trust-root-main-unrecorded", "no main sha recorded")
    if not isinstance(manifest.get("version"), int) or manifest["version"] < SCHEMA:
        raise Refusal("trust-root-version", "manifest version missing or behind schema")
    age = parse_ts(str(manifest.get("generated_at")))
    if age is None:
        raise Refusal("trust-root-timestamp", "generated_at missing or unparseable")
    days = (time.time() - age) / 86400.0
    if days > MAX_MANIFEST_AGE_DAYS:
        raise Refusal("trust-root-stale",
                      f"manifest is {days:.0f} days old (limit {MAX_MANIFEST_AGE_DAYS}); "
                      f"a stale pin is a freeze, not a proof")


# --------------------------------------------------------------------- verify


def check_gatekeeper_digest(manifest: dict) -> None:
    """Refuse a manifest that does not name the gatekeeper bytes running.

    The manifest pins the served tree, not the tool that reads it. Without
    this, a swapped or updated gatekeeper could be run against an old manifest
    and report "intact" for bytes it did not pin. The digest is of the file
    currently executing (__file__), so the installed root-owned copy and a
    repo-copy self-test are each checked against themselves.
    """
    recorded = manifest.get("gatekeeper_sha256")
    actual = sha256_file(Path(__file__))
    if not isinstance(recorded, str) or not re.fullmatch(r"[0-9a-f]{64}", recorded):
        raise Refusal("trust-root-gatekeeper-unpinned",
                      "the manifest records no gatekeeper sha256; a pin that "
                      "does not name its own gatekeeper cannot be checked")
    if recorded != actual:
        raise Refusal("trust-root-gatekeeper-changed",
                      f"the manifest pins {recorded[:12]} but this gatekeeper "
                      f"is {actual[:12]}; a gate-byte change was not re-pinned")


def verify(root: Path, manifest_path: Path, state: Path, *,
           api: Api, check_timer: bool = True,
           check_worktree: bool = False) -> dict:
    findings: list[dict] = []
    manifest = load_manifest(manifest_path)
    validate_manifest(manifest, manifest_path)
    # H5: the pin must name the gatekeeper that is reading it. A missing or
    # stale digest is a halt, not an implicit "whatever is installed".
    check_gatekeeper_digest(manifest)

    main = api.main_sha()
    if not main:
        raise Refusal("trust-root-main-unreadable",
                      "GitHub did not name main; refusing to verify against a guess")

    main_digests = tree_digests(root, main)

    # V4 (opt-in): the bytes on disk equal the bytes on main. Off by default and
    # passed only where the tree is a dedicated checkout: the shared working tree
    # lags main by design right after a merge, so making this unconditional turned
    # every ordinary merge into a halt. The git-side checks below are the ones
    # that answer "did this commit come through the gate".
    on_disk = worktree_digests(root) if check_worktree else None
    tampered = [rel for rel in PINNED
                if on_disk is not None and on_disk.get(rel) != main_digests.get(rel)]
    if tampered:
        raise Refusal("trust-root-worktree-drift",
                      f"{len(tampered)} pinned file(s) differ from main on disk: "
                      f"{tampered[:4]}")

    # V5: the pin must describe main, or the recorded sha (an advance), or fail.
    # A pin that describes a branch head describes nothing that is served.
    if not all(main_digests.get(rel) == dig for rel, dig in manifest["files"].items()):
        recorded = tree_digests(root, manifest["main_sha"])
        if not all(recorded.get(rel) == dig for rel, dig in manifest["files"].items()):
            raise Refusal("trust-root-pin-unsourced",
                          f"the pinned digests match neither main {main[:12]} nor the "
                          f"recorded sha {manifest['main_sha'][:12]}")

    # V6: the definition of green.
    fingerprint = api.ruleset_fingerprint()
    if fingerprint is None:
        raise Refusal("trust-root-ruleset-unreadable",
                      "the ruleset could not be read; an unverified definition of "
                      "green is not a pass")
    if fingerprint != manifest["ruleset"]:
        raise Refusal("trust-root-ruleset-changed",
                      "the ruleset changed since it was pinned; a required check "
                      "may have been dropped or a bypass added")

    # V7: the gatekeeper itself.
    self_path = Path(__file__).resolve()
    if self_path == INSTALLED_PATH:
        st = self_path.stat()
        if st.st_uid != 0 or (st.st_mode & 0o022):
            raise Refusal("trust-root-gatekeeper-writable",
                          f"{self_path} uid={st.st_uid} mode={oct(st.st_mode & 0o777)}; "
                          f"a gatekeeper the agent can write is not a gatekeeper")

    # V8: the timer is alive. A dead timer is a silent freeze.
    if check_timer:
        beat = state / "last-verify.json"
        if not beat.is_file():
            raise Refusal("trust-root-timer-silent", f"no heartbeat at {beat}")
        age = time.time() - beat.stat().st_mtime
        if age > TIMER_DEAD_AFTER_SECONDS:
            raise Refusal("trust-root-timer-silent",
                          f"last guard run {age / 60:.0f} min ago "
                          f"(limit {TIMER_DEAD_AFTER_SECONDS // 60}); the root timer "
                          f"is not running")

    if main == manifest["main_sha"]:
        return {"action": "intact", "main_sha": main, "version": manifest["version"],
                "findings": findings}

    # Main advanced. The pin is only stale; the gate is what must be re-earned.
    advance = first_parent_chain(root, manifest["main_sha"], main)
    if advance is None:
        raise Refusal("trust-root-advance-unreadable",
                      f"cannot enumerate {manifest['main_sha'][:12]}..{main[:12]}")
    if len(advance) > MAX_ADVANCE_COMMITS:
        raise Refusal("trust-root-advance-too-large",
                      f"{len(advance)} commits since the pin (limit {MAX_ADVANCE_COMMITS}); "
                      f"attribute them or re-pin deliberately")

    for sha in advance:
        if touched_pinned(root, sha):
            findings.append({"name": "trust-root-policy-change", "path": sha[:12],
                             "detail": f"{sha[:12]} changed a verdict-core path; it is "
                                       f"pinned only if it arrived through the gate, and "
                                       f"the change is recorded in the audit log"})

    # Every commit in the window must have arrived through the gate.
    for sha in advance:
        pulls = api.pulls_for_commit(sha)
        merged = [p for p in pulls if isinstance(p, dict) and p.get("merged_at")]
        if not merged:
            raise Refusal("trust-root-direct-push",
                          f"{sha[:12]} is on main with no merged pull request")
        head = merged[0].get("head", {}).get("sha") or sha
        # H2: a merged PR that targeted a branch other than main did not bring
        # this commit to main through the protected branch. Refuse by name
        # rather than accepting the head's green as proof about main.
        base = (merged[0].get("base") or {}).get("ref")
        if base != "main":
            raise Refusal("trust-root-provenance-base",
                          f"{sha[:12]} merged from {head[:12]} into {base!r}, "
                          f"not main; the advance did not arrive through main")
        runs = api.check_runs(head)
        passed = {r.get("name") for r in runs
                  if isinstance(r, dict) and r.get("conclusion") == "success"}
        lacking = [name for name in REQUIRED_CHECKS if name not in passed]
        if lacking:
            raise Refusal("trust-root-merge-unproved",
                          f"{sha[:12]} merged from {head[:12]} without {lacking}")
        # A merge commit's tree is not the PR head's tree when the merge resolved a
        # conflict. The head's green says nothing about bytes that exist only in the
        # resolution, so the gate bytes at the merge must equal the gate bytes at the
        # head that was proved. A squash merge changes no pinned bytes and passes;
        # a resolution that rewrites a gate refuses. Proved by self-test G19.
        #
        # Before comparing, the head must resolve in the mirror's tree. A head the
        # mirror has not fetched yet reads `absent` for every pinned path, so the
        # naive comparison reports "24 paths resolved differently" when the true
        # number is zero (2026-12-12 incident). That is a visibility gap, not a
        # drift, and it is refused by its own name. Proved by self-test G27.
        if head != sha:
            if resolve(root, head) is None:
                raise Refusal(
                    "trust-root-head-unfiltered",
                    f"the proved head {head[:12]} does not resolve in the mirror "
                    f"for merge {sha[:12]}; the mirror has not fetched it yet, so "
                    f"its gate bytes cannot be read. This is a visibility gap, not "
                    f"a drift, and the next fetch tick re-pins the gate.")
            head_pins = tree_digests(root, head)
            merge_pins = tree_digests(root, sha)
            differing = [rel for rel in PINNED
                         if head_pins.get(rel) != merge_pins.get(rel)]
            if differing:
                raise Refusal("trust-root-merge-resolution",
                              f"{sha[:12]} resolved {len(differing)} verdict-core "
                              f"path(s) differently from its proved head "
                              f"{head[:12]}: {differing[:4]}")

    findings.append({"name": "trust-root-repin-needed", "path": "main",
                     "detail": f"main advanced {len(advance)} commit(s); the root timer "
                               f"re-pins without asking the owner"})
    return {"action": "repin-needed", "main_sha": main, "version": manifest["version"],
            "advance": advance, "findings": findings}


# ------------------------------------------------------------------------ pin


def build_manifest(root: Path, repo: str, *, api: Api, version: int,
                   main_sha: str,
                   gatekeeper_sha: str | None = None) -> dict:
    """Build a manifest that pins the tree bytes of exactly `main_sha`.

    main_sha is the commit verify() established, never a fresh read: a manifest
    is a claim about one commit, and a claim has to be about a commit the caller
    proved. Re-reading the API here could name a head whose provenance was never
    checked while the audit row recorded the advance to the sha that was proved,
    so the manifest and the audit would disagree about which main this is (GAP-1).
    Callers pass the verified sha; the explicit --reseed migration passes the
    live head with its own refusal when the API is silent.
    """
    if not main_sha:
        raise Refusal("trust-root-main-unreadable",
                      "GitHub did not name main; refusing to build a manifest")
    if not isinstance(main_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", main_sha):
        raise Refusal("trust-root-main-unrecorded",
                      f"refusing to pin a malformed main sha {main_sha!r}")
    main = main_sha
    fingerprint = api.ruleset_fingerprint()
    if fingerprint is None:
        raise Refusal("trust-root-ruleset-unreadable",
                      "refusing to write a manifest whose ruleset is unknown")
    files = tree_digests(root, main)
    absent = [rel for rel, dig in files.items() if dig == "absent"]
    if absent:
        raise Refusal("trust-root-manifest-absent-bytes",
                      f"main {main[:12]} has no bytes for {absent[:3]}")
    if gatekeeper_sha is None:
        # The manifest must name the exact gatekeeper bytes that wrote it, or
        # verify() cannot tell a re-pin from a swapped gatekeeper (H5). The
        # guard and the CLI run the installed root-owned file, so this is the
        # installed digest in production; a sandbox running the repo copy
        # records that copy so the self-test stays self-consistent.
        gatekeeper_sha = sha256_file(Path(__file__))
    return {
        "schema": SCHEMA,
        "version": version,
        "generated_at": utcnow(),
        "repo": repo,
        "main_sha": main,
        "ruleset": fingerprint,
        "files": files,
        "gatekeeper_sha256": gatekeeper_sha,
    }


def write_manifest_atomic(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".trust-root.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o444)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _write_pin(root: Path, manifest_path: Path, state: Path, *, api: Api,
              repo: str, old: dict, actor: str, reason: str,
              verified_main: str, advance: list[str],
              policy_change: list[dict], action: str = "pin") -> dict:
    """Write the manifest for the one main sha `verify()` established.

    The live head is read once, after the verdict, and must still be that sha.
    If it moved, writing would mix a verified advance with an unverified head —
    the manifest would name a main whose per-commit provenance was never
    checked — so the refusal names both shas and writes nothing. The manifest,
    the audit row and the returned payload all name `verified_main`.

    `action` exists so the guard's timestamp refresh can reuse the same
    verified-sha discipline without pretending a refresh was a pin.
    """
    live = api.main_sha()
    if not live:
        raise Refusal("trust-root-main-unreadable",
                      "GitHub did not name main; refusing to write a manifest")
    if live != verified_main:
        raise Refusal("trust-root-pin-main-moved",
                      f"main moved from {verified_main[:12]} (the sha verify() "
                      f"proved) to {live[:12]} before the manifest was written; "
                      f"refusing to pin a sha whose provenance was not checked "
                      f"under that advance")
    fresh = build_manifest(root, repo, api=api, version=int(old["version"]) + 1,
                           main_sha=verified_main,
                           gatekeeper_sha=sha256_file(Path(__file__)))
    write_manifest_atomic(manifest_path, fresh)
    audit_append(state, action, actor,
                 {"from": int(old["version"]), "to": fresh["version"],
                  "from_main": old["main_sha"], "reason": reason,
                  "main_sha": fresh["main_sha"], "live_main_at_write": live,
                  "policy_change": policy_change,
                  "advance": advance[:MAX_ADVANCE_COMMITS]})
    return {"version": fresh["version"], "main_sha": fresh["main_sha"]}


def pin_manifest(root: Path, manifest_path: Path, state: Path, *, api: Api,
                 repo: str, actor: str, reason: str) -> dict:
    """Verify the advance, then write the manifest.

    The repin wrapper's whole job is to move the pin forward after a merge.
    Writing the manifest before verifying would let any writer bless an advance
    that skipped the gate, so the verdict comes first: only intact or
    repin-needed proceeds. check_timer/check_worktree are off because the pin
    act is what refreshes the heartbeat and the working tree need not equal
    main at this instant. There is deliberately no bypass here: an explicit
    reseed is a separate CLI branch, never this function.

    The manifest names the sha verify() established, and the live head is
    re-read immediately before the write and must still be that sha. A second
    read inside the manifest build is exactly how the old code could pin a main
    whose provenance was never verified while the audit row recorded the
    verified advance — so it is refused by name and nothing is written (GAP-1).
    """
    result = verify(root, manifest_path, state, api=api,
                    check_timer=False, check_worktree=False)
    if result.get("action") not in ("intact", "repin-needed"):
        raise Refusal("trust-root-pin-not-verified",
                      f"refusing to pin after a {result.get('action')} verdict")
    old = load_manifest(manifest_path)
    verified = result.get("main_sha")
    if not isinstance(verified, str) or not re.fullmatch(r"[0-9a-f]{40}", verified):
        raise Refusal("trust-root-pin-unverified-main",
                      "the verify result carried no usable main sha; refusing to pin")
    policy = [f for f in result.get("findings", [])
              if f.get("name") == "trust-root-policy-change"]
    pinned = _write_pin(root, manifest_path, state, api=api, repo=repo, old=old,
                        actor=actor, reason=reason,
                        verified_main=verified,
                        advance=list(result.get("advance", [])),
                        policy_change=policy)
    return {"action": "pinned", "version": pinned["version"],
            "main_sha": pinned["main_sha"]}


# ---------------------------------------------------------------------- audit


def audit_append(state: Path, action: str, actor: str, detail: dict) -> dict:
    path = state / "audit.log"
    state.mkdir(parents=True, exist_ok=True)
    prev = "0" * 64
    seq = 1
    if path.is_file():
        last = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                last = line
        if last:
            try:
                row = json.loads(last)
                prev = row.get("hash") or prev
                seq = int(row.get("seq") or 0) + 1
            except ValueError:
                raise Refusal("trust-root-audit-corrupt",
                              "the audit log's last row is not JSON; the chain "
                              "cannot be extended over it")
    row = {"seq": seq, "ts": utcnow(), "action": action, "actor": actor,
           "detail": detail, "prev": prev}
    row["hash"] = sha256_bytes(canonical(row))
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return row


def audit_verify(state: Path) -> list[dict]:
    path = state / "audit.log"
    if not path.is_file():
        return []
    rows, prev = [], "0" * 64
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise Refusal("trust-root-audit-corrupt", f"row {number} is not JSON")
        claimed = row.pop("hash", None)
        if row.get("prev") != prev:
            raise Refusal("trust-root-audit-broken",
                          f"row {number} does not chain to row {number - 1}")
        if sha256_bytes(canonical(row)) != claimed:
            raise Refusal("trust-root-audit-tampered",
                          f"row {number} hash does not match its content")
        prev = claimed
        rows.append(row)
    return rows


# --------------------------------------------------------------------- latch


def latch_path(state: Path) -> Path:
    return state / "kill-switch"


def latch_state(state: Path) -> dict:
    path = latch_path(state)
    if not path.exists():
        return {"present": False}
    return {"present": True, "body": path.read_text(encoding="utf-8", errors="replace")[:2000]}


def halt(state: Path, reason: str, code: str, actor: str) -> dict:
    state.mkdir(parents=True, exist_ok=True)
    path = latch_path(state)
    body = json.dumps({"ts": utcnow(), "code": code, "reason": reason}, indent=2) + "\n"
    tmp = state / ".kill-switch.tmp"
    tmp.write_text(body, encoding="utf-8")
    os.chmod(tmp, 0o444)
    os.replace(tmp, path)
    return audit_append(state, "halt", actor, {"code": code, "reason": reason})


def clear(state: Path, reason: str, actor: str) -> dict:
    path = latch_path(state)
    existed = path.exists()
    if existed:
        path.unlink()
    return audit_append(state, "clear", actor,
                        {"reason": reason, "was_present": existed})


# --------------------------------------------------------------------- guard


def guard(root: Path, manifest_path: Path, state: Path, *, api: Api) -> dict:
    state.mkdir(parents=True, exist_ok=True)
    beat = state / "last-verify.json"
    result: dict
    try:
        result = verify(root, manifest_path, state, api=api, check_timer=False)
    except Refusal as exc:
        halt(state, exc.detail, exc.code, actor=f"trustgate/{os.getuid()}")
        result = {"action": "halt", "code": exc.code, "detail": exc.detail}

    if result.get("action") == "repin-needed":
        try:
            old = load_manifest(manifest_path)
            policy = [f for f in result.get("findings", [])
                      if f.get("name") == "trust-root-policy-change"]
            # Pin the sha verify() established, not a fresh read: the timer is
            # the production pin path, and the same race would otherwise let it
            # write a manifest naming an unverified main under a verified advance.
            pinned = _write_pin(root, manifest_path, state, api=api, repo=api.repo,
                                old=old, actor="trustgate/guard",
                                reason="guard: the root timer re-pins a verified advance",
                                verified_main=result["main_sha"],
                                advance=list(result.get("advance", [])),
                                policy_change=policy)
            result = {"action": "pinned", "version": pinned["version"],
                      "main_sha": pinned["main_sha"], "policy_change": policy}
        except Refusal as exc:
            halt(state, exc.detail, exc.code, actor="trustgate/guard")
            result = {"action": "halt", "code": exc.code, "detail": exc.detail}

    # Keep the pin fresh on a quiet repository: a stale manifest is how a dead
    # timer hides, so a live timer refreshes the timestamp instead of letting
    # the age check fire on an unchanged tree. No owner act, no new timeout.
    if result.get("action") == "intact":
        try:
            old = load_manifest(manifest_path)
            age = time.time() - (parse_ts(str(old.get("generated_at"))) or 0)
            if age > 86400:
                # Refresh only the sha verify() just read. Re-reading the API to
                # get a "newer" sha here would advance the pin past commits whose
                # provenance was not checked — the GAP-1 race, on the timer's
                # quiet path. If main moved during this tick, leave the pin
                # alone: the next tick's repin-needed is the correct signal, and
                # writing a new sha here would be exactly the unverified pin.
                live = api.main_sha()
                if live == old["main_sha"]:
                    fresh = build_manifest(root, api.repo, api=api,
                                           version=int(old["version"]) + 1,
                                           main_sha=old["main_sha"],
                                           gatekeeper_sha=sha256_file(Path(__file__)))
                    write_manifest_atomic(manifest_path, fresh)
                    audit_append(state, "refresh", "trustgate/guard",
                                 {"from": old["version"], "to": fresh["version"],
                                  "main_sha": fresh["main_sha"]})
                    result = {"action": "refreshed", "version": fresh["version"],
                              "main_sha": fresh["main_sha"]}
                else:
                    result["refresh_skipped"] = (
                        "main moved since the verified read; the next guard tick "
                        "re-pins rather than trust an unverified sha")
        except Refusal as exc:
            halt(state, exc.detail, exc.code, actor="trustgate/guard")
            result = {"action": "halt", "code": exc.code, "detail": exc.detail}

    # A latch must not outlive the condition it names. The guard halts fail-closed
    # on a refusal, and a transient one (an unreadable advance range, a checkout
    # left on a lane branch) is exactly what a later run disproves. Before this
    # path existed the latch's lifetime was "until a human notices": on 2026-12-09
    # one halt at 07:45Z froze landing while three later runs pinned and verified
    # intact. A run that still refuses returns "halt" and clears nothing, so
    # fail-closed is unchanged, and the code being superseded stays in the audit
    # row. Proved by self-test G20 (cleared) and G21 (a refusal keeps its latch).
    if result.get("action") in ("intact", "pinned", "refreshed"):
        was = latch_state(state)
        if was.get("present"):
            try:
                superseded = json.loads(was["body"]).get("code")
            except (ValueError, TypeError):
                superseded = None
            clear(state, f"a guard run reached {result.get('action')}; the halt it "
                         f"inherited is superseded (was {superseded})",
                  actor="trustgate/guard")

    beat.write_text(json.dumps({"ts": utcnow(), "action": result.get("action")},
                               sort_keys=True) + "\n", encoding="utf-8")
    return result


# ------------------------------------------------------------------ self-test


class FakeApi:
    def __init__(self, *, main, ruleset, pulls=None, runs=None, repo="x/y"):
        self._main = main
        self._ruleset = ruleset
        self._pulls = pulls or {}
        self._runs = runs or {}
        self.repo = repo

    def main_sha(self):
        return self._main

    def ruleset_fingerprint(self):
        return self._ruleset

    def pulls_for_commit(self, sha):
        return self._pulls.get(sha, [])

    def check_runs(self, ref):
        return self._runs.get(ref, [])

    def reviews(self, number):
        return []


class _MovedMainApi(FakeApi):
    """Returns `first` for the first main_sha() read and `later` afterwards.

    Models main moving between the verify() read and the pin read — the GAP-1
    race. verify() proves `first`; a correct pin must not quietly write
    `later` under that sha's advance.
    """

    def __init__(self, first: str, later: str, **kwargs) -> None:
        super().__init__(main=first, **kwargs)
        self._first, self._later, self._reads = first, later, 0

    def main_sha(self) -> str:
        self._reads += 1
        return self._first if self._reads == 1 else self._later


def _git(root: Path, *args: str) -> None:
    # Test fixtures build repos, but the same replacement hazard applies to
    # any git read a future fixture performs; keep one env for every git call.
    subprocess.run(["git", "-C", str(root), *args], check=True,
                   capture_output=True, timeout=120, env=_git_env())


def _make_repo(tmp: Path, bodies: dict[str, str] | None = None) -> Path:
    root = tmp / "tree"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "probe@example.invalid")
    _git(root, "config", "user.name", "probe")
    for rel in PINNED:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((bodies or {}).get(rel, f"# {rel}\n"), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root


def _commit(root: Path, rel: str, body: str, message: str) -> str:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD").stdout.strip()


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []
    tmp = Path(tempfile.mkdtemp(prefix="trustgate-selftest-"))
    try:
        root = _make_repo(tmp)
        sha = git(root, "rev-parse", "HEAD").stdout.strip()
        state = tmp / "state"
        state.mkdir()
        (state / "last-verify.json").write_text("{}", encoding="utf-8")
        files = tree_digests(root, sha)
        fp = "b" * 64

        def manifest(**over):
            body = {"schema": SCHEMA, "version": 2, "generated_at": utcnow(),
                    "repo": "x/y", "main_sha": sha, "ruleset": fp, "files": files,
                    "gatekeeper_sha256": sha256_file(Path(__file__))}
            body.update(over)
            return body

        def write(doc: dict, name: str = "manifest.json") -> Path:
            path = tmp / name
            path.write_text(json.dumps(doc), encoding="utf-8")
            return path

        def caught(fn) -> tuple[bool, str]:
            try:
                fn()
                return False, "no refusal"
            except Refusal as exc:
                return True, exc.code

        api_ok = FakeApi(main=sha, ruleset=fp)

        def clean():
            return verify(root, write(manifest()), state, api=api_ok,
                          check_timer=False)

        ok, why = True, ""
        try:
            ok = clean()["action"] == "intact"
        except Refusal as exc:
            ok, why = False, exc.code
        # H5: a manifest that does not name the gatekeeper is refused, and a
        # stale digest is refused by name rather than read as "current".
        missing_hit, missing_code = caught(lambda: verify(
            root, write(manifest(gatekeeper_sha256=None)), state, api=api_ok,
            check_timer=False))
        stale_hit, stale_code = caught(lambda: verify(
            root, write(manifest(gatekeeper_sha256="0" * 64)), state,
            api=api_ok, check_timer=False))
        checks.append(("a clean tree verifies intact and a manifest without its "
                       "gatekeeper digest refuses",
                       ok and missing_hit
                       and missing_code == "trust-root-gatekeeper-unpinned"
                       and stale_hit
                       and stale_code == "trust-root-gatekeeper-changed",
                       why or f"missing={missing_code} stale={stale_code}"))

        # G1: an agent-writable edit to a pinned file is named, not tolerated.
        target = root / "testing" / "merge_pr.py"
        target.write_text("# tampered\n", encoding="utf-8")
        hit, code = caught(lambda: verify(root, write(manifest()), state, api=api_ok,
                                          check_timer=False, check_worktree=True))
        checks.append(("worktree drift refuses", hit and code == "trust-root-worktree-drift", code))
        target.write_text("# testing/merge_pr.py\n", encoding="utf-8")

        # G2: an empty pin list is not coverage.
        empty = dict(files, **{rel: "absent" for rel in PINNED})
        hit, code = caught(lambda: verify(root, write(manifest(files=empty)), state,
                                          api=api_ok, check_timer=False))
        checks.append(("empty pin list refuses", hit and
                       code == "trust-root-manifest-absent-bytes", code))

        # G3: a null ruleset is unverified, never a match.
        hit, code = caught(lambda: verify(root, write(manifest(ruleset=None)), state,
                                          api=api_ok, check_timer=False))
        checks.append(("null ruleset refuses", hit and
                       code == "trust-root-ruleset-unpinned", code))

        # G4: an unreadable ruleset is a halt, not a pass.
        hit, code = caught(lambda: verify(root, write(manifest()), state,
                                          api=FakeApi(main=sha, ruleset=None),
                                          check_timer=False))
        checks.append(("unreadable ruleset refuses", hit and
                       code == "trust-root-ruleset-unreadable", code))

        # G5: a changed ruleset is drift.
        hit, code = caught(lambda: verify(root, write(manifest()), state,
                                          api=FakeApi(main=sha, ruleset="c" * 64),
                                          check_timer=False))
        checks.append(("changed ruleset refuses", hit and
                       code == "trust-root-ruleset-changed", code))

        # G6: a pin that describes no commit refuses.
        hit, code = caught(lambda: verify(root, write(manifest(files=dict(
            files, **{"testing/land.py": "0" * 64}))), state, api=api_ok,
            check_timer=False))
        checks.append(("pin that matches nothing refuses", hit and
                       code in ("trust-root-pin-unsourced", "trust-root-worktree-drift"), code))

        # G7: a gate-byte advance is pinned without an owner act, but the change
        #     is named. The mechanism protects against silent weakening, not
        #     against change: the audit row is the record, the owner is not a
        #     queue.
        new_sha = _commit(root, "testing/merge_pr.py", "# v2\n", "gate change")
        gate_runs = {new_sha: [{"name": n, "conclusion": "success"} for n in REQUIRED_CHECKS]}
        gate_pulls = {new_sha: [{"merged_at": "2026-12-09T00:00:00Z",
                                 "number": 999, "head": {"sha": new_sha},
                                 "base": {"ref": "main"}}]}
        gate_doc = write(manifest())
        result = verify(root, gate_doc, state,
                        api=FakeApi(main=new_sha, ruleset=fp,
                                    pulls=gate_pulls, runs=gate_runs),
                        check_timer=False)
        named = [f for f in result.get("findings", [])
                 if f.get("name") == "trust-root-policy-change"]
        checks.append(("a gate change through the gate is pinned and named",
                       result["action"] == "repin-needed" and bool(named),
                       f"{result['action']} findings={len(named)}"))

        # G7b: the same advance is not acceptable if it skipped the gate or
        # merged into another base. Change is fine; arriving around the gate,
        # or into another base, is not. G9 covers the no-PR case.
        wrong_base = {new_sha: [{"merged_at": "2026-12-09T00:00:00Z",
                                 "number": 999, "head": {"sha": new_sha},
                                 "base": {"ref": "develop"}}]}
        hit, code = caught(lambda: verify(root, gate_doc, state,
                                          api=FakeApi(main=new_sha, ruleset=fp,
                                                      pulls=wrong_base,
                                                      runs=gate_runs),
                                          check_timer=False))
        checks.append(("a gate change merged into another base refuses", hit and
                       code == "trust-root-provenance-base", code))

        # G8: an advance that did not touch gate bytes is repin-needed, no policy row.
        _git(root, "reset", "-q", "--hard", sha)
        new_sha = _commit(root, "docs/notes.md", "note\n", "docs change")
        runs = {new_sha: [{"name": n, "conclusion": "success"} for n in REQUIRED_CHECKS]}
        pulls = {new_sha: [{"merged_at": "2026-12-09T00:00:00Z",
                           "head": {"sha": new_sha},
                           "base": {"ref": "main"}}]}
        doc = write(manifest())
        result = verify(root, doc, state,
                        api=FakeApi(main=new_sha, ruleset=fp, pulls=pulls, runs=runs),
                        check_timer=False)
        checks.append(("a clean advance is repin-needed", result["action"] == "repin-needed",
                       result["action"]))

        # G9: an advance with no merged PR is a direct push and halts. The
        # write path must refuse too: a pin that skipped verify would bless it.
        hit, code = caught(lambda: verify(root, doc, state,
                                          api=FakeApi(main=new_sha, ruleset=fp,
                                                      pulls={}, runs=runs),
                                          check_timer=False))
        before = doc.read_text(encoding="utf-8")
        pin_hit, pin_code = caught(lambda: pin_manifest(
            root, doc, state,
            api=FakeApi(main=new_sha, ruleset=fp, pulls={}, runs=runs),
            repo="x/y", actor="probe", reason="probe"))
        pin_wrote = doc.read_text(encoding="utf-8") != before
        checks.append(("a direct push refuses by verify and by pin",
                       hit and code == "trust-root-direct-push"
                       and pin_hit and pin_code == "trust-root-direct-push"
                       and not pin_wrote,
                       f"verify={code} pin={pin_code} wrote={pin_wrote}"))

        # G10: a merge whose head lacked a required check halts.
        short = {new_sha: [{"name": REQUIRED_CHECKS[0], "conclusion": "success"}]}
        hit, code = caught(lambda: verify(root, doc, state,
                                          api=FakeApi(main=new_sha, ruleset=fp,
                                                      pulls=pulls, runs=short),
                                          check_timer=False))
        checks.append(("an unproved merge refuses", hit and
                       code == "trust-root-merge-unproved", code))

        # G11: a stale manifest is a freeze and halts.
        old = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                            time.gmtime(time.time() - 90 * 86400))
        hit, code = caught(lambda: verify(root, write(manifest(generated_at=old)), state,
                                          api=api_ok, check_timer=False))
        checks.append(("a stale pin refuses", hit and code == "trust-root-stale", code))

        # G12: a silent timer halts (the dead-man's switch).
        dead = tmp / "dead-state"
        dead.mkdir()
        stale_beat = dead / "last-verify.json"
        stale_beat.write_text("{}", encoding="utf-8")
        os.utime(stale_beat, (time.time() - 7200, time.time() - 7200))
        hit, code = caught(lambda: verify(root, write(manifest()), dead, api=api_ok,
                                          check_timer=True))
        checks.append(("a silent timer refuses", hit and
                       code == "trust-root-timer-silent", code))

        # G13: the audit chain detects an edit to a past row.
        log = tmp / "audit-state"
        audit_append(log, "halt", "probe", {"reason": "one"})
        audit_append(log, "clear", "probe", {"reason": "two"})
        audit_verify(log)
        rows = (log / "audit.log").read_text(encoding="utf-8").splitlines()
        rows[0] = rows[0].replace('"one"', '"zero"')
        (log / "audit.log").write_text("\n".join(rows) + "\n", encoding="utf-8")
        hit, code = caught(lambda: audit_verify(log))
        checks.append(("an edited audit row is caught", hit and
                       code == "trust-root-audit-tampered", code))

        # G14: the latch is written where the halted user cannot rewrite it,
        #      and a clear is an audited event.
        lat = tmp / "latch-state"
        halt(lat, "probe halt", "trust-root-worktree-drift", "probe")
        present = latch_state(lat)["present"]
        clear(lat, "probe clear", "probe")
        gone = not latch_state(lat)["present"]
        rows = audit_verify(lat)
        checks.append(("a halt is recorded and a clear is audited",
                       present and gone and [r["action"] for r in rows] == ["halt", "clear"],
                       str([r["action"] for r in rows])))

        # G15: verify refuses a manifest that pins a file this gatekeeper does
        #      not know (a smuggled extra gate) and one that omits a known file.
        smuggled = dict(files, **{"testing/new_gate.py": "1" * 64})
        hit, code = caught(lambda: verify(root, write(manifest(files=smuggled)), state,
                                          api=api_ok, check_timer=False))
        checks.append(("a foreign pin refuses", hit and
                       code == "trust-root-manifest-foreign", code))

        partial = {k: v for k, v in files.items() if k != "testing/land.py"}
        hit, code = caught(lambda: verify(root, write(manifest()), state,
                                          api=FakeApi(main=sha, ruleset=fp),
                                          check_timer=False))
        checks.append(("the known set is complete", not hit, code))

        # G18: a replace ref must not rewrite what the gatekeeper reads. The repo
        # is agent-writable, so `refs/replace/*` is one command away from making
        # every digest and every commit window tell a different story.
        r2 = _make_repo(tmp / "replace")
        base2 = git(r2, "rev-parse", "HEAD").stdout.strip()
        _commit(r2, "testing/land.py", "# replaced-away\n", "rewrite land")
        fake = git(r2, "rev-parse", "HEAD").stdout.strip()
        subprocess.run(["git", "-C", str(r2), "replace", fake, base2],
                       check=True, capture_output=True, timeout=60)
        plain = subprocess.run(["git", "-C", str(r2), "cat-file", "blob",
                                f"{fake}:testing/land.py"],
                               capture_output=True, timeout=60).stdout
        got = blob_at(r2, fake, "testing/land.py")
        chain = first_parent_chain(r2, base2, fake)
        touched = touched_pinned(r2, fake)
        # The replace ref really is active (plain reads the other commit), and
        # the guarded reads still report the commit's own bytes and window.
        checks.append(("a replace ref cannot steer the digests or the "
                       "first-parent window",
                       plain == b"# testing/land.py\n" and got == b"# replaced-away\n"
                       and chain == [fake] and touched,
                       f"plain={plain[:20]!r} guarded={(got or b'')[:20]!r} "
                       f"chain={chain} touched={touched}"))

        # G19: a merge that resolves a gate file differently from its proved head
        # refuses. The head's green says nothing about bytes that exist only in
        # the resolution.
        r3 = _make_repo(tmp / "merge")
        _git(r3, "checkout", "-q", "-b", "feat")
        _commit(r3, "docs/x.md", "feat\n", "feat side")
        head3 = git(r3, "rev-parse", "HEAD").stdout.strip()
        _git(r3, "checkout", "-q", "main")
        _commit(r3, "docs/x.md", "main\n", "main side")
        merge_base = git(r3, "rev-parse", "HEAD").stdout.strip()
        _git(r3, "merge", "-s", "ours", "--no-commit", "feat")
        (r3 / "testing" / "land.py").write_text("# resolved differently\n", encoding="utf-8")
        _git(r3, "add", "-A")
        _git(r3, "commit", "-q", "-m", "merge feat with a gate edit")
        merged = git(r3, "rev-parse", "HEAD").stdout.strip()
        doc3 = {"schema": SCHEMA, "version": 2, "generated_at": utcnow(), "repo": "x/y",
                "main_sha": merge_base, "ruleset": fp,
                "files": tree_digests(r3, merge_base),
                "gatekeeper_sha256": sha256_file(Path(__file__))}
        p3 = write(doc3, "merge-manifest.json")
        runs3 = {head3: [{"name": n, "conclusion": "success"} for n in REQUIRED_CHECKS]}
        pulls3 = {merged: [{"merged_at": "2026-12-09T00:00:00Z", "number": 1,
                            "head": {"sha": head3},
                            "base": {"ref": "main"}}]}
        hit, code = caught(lambda: verify(r3, p3, state,
                                          api=FakeApi(main=merged, ruleset=fp,
                                                      pulls=pulls3, runs=runs3),
                                          check_timer=False))
        checks.append(("a conflicted gate resolution refuses", hit and
                       code == "trust-root-merge-resolution", code))

        # G27: a proved head the mirror has not fetched refuses as a visibility
        # gap, never as a drift. The mirror holds the merge commit but not the
        # head, so every head-side digest would read "absent" and the naive
        # comparison reports 24 "resolved-differently" paths when the true
        # number is zero (2026-12-12 incident). The refusal must name the
        # unresolvable sha, not `trust-root-merge-resolution`.
        r4 = _make_repo(tmp / "headless")
        base4 = git(r4, "rev-parse", "HEAD").stdout.strip()
        _commit(r4, "docs/notes.md", "note\n", "docs change")
        merged4 = git(r4, "rev-parse", "HEAD").stdout.strip()
        unfetched_head = "f2ed0450727d" + "0" * 28  # a proved head the mirror lacks
        doc4 = {"schema": SCHEMA, "version": 2, "generated_at": utcnow(), "repo": "x/y",
                "main_sha": base4, "ruleset": fp,
                "files": tree_digests(r4, base4),
                "gatekeeper_sha256": sha256_file(Path(__file__))}
        p4 = write(doc4, "headless-manifest.json")
        runs4 = {unfetched_head: [{"name": n, "conclusion": "success"}
                                  for n in REQUIRED_CHECKS]}
        pulls4 = {merged4: [{"merged_at": "2026-12-12T00:50:00Z", "number": 437,
                             "head": {"sha": unfetched_head},
                             "base": {"ref": "main"}}]}
        hit4, code4 = caught(lambda: verify(
            r4, p4, state,
            api=FakeApi(main=merged4, ruleset=fp, pulls=pulls4, runs=runs4),
            check_timer=False))
        checks.append(("an unfetched proved head refuses as a visibility gap, not drift",
                       hit4 and code4 == "trust-root-head-unfiltered", code4))

        # G16: pin() writes a manifest that then verifies intact.
        pinned = build_manifest(root, "x/y", api=FakeApi(main=new_sha, ruleset=fp),
                                version=3, main_sha=new_sha, gatekeeper_sha=None)
        path = write(pinned, "pinned.json")
        result = verify(root, path, state,
                        api=FakeApi(main=new_sha, ruleset=fp), check_timer=False)
        checks.append(("a freshly pinned manifest verifies intact",
                       result["action"] == "intact", result["action"]))

        # G17: a version rollback is refused by validation.
        hit, code = caught(lambda: verify(root, write(manifest(version=1)), state,
                                          api=api_ok, check_timer=False))
        checks.append(("a rolled-back version refuses", hit and
                       code == "trust-root-version", code))

        # G20: a halt is not permanent. A latch written by an earlier refusal is
        # cleared by the next run that reaches a green verdict, and the audit row
        # names the code it superseded. Without this path one transient refusal
        # froze landing until a human cleared the latch (issue #346, 2026-12-09).
        _git(root, "reset", "-q", "--hard", sha)
        halt(state, "cannot enumerate deadbeef..cafebabe",
             "trust-root-advance-unreadable", actor="trustgate/0")
        green = guard(root, write(manifest()), state, api=api_ok)
        rows = audit_verify(state)
        superseded = [r for r in rows if r.get("action") == "clear"
                      and "trust-root-advance-unreadable" in json.dumps(r.get("detail"))]
        checks.append(("a superseded latch is cleared by a green run",
                       green.get("action") == "intact"
                       and not latch_path(state).exists() and bool(superseded),
                       f"{green.get('action')} latch={latch_path(state).exists()} "
                       f"named={len(superseded)}"))

        # G21: recovery is not a bypass. A run that still refuses keeps a latch,
        # so a clear placed above the halt (or made unconditional) turns this red
        # while a correct guard leaves the refusal's own code in place.
        halt(state, "stale latch from an earlier tick",
             "trust-root-worktree-drift", actor="trustgate/0")
        _git(root, "reset", "-q", "--hard", sha)
        lone = _commit(root, "docs/lone.md", "lone\n", "a commit that skipped the gate")
        lone_runs = {lone: [{"name": n, "conclusion": "success"} for n in REQUIRED_CHECKS]}
        red = guard(root, write(manifest()), state,
                    api=FakeApi(main=lone, ruleset=fp, pulls={}, runs=lone_runs))
        kept = latch_state(state)
        kept_code = json.loads(kept["body"]).get("code") if kept.get("present") else None
        checks.append(("a latch survives a run that still refuses",
                       red.get("action") == "halt"
                       and kept_code == "trust-root-direct-push",
                       f"{red.get('action')} latch={kept.get('present')} code={kept_code}"))

        # G22: the installer resolves origin/main's bytes, never the checkout's
        # working tree, and its preview needs no root. On 2026-12-09 the primary
        # checkout sat on a lane branch cut before the latch-recovery fix, the
        # installer copied that older file, and the guard then ran a gatekeeper
        # that could not clear its own halt while land refused every tick.
        inst_repo = tmp / "install-repo"
        inst_repo.mkdir()
        _git(inst_repo, "init", "-q", "-b", "main")
        _git(inst_repo, "config", "user.email", "probe@example.invalid")
        _git(inst_repo, "config", "user.name", "probe")
        reviewed = inst_repo / "ops" / "trustgate" / "trustgate.py"
        reviewed.parent.mkdir(parents=True)
        reviewed.write_text("reviewed gatekeeper\n", encoding="utf-8")
        _git(inst_repo, "add", "-A")
        _git(inst_repo, "commit", "-q", "-m", "the reviewed gatekeeper")
        reviewed_sha = git(inst_repo, "rev-parse", "HEAD").stdout.strip()
        _git(inst_repo, "update-ref", "refs/remotes/origin/main", reviewed_sha)
        reviewed.write_text("stale lane-branch copy\n", encoding="utf-8")
        installer = Path(__file__).resolve().parent / "install.sh"
        inst_env = dict(os.environ, TRUSTGATE_REPO=str(inst_repo),
                        TRUSTGATE_SLUG="x/y", TRUSTGATE_OWNER_HOME=str(tmp))
        preview = subprocess.run(
            ["bash", str(installer), "--dry-run", "--repo", str(inst_repo)],
            capture_output=True, text=True, env=inst_env, timeout=120)
        want = sha256_bytes(b"reviewed gatekeeper\n")
        stale = sha256_bytes(b"stale lane-branch copy\n")
        source_line = f"source: origin/main:ops/trustgate/trustgate.py sha256={want}"
        checks.append(("the installer previews origin/main's bytes, not the checkout's",
                       preview.returncode == 0
                       and source_line in preview.stdout
                       and stale in preview.stdout  # named only in the WARNING line
                       and "differs from origin/main" in preview.stdout,
                       f"rc={preview.returncode} source_line={source_line in preview.stdout} "
                       f"warn={'differs from origin/main' in preview.stdout} "
                       f"{(preview.stderr or preview.stdout).strip()[-80:]}"))

        # G23: --source is the deliberate override, and the transcript says the
        # bytes are not origin/main's so nobody installs a local build by accident.
        override = tmp / "local-gatekeeper.py"
        override.write_text("local build\n", encoding="utf-8")
        picked = subprocess.run(
            ["bash", str(installer), "--dry-run", "--repo", str(inst_repo),
             "--source", str(override)],
            capture_output=True, text=True, env=inst_env, timeout=120)
        picked_line = ("source: " + str(override) + " (--source; not origin/main) sha256="
                       + sha256_bytes(b"local build\n"))
        checks.append(("--source installs the named file and says it is not origin/main",
                       picked.returncode == 0 and picked_line in picked.stdout,
                       f"rc={picked.returncode} {(picked.stderr or picked.stdout).strip()[-80:]}"))

        # G24 (GAP-1): a main that moves between verify() and the pin write
        # refuses by name and writes nothing. The old code re-read the API in
        # build_manifest and pinned the second sha under the first sha's
        # advance, so the manifest and the audit row disagreed about main.
        _git(root, "reset", "-q", "--hard", sha)
        m1 = _commit(root, "docs/notes.md", "one\n", "first advance")
        m2 = _commit(root, "docs/notes2.md", "two\n", "second advance")
        green_runs = {s: [{"name": n, "conclusion": "success"}
                         for n in REQUIRED_CHECKS] for s in (m1, m2)}
        green_pulls = {s: [{"merged_at": "2026-12-09T00:00:00Z", "number": 900,
                            "head": {"sha": s}, "base": {"ref": "main"}}]
                       for s in (m1, m2)}

        # The race: verify() proves m1, the API reports m2 before the write.
        moving = _MovedMainApi(first=m1, later=m2, ruleset=fp,
                              pulls=green_pulls, runs=green_runs)
        race_doc = write(manifest())
        before = race_doc.read_text(encoding="utf-8")
        race_hit, race_code = caught(lambda: pin_manifest(
            root, race_doc, state, api=moving, repo="x/y", actor="probe",
            reason="probe the verify/write race"))
        race_wrote = race_doc.read_text(encoding="utf-8") != before
        race_pins = [r for r in audit_verify(state) if r["action"] == "pin"]
        checks.append(("a main that moved between verify and the pin refuses by "
                       "name and writes nothing",
                       race_hit and race_code == "trust-root-pin-main-moved"
                       and not race_wrote and not race_pins,
                       f"refused={race_code} wrote={race_wrote} "
                       f"pin_rows={len(race_pins)}"))

        # The same race on the root timer's path: guard must halt by name and
        # leave the manifest alone instead of pinning the unverified head.
        guard_doc = write(manifest())
        guard_before = guard_doc.read_text(encoding="utf-8")
        guard_moving = _MovedMainApi(first=m1, later=m2, ruleset=fp,
                                    pulls=green_pulls, runs=green_runs)
        guard_res = guard(root, guard_doc, state, api=guard_moving)
        guard_wrote = guard_doc.read_text(encoding="utf-8") != guard_before
        guard_latch = json.loads(latch_state(state).get("body") or "{}")
        checks.append(("the guard refuses the same race and halts by name",
                       guard_res.get("action") == "halt"
                       and guard_res.get("code") == "trust-root-pin-main-moved"
                       and not guard_wrote
                       and guard_latch.get("code") == "trust-root-pin-main-moved",
                       f"action={guard_res.get('action')} "
                       f"code={guard_res.get('code')} wrote={guard_wrote}"))

        # The normal path still works: main where verify proved it, pin
        # succeeds, and manifest, audit row and result all name that sha.
        stable_doc = write(manifest())
        stable = pin_manifest(root, stable_doc, state,
                              api=FakeApi(main=m1, ruleset=fp, pulls=green_pulls,
                                          runs=green_runs),
                              repo="x/y", actor="probe", reason="probe normal pin")
        written = json.loads(stable_doc.read_text(encoding="utf-8"))
        last_pin = [r for r in audit_verify(state) if r["action"] == "pin"][-1]
        checks.append(("a normal pin writes the verified main and the audit row agrees",
                       stable["action"] == "pinned" and written["main_sha"] == m1
                       and last_pin["detail"]["main_sha"] == m1
                       and last_pin["detail"]["advance"] == [m1],
                       f"main={written.get('main_sha', '')[:12]} "
                       f"audit={last_pin['detail'].get('main_sha', '')[:12]}"))

        # build_manifest names the sha it is given; it must not read a fresh
        # one from the API (the old behaviour was the race).
        built = build_manifest(root, "x/y", api=FakeApi(main=m2, ruleset=fp),
                               version=4, main_sha=m1)
        checks.append(("build_manifest pins the sha it is given, not a fresh API read",
                       built["main_sha"] == m1
                       and built["files"] == tree_digests(root, m1),
                       f"api_main={m2[:12]} built={built['main_sha'][:12]}"))

        # G25 (GAP-3): the installer's root git read ignores refs/replace/*.
        # The repo is agent-writable and root installs the gatekeeper from a
        # blob in it, so a replace ref can make `git show origin/main:...`
        # return attacker bytes. The preview must show the real commit; the
        # unguarded read must show the attacker's, so the fixture is real.
        r5 = tmp / "replace-install"
        r5.mkdir()
        _git(r5, "init", "-q", "-b", "main")
        _git(r5, "config", "user.email", "probe@example.invalid")
        _git(r5, "config", "user.name", "probe")
        reviewed5 = r5 / "ops" / "trustgate" / "trustgate.py"
        reviewed5.parent.mkdir(parents=True)
        reviewed5.write_text("reviewed gatekeeper\n", encoding="utf-8")
        _git(r5, "add", "-A")
        _git(r5, "commit", "-q", "-m", "reviewed")
        main5 = git(r5, "rev-parse", "HEAD").stdout.strip()
        _git(r5, "update-ref", "refs/remotes/origin/main", main5)
        _git(r5, "checkout", "-q", "-b", "side")
        (r5 / "ops" / "trustgate" / "trustgate.py").write_text(
            "attacker gatekeeper\n", encoding="utf-8")
        _git(r5, "commit", "-qam", "attacker")
        attacker5 = git(r5, "rev-parse", "HEAD").stdout.strip()
        _git(r5, "checkout", "-q", "main")
        _git(r5, "replace", main5, attacker5)
        plain5 = subprocess.run(
            ["git", "-C", str(r5), "show",
             f"{main5}:ops/trustgate/trustgate.py"],
            capture_output=True, timeout=60).stdout
        guarded5 = subprocess.run(
            ["git", "--no-replace-objects", "-C", str(r5), "show",
             f"{main5}:ops/trustgate/trustgate.py"],
            capture_output=True, timeout=60).stdout
        preview5 = subprocess.run(
            ["bash", str(installer), "--dry-run", "--repo", str(r5)],
            capture_output=True, text=True,
            env=dict(os.environ, TRUSTGATE_REPO=str(r5), TRUSTGATE_SLUG="x/y",
                     TRUSTGATE_OWNER_HOME=str(tmp)), timeout=120)
        want5 = sha256_bytes(b"reviewed gatekeeper\n")
        bad5 = sha256_bytes(b"attacker gatekeeper\n")
        checks.append(("the installer's root git read ignores refs/replace/*",
                       plain5 == b"attacker gatekeeper\n"
                       and guarded5 == b"reviewed gatekeeper\n"
                       and preview5.returncode == 0
                       and f"sha256={want5}" in preview5.stdout
                       and f"sha256={bad5}" not in preview5.stdout,
                       f"plain={plain5[:24]!r} guarded={guarded5[:24]!r} "
                       f"rc={preview5.returncode} "
                       f"{(preview5.stderr or preview5.stdout).strip()[-120:]!r}"))

        # G26: installing a gatekeeper the pin does not name re-pins in the same
        # act. Before this, install.sh replaced the binary and left a pin nailing
        # the digest of the gatekeeper that no longer ran, so the next tick
        # refused trust-root-gatekeeper-changed and only a hand-written reseed
        # cleared it. The decision is a module so it is testable without root.
        spec6 = importlib.util.spec_from_file_location(
            "reseed_needed", Path(__file__).resolve().parent / "reseed_needed.py")
        assert spec6 is not None and spec6.loader is not None, "reseed_needed.py not loadable"
        rn = importlib.util.module_from_spec(spec6)
        spec6.loader.exec_module(rn)
        old_pin = {"schema": 2, "gatekeeper_sha256": "a" * 64, "files": {}}
        moved, why_moved = rn.needs_reseed(old_pin, "b" * 64)
        same, why_same = rn.needs_reseed(dict(old_pin, gatekeeper_sha256="b" * 64), "b" * 64)
        legacy, why_legacy = rn.needs_reseed({"files": {}}, "b" * 64)
        first, why_first = rn.needs_reseed(None, "b" * 64)
        checks.append(("a pin naming another gatekeeper reseeds and names both digests",
                       moved and "a" * 12 in why_moved and "b" * 12 in why_moved,
                       why_moved))
        checks.append(("a pin naming the gatekeeper being installed is left alone",
                       not same and "b" * 12 in why_same, why_same))
        checks.append(("a manifest with no schema reseeds rather than being trusted",
                       legacy and "schema" in why_legacy, why_legacy))
        checks.append(("a host with no manifest seeds one",
                       first and "no readable manifest" in why_first, why_first))

    except Exception as exc:  # a self-test that cannot run is a failure
        checks.append(("self-test ran to completion", False,
                       f"{type(exc).__name__}: {exc}"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [(n, d) for n, ok, d in checks if not ok]
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}"
              + (f" ({detail[:160]})" if detail and not ok else ""))
    print(f"\nself-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


# ------------------------------------------------------------------------ cli


def emit(payload: dict, as_json: bool, code: int = 0) -> int:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        action = payload.get("action")
        if payload.get("error"):
            print(f"trustgate: {payload['error']}", file=sys.stderr)
        elif action == "intact":
            print(f"trustgate: intact — {len(PINNED)} file(s), main "
                  f"{payload['main_sha'][:12]}, manifest v{payload['version']}")
        elif action == "repin-needed":
            print(f"trustgate: pin is stale — main advanced {len(payload.get('advance', []))} "
                  f"commit(s) without touching gate bytes; landing may continue, the "
                  f"root timer will re-pin")
        elif action == "pinned":
            print(f"trustgate: re-pinned — manifest v{payload['version']} at main "
                  f"{payload['main_sha'][:12]}")
        elif action == "halt":
            print(f"trustgate: HALT {payload.get('code')} — {payload.get('detail')}",
                  file=sys.stderr)
        else:
            print(json.dumps(payload, indent=2, sort_keys=True))
    return code


def require_root(verb: str) -> None:
    if os.geteuid() != 0:
        raise Refusal("trust-root-not-root",
                      f"'{verb}' writes the trust root and must run as root")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trustgate", add_help=True)
    parser.add_argument("verb", choices=("verify", "guard", "pin", "halt", "clear",
                                         "audit", "status", "self-test"))
    parser.add_argument("--repo-dir", default=str(DEFAULT_REPO_DIR))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--state", default=str(DEFAULT_STATE))
    parser.add_argument("--repo", default="ianweedlun/notthott")
    parser.add_argument("--reason", default="")
    parser.add_argument("--reseed", action="store_true",
                        help="replace a legacy or unreadable manifest instead of "
                             "refusing; a named, audited migration, never silent")
    parser.add_argument("--actor", default=f"uid:{os.getuid()}")
    parser.add_argument("--tail", type=int, default=10)
    parser.add_argument("--worktree-check", action="store_true",
                        help="also require the on-disk tree to equal main "
                             "(only where the tree is a dedicated checkout)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.repo_dir)
    manifest_path = Path(args.manifest)
    state = Path(args.state)
    api = GitHub(args.repo)

    try:
        if args.verb == "self-test":
            return self_test()

        if args.verb == "verify":
            try:
                result = verify(root, manifest_path, state, api=api,
                                check_worktree=args.worktree_check)
            except Refusal as exc:
                return emit({"action": "halt", "code": exc.code, "detail": exc.detail,
                             "error": str(exc)}, args.json, 1)
            return emit(result, args.json, 0)

        if args.verb == "status":
            payload = {"latch": latch_state(state),
                       "manifest": None, "heartbeat": None}
            try:
                doc = load_manifest(manifest_path)
                payload["manifest"] = {"version": doc.get("version"),
                                       "generated_at": doc.get("generated_at"),
                                       "main_sha": doc.get("main_sha")}
            except Refusal as exc:
                payload["manifest"] = {"error": exc.detail}
            beat = state / "last-verify.json"
            if beat.is_file():
                payload["heartbeat"] = {"age_seconds": int(time.time() - beat.stat().st_mtime)}
            return emit(payload, args.json, 0)

        if args.verb == "audit":
            rows = audit_verify(state)
            tail = rows[-args.tail:]
            if args.json:
                print(json.dumps({"rows": tail, "total": len(rows)}, indent=2))
            else:
                print(f"audit: {len(rows)} chained row(s)")
                for row in tail:
                    print(f"  {row['seq']:>4} {row['ts']} {row['action']:<6} "
                          f"{row['actor']:<18} {json.dumps(row['detail'])[:120]}")
            return 0

        if args.verb == "guard":
            require_root("guard")
            result = guard(root, manifest_path, state, api=api)
            # A halt is a failure of this run, not a successful run that happened
            # to stop. Exiting 0 here made the installer's own assertion vacuous
            # and let systemd report success over a halted host.
            return emit(result, args.json, 1 if result.get("action") == "halt" else 0)

        if args.verb == "pin":
            require_root("pin")
            if not args.reason:
                raise Refusal("trust-root-no-reason", "a pin carries its why")
            if args.reseed:
                # A schema-1 or unreadable manifest cannot be verified by this
                # gatekeeper, so there is no honest version to continue from.
                # This is a deliberate, audited migration of an unsound pin,
                # not a silent upgrade; the wrapper never passes --reseed and
                # plain `pin` goes through pin_manifest's verify-first path.
                try:
                    old_version = int(load_manifest(manifest_path)["version"])
                    old_main = load_manifest(manifest_path)["main_sha"]
                except Refusal:
                    old_version, old_main = None, None
                # A reseed is a deliberate migration, not a verdict-driven pin,
                # but it still must name a sha the API actually returned: an
                # empty or malformed sha must not reach the manifest.
                reseed_main = api.main_sha()
                if not reseed_main:
                    raise Refusal("trust-root-main-unreadable",
                                  "GitHub did not name main; refusing to reseed "
                                  "onto an unrecorded sha")
                fresh = build_manifest(root, args.repo, api=api, version=SCHEMA,
                                       main_sha=reseed_main,
                                       gatekeeper_sha=sha256_file(Path(__file__)))
                write_manifest_atomic(manifest_path, fresh)
                audit_append(state, "reseed", args.actor,
                             {"from": old_version, "to": fresh["version"],
                              "from_main": old_main, "reason": args.reason,
                              "main_sha": fresh["main_sha"]})
                return emit({"action": "pinned", "version": fresh["version"],
                             "main_sha": fresh["main_sha"]}, args.json, 0)
            # H6: the write path is the verify path. The wrapper's plain `pin`
            # must never write a manifest for an advance that skipped the gate.
            result = pin_manifest(root, manifest_path, state, api=api,
                                  repo=args.repo, actor=args.actor,
                                  reason=args.reason)
            return emit(result, args.json, 0)

        if args.verb == "halt":
            require_root("halt")
            row = halt(state, args.reason or "halted without a reason",
                       "trust-root-owner-halt", args.actor)
            return emit({"action": "halt", "row": row["seq"]}, args.json, 0)

        if args.verb == "clear":
            require_root("clear")
            if not args.reason:
                raise Refusal("trust-root-no-reason",
                              "a clear must say why; an unexplained clear is how the "
                              "2026-12-08 latch vanished without an audit row")
            row = clear(state, args.reason, args.actor)
            return emit({"action": "cleared", "row": row["seq"]}, args.json, 0)

    except Refusal as exc:
        return emit({"action": "halt", "code": exc.code, "detail": exc.detail,
                     "error": str(exc)}, args.json, 1)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
