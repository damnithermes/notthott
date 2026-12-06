#!/usr/bin/env python3
"""vendor_gate.py — third-party code this project ships stays pinned, licensed and counted.

The scope is **the bytes we hand to someone else**: the copies under `vendor/`
and the addon fork that ships as a release artefact. A third-party file the tree
merely holds — the Pico CSS copy in `lab/chat/mockups/` — is an internal
experiment that is never served, so it is not redistributed and not this gate's
business. `vendor/README.md` states the rule; `vendor/MANIFEST.json` records the
roots it is checked over, so the sentence and the walk cannot drift apart.

This gate is the other half of the rule `site_gates.py` enforces. That one says
which imports the site may write; this one says which copies it may carry. The
pair replaces "stdlib only" with "nothing installed": a dependency may live in
`vendor/`, but only as a copy that names its version, its licence and its
upstream, and whose bytes are hashed here.

What this refuses:

  scope-recorded   the manifest names the roots the gate walks, and every claimed
                   file lives under one of them — a scope that shrank is a red,
                   not a quieter walk
  manifest-parses  vendor/MANIFEST.json exists with an entries list
  covered          every *tracked* file under a scope root is claimed by exactly
                   one entry. The list comes from git's index, not from walking
                   the disk: a build artefact git ignores (`dist/*.zip`) is
                   input produced here, not third-party bytes carried in the
                   tree, so it is a named skip — `ignored build artefact, not
                   carried: <path>`, exit 0. An untracked file git does *not*
                   ignore is red too: it is either a vendor file somebody
                   forgot to manifest or litter that belongs in .gitignore
  hash-matches     every claimed file exists and hashes to the recorded sha256
  named            every entry names a version, a licence and an upstream URL
  licence-allowed  the licence is one an AGPL project can carry in-tree
  version-read     an entry's `version_file` carries the version it records
  fork-base        an entry with an `upstream_base` names a repo, a tag and a
                   commit, and the gate prints how many of its files differ from
                   that base. `base unrecorded` is the defect this refuses: a
                   fork with no recorded base cannot answer "what version is this"
  clone-pinned     a recorded clone present on disk has `HEAD` equal to its
                   recorded commit. An absent clone is a named skip with the
                   recorded sha printed, exit 0 — a clean checkout has no 13 GB
                   of upstream in it, and that is the normal case for CI

Run by hand after adding anything to a scope root; CI runs it with the rest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ALLOWED = {
    "MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib", "Apache-2.0",
    "MPL-2.0", "LGPL-2.1", "LGPL-3.0", "GPL-2.0", "GPL-3.0", "AGPL-3.0",
}
# The registry describes itself; those two files are not third-party bytes.
SKIP = {"vendor/README.md", "vendor/MANIFEST.json"}
# The two roots this project reads from a local install and never redistributes
# (ATTRIBUTION.md). The rule is about what git *carries*, so it is checked
# against the index: a checkout with a local export on disk is the normal case.
GAME_DATA = (
    ("wow-sync/databases/polestar/data/sources/client-tables", ".csv"),
    ("wow-sync/databases/polestar/data/forever", ".json"),
)
# The origin registry: which art classes the site may serve, and what each one
# must carry. `client` bytes are Blizzard's, displayed and never tracked;
# `generated` is a build artefact and may not sit where the site serves from.
ORIGINS = "wow-site/data/asset-origins.json"
ORIGIN_CLASSES = ("client", "generated")
SHA = re.compile(r"^[0-9a-f]{40}$")
# The addon's TOC is its manifest; `## Version: 0.25.0` is the shipped version.
VERSION_LINE = re.compile(r"^##\s*Version:\s*(\S+)\s*$", re.M)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_head(path: Path) -> str | None:
    """The commit a checkout is on, or None when it is not a git checkout."""
    try:
        done = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    head = done.stdout.strip()
    if done.returncode != 0 or not SHA.match(head):
        return None
    return head


def _git_paths(root: Path, *args: str) -> set[str] | None:
    """Paths git reports, relative to `root`, or None when git cannot answer.

    `root` is a checkout for every run that matters — the gate is run by hand
    after adding a vendor file and by CI afterwards — so the index is the honest
    source for "is this file carried?". A root that is not a git checkout (the
    self-test's planted trees before `git init`, a tarball export) gets None and
    the gate falls back to treating every unclaimed file as a red.
    """
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", *args],
            capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return {raw.decode("utf-8", "surrogateescape")
            for raw in done.stdout.split(b"\0") if raw}


def _git_ignored(root: Path, relative: str) -> bool | None:
    """Whether the tree's rules would ignore `relative`. None when git cannot say."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", "--no-index", relative],
            capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode == 0:
        return True
    if done.returncode == 1:
        return False
    return None


def check_origins(root: Path, carried: set[str] | None,
                  problems: list[str], notes: list[str]) -> None:
    """The `client` and `generated` classes, checked where they are declared.

    Four refusals, each named: client art tracked in the index, a client cache
    the tree's `.gitignore` stopped covering, a client row missing its build id
    or its attribution, and a `generated` artefact sitting under a served root.
    The registry is the only place an asset says which class it is; a gate that
    sniffed file types would decide that for the tree, and would be wrong the
    first time somebody served a PNG they authored.
    """
    path = root / ORIGINS
    if not path.is_file():
        problems.append(
            f"origins-recorded: no {ORIGINS}; the client and generated asset "
            f"classes have no registry to check")
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        problems.append(f"origins-recorded: {exc}")
        return
    if not isinstance(data, dict):
        problems.append(f"origins-recorded: {ORIGINS} is not an object")
        return
    served = [str(item).strip().strip("/") + "/"
              for item in data.get("served_roots") or [] if str(item).strip()]
    if not served:
        problems.append("origins-recorded: the registry names no served root, so a "
                        "generated artefact has nowhere to be refused")
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        problems.append("origins-recorded: the registry holds no rows")
        return

    for index, row in enumerate(rows):
        row = row if isinstance(row, dict) else {}
        label = str(row.get("name") or f"row {index}").strip()
        origin = str(row.get("origin") or "").strip()
        if origin not in ORIGIN_CLASSES:
            problems.append(
                f"origin-invalid: {label} origin is {origin!r}; the registry "
                f"classes here are {', '.join(ORIGIN_CLASSES)}")
            continue
        if origin == "generated":
            target = str(row.get("path") or row.get("root") or "").strip().strip("/")
            if not target:
                problems.append(f"generated-unpath: {label} names no path")
                continue
            hits = [root_rel for root_rel in served
                    if target.startswith(root_rel) or f"{target}/" == root_rel]
            if hits:
                problems.append(
                    f"generated-in-served-path: {target} is origin=generated and "
                    f"sits under a served root ({hits[0]}); a build artefact may "
                    f"not be served")
            else:
                notes.append(f"{label}: generated artefact at {target}, outside "
                             f"every served root")
            continue

        for field, code, why in (
            ("attribution", "client-unattributed", "the sentence naming its terms"),
            ("build", "client-unpinned", "the build id the art was drawn from"),
            ("producer", "client-unproduced", "the command that draws it"),
            ("served", "client-unserved", "the route prefix it is served on"),
        ):
            if not str(row.get(field) or "").strip():
                problems.append(f"{code}: {label} has no {field} — {why}")
        relative = str(row.get("root") or "").strip().strip("/")
        if not relative:
            problems.append(f"client-unrooted: {label} names no cache root")
            continue
        tracked = sorted(item for item in (carried or set())
                         if item.startswith(relative + "/"))
        if tracked:
            problems.append(
                f"client-art-tracked: {len(tracked)} client art file(s) under "
                f"{relative}/ are in the index ({tracked[0]}); Blizzard's bytes "
                f"are displayed, never committed")
        ignored = _git_ignored(root, relative + "/probe.webp")
        if ignored is True:
            notes.append(f"{label}: {relative}/ is gitignored and carries "
                         f"{len(tracked)} tracked file(s)")
        elif ignored is False:
            problems.append(
                f"client-uncovered: {relative}/ is not matched by .gitignore; a "
                f"client byte under it could become tracked")
        else:
            notes.append(f"{label}: git could not answer whether {relative}/ is "
                         f"ignored; a checkout is where that means anything")


def _read_version(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    match = VERSION_LINE.search(path.read_text(encoding="utf-8", errors="replace"))
    return match.group(1) if match else None


def check(root: Path) -> tuple[list[str], list[str]]:
    """Every problem with the vendor tree and the pins, plus what it checked.

    Returns (problems, notes). Problems mean exit 1; notes are the evidence a
    green run is supposed to print — the divergence of a fork, the sha a clone
    is at, or the named reason a clone could not be verified.
    """
    manifest_path = root / "vendor" / "MANIFEST.json"
    if not manifest_path.is_file():
        return (["manifest-parses: no vendor/MANIFEST.json"], [])
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return ([f"manifest-parses: {exc}"], [])

    entries = manifest.get("entries")
    if not isinstance(entries, list):
        return (["manifest-parses: no entries list"], [])

    problems: list[str] = []
    notes: list[str] = []

    # Game data is not third-party *source* — it is not ours to carry at all.
    # The check reads git's index, the same source the covered walk trusts: a
    # 14.7 MB export on an operator's disk is a local install, not a regression.
    carried = _git_paths(root)
    if carried is None:
        notes.append(
            "git-unavailable: the game-data rule could not read the index; "
            "a checkout is where it means anything")
    else:
        for relative, suffix in GAME_DATA:
            hits = sorted(path for path in carried
                          if path.startswith(relative + "/") and path.endswith(suffix))
            if hits:
                problems.append(
                    f"not-redistributed: {len(hits)} tracked game-data file(s) under "
                    f"{relative}/ ({hits[0]}); the repository does not redistribute "
                    f"game data; see ATTRIBUTION.md")

    # The asset classes: client art displayed from a gitignored cache, and build
    # artefacts kept out of every served path. Same rule, its own registry.
    check_origins(root, carried, problems, notes)

    scope = manifest.get("scope")
    if not isinstance(scope, list) or not [s for s in scope if str(s).strip()]:
        problems.append("scope-recorded: the manifest names no scope roots; the "
                        "walk would cover nothing")
        scope = []
    scope = [str(s).strip().strip("/") for s in scope if str(s).strip()]
    for scoped in scope:
        if not (root / scoped).is_dir():
            problems.append(f"scope-recorded: {scoped} is not a directory")

    claimed: dict[str, str] = {}
    for index, entry in enumerate(entries):
        label = entry.get("name") or f"entry {index}"
        for field in ("name", "version", "licence", "upstream"):
            if not str(entry.get(field) or "").strip():
                problems.append(f"named: {label} has no {field}")
        licence = str(entry.get("licence") or "").strip()
        if licence and licence not in ALLOWED:
            problems.append(f"licence-allowed: {label} is {licence}")

        files = entry.get("files") or []
        for item in files:
            rel = str(item.get("path") or "")
            if not rel:
                problems.append(f"covered: {label} lists a file with no path")
                continue
            if rel in claimed:
                problems.append(f"covered: {rel} claimed by {claimed[rel]} and {label}")
            claimed[rel] = label
            target = root / rel
            if not target.is_file():
                problems.append(f"hash-matches: {rel} does not exist")
                continue
            actual = _sha256(target)
            if actual != item.get("sha256"):
                problems.append(f"hash-matches: {rel} is {actual[:12]}, manifest says "
                                f"{str(item.get('sha256'))[:12]}")

        version_file = str(entry.get("version_file") or "").strip()
        live_version = None
        if version_file:
            live_version = _read_version(root, version_file)
            if live_version is None:
                problems.append(
                    f"version-read: {label} version_file {version_file} has no "
                    f"'## Version:' line to read")
            elif entry.get("version") and live_version != str(entry["version"]).strip():
                problems.append(
                    f"version-read: {label} records {entry['version']}, "
                    f"{version_file} says {live_version}")

        base = entry.get("upstream_base")
        display = entry.get("label") or label
        if not isinstance(base, dict):
            if entry.get("fork"):
                problems.append(
                    f"fork-base: {display} upstream base unrecorded; record "
                    f"repo, tag and commit or the fork cannot say what version "
                    f"it came from")
            elif base is not None:
                problems.append(
                    f"fork-base: {display} upstream_base is not an object")
        else:
            tag = str(base.get("tag") or "").strip()
            commit = str(base.get("commit") or "").strip()
            repo = str(base.get("repo") or "").strip()
            if not (tag and repo and SHA.match(commit)):
                problems.append(
                    f"fork-base: {display} upstream base unrecorded; record "
                    f"repo, tag and commit or the fork cannot say what version "
                    f"it came from")
            else:
                changed = [f for f in files
                           if f.get("base_sha256") and f.get("base_sha256") != f.get("sha256")]
                added = [f for f in files if not f.get("base_sha256")]
                version = live_version or str(entry.get("version") or "?").strip()
                notes.append(
                    f"{display}: upstream base {tag} ({commit[:12]}), local "
                    f"{version}, {len(changed) + len(added)} of {len(files)} "
                    f"files differ from base ({len(changed)} changed, "
                    f"{len(added)} added by the fork)")

    for rel, label in sorted(claimed.items()):
        if not any(rel == scoped or rel.startswith(scoped + "/") for scoped in scope):
            problems.append(
                f"scope-recorded: {rel} is claimed by {label} but sits outside "
                f"every recorded scope root")

    tracked = _git_paths(root, "--", *scope) if scope else set()
    ignored: set[str] | None = set()
    if tracked is None:
        notes.append(
            f"git-unavailable: {root} is not a checkout git can read; every "
            f"file under a scope root is treated as carried")
    else:
        ignored = _git_paths(root, "--others", "--ignored",
                             "--exclude-standard", "--", *scope)
        if ignored is None:
            ignored = set()

    for scoped in scope:
        base = root / scoped
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if rel in SKIP or rel in claimed:
                continue
            if tracked is None:
                problems.append(f"covered: {rel} is not in the manifest")
            elif rel in tracked:
                problems.append(
                    f"covered: {rel} is tracked but not in the manifest")
            elif rel in ignored:
                notes.append(f"ignored build artefact, not carried: {rel}")
            else:
                problems.append(
                    f"covered: {rel} is untracked and not ignored; add it to "
                    f"the manifest or ignore it")

    clones = manifest.get("clones")
    if clones is None:
        problems.append("clone-pinned: the manifest records no clones list; a "
                        "vendored checkout with no recorded revision is the "
                        "defect this refuses")
    elif not isinstance(clones, list):
        problems.append("clone-pinned: clones is not a list")
    else:
        for index, clone in enumerate(clones):
            clone = clone if isinstance(clone, dict) else {}
            label = str(clone.get("name") or f"clone {index}").strip()
            commit = str(clone.get("commit") or "").strip()
            for field in ("name", "path", "upstream", "tag"):
                if not str(clone.get(field) or "").strip():
                    problems.append(f"clone-pinned: {label} has no {field}")
            if not SHA.match(commit):
                problems.append(f"clone-pinned: {label} has no recorded commit sha")
                commit = ""
            path = root / str(clone.get("path") or "")
            if not path.exists():
                notes.append(
                    f"{label}: clone absent, revision unverified "
                    f"(recorded {commit[:12] or 'nothing'})")
                continue
            head = _git_head(path)
            if head is None:
                problems.append(
                    f"clone-unreadable: {label} at {clone.get('path')} is not a "
                    f"git checkout the gate can read")
            elif commit and head != commit:
                problems.append(
                    f"clone-drifted: {label} clone is at {head[:12]}, manifest "
                    f"records {commit[:12]}")
            else:
                notes.append(
                    f"{label}: clone at {head[:12]} matches the pin "
                    f"({clone.get('tag')})")
    return problems, notes


def _write(root: Path, rel: str, text: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=vendor-gate",
         "-c", "user.email=vendor-gate@example.invalid", *args],
        capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"self-test: git {' '.join(args)} failed: {done.stderr}")
    return done.stdout.strip()


def self_test() -> int:
    """Plant each defect in a copy of a clean tree; every one must go red.

    The absent-clone case is the one that must stay *green*: a clone missing from
    a clean checkout is the normal case, and the gate has to say so by name
    rather than pass silently or crash.
    """
    recorded_clone = "a" * 40
    reddened: list[str] = []
    greened: list[str] = []

    def manifest(root: Path) -> dict:
        tiny = root / "vendor" / "tiny"
        addon = root / "shipped" / "addon"
        return {
            "about": "self-test tree",
            "scope": ["vendor", "shipped"],
            "entries": [{
                "name": "tiny", "version": "1.0.0", "licence": "MIT",
                "upstream": "https://example.invalid/tiny",
                "python_module": "tiny",
                "version_file": "vendor/tiny/VERSION",
                "files": [
                    {"path": "vendor/tiny/tiny.py",
                     "sha256": _sha256(tiny / "tiny.py"),
                     "base_sha256": _sha256(tiny / "tiny.py")},
                    {"path": "vendor/tiny/VERSION",
                     "sha256": _sha256(tiny / "VERSION"),
                     "base_sha256": _sha256(tiny / "VERSION")},
                ],
            }, {
                "name": "addon", "version": "0.25.0", "licence": "GPL-3.0",
                "upstream": "https://example.invalid/upstream",
                "label": "addon fork",
                "fork": True,
                "version_file": "shipped/addon/addon.toc",
                "upstream_base": {
                    "repo": "https://example.invalid/upstream",
                    "tag": "v0.20.0",
                    "commit": "b" * 40,
                },
                "files": [
                    {"path": "shipped/addon/addon.lua",
                     "sha256": _sha256(addon / "addon.lua"),
                     "base_sha256": _sha256(addon / "addon.lua")},
                    {"path": "shipped/addon/Export.lua",
                     "sha256": _sha256(addon / "Export.lua")},
                    {"path": "shipped/addon/addon.toc",
                     "sha256": _sha256(addon / "addon.toc"),
                     "base_sha256": _sha256(addon / "addon.toc")},
                ],
            }],
            "clones": [{
                "name": "polestar",
                "path": "wow-leveling/router/polestar/polestar",
                "commit": recorded_clone,
                "tag": "v0.4.3.1",
                "upstream": "https://example.invalid/polestar",
            }],
        }

    def fresh() -> Path:
        root = Path(tempfile.mkdtemp(prefix="vendor-gate-"))
        _write(root, "vendor/tiny/tiny.py", "VALUE = 1\n")
        _write(root, "vendor/tiny/VERSION", "## Version: 1.0.0\n")
        _write(root, "shipped/addon/addon.lua", "-- upstream body\n")
        _write(root, "shipped/addon/Export.lua", "-- added by the fork\n")
        _write(root, "shipped/addon/addon.toc", "## Title: addon\n## Version: 0.25.0\n")
        _write(root, "vendor/MANIFEST.json", json.dumps(manifest(root), indent=2))
        # The origin registry the asset-class check reads. A served root exists
        # in the planted tree so a generated artefact has somewhere to sit.
        _write(root, "wow-site/static/.keep", "")
        _write(root, ".gitignore", "served/cache/\n")
        _write(root, "wow-site/data/asset-origins.json", json.dumps({
            "about": "self-test registry",
            "served_roots": ["wow-site/static/"],
            "rows": [{
                "name": "planted-renders", "origin": "client",
                "root": "served/cache", "served": "/render/",
                "build": "1.0.0", "producer": "bin/draw.py",
                "attribution": "example.invalid terms",
            }],
        }, indent=2))
        # The gate asks git which files are carried, so the planted tree is a
        # checkout too: an index is what makes tracked-vs-ignored meaningful.
        _git(root, "init", "-q")
        _git(root, "add", "-A")
        return root

    def clean_clone(root: Path) -> str:
        clone = root / "wow-leveling" / "router" / "polestar" / "polestar"
        clone.mkdir(parents=True)
        _git(clone, "init", "-q")
        _write(clone, "README.md", "clone\n")
        _git(clone, "add", "README.md")
        _git(clone, "commit", "-q", "-m", "base")
        return _git(clone, "rev-parse", "HEAD")

    def rewrite(root: Path, mutate) -> None:
        data = json.loads((root / "vendor" / "MANIFEST.json").read_text())
        mutate(data)
        _write(root, "vendor/MANIFEST.json", json.dumps(data, indent=2))

    def plant(name: str, mutate, want: str | None,
              want_note: str | None = None) -> None:
        root = fresh()
        try:
            mutate(root)
            problems, notes = check(root)
            if want is None:
                if problems:
                    raise SystemExit(f"self-test: {name} should be green, got {problems}")
                if want_note and not [n for n in notes if n.startswith(want_note)]:
                    raise SystemExit(
                        f"self-test: {name} should name {want_note!r}: {notes}")
                print(f"PASS {name}" + (f" -> {want_note}" if want_note else ""))
                greened.append(name)
                return
            hits = [p for p in problems if p.startswith(want)]
            if not hits:
                raise SystemExit(
                    f"self-test: {name} did not turn the gate red with {want}: {problems}")
            print(f"PASS {name} -> {hits[0]}")
            reddened.append(name)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def tamper(root: Path) -> None:
        _write(root, "vendor/tiny/tiny.py", "VALUE = 2\n")

    def unlisted(root: Path) -> None:
        _write(root, "vendor/tiny/extra.py", "OTHER = 1\n")

    def unlisted_under_addon(root: Path) -> None:
        # The second scope root: a file the project ships, claimed by nothing.
        _write(root, "shipped/addon/Planted.lua", "-- third-party-looking\n")

    def tracked_unlisted(root: Path) -> None:
        # Carried in the index and claimed by nothing: the canary. A gate that
        # only read the disk could go green here; reading git keeps it red.
        _write(root, "shipped/addon/Planted.lua", "-- third-party-looking\n")
        _git(root, "add", "shipped/addon/Planted.lua")

    def ignored_artefact(root: Path) -> None:
        # Build output under a scope root, excluded by the tree's .gitignore:
        # not carried, so not third-party bytes. Named skip, exit 0.
        _write(root, ".gitignore", "served/cache/\nshipped/addon/dist/\n")
        _git(root, "add", ".gitignore")
        _write(root, "shipped/addon/dist/Planted-0.25.0.zip", "PK\x03\x04\n")

    def tampered_addon(root: Path) -> None:
        _write(root, "shipped/addon/addon.lua", "-- changed under the hash\n")

    def missing_upstream(root: Path) -> None:
        rewrite(root, lambda data: data["entries"][0].pop("upstream"))

    def proprietary(root: Path) -> None:
        rewrite(root, lambda data: data["entries"][0].__setitem__("licence", "Proprietary"))

    def base_unrecorded(root: Path) -> None:
        rewrite(root, lambda data: data["entries"][1].pop("upstream_base"))

    def base_no_commit(root: Path) -> None:
        rewrite(root, lambda data: data["entries"][1]["upstream_base"].pop("commit"))

    def version_drifts(root: Path) -> None:
        _write(root, "vendor/tiny/VERSION", "## Version: 1.0.1\n")

    def base_drifts(root: Path) -> None:
        rewrite(root, lambda data: data["entries"][1]["upstream_base"].__setitem__(
            "tag", ""))

    def claimed_outside_scope(root: Path) -> None:
        # A claimed file under no recorded root: a scope that shrank is a red.
        _write(root, "lab/chat/mockups/pico.css", "body{}\n")

        def mutate(data):
            data["entries"][0]["files"].append(
                {"path": "lab/chat/mockups/pico.css",
                 "sha256": _sha256(root / "lab/chat/mockups/pico.css")})
        rewrite(root, mutate)

    def scope_shrinks(root: Path) -> None:
        rewrite(root, lambda data: data["scope"].remove("shipped"))

    def clone_absent(root: Path) -> None:
        pass

    def clone_drifts(root: Path) -> None:
        clean_clone(root)  # a real checkout at a commit the manifest does not record

    def clone_matches(root: Path) -> None:
        head = clean_clone(root)
        rewrite(root, lambda data: data["clones"][0].__setitem__("commit", head))

    def clone_unrecorded(root: Path) -> None:
        rewrite(root, lambda data: data["clones"][0].pop("commit"))

    def tracked_game_data(root: Path) -> None:
        # The old defect: the client export carried in the index. Red.
        _write(root, "wow-sync/databases/polestar/data/sources/client-tables/"
                     "1.60.1.71139/ItemSparse.csv", "ID,Display_lang\n1,Copper Cog\n")
        _git(root, "add", "wow-sync/databases/polestar/data/sources/client-tables")

    def tracked_forever_dump(root: Path) -> None:
        _write(root, "wow-sync/databases/polestar/data/forever/quests.json", "{}\n")
        _git(root, "add", "wow-sync/databases/polestar/data/forever")

    def ignored_game_data(root: Path) -> None:
        # The normal case: a local install on disk, ignored by the rules. Green.
        _write(root, ".gitignore",
               "served/cache/\n"
               "wow-sync/databases/polestar/data/sources/client-tables/*/*.csv\n"
               "wow-sync/databases/polestar/data/forever/*.json\n")
        _git(root, "add", ".gitignore")
        _write(root, "wow-sync/databases/polestar/data/sources/client-tables/"
                     "1.60.1.71139/ItemSparse.csv", "ID,Display_lang\n1,Copper Cog\n")
        _write(root, "wow-sync/databases/polestar/data/forever/quests.json", "{}\n")

    # --- the client origin class -------------------------------------------------

    def rewrite_origins(root: Path, mutate) -> None:
        path = root / "wow-site/data/asset-origins.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        mutate(data)
        _write(root, "wow-site/data/asset-origins.json", json.dumps(data, indent=2))

    def client_art_tracked(root: Path) -> None:
        # Blizzard's bytes in the index: the defect this class exists for.
        _write(root, "served/cache/30606.webp", "RIFF\x00\x00\x00\x00WEBP")
        _git(root, "add", "-f", "served/cache/30606.webp")

    def client_art_on_disk(root: Path) -> None:
        # The normal case: a rendered cache on an operator's disk, ignored. Green.
        _write(root, "served/cache/30606.webp", "RIFF\x00\x00\x00\x00WEBP")

    def client_cache_uncovered(root: Path) -> None:
        # The .gitignore lost the rule, so the next `git add -A` would carry art.
        _write(root, ".gitignore", "# nothing under served/\n")
        _git(root, "add", ".gitignore")

    def client_row_unattributed(root: Path) -> None:
        rewrite_origins(root, lambda data: data["rows"][0].pop("attribution"))

    def generated_in_served_path(root: Path) -> None:
        def mutate(data):
            data["rows"].append({"name": "planted-chart", "origin": "generated",
                                 "path": "wow-site/static/chart.png"})
        rewrite_origins(root, mutate)

    def generated_outside_served(root: Path) -> None:
        def mutate(data):
            data["rows"].append({"name": "planted-report", "origin": "generated",
                                 "path": "lab/out/chart.png"})
        rewrite_origins(root, mutate)

    root = fresh()
    try:
        problems, notes = check(root)
        if problems:
            raise SystemExit(f"self-test: the clean tree is red: {problems}")
        skip = [n for n in notes if n.startswith("polestar: clone absent, revision unverified")]
        if not skip:
            raise SystemExit(f"self-test: absent clone was not reported by name: {notes}")
        fork = [n for n in notes if n.startswith("addon fork: upstream base v0.20.0")]
        if len(fork) != 1 or "1 of 3 files differ from base (0 changed, 1 added by the fork)" not in fork[0]:
            raise SystemExit(f"self-test: the fork divergence was not printed: {notes}")
        print(f"PASS clean, and {skip[0]}")
        print(f"PASS clean, and {fork[0]}")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    plant("tampered-bytes", tamper, "hash-matches")
    plant("unlisted-file", unlisted, "covered")
    plant("unlisted-file-under-addon-root", unlisted_under_addon, "covered")
    plant("tracked-file-unlisted", tracked_unlisted, "covered")
    plant("ignored-artefact-is-a-skip", ignored_artefact, None,
          "ignored build artefact, not carried: shipped/addon/dist/Planted-0.25.0.zip")
    plant("tampered-addon-bytes", tampered_addon, "hash-matches")
    plant("missing-upstream", missing_upstream, "named")
    plant("licence-not-allowed", proprietary, "licence-allowed")
    plant("fork-base-unrecorded", base_unrecorded, "fork-base")
    plant("fork-base-no-commit", base_no_commit, "fork-base")
    plant("fork-base-no-tag", base_drifts, "fork-base")
    plant("version-drifts-from-entry", version_drifts, "version-read")
    plant("claimed-outside-scope", claimed_outside_scope, "scope-recorded")
    plant("scope-no-longer-covers-fork", scope_shrinks, "scope-recorded")
    plant("clone-absent-is-a-skip", clone_absent, None)
    plant("clone-at-recorded-commit", clone_matches, None)
    plant("clone-drifted", clone_drifts, "clone-drifted")
    plant("clone-unrecorded", clone_unrecorded, "clone-pinned")
    plant("game-data-tracked", tracked_game_data, "not-redistributed")
    plant("forever-dump-tracked", tracked_forever_dump, "not-redistributed")
    plant("game-data-on-disk-is-ignored", ignored_game_data, None)
    plant("client-art-tracked", client_art_tracked, "client-art-tracked")
    plant("client-art-on-disk-is-ignored", client_art_on_disk, None,
          "planted-renders: served/cache/ is gitignored and carries 0 tracked file(s)")
    plant("client-cache-uncovered", client_cache_uncovered, "client-uncovered")
    plant("client-row-unattributed", client_row_unattributed, "client-unattributed")
    plant("generated-in-served-path", generated_in_served_path, "generated-in-served-path")
    plant("generated-outside-served", generated_outside_served, None,
          "planted-report: generated artefact at lab/out/chart.png")
    print(f"PASS self-test: every planted defect turned the gate red "
          f"({len(reddened)}), every legit drop-in stayed green ({len(greened)})")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="vendor_gate — third-party copies stay pinned and licensed")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent),
                        help="repository root (default: the checkout this file is in)")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    problems, notes = check(Path(args.root))
    for note in notes:
        print(f"note {note}")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        print(f"FAIL — {len(problems)} vendor problem(s)")
        return 1
    skipped = sum(1 for note in notes if "clone absent" in note)
    ignored = sum(1 for note in notes if note.startswith("ignored build artefact"))
    extra = []
    if ignored:
        extra.append(f"{ignored} ignored artefact(s) not carried")
    if skipped:
        extra.append(f"{skipped} clone(s) absent and named")
    print(f"PASS — every shipped third-party file is pinned, licensed and counted"
          f"{'; ' + ', '.join(extra) if extra else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
