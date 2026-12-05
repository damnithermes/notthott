#!/usr/bin/env python3
"""provenance_gate.py — one build id, one provenance, or a named refusal.

The site's credibility is the sentence "this number came from build X". That
sentence is only true while four independently written places agree:

  meta.build   `client_items.sqlite3` -> `meta` key `build`. The authority:
               every other location is compared against this value, and the
               build id is never re-derived from a CSV header.
  tables-dir   `client-tables/<build>/`, the directory the read model lives in.
  icons-dir    the directory holding the PNGs. It is `<build>/icons` today, so
               a build-named directory in its place is a second claim, not a
               rename.
  pages        every build id a page renders: the read model's `build` (the
               knowledge-base chip) and `client_build` (the game-client chip),
               `wow-site/CAPABILITIES.md` (its not-yet rows are drawn on
               /gaps), `wow-site/data/comments/character_looks.json` (the seeded
               archive) and `wow-site/content/*.toml` (rendered prose).

A build bump that updates one of those and not the others produces a site that
is internally confident and factually mixed. Each file is individually valid, so
nothing notices; this gate is what notices.

Checks:

  one-build     the authority exists and the tables directory carries the same
                value; a build id absent from `meta` is not a build, it is a gap
  icons-dir     the icon cache is filed under the build, and no build-named
                directory inside the build directory contradicts it
  pages         every build id the pages render equals the authority, each
                failure naming the source that carries the other value
  docs          `docs/*.md` may pin the current build or write an old one as
                history. History is only history when the line says so
                (`history|historical|previously|earlier|older|superseded|
                no longer|retired`, or the `build <id> was` form). The
                changelog and the timeline ledger are history by construction
                and are not read here
  hashes        `meta.sha256`/`sparse_size` describe `ItemSparse.csv` and
                `meta.item_sha256`/`item_size` describe `Item.csv`. Content is
                the proof: a copied export whose mtime moved but whose bytes are
                the same is verified and the mtime is printed as a note
  icons-cover   for a fixed sample of item pages, the icon file the page would
                reference exists. An id the client records no icon for must draw
                the named placeholder, not a 404

The export CSVs are not in the tree (the 49 GB client is not in version
control). When they are absent the hash check reports **unverified** and the run
exits 3; it never reports a pass it did not earn. Point it at the export with
`--exports <dir>` (or `NOTTHOTT_EXPORTS=<dir>`) to verify.

Mixed tree: two build directories under `client-tables/` fail the run and name
both, because the choice of build is a claim. The gate never picks one silently.

Read-only: every file is opened read-only (sqlite `mode=ro`), nothing is written
outside `--self-test`'s temp tree, and there is no clock and no network.

Exit 0 pass (every check verified and agreed), 1 failure, 2 usage, 3 unverified
(no failure found, but something could not be checked — a caller that treats 3
as green has undone the point of the gate).

Run: python3 testing/provenance_gate.py --exports ~/.cache/notthott/avatars/tables
     python3 testing/provenance_gate.py --json
     python3 testing/provenance_gate.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get("NOTTHOTT_HOME")
            or Path(__file__).resolve().parents[1])
TABLES_REL = Path("wow-sync/databases/polestar/data/sources/client-tables")
DB_NAME = "client_items.sqlite3"
READ_REL = Path("wow-sync/databases/recipes/wow-forever-db/wow_read.db")
CAPABILITIES_REL = Path("wow-site/CAPABILITIES.md")
LOOKS_REL = Path("wow-site/data/comments/character_looks.json")
CONTENT_REL = Path("wow-site/content")
DOCS_REL = Path("docs")

SCHEMA = "notthott-provenance/1"
PASS, FAIL, UNVERIFIED = "pass", "fail", "unverified"

# A directory is a build when its whole name is a WoW build id: a dotted
# version whose last component is the five-digit build number. The shape is
# narrow on purpose — `127.0.0.1` in a serving doc is not a build, and a token
# that cannot be a build must never be reported as one.
BUILD_DIR = re.compile(r"^\d{1,2}\.\d{1,4}\.\d{1,4}\.\d{4,6}$")
BUILD_TOKEN = re.compile(r"\b\d{1,2}\.\d{1,4}\.\d{1,4}\.\d{4,6}\b")
# A line that names a build other than the current one is only allowed to be an
# old build when it says it is one. `build 1.60.1.70000 was` is the documented
# shape; the words below are the prose form of the same marker.
HISTORY = re.compile(
    r"\b(?:history|historical|previously|earlier|older|superseded|"
    r"no longer|retired|deprecated)\b", re.IGNORECASE)
HISTORY_FORM = re.compile(r"\bbuild\s+\d{1,2}\.\d{1,4}\.\d{1,4}\.\d{4,6}\s+was\b",
                          re.IGNORECASE)

# The fixed sample the card asks for: one id per icon state the item page draws.
# 19019 and 6948 have an ItemSparse row and an icon; 868's ItemSparse row is
# TACT-encrypted, so its icon comes from Item.csv and the page must not read it
# as iconless; 19972 is named and the client records IconFileDataID 0 for it, so
# the page must draw the placeholder and there is no file to require.
SAMPLE_ITEMS = (
    (19019, "ItemSparse row and icon"),
    (868, "encrypted ItemSparse row, icon from Item.csv"),
    (6948, "ItemSparse row and icon"),
    (19972, "IconFileDataID 0, placeholder"),
)


class GateGap(RuntimeError):
    """An input the gate cannot read at all: a named gap, never a quiet pass."""


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except (ValueError, OSError):
        return str(path)


def _tokens(text: str):
    for index, line in enumerate(text.splitlines(), 1):
        for match in BUILD_TOKEN.finditer(line):
            yield index, match.group(0), line


def _read_meta(path: Path) -> dict:
    """The `meta` table as strings. Read-only, the only authority named."""
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute("SELECT key, value FROM meta").fetchall()
    except sqlite3.Error as exc:
        raise GateGap(f"{path.name} has no readable meta table: {exc}")
    finally:
        con.close()
    return {str(key): str(value) for key, value in rows}


def _read_model_meta(path: Path) -> dict:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute("SELECT key, value FROM read_model_meta").fetchall()
    except sqlite3.Error as exc:
        raise GateGap(f"{path.name} has no readable read_model_meta: {exc}")
    finally:
        con.close()
    return {str(key): str(value) for key, value in rows}


def _icon_rows(path: Path, ids) -> dict:
    """item id -> icon file data id, for the sampled ids only."""
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        marks = ",".join("?" for _ in ids)
        rows = con.execute(
            f"SELECT id, icon_file_data_id FROM icon WHERE id IN ({marks})",
            tuple(ids)).fetchall()
    finally:
        con.close()
    return {int(row[0]): int(row[1]) for row in rows}


def _item_rows(path: Path, ids) -> set:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        marks = ",".join("?" for _ in ids)
        rows = con.execute(
            f"SELECT id FROM items WHERE id IN ({marks})", tuple(ids)).fetchall()
    finally:
        con.close()
    return {int(row[0]) for row in rows}


class Report:
    """One ordered list of checks, each pass / fail / unverified / skipped."""

    def __init__(self, root: Path):
        self.root = root
        self.build = ""
        self.locations = []          # (name, value, source)
        self.checks = []             # {"name", "status", "detail", "counts"}
        self.notes = []

    def check(self, name: str, detail: str = ""):
        entry = {"name": name, "status": PASS, "detail": detail,
                 "problems": [], "unverified": []}
        self.checks.append(entry)
        return entry

    def location(self, name: str, value: str, source: str):
        self.locations.append((name, value, source))

    def note(self, text: str):
        self.notes.append(text)

    def fail(self, entry, text: str):
        entry["status"] = FAIL
        entry["problems"].append(text)

    def cannot(self, entry, text: str):
        if entry["status"] == PASS:
            entry["status"] = UNVERIFIED
        entry["unverified"].append(text)

    @property
    def status(self) -> str:
        states = {entry["status"] for entry in self.checks}
        if FAIL in states:
            return FAIL
        if UNVERIFIED in states:
            return UNVERIFIED
        return PASS

    @property
    def exit_code(self) -> int:
        return {PASS: 0, FAIL: 1, UNVERIFIED: 3}[self.status]

    def as_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "status": self.status,
            "exit": self.exit_code,
            "root": str(self.root),
            "authority": "client_items.sqlite3 meta.build",
            "build": self.build,
            "locations": [{"name": name, "value": value, "source": source}
                          for name, value, source in self.locations],
            "checks": self.checks,
            "notes": self.notes,
        }


def _discover_builds(tables: Path) -> list:
    if not tables.is_dir():
        return []
    return sorted((child for child in tables.iterdir()
                   if child.is_dir() and BUILD_DIR.match(child.name)),
                  key=lambda path: path.name)


def _page_claims(root: Path, report: Report):
    """Every build id a page renders, with the file that carries it."""
    claims = []
    missing = []

    read_db = root / READ_REL
    if read_db.is_file():
        try:
            meta = _read_model_meta(read_db)
        except (GateGap, sqlite3.Error) as exc:
            missing.append(f"read model: {exc}")
        else:
            for key in ("build", "client_build"):
                value = (meta.get(key) or "").strip()
                if value:
                    claims.append((f"{_rel(read_db, root)} read_model_meta.{key}",
                                   value))
    else:
        missing.append(f"read model: {_rel(read_db, root)} is not there")

    capabilities = root / CAPABILITIES_REL
    if capabilities.is_file():
        for line, value, _text in _tokens(capabilities.read_text(encoding="utf-8")):
            claims.append((f"{_rel(capabilities, root)}:{line}", value))
    else:
        missing.append(f"pages: {_rel(capabilities, root)} is not there")

    looks = root / LOOKS_REL
    if looks.is_file():
        try:
            document = json.loads(looks.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            missing.append(f"pages: {_rel(looks, root)} is unreadable: {exc}")
        else:
            for value in sorted(_build_values(document)):
                claims.append((f"{_rel(looks, root)} build field", value))
    else:
        missing.append(f"pages: {_rel(looks, root)} is not there")

    content = root / CONTENT_REL
    if content.is_dir():
        for path in sorted(content.glob("*.toml")):
            for line, value, _text in _tokens(path.read_text(encoding="utf-8")):
                claims.append((f"{_rel(path, root)}:{line}", value))
    return claims, missing


def _build_values(node):
    """Every string under a `build` key, including nested documents."""
    found = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "build" and isinstance(value, str):
                found.add(value.strip())
            else:
                found.update(_build_values(value))
    elif isinstance(node, list):
        for value in node:
            found.update(_build_values(value))
    return found


def _find_export(root: Path, build_dir: Path, build: str, explicit):
    """(source, directory) for the export the DB was built from, or (None, None).

    Explicit wins and is not second-guessed: a caller that names a directory is
    asking about that export. Otherwise the builder's own layout is checked (the
    CSVs beside the cache), then `NOTTHOTT_EXPORTS`.
    """
    candidates = []
    if explicit:
        candidates.append(("--exports", Path(explicit).expanduser()))
    else:
        candidates.append(("build directory", build_dir))
        env = os.environ.get("NOTTHOTT_EXPORTS", "").strip()
        if env:
            base = Path(env).expanduser()
            if build:
                candidates.append(("$NOTTHOTT_EXPORTS/<build>", base / build))
            candidates.append(("$NOTTHOTT_EXPORTS", base))
    for source, directory in candidates:
        if (directory / "ItemSparse.csv").is_file():
            return source, directory
    return None, None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_hash(report: Report, entry, directory: Path, name: str,
                sha_key: str, size_key: str, mtime_key: str, meta: dict):
    path = directory / name
    recorded_sha = meta.get(sha_key)
    recorded_size = meta.get(size_key)
    recorded_mtime = meta.get(mtime_key)
    if not path.is_file():
        if recorded_sha:
            report.cannot(entry,
                          f"meta.{sha_key} records a hash but {name} is not at "
                          f"{path}; that half of the provenance was not checked")
        return
    if not recorded_sha:
        report.fail(entry,
                    f"{name} is present but meta has no {sha_key}; the cache was "
                    f"built without it or its provenance was dropped")
        return
    actual_sha = _sha256(path)
    actual_size = path.stat().st_size
    actual_mtime = path.stat().st_mtime_ns
    if actual_sha != recorded_sha:
        report.fail(entry,
                    f"{name} sha256 {actual_sha} != meta.{sha_key} "
                    f"{recorded_sha} ({path})")
        return
    if recorded_size is not None:
        try:
            expected_size = int(recorded_size)
        except (TypeError, ValueError):
            report.fail(entry, f"meta.{size_key} {recorded_size!r} is not a size")
            return
        if actual_size != expected_size:
            report.fail(entry,
                        f"{name} is {actual_size} bytes, meta.{size_key} says "
                        f"{expected_size} ({path})")
            return
    if recorded_mtime is not None:
        try:
            expected_mtime = int(recorded_mtime)
        except (TypeError, ValueError):
            report.note(f"meta.{mtime_key} {recorded_mtime!r} is not a timestamp")
        else:
            if actual_mtime == expected_mtime:
                report.note(f"{name}: sha256 and mtime both match meta")
            else:
                # A copy has a new mtime and the same bytes. The hash is the
                # proof; the mtime records which file the builder read.
                report.note(
                    f"{name}: bytes match meta.{sha_key}, but this copy's mtime "
                    f"{actual_mtime} is not the recorded {mtime_key} "
                    f"{expected_mtime}; the recorded file is elsewhere, the "
                    f"content is the same")


def run(root: Path, exports=None) -> Report:
    root = Path(root)
    report = Report(root)

    one = report.check("one-build")
    icons_dir = report.check("icons-dir")
    pages = report.check("pages")
    docs = report.check("docs")
    hashes = report.check("hashes")
    cover = report.check("icons-cover")

    tables = root / TABLES_REL
    builds = _discover_builds(tables)
    if not builds:
        report.cannot(one, f"no build directory under {_rel(tables, root)}; "
                           f"there is nothing to compare")
        for entry in (icons_dir, pages, docs, hashes, cover):
            report.cannot(entry, "no client build on this tree")
        return report
    if len(builds) > 1:
        names = ", ".join(path.name for path in builds)
        report.fail(one, f"{len(builds)} build directories under "
                         f"{_rel(tables, root)}: {names}. The choice of build is "
                         f"a claim, so this run refuses to pick one")
        report.notes.append("mixed tree: no build was chosen")
        for entry in (icons_dir, pages, docs, hashes, cover):
            report.cannot(entry, "the mixed tree has no single build")
        return report

    build_dir = builds[0]
    db = build_dir / DB_NAME
    report.location("tables-dir", build_dir.name, _rel(build_dir, root))

    meta = {}
    if not db.is_file():
        report.cannot(one, f"{_rel(db, root)} is not there; meta.build, the "
                           f"authority, cannot be read")
    else:
        try:
            meta = _read_meta(db)
        except GateGap as exc:
            report.cannot(one, str(exc))
    build = (meta.get("build") or "").strip()
    report.build = build

    if build:
        report.location("meta.build", build,
                        f"{_rel(db, root)} meta key 'build' (authority)")
        if build != build_dir.name:
            report.fail(one, f"meta.build is {build} but the tables directory is "
                             f"{_rel(build_dir, root)}; the cache describes a "
                             f"build whose directory is not where it lives")
    elif db.is_file():
        report.cannot(one, f"{_rel(db, root)} has no meta.build; no authority "
                           f"to compare the other locations against")

    # -- icons directory ---------------------------------------------------
    odd = sorted(child for child in build_dir.iterdir()
                 if child.is_dir() and BUILD_DIR.match(child.name))
    if odd:
        for child in odd:
            report.location("icons-dir", child.name, _rel(child, root))
        report.fail(icons_dir,
                    f"the build directory {_rel(build_dir, root)} contains "
                    f"build-named director{'ies' if len(odd) > 1 else 'y'} "
                    f"{', '.join(child.name for child in odd)}; the icon cache "
                    f"is read from '<build>/icons', so "
                    f"{build or '(no meta.build)'} and "
                    f"{', '.join(child.name for child in odd)} are two claims")
        icons_path = None
    elif (build_dir / "icons").is_dir():
        icons_path = build_dir / "icons"
        report.location("icons-dir", build_dir.name, _rel(icons_path, root))
    else:
        icons_path = None
        report.cannot(icons_dir,
                      f"no icon cache at {_rel(build_dir / 'icons', root)}; the "
                      f"host has not extracted one and coverage was not checked")

    # -- pages -------------------------------------------------------------
    claims, page_missing = _page_claims(root, report)
    if claims:
        values = sorted({value for _source, value in claims})
        report.location("pages", ", ".join(values), "every source below")
        for source, value in claims:
            if not build:
                continue
            if value != build:
                report.fail(pages, f"{source} renders build {value}, meta.build "
                                   f"is {build}")
        if not build:
            report.cannot(pages, "meta.build is unreadable; the rendered build "
                                 "ids were listed but not compared")
    for reason in page_missing:
        report.cannot(pages, reason)
    if not claims:
        report.cannot(pages, "no page source was readable; nothing rendered "
                             "was checked")

    # -- docs --------------------------------------------------------------
    docs_dir = root / DOCS_REL
    doc_files = sorted(docs_dir.glob("*.md")) if docs_dir.is_dir() else []
    if not doc_files:
        report.cannot(docs, f"no docs/*.md under {_rel(docs_dir, root)}")
    historical = 0
    for path in doc_files:
        for line, value, text in _tokens(path.read_text(encoding="utf-8")):
            if not build:
                continue
            if value == build:
                continue
            if HISTORY.search(text) or HISTORY_FORM.search(text):
                historical += 1
                continue
            report.fail(docs, f"{_rel(path, root)}:{line} pins build {value}, "
                              f"meta.build is {build}; an old build is only "
                              f"history when the line says so")
    if not build and doc_files:
        report.cannot(docs, "meta.build is unreadable; docs were not compared")
    if historical:
        report.notes.append(f"docs: {historical} historical build reference(s), "
                            f"each marked as history")

    # -- recorded hash vs the export --------------------------------------
    if build and meta:
        source, export_dir = _find_export(root, build_dir, build, exports)
        if export_dir is None:
            looked = str(Path(exports).expanduser()) if exports else _rel(
                build_dir, root)
            report.cannot(hashes,
                          f"the ItemSparse export is not at {looked}; the "
                          f"recorded sha256 was not checked against any file "
                          f"(pass --exports <dir> to verify)")
        else:
            report.notes.append(f"hashes: export read from {source} "
                                f"({_rel(export_dir, root)})")
            _check_hash(report, hashes, export_dir, "ItemSparse.csv",
                        "sha256", "sparse_size", "sparse_mtime_ns", meta)
            _check_hash(report, hashes, export_dir, "Item.csv",
                        "item_sha256", "item_size", "item_mtime_ns", meta)
    else:
        report.cannot(hashes, "no meta.build or no readable meta; the recorded "
                              "hash was not checked against any file")

    # -- icons cover the items the pages show ------------------------------
    if icons_path is None:
        report.cannot(cover, "no icon cache to read")
    elif not db.is_file() or not build:
        report.cannot(cover, "the item cache is not readable")
    else:
        ids = [item_id for item_id, _why in SAMPLE_ITEMS]
        try:
            icons = _icon_rows(db, ids)
            present = _item_rows(db, ids)
        except sqlite3.Error as exc:
            report.cannot(cover, f"the item cache could not be read: {exc}")
        else:
            pngs = 0
            for item_id, why in SAMPLE_ITEMS:
                fdid = icons.get(item_id, 0)
                entry = f"item {item_id} ({why})"
                if fdid:
                    path = icons_path / f"{fdid}.png"
                    if not path.is_file():
                        report.fail(cover,
                                    f"{entry} references icon {fdid}, but "
                                    f"{_rel(path, root)} is missing; the page "
                                    f"would draw the placeholder where the "
                                    f"build has an icon")
                    else:
                        pngs += 1
                elif item_id in present:
                    report.notes.append(
                        f"icons: {entry} has no icon in this build; the page "
                        f"must draw the named placeholder")
                else:
                    report.notes.append(
                        f"icons: {entry} is not in the items table; there is no "
                        f"page to cover")
            cover["counts"] = {"sampled": len(SAMPLE_ITEMS),
                               "with_icon": pngs}
    return report


def render(report: Report) -> str:
    lines = []
    if report.build:
        authority = report.build
    elif any(entry["status"] == FAIL for entry in report.checks) and \
            "mixed tree" in " ".join(report.notes):
        authority = "(none chosen: the tree holds more than one build)"
    else:
        authority = "(no meta.build)"
    lines.append(f"build: {authority}")
    if report.locations:
        lines.append("locations (the build id each carries):")
        order = {"meta.build": 0, "tables-dir": 1, "icons-dir": 2, "pages": 3}
        for name, value, source in sorted(
                report.locations, key=lambda row: order.get(row[0], 99)):
            lines.append(f"  {name.ljust(10)}  {value.ljust(14)}  {source}")
    for entry in report.checks:
        if entry["status"] == PASS:
            note = ""
            counts = entry.get("counts") or {}
            if counts:
                note = (f" ({counts['with_icon']}/{counts['sampled']} sampled "
                        f"items carry an icon file)")
            lines.append(f"PASS {entry['name']}{note}")
        elif entry["status"] == FAIL:
            for problem in entry["problems"]:
                lines.append(f"FAIL {entry['name']}: {problem}")
        else:
            for reason in entry["unverified"]:
                lines.append(f"UNVERIFIED {entry['name']}: {reason}")
    for note in report.notes:
        lines.append(f"note: {note}")
    if report.status == PASS:
        lines.append(f"PASS — one build id everywhere it is written and the "
                     f"recorded provenance describes its input (build "
                     f"{report.build})")
    elif report.status == FAIL:
        lines.append("FAIL — the build id or its provenance does not agree")
    else:
        lines.append("UNVERIFIED — no failure was found, but something could "
                     "not be checked; this is not green")
    return "\n".join(lines)


# ------------------------------------------------------------------ self-test

def _write_fixture(root: Path, build: str = "1.60.1.71139") -> Path:
    """A tiny tree shaped like the real one, for the planted proofs."""
    build_dir = root / TABLES_REL / build
    build_dir.mkdir(parents=True)
    sparse = (b"ID,Display_lang,OverallQualityID\n"
              b"19019,Thunderfury,5\n6948,Hearthstone,1\n"
              b"19972,No icon in this build,1\n")
    item = (b"ID,IconFileDataID\n19019,135349\n868,133488\n6948,134414\n")
    (build_dir / "ItemSparse.csv").write_bytes(sparse)
    (build_dir / "Item.csv").write_bytes(item)
    icons = build_dir / "icons"
    icons.mkdir()
    for fdid in (135349, 133488, 134414):
        (icons / f"{fdid}.png").write_bytes(b"\x89PNG\r\n\x1a\nfixture")

    database = build_dir / DB_NAME
    con = sqlite3.connect(database)
    con.executescript(
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
        "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);"
        "CREATE TABLE icon (id INTEGER PRIMARY KEY, icon_file_data_id INTEGER);")
    stat = (build_dir / "ItemSparse.csv").stat()
    item_stat = (build_dir / "Item.csv").stat()
    meta = {
        "schema": "1",
        "build": build,
        "sha256": hashlib.sha256(sparse).hexdigest(),
        "sparse_size": str(stat.st_size),
        "sparse_mtime_ns": str(stat.st_mtime_ns),
        "item_sha256": hashlib.sha256(item).hexdigest(),
        "item_size": str(item_stat.st_size),
        "item_mtime_ns": str(item_stat.st_mtime_ns),
    }
    con.executemany("INSERT INTO meta (key, value) VALUES (?, ?)",
                    sorted(meta.items()))
    con.executemany("INSERT INTO items (id, name) VALUES (?, ?)",
                    [(19019, "Thunderfury"), (6948, "Hearthstone"),
                     (19972, "No icon")])
    con.executemany("INSERT INTO icon (id, icon_file_data_id) VALUES (?, ?)",
                    [(19019, 135349), (868, 133488), (6948, 134414)])
    con.commit()
    con.close()

    read_db = root / READ_REL
    read_db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(read_db)
    con.execute("CREATE TABLE read_model_meta (key TEXT PRIMARY KEY, "
                "value TEXT NOT NULL)")
    con.executemany("INSERT INTO read_model_meta (key, value) VALUES (?, ?)",
                    [("build", build), ("client_build", build)])
    con.commit()
    con.close()

    capabilities = root / CAPABILITIES_REL
    capabilities.parent.mkdir(parents=True, exist_ok=True)
    capabilities.write_text(
        "| repair cost | wow-site | build " + build + " carries no cap |\n",
        encoding="utf-8")
    looks = root / LOOKS_REL
    looks.parent.mkdir(parents=True, exist_ok=True)
    looks.write_text(json.dumps({"build": build, "looks": [{"build": build}]}),
                     encoding="utf-8")
    content = root / CONTENT_REL
    content.mkdir(parents=True, exist_ok=True)
    (content / "how.toml").write_text('title = "How"\n', encoding="utf-8")
    docs = root / DOCS_REL
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "data-precedence.md").write_text(
        "| 1 | the pinned export `" + build + "` |\n", encoding="utf-8")
    return build_dir


def _plant_meta(build_dir: Path, key: str, value: str):
    con = sqlite3.connect(build_dir / DB_NAME)
    try:
        con.execute("UPDATE meta SET value = ? WHERE key = ?", (value, key))
        con.commit()
    finally:
        con.close()


def self_test() -> int:
    failures = 0
    executed = []

    def expect(label, tree, status, exit_code, needles=(), absent=()):
        nonlocal failures
        executed.append(label)
        report = run(tree)
        output = render(report)
        if report.status != status or report.exit_code != exit_code:
            print(f"FAIL {label}: expected {status}/exit {exit_code}, got "
                  f"{report.status}/exit {report.exit_code}")
            print(output)
            failures += 1
            return
        for needle in needles:
            if needle not in output:
                print(f"FAIL {label}: output does not name {needle!r}")
                print(output)
                failures += 1
                return
        for needle in absent:
            if needle in output:
                print(f"FAIL {label}: output must not say {needle!r}")
                print(output)
                failures += 1
                return
        print(f"PASS {label}: {status}, exit {exit_code}")

    with tempfile.TemporaryDirectory(prefix="provenance-gate-") as tmp:
        tmp = Path(tmp)
        clean = tmp / "clean"
        _write_fixture(clean)

        expect("clean-tree", clean, PASS, 0,
               needles=("meta.build", "tables-dir", "icons-dir", "pages",
                        "PASS —"))

        case = tmp / "icons-renamed"
        shutil.copytree(clean, case)
        build_dir = case / TABLES_REL / "1.60.1.71139"
        (build_dir / "icons").rename(build_dir / "1.60.1.71141")
        expect("icons-renamed", case, FAIL, 1,
               needles=("1.60.1.71141", "1.60.1.71139", "icons-dir"))

        case = tmp / "sha-corrupt"
        shutil.copytree(clean, case)
        build_dir = case / TABLES_REL / "1.60.1.71139"
        _plant_meta(build_dir, "item_sha256", "0" * 64)
        expect("sha-corrupt", case, FAIL, 1,
               needles=("Item.csv", "item_sha256"))

        case = tmp / "second-build"
        shutil.copytree(clean, case)
        (case / TABLES_REL / "1.60.1.71141").mkdir()
        expect("second-build", case, FAIL, 1,
               needles=("1.60.1.71141", "1.60.1.71139", "refuses to pick one"))

        case = tmp / "no-export"
        shutil.copytree(clean, case)
        build_dir = case / TABLES_REL / "1.60.1.71139"
        (build_dir / "ItemSparse.csv").unlink()
        (build_dir / "Item.csv").unlink()
        expect("no-export", case, UNVERIFIED, 3,
               needles=("UNVERIFIED hashes", "not checked against any file"),
               absent=("PASS —",))

        case = tmp / "doc-other-build"
        shutil.copytree(clean, case)
        (case / "docs" / "data-precedence.md").write_text(
            "| 1 | the pinned export `1.60.1.71000` |\n", encoding="utf-8")
        expect("doc-other-build", case, FAIL, 1,
               needles=("docs/data-precedence.md", "1.60.1.71000",
                        "1.60.1.71139"))

        case = tmp / "doc-history"
        shutil.copytree(clean, case)
        (case / "docs" / "data-precedence.md").write_text(
            "| 1 | the pinned export `1.60.1.71139` |\n"
            "build 1.60.1.71000 was the previous pin, superseded.\n",
            encoding="utf-8")
        expect("doc-history", case, PASS, 0)

        case = tmp / "missing-icon"
        shutil.copytree(clean, case)
        (case / TABLES_REL / "1.60.1.71139" / "icons" / "135349.png").unlink()
        expect("missing-icon", case, FAIL, 1,
               needles=("item 19019", "135349", "placeholder"))

        case = tmp / "page-drift"
        shutil.copytree(clean, case)
        (case / CAPABILITIES_REL).write_text(
            "| repair cost | wow-site | build 1.60.1.71141 carries no cap |\n",
            encoding="utf-8")
        expect("page-drift", case, FAIL, 1,
               needles=("CAPABILITIES.md", "1.60.1.71141", "pages"))

        case = tmp / "no-tree"
        case.mkdir()
        expect("no-tree", case, UNVERIFIED, 3,
               needles=("UNVERIFIED one-build",),
               absent=("PASS —",))

        case = tmp / "db-missing"
        shutil.copytree(clean, case)
        (case / TABLES_REL / "1.60.1.71139" / DB_NAME).unlink()
        expect("db-missing", case, UNVERIFIED, 3,
               needles=("client_items.sqlite3",),
               absent=("PASS —",))

    if failures:
        print(f"FAIL self-test: {failures} case(s) not caught "
              f"({len(executed)} run)")
        return 1
    print(f"PASS self-test: every planted defect turned the gate red, and the "
          f"unverified cases exit 3 ({len(executed)} cases)")
    return 0


# ------------------------------------------------------------------ runner

def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="One build id across meta, tables, icons and pages.")
    parser.add_argument("--root", default=str(ROOT),
                        help="the checkout to read (default: NOTTHOTT_HOME or "
                             "this script's repository)")
    parser.add_argument("--exports", default="",
                        help="the directory holding the ItemSparse.csv/Item.csv "
                             "the DB was built from; absent means the hash "
                             "check reports unverified")
    parser.add_argument("--json", action="store_true",
                        help="print the report as JSON")
    parser.add_argument("--self-test", action="store_true",
                        help="plant one defect per check and require each to go red")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    report = run(Path(args.root), exports=args.exports or None)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
    else:
        print(render(report))
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
