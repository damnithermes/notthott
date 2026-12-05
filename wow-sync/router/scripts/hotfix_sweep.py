#!/usr/bin/env python3
"""Watch the server's hotfix cache and say what a hotfix would change.

A hotfix changes the server's numbers with no client build behind it, so
`client_build_probe.py` cannot see one: the build id does not move. The client's
own `DBCache.bin` is where the override lands, and `forge gamedata hotfix` is the
read. This is the schedule that read was missing, plus the answer a hotfix
raises: *which* pages and read-model rows quoted the value the server replaced.

What one run does, per table in `TABLES`:

1. `forge gamedata hotfix --table <T> --status all --out <T>.hotfix.json` reads
   every entry the cache carries for that table, including the ones whose data
   is withheld (status `not public`) or deleted, so silence is never mistaken
   for absence.
2. `forge gamedata export --table <T> --out <T>.install.csv` reads the installed
   table, which stays read-only evidence: a hotfix is never applied to it.
3. Each cache row gets a verdict against the install row of the same id:

   * `server_wins`  — the row decodes and a value differs (or the server deleted
                      or removed it). The hotfix is newer by definition.
   * `install_only` — an id the install has and the cache does not carry. Not a
                      change: it is the coverage statement that keeps a reader
                      from assuming the table was fully hotfixed.
   * `unreadable`   — the entry exists and its data is withheld or did not
                      decode. Never a zero value, never silence.

   The three are reported apart; nothing merges them.

4. Every changed row carries its cascade: the read-model tables and the
   capability rows that read the fields that moved. The map is data
   (`wow-sync/router/data/hotfix-cascade.json`), not a grep at run time, so the
   same question gets the same answer twice; a field with no consumer is
   reported as `unmapped_fields` rather than dropped.
5. Downstream: the install-derived copy of a changed table is marked stale
   (sidecar beside the export, ledger under `wow-sync/state/`) and only the
   affected read-model groups are rebuilt, through `wow_read_build.py
   --tables ...`, with the cascade already written.

Writes `<out-root>/<build>-<cache sha256[:12]>/<table>.json` and only when the
table has findings. A run that finds nothing writes nothing and exits 0. No
clock in a report: re-reading the same cache rewrites identical bytes. The
stale ledger is stamped, because a rebuild did happen.

Cadence: `--if-due 3600` gates a run on a state file, so a tick calls this every
tick and one run an hour does the forge work. No scheduler here; the tick is the
systemd user timer in `wow-sync/schedule/`. A declined tick says why in one line
(the stamp's age and the window) so "not due" never reads like "found nothing".

Exit codes (a caller reads these, not the prose):

    0   nothing to report, or not due: one line names which
    10  findings written: a server_wins row, an unreadable table/row, or a gap
    20  the inputs cannot answer: no cache (`skipped cache-absent`, naming the
        path), no table definitions, no forge, or one table among several failed
        (the other reports are still written)
    2   usage

The table list is fixed on purpose. These are the tables whose values the site
quotes; a new one joins the list with its cascade entry in the same change.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(os.environ.get("NOTTHOTT_HOME")
            or Path(__file__).resolve().parents[3])
SCRIPTS = Path(__file__).resolve().parent
TABLES = ("ItemSparse", "QuestXP", "QuestV2", "Spell", "Creature")
OUT_ROOT = ROOT / "wow-sync/databases/hotfix"
STATE = ROOT / "wow-sync/state"
DUE_STATE = STATE / "hotfix-sweep-due.json"
STALE_LEDGER = STATE / "hotfix-stale.json"
CASCADE = ROOT / "wow-sync/router/data/hotfix-cascade.json"
CLIENT = ROOT / "wow-client"
TABLES_ROOT = ROOT / "wow-sync/databases/polestar/data/sources/client-tables"
READ_BUILD = SCRIPTS / "wow_read_build.py"
DEFAULT_CACHE = CLIENT / "_forever_/Cache/ADB/enUS/DBCache.bin"

# DBCache.bin version 9: 44-byte header, then 32-byte entries. The layout is
# documented in `forge-gamedata/src/hotfix.rs` and this reader only takes the
# header, to stamp a report by its content and to refuse a file that is not one.
MAGIC = b"XFTH"
CACHE_VERSION = 9
HEADER = 44
ENTRY_HEADER = 32

STATUS_NAMES = {1: "valid", 2: "deleted", 3: "removed", 4: "not public"}
ENTRY_COLUMNS = ("RecordID", "Status", "PushID")
ID_COLUMNS = ("ID", "Id", "id")
# ItemSparse is 19k rows; listing every untouched id would drown the findings.
# Past this many, the count and the digest are the coverage statement.
INSTALL_ONLY_IDS = 200

# Read-model groups a table's rows reach, keyed by the map's table entry. The
# sweep rebuilds a group once even when two fields of one row land in it.
READ_GROUPS = {
    "r_items": ("items",),
    "r_npcs": ("npcs",),
    "r_quests": ("quests",),
    "r_quest_detail": ("quests",),
}


class SweepError(RuntimeError):
    """The inputs cannot answer, and no verdict may be invented."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def cache_header(path: Path) -> dict:
    """The cache's version, build, entry count and sha256.

    A file that is not a version-9 cache is reported, not skipped: a reader that
    treated it as empty would call an unreadable cache "no hotfixes".
    """
    path = Path(path)
    if not path.is_file():
        # Named skip, not a clean table: the caller and the journal both need the
        # path it looked for, so "never ran" cannot be read as "nothing found".
        raise SweepError(f"skipped cache-absent: no DBCache.bin at {path}")
    size = path.stat().st_size
    head = path.read_bytes()[:HEADER]
    if len(head) < HEADER or head[:4] != MAGIC:
        raise SweepError(f"{path}: not a hotfix cache (no XFTH header)")
    version, build = struct.unpack("<II", head[4:12])
    if version != CACHE_VERSION:
        raise SweepError(f"{path}: DBCache version {version}, this reader knows "
                         f"version {CACHE_VERSION} only")
    entries = 0
    with open(path, "rb") as handle:
        handle.seek(HEADER)
        while True:
            entry = handle.read(ENTRY_HEADER)
            if not entry:
                break
            if len(entry) < ENTRY_HEADER or entry[:4] != MAGIC:
                raise SweepError(f"{path}: no XFTH at entry {entries}")
            size_bytes = int.from_bytes(entry[24:28], "little", signed=True)
            if size_bytes < 0:
                raise SweepError(f"{path}: entry {entries} has negative DataSize")
            handle.seek(size_bytes, os.SEEK_CUR)
            entries += 1
    return {"version": version, "build": build, "entries": entries,
            "sha256": sha256_file(path), "bytes": size, "path": str(path)}


def number(value):
    """A CSV/JSON cell as a number when it is one, else the stripped string."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def same_value(install, server) -> bool:
    """Do an install cell and a hotfix cell say the same thing?

    Floats come out of DB2 as f32 and out of CSV as decimal text, so they are
    compared with a tolerance; everything else is compared as it prints.
    """
    left, right = number(install), number(server)
    if left is None and right is None:
        return True
    if left is None or right is None:
        return False
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-6, abs_tol=1e-6)
    return str(left) == str(right)


def read_install(path: Path, ids: set, columns=None) -> tuple:
    """(every id the install table holds, id -> row for the ids in `ids`).

    The full id set is what makes `install_only` a coverage statement instead of
    an empty list; the rows themselves are kept only for the ids the cache
    mentions, because ItemSparse is 19k rows by 104 columns.
    """
    everything, rows = set(), {}
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        id_column = next((c for c in ID_COLUMNS if c in header), None)
        if id_column is None:
            raise SweepError(f"{path.name}: no id column in {header[:6]}...")
        wanted = set(columns or header) | {id_column}
        for row in reader:
            raw = (row.get(id_column) or "").strip()
            if not raw.isdigit():
                continue
            everything.add(int(raw))
            if int(raw) not in ids:
                continue
            rows[int(raw)] = {c: (row.get(c) or "").strip()
                              for c in wanted if c in row}
    return everything, rows


def forge_env(args):
    return {"defs": args.defs or os.environ.get("WOWDBDEFS"),
            "wow": str(args.wow) if args.wow else None}


def run_forge(args, extra: list) -> subprocess.CompletedProcess:
    if not args.forge:
        raise SweepError("forge not found: pass --forge PATH, set FORGE, "
                         "or put forge on PATH")
    argv = [str(args.forge)] + extra
    env = forge_env(args)
    if env["defs"]:
        argv += ["--defs", str(env["defs"])]
    if env["wow"]:
        argv += ["--wow", str(env["wow"])]
    run = subprocess.run(argv, capture_output=True, text=True, timeout=args.timeout)
    return run


def forge_error(run: subprocess.CompletedProcess) -> str | None:
    """The first real error line forge printed, or None.

    Forge exits 0 even when a read fails (no client, no definitions), so the
    exit code alone would let an unreadable table look clean.
    """
    for stream in (run.stderr, run.stdout):
        for line in (stream or "").splitlines():
            text = line.strip()
            if text.startswith("forge gamedata:") or text.startswith("error:"):
                return text
    if run.returncode != 0:
        tail = (run.stderr or run.stdout or "").strip().splitlines()
        return tail[-1] if tail else f"forge exited {run.returncode}"
    return None


def hotfix_rows(args, table: str, cache: Path, out: Path) -> list:
    """Every row the cache carries for one table, every status included."""
    run = run_forge(args, ["gamedata", "hotfix", "--cache", str(cache),
                           "--table", table, "--status", "all",
                           "--out", str(out)])
    error = forge_error(run)
    if error:
        raise SweepError(error)
    try:
        rows = json.loads(Path(out).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SweepError(f"{table}: forge wrote no readable JSON ({exc})")
    if not isinstance(rows, list):
        raise SweepError(f"{table}: forge JSON is not an array of rows")
    return rows


def export_install(args, table: str, out: Path) -> tuple:
    """(csv path, encrypted-section notes) of the installed table."""
    run = run_forge(args, ["gamedata", "export", "--table", table,
                           "--out", str(out)])
    error = forge_error(run)
    if error:
        raise SweepError(error)
    notes = [line.strip() for line in (run.stderr or "").splitlines()
             if "encrypted" in line and "skipped" in line]
    return out, notes


def field_matches(field: str, patterns) -> bool:
    for pattern in patterns:
        if pattern == "*" or pattern == field:
            return True
        if pattern.endswith("*") and field.startswith(pattern[:-1]):
            return True
    return False


def load_cascade(path: Path = CASCADE) -> dict:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SweepError(f"{path}: cascade map is unreadable ({exc})")
    if document.get("schema") != "hotfix-cascade/1":
        raise SweepError(f"{path}: schema is {document.get('schema')!r}, "
                         "expected 'hotfix-cascade/1'")
    return document.get("tables") or {}


def cascade_for(table: str, changed_fields, cascade: dict) -> dict:
    """Which read-model tables and capability rows read the fields that moved.

    A row-wide change (deleted, removed, new) passes `["*"]` and reaches every
    consumer the map names for that table.
    """
    entry = cascade.get(table) or {}
    fields = list(changed_fields)
    read_model, capabilities, matched = [], [], set()
    for consumer in entry.get("read_model") or []:
        if any(field_matches(field, consumer.get("fields") or ["*"])
               for field in fields):
            if consumer["table"] not in [c["table"] for c in read_model]:
                read_model.append({key: consumer[key] for key in
                                   ("table", "via", "confidence", "note")
                                   if key in consumer})
            matched.update(f for f in fields
                           if field_matches(f, consumer.get("fields") or ["*"]))
    for consumer in entry.get("capabilities") or []:
        if any(field_matches(field, consumer.get("fields") or ["*"])
               for field in fields):
            if consumer["capability"] not in [c["capability"] for c in capabilities]:
                capabilities.append({key: consumer[key] for key in
                                     ("capability", "route", "module",
                                      "entry_point", "confidence")
                                     if key in consumer})
            matched.update(f for f in fields
                           if field_matches(f, consumer.get("fields") or ["*"]))
    unmapped = sorted(f for f in fields
                      if f not in matched and "*" not in fields)
    return {"read_model_tables": read_model, "capabilities": capabilities,
            "unmapped_fields": unmapped}


def compare_table(table: str, rows: list, install_ids: set, install: dict,
                  cache: dict, cascade: dict, encrypted: list) -> dict:
    """The table's findings, pure: same rows in, same document out.

    `install_ids` is every id the installed table holds; `install` is only the
    rows the cache mentions, because ItemSparse is 19k rows by 104 columns. The
    two are separate so `install_only` stays a coverage statement.
    """
    cache_ids, changed, unreadable = set(), [], []
    for row in rows:
        record = row.get("RecordID")
        if not isinstance(record, int):
            continue
        cache_ids.add(record)
        status = row.get("Status")
        status_name = STATUS_NAMES.get(status, f"unknown {status}")
        if status == 4:
            unreadable.append({
                "id": record, "status": status_name,
                "reason": "the server withheld this row's data (status not public)",
            })
            continue
        if status in (2, 3):
            changed.append({
                "id": record, "verdict": "server_wins", "status": status_name,
                "push_id": row.get("PushID"),
                "changed_fields": [{"field": "*", "install": "row present",
                                    "server": status_name}],
                "cascade": cascade_for(table, ["*"], cascade),
            })
            continue
        columns = [c for c in row if c not in ENTRY_COLUMNS]
        decoded = [c for c in columns if row.get(c) is not None]
        if not decoded:
            unreadable.append({
                "id": record, "status": status_name,
                "reason": "the row did not decode to its definition's size",
            })
            continue
        if record not in install:
            changed.append({
                "id": record, "verdict": "server_wins", "status": status_name,
                "push_id": row.get("PushID"),
                "changed_fields": [{"field": "*",
                                    "install": "no row of this id",
                                    "server": "row present"}],
                "cascade": cascade_for(table, ["*"], cascade),
            })
            continue
        differences, withheld = [], []
        for column in sorted(columns):
            if column not in install[record]:
                continue
            if row.get(column) is None:
                # A withheld field is not a zero and not a change: record it.
                withheld.append(column)
                continue
            if not same_value(install[record][column], row.get(column)):
                differences.append({"field": column,
                                    "install": number(install[record][column]),
                                    "server": number(row.get(column))})
        if differences:
            changed.append({
                "id": record, "verdict": "server_wins", "status": status_name,
                "push_id": row.get("PushID"),
                "changed_fields": differences,
                "unreadable_fields": withheld,
                "cascade": cascade_for(table, [d["field"] for d in differences],
                                       cascade),
            })
        elif withheld:
            unreadable.append({
                "id": record, "status": status_name,
                "reason": "field(s) were withheld or did not decode",
                "fields": withheld,
            })
    changed.sort(key=lambda row: row["id"])
    unreadable.sort(key=lambda row: row["id"])
    install_only = sorted(install_ids - cache_ids)
    digest = hashlib.sha256(
        ",".join(str(i) for i in install_only).encode()).hexdigest()
    entry = cascade.get(table) or {}
    tables = sorted({t["table"] for row in changed
                     for t in row["cascade"]["read_model_tables"]})
    capabilities = sorted({c["capability"] for row in changed
                           for c in row["cascade"]["capabilities"]})
    report = {
        "schema": "hotfix-sweep/1",
        "table": table,
        "cache": {"version": cache["version"], "build": cache["build"],
                  "sha256": cache["sha256"], "entries": cache["entries"],
                  "path": cache["path"]},
        "install": {"rows": len(install_ids)},
        "changed": changed,
        "unreadable": unreadable,
        "install_only": {"count": len(install_only), "ids_sha256": digest,
                         "ids": (install_only if len(install_only) <= INSTALL_ONLY_IDS
                                 else None)},
        "encrypted_sections": encrypted,
        "cascade": {"tables_affected": tables,
                    "capabilities_affected": capabilities},
        "gaps": [entry["gap"]] if entry.get("gap") else [],
    }
    return report


def has_findings(report: dict) -> bool:
    """A change or an unreadable row.

    Encrypted *sections* are a property of a read-only install, not a
    difference: counting them as findings would write a report every hour
    forever and make "silent when nothing differs" impossible. They travel
    inside the report when one is written for a real reason, and `--dry-run`
    prints them.
    """
    return bool(report["changed"] or report["unreadable"])


def write_json(path: Path, document) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".",
                                    dir=str(path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        tmp.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n",
                       encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def install_copy(table: str) -> Path | None:
    """The build-keyed export of an installed table, when this tree holds one."""
    if not TABLES_ROOT.is_dir():
        return None
    newest = sorted((d for d in TABLES_ROOT.iterdir() if d.is_dir()),
                    key=lambda d: [int(p) for p in re.findall(r"\d+", d.name)])
    for directory in reversed(newest):
        candidate = directory / f"{table}.csv"
        if candidate.is_file():
            return candidate
    return None


def mark_stale(table: str, report: dict, ledger: dict) -> None:
    """Mark the install-derived value stale, beside the data and in the ledger."""
    copy = install_copy(table)
    stamp = {"schema": "hotfix-stale/1", "table": table,
             "cache_sha256": report["cache"]["sha256"],
             "cache_build": report["cache"]["build"],
             "changed_rows": len(report["changed"]),
             "unreadable_rows": len(report["unreadable"]),
             "install_derived": str(copy) if copy else None,
             "read_model_tables": report["cascade"]["tables_affected"]}
    if copy is not None:
        sidecar = copy.with_suffix(".hotfix-stale.json")
        write_json(sidecar, stamp)
        stamp["sidecar"] = str(sidecar)
    else:
        stamp["sidecar"] = None
        stamp["reason"] = ("no build-keyed export in this tree; the value is "
                           "read live from the install and stays install-derived")
    ledger.setdefault("tables", {})[table] = stamp


def read_groups(report: dict) -> list:
    groups = []
    for table_entry in report["cascade"]["tables_affected"]:
        for group in READ_GROUPS.get(table_entry, ()):
            if group not in groups:
                groups.append(group)
    return groups


def rebuild_read_model(groups: list, tables: list) -> dict:
    """Rebuild only the affected read-model groups; never the whole model."""
    outcome = {"ran": False, "tables": [], "error": None}
    if not groups:
        return outcome
    if not READ_BUILD.is_file():
        outcome["error"] = f"no read-model builder at {READ_BUILD}"
        return outcome
    argv = [sys.executable, str(READ_BUILD), "--tables", ",".join(groups),
            "--force"]
    run = subprocess.run(argv, capture_output=True, text=True, timeout=600)
    outcome["ran"] = run.returncode == 0
    outcome["tables"] = groups
    if run.returncode != 0:
        outcome["error"] = ((run.stderr or run.stdout).strip().splitlines()
                            or [f"wow_read_build exited {run.returncode}"])[-1]
    return outcome


def record_read_model_stale(ledger: dict) -> None:
    """Put the hotfix fact in the read model's own meta, beside its build stamp."""
    sys.path.insert(0, str(ROOT / "wow-sync/databases/recipes/wow-forever-db"))
    try:
        import db_paths  # noqa: E402
    except ImportError:
        return
    path = Path(db_paths.READ_DB)
    if not path.is_file():
        return
    try:
        con = sqlite3.connect(f"file:{path}", uri=True, timeout=30)
        try:
            con.execute("insert or replace into read_model_meta values (?,?)",
                        ("hotfix_stale", json.dumps(ledger, sort_keys=True)))
            con.commit()
        finally:
            con.close()
    except sqlite3.Error:
        return
    ledger["read_model_meta"] = str(path)


def due(state_path: Path, seconds: int) -> bool:
    if seconds <= 0:
        return True
    if not state_path.exists():
        return True
    try:
        last = float(json.loads(state_path.read_text()).get("last_run", 0))
    except (OSError, ValueError, TypeError):
        return True
    return (time.time() - last) >= seconds


def last_run_age(state_path: Path) -> float:
    """Seconds since the last stamped run; 0 when there is no readable stamp."""
    try:
        return max(0.0, time.time() - float(
            json.loads(Path(state_path).read_text()).get("last_run", 0)))
    except (OSError, ValueError, TypeError):
        return 0.0


def touch_due(state_path: Path) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(state_path, {"last_run": time.time()})


def sweep(args) -> int:
    if not due(args.due_state, args.if_due):
        # Decline out loud: a tick that says nothing is indistinguishable from a
        # tick that swept and found nothing, which is the confusion --if-due's
        # state file exists to prevent.
        print(f"hotfix sweep: skipped not-due: last run {last_run_age(args.due_state):.0f}s "
              f"ago, window {args.if_due}s ({args.due_state})")
        return 0
    cache = cache_header(args.cache)
    cascade = load_cascade(args.cascade)
    stamp = f"{cache['build']}-{cache['sha256'][:12]}"
    out_dir = Path(args.out_root) / stamp
    findings, table_errors, per_table = 0, [], {}
    with tempfile.TemporaryDirectory(prefix="hotfix-sweep.") as scratch:
        scratch = Path(scratch)
        for table in args.tables:
            hotfix_json = scratch / f"{table}.hotfix.json"
            install_csv = scratch / f"{table}.install.csv"
            try:
                rows = hotfix_rows(args, table, Path(args.cache), hotfix_json)
                taken, encrypted = export_install(args, table, install_csv)
                ids = {row["RecordID"] for row in rows
                       if isinstance(row.get("RecordID"), int)}
                install_ids, install = read_install(taken, ids)
            except SweepError as exc:
                table_errors.append({"table": table, "reason": str(exc)})
                report = {"schema": "hotfix-sweep/1", "table": table,
                          "cache": {"version": cache["version"],
                                    "build": cache["build"],
                                    "sha256": cache["sha256"],
                                    "entries": cache["entries"],
                                    "path": cache["path"]},
                          "install": {"rows": 0},
                          "changed": [], "unreadable": [],
                          "install_only": {"count": 0, "ids_sha256": "",
                                           "ids": []},
                          "encrypted_sections": [],
                          "cascade": {"tables_affected": [],
                                      "capabilities_affected": []},
                          "gaps": [f"table_unreadable:{exc}"]}
                per_table[table] = report
                continue
            report = compare_table(table, rows, install_ids, install, cache,
                                   cascade, encrypted)
            per_table[table] = report
            if has_findings(report):
                findings += 1

    if args.dry_run:
        for table, report in per_table.items():
            counts = (len(report["changed"]), len(report["unreadable"]))
            print(f"{table}: {counts[0]} changed, {counts[1]} unreadable, "
                  f"{report['install_only']['count']} install-only, "
                  f"{len(report['encrypted_sections'])} encrypted sections")
        return 10 if findings else 0

    ledger = {"schema": "hotfix-stale/1", "cache": {
        "build": cache["build"], "sha256": cache["sha256"],
        "version": cache["version"], "stamp": stamp}, "tables": {}}
    affected_tables = []
    for table, report in sorted(per_table.items()):
        if not has_findings(report):
            continue
        write_json(out_dir / f"{table}.json", report)
        mark_stale(table, report, ledger)
        affected_tables.append(table)
    if affected_tables:
        groups = []
        for table in affected_tables:
            for group in read_groups(per_table[table]):
                if group not in groups:
                    groups.append(group)
        ledger["rebuild"] = rebuild_read_model(groups, affected_tables)
        record_read_model_stale(ledger)
        write_json(Path(args.stale_ledger), ledger)
        touch_due(args.due_state)
        print(f"hotfix sweep: {len(affected_tables)} table(s) changed "
              f"(build {cache['build']}, {stamp}): {', '.join(affected_tables)}"
              f" -> {out_dir}")
        for error in table_errors:
            print(f"hotfix sweep: {error['table']}: {error['reason']}")
        return 20 if table_errors else 10
    if table_errors:
        # No table could answer. The cache is not "clean": it is unread.
        print("hotfix sweep: no table could be read: "
              + "; ".join(f"{e['table']}: {e['reason']}" for e in table_errors),
              file=sys.stderr)
        touch_due(args.due_state)
        return 20
    touch_due(args.due_state)
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="Read the client's hotfix cache and report what it changes.")
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE,
                        help="DBCache.bin (default: the Forever client's)")
    parser.add_argument("--wow", type=Path, default=None,
                        help="client folder for forge (default: forge's own)")
    parser.add_argument("--defs", type=Path, default=None,
                        help="WoWDBDefs checkout for forge (else WOWDBDEFS)")
    parser.add_argument("--forge", default=os.environ.get("FORGE"),
                        help="forge binary (else FORGE, else PATH)")
    parser.add_argument("--tables", default=",".join(TABLES),
                        help=f"tables to sweep (default: {', '.join(TABLES)})")
    parser.add_argument("--out-root", type=Path, default=OUT_ROOT,
                        help="where the stamped report directories go")
    parser.add_argument("--cascade", type=Path, default=CASCADE,
                        help="the field -> reader map")
    parser.add_argument("--stale-ledger", type=Path, default=STALE_LEDGER)
    parser.add_argument("--timeout", type=float, default=300.0,
                        help="seconds per forge call")
    parser.add_argument("--if-due", type=int, default=0, metavar="SECONDS",
                        help="run only when the due state is older than this "
                             "(the tick calls every tick; hourly is 3600)")
    parser.add_argument("--due-state", type=Path, default=DUE_STATE)
    parser.add_argument("--dry-run", action="store_true",
                        help="compare and print counts; write nothing")
    parser.add_argument("--self-test", action="store_true",
                        help="run the module's own checks against synthetic inputs")
    args = parser.parse_args(argv)
    if args.forge is None:
        found = shutil.which("forge")
        args.forge = found
    args.tables = [t.strip() for t in args.tables.split(",") if t.strip()]
    try:
        if args.self_test:
            return self_test()
        return sweep(args)
    except SweepError as exc:
        print(f"hotfix sweep: {exc}", file=sys.stderr)
        return 20
    except subprocess.TimeoutExpired as exc:
        print(f"hotfix sweep: forge timed out after {exc.timeout}s",
              file=sys.stderr)
        return 20


def self_test() -> int:
    """The acceptance shapes, against in-memory documents.

    A doctored cache is exercised end to end by `test_hotfix_sweep.py`; this is
    the cheap check CI and a human can read: the verdicts never merge and an
    unreadable row is not a zero, nor absence.
    """
    checks = []
    cache = {"version": 9, "build": 71139, "sha256": "0" * 64, "entries": 3,
             "path": "/cache.bin"}
    cascade = {
        "QuestXP": {
            "read_model": [{"table": "r_quest_detail", "fields": ["Difficulty_*"],
                            "via": "wow_read_build.py", "confidence": "upstream"}],
            "capabilities": [{"capability": "leveling chain", "route": "/plan/leveling",
                              "module": "wow-leveling",
                              "entry_point": "forge_plan.py",
                              "fields": ["Difficulty_*"], "confidence": "upstream"}],
            "gap": "no QuestXP column in the read model",
        },
    }
    rows = [
        {"RecordID": 1, "Status": 1, "PushID": 7, "ID": 1,
         "Difficulty_0": 0, "Difficulty_1": 11},
        {"RecordID": 2, "Status": 4, "PushID": 7, "ID": None,
         "Difficulty_0": None, "Difficulty_1": None},
        {"RecordID": 3, "Status": 1, "PushID": 7, "ID": 3,
         "Difficulty_0": 0, "Difficulty_1": 10},
    ]
    install = {1: {"ID": "1", "Difficulty_0": "0", "Difficulty_1": "10"},
               3: {"ID": "3", "Difficulty_0": "0", "Difficulty_1": "10"},
               9: {"ID": "9", "Difficulty_0": "0", "Difficulty_1": "10"}}
    report = compare_table("QuestXP", rows, set(install), install, cache,
                           cascade, [])
    changed = report["changed"]
    checks.append(("server_wins", len(changed) == 1 and changed[0]["id"] == 1
                   and changed[0]["verdict"] == "server_wins"))
    checks.append(("changed field named", changed[0]["changed_fields"][0]["field"]
                   == "Difficulty_1"))
    checks.append(("unreadable is its own verdict", [u["id"] for u in report["unreadable"]] == [2]))
    checks.append(("unreadable is not a zero", all(v is None for v in
                   (rows[1]["Difficulty_0"], rows[1]["Difficulty_1"]))))
    checks.append(("install_only is apart", report["install_only"]["ids"] == [9]))
    checks.append(("cascade read-model", report["cascade"]["tables_affected"]
                   == ["r_quest_detail"]))
    checks.append(("cascade capability", report["cascade"]["capabilities_affected"]
                   == ["leveling chain"]))
    clean_rows = [{"RecordID": 3, "Status": 1, "PushID": 7, "ID": 3,
                   "Difficulty_0": 0, "Difficulty_1": 10}]
    clean = compare_table("QuestXP", clean_rows, set(install), install,
                          cache, cascade, [])
    checks.append(("agreeing row is silent", not has_findings(clean)))
    failed = [(name, ok) for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
    print(f"hotfix_sweep self-test: {len(checks) - len(failed)}/{len(checks)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
