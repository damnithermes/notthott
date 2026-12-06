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

It also holds the other end of the same question: the art this project **may
show and may not carry**. The owner's ruling (2026-12-05) draws the origin
taxonomy — `client` is served for display and never committed, `vendor` is
served only as a pinned copy, `human` is ours, `generated` never appears where a
visitor would take it for the game's art. `client` rows are the committed
provenance records that name what was drawn from the client and how it is
credited; the pixels themselves live in a gitignored cache on the serving host.
Checked against git's index and `git check-ignore`, never by looking at an image.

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
  client-art-tracked      a file git carries that is client art: a client format
                   (`.blp`, `.m2`, `.skin`, `.wmo`, …) anywhere in the tree, an
                   image inside a render cache, or the `out` render a provenance
                   row names. Blizzard's artwork is display-only; this tree never
                   carries a byte of it
  client-cache-uncovered  a cache the renderers write is no longer covered by
                   `.gitignore`, so the next `git add` would commit the art. The
                   gate asks git about a prospective path, so a rule somebody
                   deletes turns this red instead of permitting the commit
  client-row-incomplete   a row in a recorded client provenance manifest that
                   does not declare `origin: client`, a build id or a file data
                   id. `lab/models/manifest.json` is the shape those rows take
  client-attribution-missing  a client row with no attribution line, or one that
                   names a row `wow-site/data/credits.json` cannot vouch for.
                   `ATTRIBUTION.md` is the one ledger; the projection must be
                   current before it can attribute anything
  generated-in-served-path  a tracked file under a served root (`wow-site/static/`)
                   that is not authored text. An image there is either the
                   client's art or agent-made, and the libre rule keeps both out

Run by hand after adding anything to a scope root or a render cache; CI runs it
with the rest.
"""
from __future__ import annotations

import argparse
import fnmatch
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
SHA = re.compile(r"^[0-9a-f]{40}$")
# The addon's TOC is its manifest; `## Version: 0.25.0` is the shipped version.
VERSION_LINE = re.compile(r"^##\s*Version:\s*(\S+)\s*$", re.M)

# The game client's own file formats. Nothing in this repository can author one,
# so a tracked file carrying one of these suffixes is Blizzard's artwork by
# construction — the oldest form of this rule, kept from the icon gate.
CLIENT_ART_SUFFIXES = (".blp", ".blte", ".wmo", ".m2", ".skin", ".adt", ".wdt",
                       ".mpq", ".casc", ".tact")
# Rendered art in the formats a renderer writes. A PNG inside a cache the
# renderers own is a render, not source, and carries the same display-only rule.
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tga",
                  ".dds", ".avif")
# Where client art may sit on disk: the caches the extractors and renderers
# write, read by the site and never carried. `(label, parent, segment)`;
# `segment` marks a directory that repeats under a versioned parent
# (`<build>/icons/`). Each entry is checked twice — nothing tracked may live
# under it, and a file written there tomorrow must stay ignored. A new cache
# adds a row here and a rule to the root `.gitignore`; the live run is what holds
# the two together.
CLIENT_ART = (
    ("model", "lab/models/cache", None),
    ("model render", "lab/models/out", None),
    # The item page's drawn models: one WebP per display id, written by
    # `lab/models/backfill.py` into the cache the `/render/` route reads.
    ("model render", "wow-site/static/render", None),
    ("character render", "wow-sync/databases/character-renders", None),
    ("comment avatar", "wow-sync/databases/comment-avatars*", None),
    ("item icon", "wow-sync/databases/polestar/data/sources/client-tables", "icons"),
    ("avatar material", "wow-sync/databases/polestar/data/sources/client-tables",
     "avatars"),
)
# The build segment exists only to match the `*` the ignore rule uses; no build
# of that number has ever existed and the number is never printed.
PROBE_BUILD = "0.0.0.0"
# The client-derived tables root: the tables are text this tree may cache, the
# art under it is never ours. Any image anywhere below it is an extracted client
# asset, whether or not a renderer subdirectory above claims it — the sentence
# `wow-sync/router/recipes/item-icons.md` makes.
CLIENT_TABLES = "wow-sync/databases/polestar/data/sources/client-tables"
# Committed provenance records for client renders. Every subject row in one is a
# `client` row and is validated as such. A new render surface (a backfill, a
# second page type) adds its manifest here in the same change that ships it.
CLIENT_MANIFESTS = ("lab/models/manifest.json",)
# What the site serves from the tree. `/vendor/` is the pinned-copy surface
# (vendor/MANIFEST.json owns it) and `/icon/`, `/avatar/` and the portrait read
# the caches above, so every served byte is covered by one rule or another.
SERVED = ("wow-site/static",)
# What a served path may carry: the text we author, which a reviewer can read in
# the diff. An image — vector included — is either the client's art or
# agent-made, and a visitor cannot tell them apart; adding a type here is a
# reviewed decision, not a default.
SERVED_TEXT = (".css", ".js", ".mjs", ".map", ".json", ".html", ".txt", ".toml",
               ".md")
# The credit ledger is the only place a credit is written (`credits.py` projects
# it); a client row names one of its rows rather than carrying a sentence.
LEDGER = "ATTRIBUTION.md"
CREDITS = "wow-site/data/credits.json"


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


def _read_version(root: Path, rel: str) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    match = VERSION_LINE.search(path.read_text(encoding="utf-8", errors="replace"))
    return match.group(1) if match else None


def _probe_path(parent: str, segment: str | None) -> str:
    """A path that would exist tomorrow: the cache root, one build, one file."""
    stem = parent.replace("*", "")
    if segment:
        return f"{stem}/{PROBE_BUILD}/{segment}/probe.bin"
    return f"{stem}/probe.bin"


def _client_art_label(rel: str) -> str | None:
    """The cache a tracked path sits in, or None when it is not client art."""
    for label, parent, segment in CLIENT_ART:
        pattern = f"{parent}/*/{segment}/*" if segment else f"{parent}/*"
        if fnmatch.fnmatchcase(rel, pattern):
            return label
    return None


def _ignored(root: Path, rel: str) -> bool | None:
    """Would git ignore `rel`? None when git cannot be asked (not a checkout).

    `--no-index` is deliberate: a file someone force-added is still a path the
    rule governs, and the question is about the rule, not the index.
    """
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", "--no-index", "--", rel],
            capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode == 0:
        return True
    if done.returncode == 1:
        return False
    return None


def _credits_rows(root: Path) -> tuple[set[str], str]:
    """The ledger's row names, and the projection's provenance, or no names.

    `wow-site/data/credits.json` is the committed projection a request may read,
    so it is what a served render's attribution resolves against. It can only
    vouch for a row while it is current: a stale `source_sha256` means the
    ledger moved and the projection did not, so it attributes nothing.
    """
    try:
        document = json.loads((root / CREDITS).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set(), ""
    sections = document.get("sections")
    if not isinstance(sections, dict):
        return set(), ""
    names = {str(row.get("name") or "") for rows in sections.values()
             if isinstance(rows, list)
             for row in rows if isinstance(row, dict)}
    ledger = root / LEDGER
    recorded = str(document.get("source_sha256") or "")
    try:
        current = _sha256(ledger) if ledger.is_file() else ""
    except OSError:
        current = ""
    if not recorded or current != recorded:
        return set(), ""
    return names - {""}, recorded


def _check_client_rows(root: Path, carried: set[str] | None, already: set[str],
                       problems: list[str], notes: list[str]) -> None:
    """Every recorded client row carries its build, its file and its credit.

    A missing manifest is not a defect — a tree with no client renders records
    nothing — but a manifest that is present is a claim, and every row in it is
    held to the taxonomy's `client` row: build id, file data id, attribution.
    """
    present = [rel for rel in CLIENT_MANIFESTS if (root / rel).is_file()]
    if not present:
        return
    names, provenance = _credits_rows(root)
    for rel in present:
        try:
            document = json.loads((root / rel).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"client-row-incomplete: {rel} does not parse: {exc}")
            continue
        subjects = document.get("subjects")
        if not isinstance(subjects, list) or not subjects:
            problems.append(
                f"client-row-incomplete: {rel} carries no subjects list; a "
                f"provenance record with no rows answers nothing")
            continue
        clean = 0
        for index, row in enumerate(subjects):
            row = row if isinstance(row, dict) else {}
            label = str(row.get("name") or f"{rel} subject {index}").strip()
            before = len(problems)
            if str(row.get("origin") or "") != "client":
                problems.append(
                    f"client-row-incomplete: {label} declares origin "
                    f"{row.get('origin')!r}; every row in {rel} is client art")
            if not str(row.get("build") or "").strip():
                problems.append(f"client-row-incomplete: {label} has no build id")
            raw_resolved = row.get("resolved")
            resolved = raw_resolved if isinstance(raw_resolved, dict) else {}
            fdid = resolved.get("model_fdid")
            if not isinstance(fdid, int) or isinstance(fdid, bool) or fdid <= 0:
                problems.append(
                    f"client-row-incomplete: {label} has no file data id "
                    f"(resolved.model_fdid)")
            attribution = str(row.get("attribution") or "").strip()
            if not attribution:
                problems.append(
                    f"client-attribution-missing: {label} has no attribution "
                    f"line; a served render names its row in {CREDITS}")
            elif not names:
                problems.append(
                    f"client-attribution-missing: {label} names {attribution!r} "
                    f"but {CREDITS} is absent or is not a current projection of "
                    f"{LEDGER}")
            elif attribution not in names:
                problems.append(
                    f"client-attribution-missing: {label} names {attribution!r}, "
                    f"which is not a row in {CREDITS}")
            rendered = str(row.get("out") or "").strip()
            while rendered.startswith("./"):
                rendered = rendered[2:]
            if carried is not None and rendered and rendered in carried \
                    and rendered not in already:
                problems.append(
                    f"client-art-tracked: {rendered} is the output of a client "
                    f"row ({label}) and is carried in the index; display only, "
                    f"never committed")
            if len(problems) == before:
                clean += 1
        if provenance:
            notes.append(
                f"{rel}: {clean} of {len(subjects)} client row(s) carry a build "
                f"id, a file data id and an attribution from {CREDITS} "
                f"({provenance[:12]})")
        else:
            notes.append(f"{rel}: {clean} of {len(subjects)} client row(s) "
                         f"validated")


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
        # Client art and agent-made imagery are the other half of the same rule:
        # one is display-only, the other never appears where a visitor would take
        # it for the game's art. Both are answered from the index, and a file can
        # only be one of them, so it is named once.
        client_flagged: set[str] = set()
        for rel in sorted(carried):
            suffix = Path(rel).suffix.lower()
            cache = _client_art_label(rel)
            if suffix in CLIENT_ART_SUFFIXES:
                problems.append(
                    f"client-art-tracked: {rel} is a client file format; Blizzard's "
                    f"art is display-only and never committed (ATTRIBUTION.md)")
                client_flagged.add(rel)
            elif cache and suffix in IMAGE_SUFFIXES:
                problems.append(
                    f"client-art-tracked: {rel} sits in the {cache} cache; "
                    f"Blizzard's art is display-only and never committed")
                client_flagged.add(rel)
            elif suffix in IMAGE_SUFFIXES and rel.startswith(CLIENT_TABLES + "/"):
                problems.append(
                    f"client-art-tracked: {rel} is an extracted client asset "
                    f"under the client tables root; the tables are caches, the "
                    f"art is display-only and never committed")
                client_flagged.add(rel)
            elif any(rel.startswith(served + "/") for served in SERVED) \
                    and suffix not in SERVED_TEXT:
                problems.append(
                    f"generated-in-served-path: {rel} is served and is not authored "
                    f"text; an image there is either the client's art or "
                    f"agent-made, and neither may be committed")

        _check_client_rows(root, carried, client_flagged, problems, notes)

    for label, parent, segment in CLIENT_ART:
        probe = _probe_path(parent, segment)
        covered = _ignored(root, probe)
        if covered is None:
            notes.append(f"git-unavailable: could not ask git whether {probe} is "
                         f"ignored, so the {label} rule is unproven")
        elif not covered:
            problems.append(
                f"client-cache-uncovered: {probe} would be committed by the next "
                f"`git add`; the {label} cache holds Blizzard's art and must stay "
                f"ignored in .gitignore")
    if not [p for p in problems
            if p.startswith(("client-", "generated-in-served-path"))]:
        notes.append(f"client art: {len(CLIENT_ART)} cache root(s) ignored, "
                     f"no client byte carried")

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
    # The ledger row a client render names. The gate never invents credit text:
    # it resolves this name in the fixture's own projection, and the live run
    # resolves against the real one.
    CLIENT_ATTRIBUTION = "WoW: Forever client files (DB2 tables, DBCache, WDB caches)"

    def client_manifest() -> dict:
        """One complete `client` row: build id, file data id, attribution."""
        return {
            "build": "1.0.0.0",
            "subjects": [{
                "kind": "item", "name": "a planted sword", "display_id": 1,
                "origin": "client", "build": "1.0.0.0",
                "resolved": {"model_fdid": 148234},
                "attribution": CLIENT_ATTRIBUTION,
                "out": "lab/models/out/item-1.webp",
            }],
        }

    def ignore_rules() -> str:
        """One rule per cache the gate probes, plus the release archive's.

        Generated from `CLIENT_ART`, so the fixture cannot keep covering a cache
        the gate stopped probing. The live run is what holds these rules to the
        repository's own `.gitignore`; the self-test holds the machinery.
        """
        rules = [Path(_probe_path(parent, segment)).parent.as_posix() + "/"
                 for _, parent, segment in CLIENT_ART]
        return "\n".join(rules + ["shipped/addon/dist/"]) + "\n"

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
        # The client-art half: one complete `client` row, the ledger it resolves
        # against, and the ignore rules a checkout carries. The projection's
        # `source_sha256` is computed from the fixture ledger, exactly as
        # `credits.py --write` does, so the clean tree is attributable.
        _write(root, LEDGER, "# Attribution\n\n| Thing | Link |\n|---|---|\n"
                             f"| {CLIENT_ATTRIBUTION} | https://example.invalid |\n")
        _write(root, CREDITS, json.dumps({
            "schema": "notthott-credits/1",
            "source": LEDGER,
            "source_sha256": _sha256(root / LEDGER),
            "sections": {"data": [{
                "name": CLIENT_ATTRIBUTION,
                "href": "https://example.invalid/client",
                "note": "Blizzard's; display only, never carried",
                "where": "every rendered model",
            }]},
            "not_shown": [],
        }, indent=2))
        _write(root, CLIENT_MANIFESTS[0], json.dumps(client_manifest(), indent=2))
        _write(root, ".gitignore", ignore_rules())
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
        _write(root, ".gitignore",
               (root / ".gitignore").read_text() + "shipped/addon/dist/\n")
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
               (root / ".gitignore").read_text()
               + "wow-sync/databases/polestar/data/sources/client-tables/*/*.csv\n"
               "wow-sync/databases/polestar/data/forever/*.json\n")
        _git(root, "add", ".gitignore")
        _write(root, "wow-sync/databases/polestar/data/sources/client-tables/"
                     "1.60.1.71139/ItemSparse.csv", "ID,Display_lang\n1,Copper Cog\n")
        _write(root, "wow-sync/databases/polestar/data/forever/quests.json", "{}\n")

    # ---- client art: one plant per way the taxonomy can be broken, and the
    # ---- two shapes that must stay green.

    def rewrite_client(root: Path, mutate) -> None:
        data = json.loads((root / CLIENT_MANIFESTS[0]).read_text())
        mutate(data)
        _write(root, CLIENT_MANIFESTS[0], json.dumps(data, indent=2))

    def client_render_tracked(root: Path) -> None:
        # A render the row names, forced into the index from the cache the rule
        # covers. `git add -f` is the whole defect: the rule was right and was
        # overridden, so only the index can answer it.
        _write(root, "lab/models/out/item-1.webp", "RIFF....WEBP")
        _git(root, "add", "-f", "lab/models/out/item-1.webp")

    def client_format_tracked(root: Path) -> None:
        # A client file format anywhere in the tree, outside every cache: the
        # oldest half of the rule, and the one a `git add -f` cannot argue with.
        _write(root, "lab/models/stray.m2", "MD21")
        _git(root, "add", "lab/models/stray.m2")

    def client_table_png_tracked(root: Path) -> None:
        # An extracted asset under the client tables root but outside a renderer
        # subdirectory: the tables are caches, the image is still Blizzard's.
        _write(root, f"{CLIENT_TABLES}/1.60.1.71139/stray.png", "\x89PNG\r\n")
        _git(root, "add", f"{CLIENT_TABLES}/1.60.1.71139/stray.png")

    def row_output_tracked(root: Path) -> None:
        # The provenance row names a render that is carried in the index, at a
        # path no cache root covers. The row and the bytes disagree with the rule.
        rewrite_client(root, lambda data: data["subjects"][0].__setitem__(
            "out", "lab/models/item-1.webp"))
        _write(root, "lab/models/item-1.webp", "RIFF....WEBP")
        _git(root, "add", "lab/models/item-1.webp")

    def client_cache_uncovered(root: Path) -> None:
        # The rule somebody deletes, which is what a bad merge onto .gitignore
        # looks like: the render cache is no longer covered, so the next
        # `git add` would carry Blizzard's art.
        text = (root / ".gitignore").read_text()
        keep = [line for line in text.splitlines() if "lab/models/out" not in line]
        _write(root, ".gitignore", "\n".join(keep) + "\n")

    def row_origin_missing(root: Path) -> None:
        rewrite_client(root, lambda data: data["subjects"][0].pop("origin"))

    def row_build_missing(root: Path) -> None:
        rewrite_client(root, lambda data: data["subjects"][0].pop("build"))

    def row_fdid_missing(root: Path) -> None:
        rewrite_client(root, lambda data: data["subjects"][0]["resolved"].pop(
            "model_fdid"))

    def row_attribution_missing(root: Path) -> None:
        rewrite_client(root, lambda data: data["subjects"][0].pop("attribution"))

    def row_attribution_unknown(root: Path) -> None:
        rewrite_client(root, lambda data: data["subjects"][0].__setitem__(
            "attribution", "Art by nobody"))

    def row_attribution_stale(root: Path) -> None:
        # A projection that no longer matches the ledger cannot vouch for a row.
        projection = json.loads((root / CREDITS).read_text())
        projection["source_sha256"] = "0" * 64
        _write(root, CREDITS, json.dumps(projection, indent=2))

    def served_generated(root: Path) -> None:
        # An image dropped into the served tree: the libre rule's own defect.
        # Its bytes are pixels, which no diff here can review or attribute.
        _write(root, "wow-site/static/item-1.webp", "RIFF....WEBP")
        _git(root, "add", "wow-site/static/item-1.webp")

    def served_text_ok(root: Path) -> None:
        # A stylesheet is what the served tree is for: authored text, reviewable
        # in the diff, no origin question to answer.
        _write(root, "wow-site/static/extra.css", "body{color:#c9a227}\n")
        _git(root, "add", "wow-site/static/extra.css")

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
        art = [n for n in notes if n.startswith("client art:")]
        if not art:
            raise SystemExit(
                f"self-test: the clean tree did not report its client-art rule: {notes}")
        rows = [n for n in notes
                if n.startswith(f"{CLIENT_MANIFESTS[0]}: 1 of 1 client row(s)")]
        if not rows:
            raise SystemExit(
                f"self-test: the clean tree did not attribute its client row: {notes}")
        print(f"PASS clean, and {skip[0]}")
        print(f"PASS clean, and {fork[0]}")
        print(f"PASS clean, and {art[0]}")
        print(f"PASS clean, and {rows[0]}")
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
    plant("client-render-tracked", client_render_tracked, "client-art-tracked")
    plant("client-format-tracked", client_format_tracked, "client-art-tracked")
    plant("client-table-png-tracked", client_table_png_tracked, "client-art-tracked")
    plant("client-row-output-tracked", row_output_tracked, "client-art-tracked")
    plant("client-cache-uncovered", client_cache_uncovered, "client-cache-uncovered")
    plant("client-row-origin-missing", row_origin_missing, "client-row-incomplete")
    plant("client-row-build-missing", row_build_missing, "client-row-incomplete")
    plant("client-row-fdid-missing", row_fdid_missing, "client-row-incomplete")
    plant("client-attribution-missing", row_attribution_missing,
          "client-attribution-missing")
    plant("client-attribution-not-in-ledger", row_attribution_unknown,
          "client-attribution-missing")
    plant("client-attribution-stale-ledger", row_attribution_stale,
          "client-attribution-missing")
    plant("generated-in-served-path", served_generated, "generated-in-served-path")
    plant("authored-text-in-served-path", served_text_ok, None)
    print(f"PASS self-test: every planted defect turned the gate red "
          f"({len(reddened)}), every legit drop-in stayed green ({len(greened)})")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="vendor_gate — third-party copies stay pinned and licensed, "
                    "and client art stays out of version control")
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
    rows = sum(1 for note in notes if "client row(s)" in note)
    extra = [f"{len(CLIENT_ART)} client-art cache(s) ignored"]
    if rows:
        extra.append(f"{rows} client provenance record(s) validated")
    if ignored:
        extra.append(f"{ignored} ignored artefact(s) not carried")
    if skipped:
        extra.append(f"{skipped} clone(s) absent and named")
    print(f"PASS — every shipped third-party file is pinned, licensed and counted, "
          f"and no client byte is carried"
          f"{'; ' + ', '.join(extra) if extra else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
