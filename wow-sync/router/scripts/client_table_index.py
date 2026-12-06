#!/usr/bin/env python3
"""client_table_index.py — every table the client holds, by name, with its columns.

The client carries 1,161 DB2 tables and the repository names 23 of them in
exports. "Does the client have a table for X?" therefore had no answer but
memory, and a gap could not say whether it was buildable from client data or
absent from the client altogether.

This script writes that answer down once:

    wow-sync/databases/polestar/data/sources/client-tables/index.json

One record per table: the fileDataID `forge gamedata list` reports, the row
count the export wrote, and the header's column names. No rows are kept — this
is an index of what exists, not a dump of what it says.

Determinism
-----------
The document is the input, restated: no clock, no directory order, sorted keys,
build and forge commit recorded. A rebuild on the same client and the same
WoWDBDefs checkout is byte-identical, which is what `--check` compares.

Resumability
------------
Each table's record is written to `<out>.parts/<Table>.json` as soon as its
export finishes, atomically. An interrupted sweep resumes with the parts it
already has; `--refresh` re-exports. A table whose export fails is recorded in
the document's `failures` map and the sweep continues, so one unreadable table
does not restart 1,160 others.

Usage
-----
    python3 wow-sync/router/scripts/client_table_index.py              # sweep, write
    python3 wow-sync/router/scripts/client_table_index.py --refresh    # re-export all
    python3 wow-sync/router/scripts/client_table_index.py --table Item # one table
    python3 wow-sync/router/scripts/client_table_index.py --lookup ItemSparse.ItemLevel
    python3 wow-sync/router/scripts/client_table_index.py --check      # rebuild from parts, byte-compare
    python3 wow-sync/router/scripts/client_table_index.py --check --live
    python3 wow-sync/router/scripts/client_table_index.py --header
    python3 wow-sync/router/scripts/client_table_index.py --json

Exit codes: 0 the question was answered, 1 no such table/column or drift,
2 usage, a named gap, or a failed gate.

The `--defs` default is the vendored polestar checkout, which is gitignored, so
this is a host tool: `--check` reads the parts it left, and CI runs the
coverage gate over the committed index instead.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CAPABILITY = "client-table-index"
SCHEMA = "notthott-client-table-index/1"
SOURCE = "the installed Warcraft client, read through `forge gamedata list/export`"
STAMP_PREFIX = "wowf"

# Declared bindings: what this program reads from outside, and the fields every
# table record writes. `table` varies — a request that names one table must
# reach the sweep, or the tool would answer every later question with whatever
# it was first pointed at. The paths do not vary: they are the run's source.
BINDINGS = {
    "reads": {
        "forge": {"kind": "source", "varies": False, "step": "open"},
        "wow": {"kind": "source", "varies": False, "step": "open"},
        "defs": {"kind": "source", "varies": False, "step": "open"},
        "table": {"kind": "request", "varies": True, "step": "sweep"},
    },
    "writes": ["columns", "filedata_id", "rows"],
}

# The plan, in order. A failure names the step it died in and the steps already
# proven, so one step is repaired rather than the whole sweep re-derived.
STEPS = ["open", "provenance", "sweep", "writes", "bindings", "replay", "emit"]

EXPORT_LINE = re.compile(r"^(?P<table>\S+): (?P<rows>\d+) rows in ")
VERSION_COMMIT = re.compile(r"\(([0-9a-f]{7,40})\)")


class StepFailed(Exception):
    """A named step failed; carries enough to repair that step alone."""

    def __init__(self, step, bindings, diagnostic, done, kind="fail"):
        super().__init__(diagnostic)
        self.step, self.bindings, self.diagnostic = step, bindings, diagnostic
        self.done, self.kind = list(done), kind

    def doc(self):
        return {
            "deopt": {
                "capability": CAPABILITY,
                "kind": self.kind,
                "step": self.step,
                "diagnostic": self.diagnostic,
                "bindings": self.bindings,
                "proven": self.done,
                "repair": ("Repair this step only. The steps under 'proven' hold "
                           "on this input; do not re-derive them. Everything "
                           "after the failed step has not run."),
            }
        }


def new_ctx():
    return {"bindings": {}, "done": []}


def use(ctx, name, value):
    if name not in BINDINGS["reads"]:
        raise RuntimeError(f"read {name!r} used but not declared in BINDINGS")
    ctx["bindings"][name] = value


@contextlib.contextmanager
def step(ctx, name):
    try:
        yield
    except StepFailed:
        raise
    except Exception as exc:
        raise StepFailed(name, dict(ctx["bindings"]),
                         f"{type(exc).__name__}: {exc}", ctx["done"]) from exc
    ctx["done"].append(name)


# ------------------------------------------------------------------ defaults

def repo_root():
    return Path(os.environ.get("NOTTHOTT_HOME")
                or Path(__file__).resolve().parents[3])


def defaults(root):
    home = Path(root)
    client_tables = home / "wow-sync" / "databases" / "polestar" / "data" / "sources" / "client-tables"
    return {
        "wow": home / "wow-client",
        "defs": home / "wow-leveling" / "router" / "polestar" / "polestar" / "data" / "sources" / "wowdbdefs",
        "out": client_tables / "index.json",
        "forge": Path(os.environ.get("FORGE") or shutil.which("forge") or "forge"),
    }


# ------------------------------------------------------------------ provenance

def forge_version(forge):
    """The forge build that read the client.

    Two checkouts can carry the same forge version string and different table
    layouts; the parenthesised commit is the part that distinguishes them, so a
    version without one is recorded verbatim and its commit as `None`.
    """
    result = subprocess.run([str(forge), "--version"], capture_output=True,
                            text=True, timeout=60)
    line = (result.stdout or result.stderr or "").strip().splitlines()
    text = line[0].strip() if line else ""
    if result.returncode != 0 or not text:
        raise RuntimeError(f"{forge} --version exited {result.returncode}: "
                           f"{(result.stderr or result.stdout or '').strip()[:200]}")
    match = VERSION_COMMIT.search(text)
    return {"version": text, "commit": match.group(1) if match else None}


def defs_commit(defs):
    """The WoWDBDefs checkout the layouts came from, when it is a git clone.

    The vendored copy is a plain directory in some trees; absence is recorded as
    `None` rather than invented, and a change of commit is visible in the diff
    of this index because column names move with it.
    """
    try:
        result = subprocess.run(["git", "-C", str(defs), "rev-parse", "--short=7", "HEAD"],
                                capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def read_list(forge, wow, defs, timeout=300):
    """`forge gamedata list` as an ordered map name -> fileDataID, plus the banner.

    The banner on stderr names the product, the build and the folder that was
    opened; the first token is the product. A list with no rows is a named gap:
    a sweep that quietly wrote an empty index would answer "the client has no
    tables" for a broken install.
    """
    result = subprocess.run(
        [str(forge), "gamedata", "list", "--wow", str(wow), "--defs", str(defs)],
        capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(f"forge gamedata list exited {result.returncode}: "
                           f"{(result.stderr or result.stdout).strip()[:300]}")
    tables = {}
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        name, _, fdid = line.partition("\t")
        if not name or not fdid.isdigit():
            raise RuntimeError(f"unreadable list line: {line!r}")
        tables[name] = int(fdid)
    if not tables:
        raise RuntimeError(f"forge gamedata list named no tables for {wow}")
    banner = (result.stderr or "").strip().splitlines()
    first = banner[0] if banner else ""
    parts = first.split()
    product = parts[0] if parts else None
    build = next((token for token in parts if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", token)), None)
    if not product or not build:
        raise RuntimeError(f"the list banner names no product/build: {first!r}")
    return tables, {"product": product, "build": build, "banner": first}


# ------------------------------------------------------------------ one table

def read_export(forge, wow, defs, table):
    """Export one table, keep its header, count its rows, drop the rows.

    Stdout is streamed through csv.reader because a quoted field can hold a
    newline: counting physical lines would overcount exactly the tables with
    descriptions in them. Stderr goes to a file, not a pipe, so a chatty export
    cannot fill a pipe while stdout is being drained.
    """
    with tempfile.TemporaryFile("w+", encoding="utf-8") as err:
        proc = subprocess.Popen(
            [str(forge), "gamedata", "export", "--table", table,
             "--wow", str(wow), "--defs", str(defs)],
            stdout=subprocess.PIPE, stderr=err)
        header, rows = None, 0
        try:
            stream = io.TextIOWrapper(proc.stdout, encoding="utf-8", errors="replace")
            reader = csv.reader(stream)
            header = next(reader, None)
            rows = sum(1 for _ in reader)
        finally:
            stream.close()
            proc.wait(timeout=1800)
        err.seek(0)
        notes = err.read()
    if proc.returncode != 0:
        # The banner is the first line on stderr and the diagnostic is the last;
        # taking the first names the client folder and hides the reason.
        lines = [line for line in notes.strip().splitlines() if line.strip()]
        reason = lines[-1].strip() if lines else f"exit {proc.returncode}"
        raise RuntimeError(reason[:300])
    if not header:
        raise RuntimeError("the export wrote no header row")
    reported = None
    for line in notes.splitlines():
        match = EXPORT_LINE.match(line)
        if match and match.group("table") == table:
            reported = int(match.group("rows"))
    return {"columns": [column.strip() for column in header],
            "rows": rows,
            "reported_rows": reported}


# ------------------------------------------------------------------ the sweep

def dump(document):
    """The one serializer. `--check` compares the bytes this returns."""
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def parts_dir(out, work_dir=None):
    return Path(work_dir) if work_dir else Path(out).with_name(Path(out).stem + ".parts")


def part_path(work, table):
    return Path(work) / f"{table}.json"


def load_part(path):
    try:
        record = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if set(record) != set(BINDINGS["writes"]):
        return None
    if not isinstance(record.get("columns"), list) or not record["columns"]:
        return None
    if not isinstance(record.get("rows"), int) or not isinstance(record.get("filedata_id"), int):
        return None
    return record


def sweep(ctx, args, tables, meta, work, selected):
    """Export every selected table that has no part yet; return records+failures.

    A part is a completed table. It is keyed by name only, so `--refresh` is the
    way to replace one — a silent staleness the index cannot show would be worse
    than a sweep that takes five minutes.
    """
    records, failures = {}, {}
    for table in selected:
        path = part_path(work, table)
        cached = None if args.refresh else load_part(path)
        if cached is not None and cached["filedata_id"] == tables[table]:
            records[table] = cached
            continue
        with step(ctx, f"sweep:{table}"):
            try:
                row = read_export(args.forge, args.wow, args.defs, table)
            except RuntimeError as exc:
                # One unreadable table is a fact about that table, not a reason
                # to throw away 1,160 finished parts.
                failures[table] = {"filedata_id": tables[table], "reason": str(exc)}
                row = None
        if row is None:
            continue
        # The CSV line count is not the row count: `SceneScriptText` holds script
        # bodies with unescaped quotes, so forge's writer emits a field the CSV
        # reader must split again (147 rows read as 401). Forge's own count is
        # the table's row count; the parse only has to lose nothing.
        parsed, reported = row["rows"], row["reported_rows"]
        rows = reported if reported is not None else parsed
        if reported is not None and parsed < reported:
            failures[table] = {"filedata_id": tables[table],
                               "reason": (f"forge reported {reported} rows, the CSV "
                                          f"parsed {parsed}: rows were lost")}
            continue
        record = {"columns": row["columns"], "filedata_id": tables[table],
                  "rows": rows}
        write_atomic(path, dump(record))
        records[table] = record
    return records, failures


def build_document(meta, forge, defs_commit_value, records, failures):
    stamp = f"{STAMP_PREFIX} {meta['build']}"
    header = {
        "capability": CAPABILITY,
        "source": SOURCE,
        "product": meta["product"],
        "build": meta["build"],
        "forge": forge,
        "defs_commit": defs_commit_value,
        "stamp": stamp,
        # No clock: the build id is the content's age. `docs/data.md` says a
        # client table is pinned by its build, not by a time bound.
        "content_checked_at": stamp,
        "generated_at": None,
        "table_count": len(records),
    }
    return {
        "schema": SCHEMA,
        "header": header,
        "tables": {name: records[name] for name in sorted(records)},
        "failures": {name: failures[name] for name in sorted(failures)},
    }


# ------------------------------------------------------------------ modes

def source_identity(args, ctx):
    use(ctx, "forge", str(args.forge))
    use(ctx, "wow", str(args.wow))
    use(ctx, "defs", str(args.defs))
    with step(ctx, "open"):
        for label, path in (("client", args.wow), ("WoWDBDefs", args.defs)):
            if not Path(path).is_dir():
                raise FileNotFoundError(f"no {label} directory at {path}")
    with step(ctx, "provenance"):
        forge = forge_version(args.forge)
        commit = defs_commit(args.defs)
    return forge, commit


def run_sweep(args, ctx):
    forge, commit = source_identity(args, ctx)
    with step(ctx, "list"):
        tables, meta = read_list(args.forge, args.wow, args.defs)
    use(ctx, "table", args.table or [])
    selected = sorted(tables)
    if args.table:
        missing = [name for name in args.table if name not in tables]
        if missing:
            raise StepFailed("open", dict(ctx["bindings"]),
                             f"the client has no table named {', '.join(missing)}",
                             ctx["done"], kind="gap")
        selected = sorted(dict.fromkeys(args.table))
    with step(ctx, "sweep"):
        work = parts_dir(args.out, args.work_dir)
        work.mkdir(parents=True, exist_ok=True)
        records, failures = sweep(ctx, args, tables, meta, work, selected)
    document = build_document(meta, forge, commit, records, failures)
    with step(ctx, "writes"):
        for name, record in document["tables"].items():
            if set(record) != set(BINDINGS["writes"]):
                raise ValueError(f"table {name} fields {sorted(record)} != declared "
                                 f"writes {sorted(BINDINGS['writes'])}")
    with step(ctx, "bindings"):
        missing = sorted(set(BINDINGS["reads"]) - set(ctx["bindings"]))
        if missing:
            raise ValueError(f"declared reads never bound: {missing}")
    return document


def assemble_from_parts(args, ctx):
    """Rebuild the document from the parts cache, without touching the client.

    The table set comes from the committed index, so a part deleted from under a
    check is a named gap rather than a silently shorter document.
    """
    target = Path(args.out)
    if not target.is_file():
        raise StepFailed("open", dict(ctx["bindings"]), f"no index at {target}",
                         ctx["done"], kind="gap")
    committed = json.loads(target.read_text(encoding="utf-8"))
    head = committed.get("header") or {}
    tables = committed.get("tables") or {}
    work = parts_dir(args.out, args.work_dir)
    records = {}
    for name in tables:
        record = load_part(part_path(work, name))
        if record is None:
            raise StepFailed("sweep", dict(ctx["bindings"]),
                             f"no part for {name}; run the sweep once "
                             f"(python3 {Path(__file__).name})", ctx["done"], kind="gap")
        records[name] = record
    meta = {"product": head.get("product"), "build": head.get("build")}
    if not meta["product"] or not meta["build"]:
        raise StepFailed("provenance", dict(ctx["bindings"]),
                         "the committed index names no product/build", ctx["done"])
    return build_document(meta, head.get("forge"), head.get("defs_commit"),
                          records, committed.get("failures") or {})


def check(args, ctx):
    document = assemble_from_parts(args, ctx)
    target = Path(args.out)
    want = target.read_bytes()
    got = dump(document).encode("utf-8")
    if want != got:
        first = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b),
                     min(len(want), len(got)))
        raise StepFailed("emit", dict(ctx["bindings"]),
                         f"{target} drifts from its own parts at byte {first} "
                         f"(committed {len(want)} bytes, rebuilt {len(got)})",
                         ctx["done"])
    print(f"PASS check: {len(document['tables'])} tables rebuild byte-identically "
          f"from {parts_dir(args.out, args.work_dir)}")
    return 0


def lookup(args, ctx):
    target = Path(args.out)
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except OSError:
        raise StepFailed("open", dict(ctx["bindings"]), f"no index at {target}",
                         ctx["done"], kind="gap")
    ref = args.lookup
    table, _, column = ref.rpartition(".")
    if not table:
        table, column = ref, ""
    record = (document.get("tables") or {}).get(table)
    if record is None:
        answer = {"ref": ref, "found": False, "table": table, "column": column or None,
                  "reason": "the client holds no table with that name"}
    elif column and column not in record["columns"]:
        answer = {"ref": ref, "found": False, "table": table, "column": column,
                  "reason": f"{table} has no column {column}",
                  "columns": record["columns"]}
    else:
        answer = {"ref": ref, "found": True, "table": table,
                  "column": column or None, "rows": record["rows"],
                  "filedata_id": record["filedata_id"],
                  "columns": record["columns"]}
    if args.json:
        print(json.dumps(answer, indent=2, sort_keys=True))
    elif answer["found"]:
        if column:
            print(f"{table}.{column}: yes ({record['rows']} rows, build "
                  f"{document['header']['build']})")
        else:
            print(f"{table}: {record['rows']} rows, fdid {record['filedata_id']}, "
                  f"columns {' '.join(record['columns'])}")
    else:
        print(f"{ref}: no — {answer['reason']}")
    return 0 if answer["found"] else 1


def emit_header(args, ctx):
    """The header alone, for the proof block and for `--json` consumers."""
    target = Path(args.out)
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except OSError:
        raise StepFailed("open", dict(ctx["bindings"]), f"no index at {target}",
                         ctx["done"], kind="gap")
    print(json.dumps(document["header"], indent=2, sort_keys=True))
    return 0


def render(document):
    head = document["header"]
    total = sum(record["rows"] for record in document["tables"].values())
    out = [f"{head['capability']} — {head['product']} {head['build']}",
           f"  source: {head['source']}",
           f"  forge:  {head['forge']['version']} ({head['forge']['commit'] or 'no commit'})",
           f"  defs:   {head['defs_commit'] or 'not a git checkout'}",
           f"  stamp:  {head['stamp']}",
           f"  tables: {head['table_count']} across {total} rows"]
    if document["failures"]:
        out.append(f"  failures: {len(document['failures'])}")
        for name, failure in document["failures"].items():
            out.append(f"    {name} (fdid {failure['filedata_id']}): {failure['reason']}")
    return "\n".join(out)


# ------------------------------------------------------------------ gates

def replay(document, path, ctx):
    """Compare the document to a checked-in expectation, byte for byte.

    The expectation is written from the fixture's fake client, never dumped from
    this program: a dump blesses whatever the tool does today, which is the
    failure the replay exists to catch.
    """
    with step(ctx, "replay"):
        p = Path(path)
        if not p.is_file():
            raise StepFailed("replay", dict(ctx["bindings"]),
                             f"no expectation file at {p}", ctx["done"], kind="gap")
        try:
            expected = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{p} is not JSON: {exc}")
        for key in ("header", "tables"):
            if key not in expected:
                raise ValueError(f"{p} has no {key!r} key")
        got = json.loads(dump(document))
        for key, want in sorted(expected["header"].items()):
            if want == "*":
                continue
            if got["header"].get(key) != want:
                raise ValueError(f"header {key!r}: expected {want!r}, "
                                 f"got {got['header'].get(key)!r}")
        want, have = expected["tables"], got["tables"]
        if set(want) != set(have):
            raise ValueError(f"tables: expected {sorted(want)}, got {sorted(have)}")
        for name in sorted(want):
            for field in sorted(set(want[name]) | set(have[name])):
                if want[name].get(field) != have[name].get(field):
                    raise ValueError(
                        f"table {name} field {field!r}: expected "
                        f"{want[name].get(field)!r}, got {have[name].get(field)!r}")


def audit_bindings(args, ctx):
    """Prove the request's table selection reaches the sweep.

    Two runs that differ only in the requested table must differ in the output.
    Identical documents mean `--table` never reached the selection — the
    hard-coded request value this gate exists to catch.
    """
    with step(ctx, "bindings"):
        everything = run_sweep(argparse.Namespace(**{**vars(args), "table": None}),
                               new_ctx())
        selected = sorted(everything["tables"])[0]
        one = run_sweep(argparse.Namespace(**{**vars(args), "table": [selected]}),
                        new_ctx())
        if sorted(one["tables"]) == sorted(everything["tables"]):
            raise ValueError(
                f"read 'table' appears unbound: (all) and {selected!r} select the "
                f"same tables, so --table is not reaching the sweep")
        print(f"PASS binding table: (all) -> {len(everything['tables'])} tables; "
              f"{selected!r} -> {len(one['tables'])}, so the request value "
              f"reached the sweep")


def self_test(args, ctx, fixture_dir):
    """Every planted defect must turn the tool red, and a resume must not re-export."""
    fake = Path(fixture_dir) / "fake-forge.py"
    if not fake.is_file():
        raise StepFailed("open", dict(ctx["bindings"]),
                         f"no fixture forge at {fake}", ctx["done"], kind="gap")
    checks = []
    tmp = Path(tempfile.mkdtemp(prefix="client-table-index-"))
    try:
        base = dict(forge=fake, wow=tmp / "client", defs=tmp / "defs",
                    out=tmp / "out" / "index.json", work_dir=None, refresh=False,
                    table=None, json=False)
        (tmp / "client").mkdir()
        (tmp / "defs").mkdir()

        def run(**overrides):
            return run_sweep(argparse.Namespace(**{**base, **overrides}), new_ctx())

        first = run()
        if sorted(first["tables"]) != ["Alpha", "Beta", "Gamma"]:
            raise AssertionError(f"the fixture client should hold three readable "
                                 f"tables, got {sorted(first['tables'])}")
        if sorted(first["failures"]) != ["Bad"]:
            raise AssertionError(f"the unreadable table should be recorded once, "
                                 f"got {first['failures']}")
        checks.append("one unreadable table is recorded and the sweep continues")

        if first["tables"]["Alpha"]["columns"] != ["ID", "Name_lang", "Score"]:
            raise AssertionError(f"Alpha's columns: {first['tables']['Alpha']['columns']}")
        if first["tables"]["Alpha"]["rows"] != 3:
            raise AssertionError(f"Alpha rows: {first['tables']['Alpha']['rows']}")
        if first["tables"]["Gamma"]["rows"] != 0:
            raise AssertionError("Gamma is the empty table; its row count should be 0")
        checks.append("header kept, rows counted, an empty table is 0 not absent")

        write_atomic(base["out"], dump(first))
        if dump(run()) != dump(first):
            raise AssertionError("two sweeps of one client differ")
        checks.append("two runs byte-identical")

        log = tmp / "client" / "exports.log"
        before = log.read_text().splitlines() if log.exists() else []
        run()
        after = log.read_text().splitlines()
        new = after[len(before):]
        if not before or new != ["Bad"]:
            raise AssertionError(f"a resume exported {new!r}; only the table with "
                                 f"no part may be retried")
        checks.append(f"resume: {len(before)} exports, only the failed table retried")

        Path(base["out"]).write_text(dump(first).replace('"rows": 5', '"rows": 6', 1),
                                     encoding="utf-8")
        try:
            check(argparse.Namespace(**base), new_ctx())
        except StepFailed as exc:
            if exc.step != "emit":
                raise AssertionError(f"drift was reported at {exc.step!r}, not 'emit'")
            checks.append("a one-row edit turns --check red at 'emit'")
        else:
            raise AssertionError("a drifted index passed --check")

        write_atomic(base["out"], dump(first))
        if check(argparse.Namespace(**base), new_ctx()) != 0:
            raise AssertionError("--check of the committed bytes did not exit 0")
        checks.append("--check exits 0 on the committed bytes")

        gone = argparse.Namespace(**{**base, "out": tmp / "out" / "absent.json"})
        try:
            assemble_from_parts(gone, new_ctx())
        except StepFailed as exc:
            if exc.kind != "gap":
                raise AssertionError(f"a missing index was reported as {exc.kind!r}")
            checks.append("a missing index is a named gap, not an empty answer")
        else:
            raise AssertionError("a missing index was answered as if it existed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"PASS self-test: {len(checks)} checks, 0 failures")
    for line in checks:
        print(f"  - {line}")
    return 0


# ------------------------------------------------------------------ main

def main(argv=None):
    p = argparse.ArgumentParser(description="index every table the client holds")
    root = repo_root()
    fallback = defaults(root)
    p.add_argument("--wow", default=str(fallback["wow"]))
    p.add_argument("--defs", default=str(fallback["defs"]))
    p.add_argument("--forge", default=str(fallback["forge"]))
    p.add_argument("--out", default=str(fallback["out"]))
    p.add_argument("--work-dir", dest="work_dir",
                   help="the resumable parts cache (default: <out>.parts)")
    p.add_argument("--table", action="append",
                   help="export only this table (repeatable)")
    p.add_argument("--refresh", action="store_true",
                   help="re-export tables whose part already exists")
    p.add_argument("--check", action="store_true",
                   help="rebuild from the parts cache and byte-compare")
    p.add_argument("--live", action="store_true",
                   help="with --check: re-export every table instead of reading parts")
    p.add_argument("--lookup", metavar="TABLE[.COLUMN]",
                   help="answer whether a table or column exists")
    p.add_argument("--header", action="store_true",
                   help="print the index header as JSON")
    p.add_argument("--json", action="store_true")
    p.add_argument("--self-test", action="store_true", dest="self_test")
    p.add_argument("--replay", metavar="EXPECTED.json")
    p.add_argument("--fixtures", default=str(root / "testing" / "fixtures" / "client-table-index"),
                   help="the fixture client the self-test and replay run against")
    p.add_argument("--check-bindings", action="store_true", dest="check_bindings")
    p.add_argument("--deopt", action="store_true")
    args = p.parse_args(argv)

    if args.deopt and not (args.lookup or args.check or args.header or args.self_test
                           or args.replay or args.check_bindings):
        print(json.dumps({"plan": STEPS, "capability": CAPABILITY,
                          "bindings": BINDINGS}, indent=2, sort_keys=True))
        return 0

    ctx = new_ctx()
    try:
        if args.check:
            if args.live:
                document = run_sweep(args, ctx)
                target = Path(args.out)
                if not target.is_file():
                    raise StepFailed("emit", dict(ctx["bindings"]),
                                     f"no index at {target} to compare", ctx["done"],
                                     kind="gap")
                if target.read_bytes() != dump(document).encode("utf-8"):
                    raise StepFailed("emit", dict(ctx["bindings"]),
                                     f"{target} drifts from a fresh sweep",
                                     ctx["done"])
                print(f"PASS live check: {len(document['tables'])} tables match a "
                      f"fresh export")
            else:
                return check(args, ctx)
        elif args.self_test:
            return self_test(args, ctx, args.fixtures)
        elif args.replay:
            fixture = Path(args.fixtures) / "fake-forge.py"
            options = argparse.Namespace(**{**vars(args), "forge": fixture,
                                            "table": None, "refresh": True})
            tmp = Path(tempfile.mkdtemp(prefix="client-table-index-replay-"))
            try:
                (tmp / "client").mkdir()
                (tmp / "defs").mkdir()
                options.wow, options.defs = tmp / "client", tmp / "defs"
                options.out, options.work_dir = tmp / "index.json", None
                document = run_sweep(options, ctx)
                replay(document, args.replay, ctx)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            print(f"PASS replay: the fixture client's {len(document['tables'])} tables "
                  f"match {args.replay}")
        elif args.check_bindings:
            fixture = Path(args.fixtures) / "fake-forge.py"
            tmp = Path(tempfile.mkdtemp(prefix="client-table-index-bind-"))
            try:
                (tmp / "client").mkdir()
                (tmp / "defs").mkdir()
                options = argparse.Namespace(**{**vars(args), "forge": fixture,
                                                "wow": tmp / "client", "defs": tmp / "defs",
                                                "out": tmp / "index.json",
                                                "work_dir": None})
                audit_bindings(options, ctx)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        elif args.lookup:
            return lookup(args, ctx)
        elif args.header:
            return emit_header(args, ctx)
        else:
            document = run_sweep(args, ctx)
            with step(ctx, "emit"):
                write_atomic(args.out, dump(document))
            if args.json:
                print(dump(document), end="")
            else:
                print(render(document))
            if document["failures"]:
                return 1
    except StepFailed as exc:
        if args.deopt:
            print(json.dumps(exc.doc(), indent=2, sort_keys=True))
        else:
            print(f"FAIL {exc.kind} at step {exc.step!r}: {exc.diagnostic}",
                  file=sys.stderr)
            print(f"  proven: {exc.done or ['(nothing)']}", file=sys.stderr)
            print("  repair this step only; run with --deopt for the JSON form",
                  file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
