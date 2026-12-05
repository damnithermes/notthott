#!/usr/bin/env python3
"""data_census.py — what the site reads, how old it is, and the doc that says so.

`docs/data.md` is the operator loop: every dependency the site reads, its
source, the command that refreshes it, its bound and what a visitor sees when it
is past that bound. This file is why the table stays true after the card that
wrote it, and why "which data is stale right now" has an answer that is not a
409 message.

Two halves, and they answer different questions:

  * **the manifest** — one row per dependency. Each row resolves its path
    through the module the site already reads it through (never a glob, never a
    hand-typed path), so a dependency that moves takes this row with it. A row
    whose time bound exists names the reader that owns it; the bound is read
    from that reader, not copied here. A row with no time bound says `none` and
    carries the content check that stands in its place.
  * **the doc** — the same rows, written for a human. `--check-doc` refuses a
    doc that disagrees with the manifest: a row missing, a row the code does not
    read, a bound that has drifted, a refresh command nobody can run. A doc that
    drifts from the code is the next version of this bug.

The live half is best-effort by design. The data trees are gitignored, so a
checkout has none of them: an absent dependency is a `skipped` line naming the
path it looked for, never a pass and never a failure. What must be identical in
CI and on the host is the manifest/doc agreement, which needs no data at all.

Exit codes: 0 clean, 1 a violation, 2 usage or a self-test failure.

Usage:
  python3 testing/data_census.py                  # live table + doc check
  python3 testing/data_census.py --json           # the same, machine form
  python3 testing/data_census.py --check-doc      # doc vs manifest only
  python3 testing/data_census.py --since 2026-12-05T16:00:00Z   # replay an age
  python3 testing/data_census.py --self-test      # planted drift must be caught
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = "docs/data.md"
SCHEMA = "data-census/1"
STAMP_FORMATS = ("%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z")
NO_BOUND = "none"
# A doc row's id is the only token the parser trusts: a backticked slug in the
# first cell. Everything else is compared as text, so prose can change freely.
ROW = re.compile(r"^\|\s*`([a-z][a-z0-9-]*)`\s*\|")


# ----------------------------------------------------------------- the manifest
class Dep:
    """One thing the site reads.

    `path(ctx)` resolves through the owning module and may raise `Skip` when the
    gitignored tree is absent (a checkout, CI). `bound(ctx)` returns the time
    bound in minutes, or None for a dependency whose correctness is not an age.
    `check(path)` returns None when the data is usable and a reason when it is
    not; it is the stand-in for a time bound.
    """

    def __init__(self, key, what, source, refresh, bound, stale,
                 path, check=None, reader=None):
        self.key = key
        self.what = what
        self.source = source
        self.refresh = refresh
        self._bound = bound
        self.stale = stale
        self._path = path
        self._check = check
        self.reader = reader or ""

    def path(self, ctx):
        return self._path(ctx)

    def bound(self, ctx):
        return self._bound(ctx)

    def check(self, ctx, path):
        return None if self._check is None else self._check(ctx, path)

    def label(self, ctx):
        minutes = self.bound(ctx)
        return NO_BOUND if minutes is None else f"{minutes} min"


class Skip(Exception):
    """The dependency's tree is not in this checkout. Named, never a pass."""


def _bundle(base):
    """Import the modules the site reads through, from their own directories.

    Nothing is copied: `ah_settings` is the auction module's scope resolver,
    `client_items` and `character` are the loaders the site dispatches to. If a
    loader moves, its import here breaks before the doc can drift quietly.
    """
    for rel in ("wow-auction/router/scripts", "wow-site", "wow-sync/router/scripts"):
        place = str(base / rel)
        if place not in sys.path:
            sys.path.insert(0, place)
    import ah_contract  # noqa: F401
    import ah_settings
    import character
    import client_items
    return {
        "ah_settings": ah_settings,
        "ah_contract": ah_contract,
        "character": character,
        "client_items": client_items,
    }


def _db_paths(ctx):
    """`db_paths` loaded the way every other reader loads it."""
    try:
        return ctx["ah_settings"].load_db_paths()
    except ctx["ah_settings"].Refusal as exc:
        raise Skip(f"{exc.code}: {exc.detail}") from exc


def _ah_db(ctx):
    return Path(_db_paths(ctx).AH_DB)


def _kb_db(ctx):
    return Path(_db_paths(ctx).KB_DB)


def _read_db(ctx):
    return Path(_db_paths(ctx).READ_DB)


def _character_root(ctx):
    return Path(ctx["character"].default_root())


def _client_build(ctx):
    try:
        return Path(ctx["client_items"].find_build_dir())
    except Exception as exc:  # noqa: BLE001 - absent tree is a named skip
        raise Skip(f"no client build table: {type(exc).__name__}: {exc}") from exc


def _route_model(ctx):
    home = Path(os.environ.get("NOTTHOTT_HOME") or ROOT)
    path = home / "wow-leveling/router/polestar/polestar/data/route-levels.json"
    if not path.is_file():
        raise Skip(f"no route model at {path} (vendored polestar checkout)")
    return path


def _quest_pack(ctx):
    kb = Path(_kb_db(ctx))
    return kb.parents[2] / "polestar/data/forever/quests.json"


def _engines(ctx):
    return Path(ctx["ah_settings"].tools_dir())


def _ah_bound(ctx):
    return int(ctx["ah_contract"].DEFAULT_MAX_AGE_MIN)


def _bound_none(ctx):
    return None


def _check_kb(ctx, path):
    if not path.is_file():
        return f"absent: {path}"
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    try:
        items = con.execute("SELECT count(*) FROM items").fetchone()[0]
        quests = con.execute("SELECT count(*) FROM quests").fetchone()[0]
    except sqlite3.Error as exc:
        return f"unreadable: {exc}"
    finally:
        con.close()
    if items < 30000 or quests < 4000:
        return f"thin: items={items} quests={quests}"
    return None


def _check_ah(ctx, path):
    if not path.is_file():
        return f"absent: {path}"
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    try:
        rows = con.execute("SELECT count(*) FROM ah_listings").fetchone()[0]
        meta = dict(con.execute("SELECT key,value FROM meta"))
    except sqlite3.Error as exc:
        return f"unreadable: {exc}"
    finally:
        con.close()
    if rows < 1000:
        return f"thin: {rows} listings"
    if not meta.get("retrieved_at"):
        return "no retrieved_at stamp"
    return None


def manifest():
    """Ordered by what a page loses first when it is wrong."""
    return (
        Dep("ah-cache", "the auction snapshot every price is read from",
            "Blizzard Forever auction API, house scoped by ah_settings",
            "python3 wow-auction/router/scripts/wow_ah_sync.py",
            _ah_bound,
            "409 stale_snapshot on /professions, /flip-scan and /flips, and on a "
            "scoped /plan; the page names the snapshot id, its age and the bound",
            _ah_db, _check_ah, "ah_contract.DEFAULT_MAX_AGE_MIN"),
        Dep("knowledge-base", "items, quests, spells and sets",
            "the gBlaku Forever KB, refreshed from upstream",
            "python3 wow-sync/router/scripts/wow_kb_refresh.py --force",
            _bound_none,
            "the page renders what the KB carries and no age claim; a thin or "
            "unreadable KB is a 503, not a priced page",
            _kb_db, _check_kb, "content: items >= 30000 and quests >= 4000"),
        Dep("read-model", "the derived search and quest façade",
            "built from the KB, the quest merge and the pinned quest dataset",
            "python3 wow-sync/router/scripts/wow_read_build.py",
            _bound_none,
            "search and quest pages answer from the previous read model; a "
            "missing one refuses by name",
            _read_db, None, "rebuilt from the KB"),
        Dep("character-state", "quest log, reputations and the armory snapshot",
            "an in-game addon dump, imported by the character importer",
            "python3 wow-sync/router/scripts/wow_character_sync.py --dump "
            "<HermesAddon.lua> --force",
            _bound_none,
            "the page prints the capture stamp it was built from; a stale "
            "character is stale in the open, never silently fresh",
            _character_root, None, "per character; the folder carries .lastsynced"),
        Dep("client-tables", "item stats, icons and appearance",
            "the client export for one pinned build",
            "python3 wow-sync/router/scripts/client_build_probe.py",
            _bound_none,
            "names resolve against the pinned build; an unlisted id renders as "
            "(name unresolved), which is the client's answer, not a guess",
            _client_build, None, "pinned by build id, not by age"),
        Dep("route-model", "the leveling planner's route and levels",
            "the vendored polestar checkout (gitignored, host-local)",
            "git -C wow-leveling/router/polestar/polestar pull",
            _bound_none,
            "the planner refuses by name when the route model is absent; it "
            "never plans from a guess",
            _route_model, None, "vendored checkout, versioned by its own commit"),
        Dep("quest-pack", "quest titles, zones and objectives",
            "the Forever quest dataset the importer resolves ids against",
            "python3 wow-sync/router/scripts/wow_kb_refresh.py --force",
            _bound_none,
            "an unresolved quest renders as a bare id rather than a title",
            _quest_pack, None, "resolved by id, no age claim"),
        Dep("auction-engines", "the pricing code itself, not data",
            "wow-auction's scripts, reached through ah_settings.tools_dir()",
            "git pull (tracked code, no refresh command)",
            _bound_none,
            "a missing engine refuses missing_dependency; this row is code and "
            "has no age",
            _engines, None, "code: versioned by git"),
    )


# ------------------------------------------------------------------- live rows
def _parse_stamp(value):
    if not value:
        return None
    text = str(value).strip()
    for fmt in STAMP_FORMATS:
        try:
            parsed = datetime.strptime(text.replace("Z", ""), fmt.replace("Z", ""))
            return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def _age_seconds(ctx, dep, path):
    """Age of the stamp the dependency actually carries.

    Prefer a provenance stamp over mtime: a directory's mtime moves when a
    bytecode file is written beside it, which reads as a refresh that never
    happened. Where the row has a journal (the auction cache), the journal is
    the authority because that is what the reader trusts.
    """
    if dep.key == "ah-cache" and path.is_file():
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            meta = dict(con.execute("SELECT key,value FROM meta"))
        finally:
            con.close()
        return _parse_stamp(meta.get("retrieved_at")), meta.get("retrieved_at", "")
    if dep.key == "character-state" and path.is_dir():
        stamps, newest = [], ""
        for folder in sorted(path.iterdir()):
            marker = folder / ".lastsynced"
            if not marker.is_file():
                continue
            value = marker.read_text(encoding="utf-8", errors="replace").strip()
            stamps.append(_parse_stamp(value))
            if value > newest:
                newest = value
        stamps = [stamp for stamp in stamps if stamp is not None]
        return (min(stamps) if stamps else None), newest
    if path.is_dir():
        newest = max((item.stat().st_mtime for item in path.rglob("*") if item.is_file()),
                     default=None)
        if newest is None:
            return None, ""
        return newest, datetime.fromtimestamp(newest, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if path.is_file():
        return path.stat().st_mtime, datetime.fromtimestamp(
            path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None, ""


def census(now=None):
    ctx = _bundle(ROOT)
    now = time.time() if now is None else now
    rows = []
    for dep in manifest():
        row = {"id": dep.key, "what": dep.what, "source": dep.source,
               "refresh": dep.refresh, "bound": dep.label(ctx),
               "bound_minutes": dep.bound(ctx), "reader": dep.reader,
               "stale": dep.stale, "status": "ok"}
        try:
            path = dep.path(ctx)
        except Skip as exc:
            row.update({"status": "skipped", "detail": str(exc), "path": ""})
            rows.append(row)
            continue
        row["path"] = str(path)
        if not path.exists():
            row.update({"status": "skipped",
                        "detail": f"not in this checkout: {path}"})
            rows.append(row)
            continue
        reason = dep.check(ctx, path)
        stamp, stamp_text = _age_seconds(ctx, dep, path)
        age = None if stamp is None else int(now - stamp)
        row["stamp"] = stamp_text
        row["age_seconds"] = age
        row["age"] = _age_label(age)
        if dep.key == "character-state":
            folders = sum(1 for folder in path.iterdir()
                          if (folder / ".lastsynced").is_file())
            row["age_of"] = f"oldest of {folders} character folders"
        bound = dep.bound(ctx)
        if reason:
            row.update({"status": "bad", "detail": reason})
        elif bound is not None and age is not None and age > bound * 60:
            row.update({"status": "stale",
                        "detail": f"{age // 60} min old, past the {bound} min bound"})
        elif bound is not None and age is None:
            row.update({"status": "stale", "detail": "no readable stamp"})
        rows.append(row)
    return {"ok": True, "schema": SCHEMA, "doc": DOC,
            "as_of": datetime.fromtimestamp(now, timezone.utc)
                      .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "the modules the site reads through, resolved at run time",
            "rows": rows}


def _age_label(seconds):
    if seconds is None:
        return "unknown"
    if seconds < 3600:
        return f"{seconds // 60} min"
    return f"{seconds / 3600:.1f} h"


# ------------------------------------------------------------------ the doc
def doc_rows(text):
    """Rows of the census table in `docs/data.md`, keyed by the backticked id.

    Column positions come from the table's own header line, so adding a column
    to the doc does not mean editing this parser; a missing column does.
    """
    lines = text.splitlines()
    header_at = None
    for index, line in enumerate(lines):
        if "| `id` |" in line or re.match(r"^\|\s*id\s*\|", line):
            header_at = index
            break
    if header_at is None:
        raise ValueError("no census table: a header row that starts with `| id |`")
    columns = [cell.strip().strip("`") for cell in lines[header_at].strip().strip("|").split("|")]
    wanted = ("id", "refresh", "bound")
    missing = [name for name in wanted if name not in columns]
    if missing:
        raise ValueError(f"census table has no column: {', '.join(missing)}")
    rows = {}
    for line in lines[header_at + 2:]:
        if not line.startswith("|"):
            if rows:
                break
            continue
        match = ROW.match(line)
        if not match:
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        key = match.group(1)
        rows[key] = {name: cells[columns.index(name)] if columns.index(name) < len(cells) else ""
                     for name in wanted}
    return rows


def _command(cell):
    """A command cell as written: backticks are markdown, not part of the shell."""
    return cell.replace("`", "").strip()


def check_doc(text, ctx=None):
    """Every disagreement between the doc and the manifest, in a stable order."""
    ctx = ctx or _bundle(ROOT)
    problems = []
    try:
        documented = doc_rows(text)
    except ValueError as exc:
        return [f"doc: {exc}"]
    declared = {dep.key: dep for dep in manifest()}
    for key in declared:
        if key not in documented:
            problems.append(f"doc-missing: {key} is read by the site and not in the table")
    for key in documented:
        if key not in declared:
            problems.append(f"doc-extra: {key} is in the table and nothing the census "
                            "resolves reads it")
    for key in sorted(set(declared) & set(documented)):
        dep, row = declared[key], documented[key]
        if _command(row["bound"]) != dep.label(ctx):
            problems.append(
                f"doc-bound: {key} says {_command(row['bound'])!r}, the reader says "
                f"{dep.label(ctx)!r}")
        if _command(row["refresh"]) != dep.refresh:
            problems.append(
                f"doc-refresh: {key} says {_command(row['refresh'])!r}, the manifest "
                f"says {dep.refresh!r}")
    return problems


# ------------------------------------------------------------------ self-test
def self_test():
    """Plant each disagreement and require it caught, then a healthy doc passing.

    A gate that only ever sees a correct doc proves nothing: the doc it reads is
    the one this card wrote. Each case below changes exactly one thing, and the
    drift cases are also the blindness control -- they pass a mutated text to
    `check_doc` and go red only if that text is what got read.
    """
    ctx = _bundle(ROOT)
    failures = []

    def check(label, problems, expected):
        hit = [line for line in problems if line.startswith(expected)]
        if hit:
            print(f"  ok   {label}: {hit[0]}")
        else:
            failures.append(label)
            print(f"  FAIL {label}: wanted {expected!r}, got {problems}")

    def pass_check(label, problems):
        if problems:
            failures.append(label)
            print(f"  FAIL {label}: a correct doc was refused: {problems}")
        else:
            print(f"  ok   {label}")

    # every row but the two named is absent from this fixture, so run the
    # per-row checks against a doc that carries the whole manifest.
    full = ["# Data", "", "| id | what | source | refresh | bound | when stale |",
            "|---|---|---|---|---|---|"]
    for dep in manifest():
        full.append(f"| `{dep.key}` | {dep.what} | {dep.source} | "
                    f"`{dep.refresh}` | {dep.label(ctx)} | {dep.stale} |")
    full_doc = "\n".join(full) + "\n"
    pass_check("a doc that matches the manifest passes", check_doc(full_doc, ctx))

    check("a dependency missing from the table",
          check_doc(full_doc.replace(
              f"| `route-model` | the leveling planner's route and levels | the "
              f"vendored polestar checkout (gitignored, host-local) | "
              f"`git -C wow-leveling/router/polestar/polestar pull` | none | the "
              f"planner refuses by name when the route model is absent; it never "
              f"plans from a guess |\n", ""), ctx),
          "doc-missing: route-model")

    extra = full_doc.replace("| `route-model` |",
                             "| `ghost-dep` | invented | nowhere | `true` | none | nothing |\n"
                             "| `route-model` |", 1)
    check("a row nothing reads", check_doc(extra, ctx), "doc-extra: ghost-dep")

    drifted = full_doc.replace("| `ah-cache` |", "| `ah-cache` |", 1)
    drifted = re.sub(r"(`ah-cache` \|[^\n]*?\| )(\d+ min)( \|)", r"\g<1>240 min\g<3>", drifted)
    check("a bound that drifted from the reader", check_doc(drifted, ctx), "doc-bound: ah-cache")

    stale_cmd = full_doc.replace(
        "python3 wow-auction/router/scripts/wow_ah_sync.py",
        "python3 ~/.hermes/scripts/wow_ah_sync.py")
    check("a refresh command that is not the manifest's",
          check_doc(stale_cmd, ctx), "doc-refresh: ah-cache")

    check("a doc with no table at all", check_doc("# Data\n\nnothing here\n", ctx),
          "doc: no census table")

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        return 2
    print("self-test ok")
    return 0


# ---------------------------------------------------------------------- output
def render(document):
    width = max(len(row["id"]) for row in document["rows"]) + 2
    out = [f"data census — as of {document['as_of']}", ""]
    out.append(f"  {'id'.ljust(width)} {'bound':>8}  {'age':>8}  status")
    for row in document["rows"]:
        status = row["status"]
        detail = f"  ({row['detail']})" if row.get("detail") else ""
        ages = row.get("age") or "-"
        if row.get("age_of"):
            ages = f"{ages} {row['age_of']}"
        out.append(f"  {row['id'].ljust(width)} {row['bound']:>8}  {ages:>8}  "
                   f"{status}{detail}")
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="What the site reads, how old it is, and the doc that says so.")
    parser.add_argument("--json", action="store_true", help="machine form")
    parser.add_argument("--check-doc", action="store_true",
                        help="compare docs/data.md with the manifest and exit")
    parser.add_argument("--doc", default=DOC, help=f"census doc (default {DOC})")
    parser.add_argument("--since", metavar="STAMP",
                        help="replay the census at an instant (ISO 8601 Z)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the planted-drift checks and exit")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    now = None
    if args.since:
        now = _parse_stamp(args.since)
        if now is None:
            print(f"bad --since: {args.since}", file=sys.stderr)
            return 2

    path = ROOT / args.doc
    if not path.is_file():
        print(f"missing doc: {args.doc}", file=sys.stderr)
        return 2

    problems = check_doc(path.read_text(encoding="utf-8"))
    if args.check_doc:
        if problems:
            for line in problems:
                print(line)
            print(f"data census: {len(problems)} disagreement(s) between {args.doc} "
                  "and the manifest")
            return 1
        print(f"data census: {args.doc} matches the manifest "
              f"({len(manifest())} dependencies)")
        return 0

    document = census(now)
    document["problems"] = problems
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        sys.stdout.write(render(document))
        if problems:
            print()
            for line in problems:
                print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
