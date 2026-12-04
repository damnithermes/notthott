#!/usr/bin/env python3
"""Probe, report, rebuild staged, gate, and only then promote.

This is the one command the sync tick and CI run; it owns no schedule of its own
(the KB refresh job calls it, and `--dry-run` is the CI shape). The order is the
contract:

    probe -> changed? -> change report -> staged read model -> gates -> promote

1. `client_build_probe.py` fetches the CDN's build id and archives the answer,
   comparing it with the stamped one. Unchanged is silent and exits 0 — a tick
   that finds nothing writes nothing.
2. The pipeline's own trigger is the build the read model **serves**. Comparing
   against the KB stamp loses the promotion in the tick where the KB moves to
   the new build (the probe would then read "unchanged"); the read model's stamp
   is idempotent, and after a promote the tick goes quiet until the next build.
3. A changed build gets its report (`client_build_report.py`) **before** anything
   rebuilds. The report is written to `client-builds/<build>/change-report.*`, and
   its baseline is the served build, so a diff never invents removals.
4. No promotion when the report carries a gap: a grown TACT-encrypted count, a
   vanished table, or a DB id that went from readable to absent. A gap is
   written once per build to `wow-sync/state/client-build-gap-<build>.json`, so
   a tick that sees the same gap again is silent instead of noisy.
5. Promotion also needs the knowledge base to be on the new build: rebuilding a
   read model from a KB that still says 71139 would promote 71139's stats under
   a 71140 label. When the KB has not caught up, the gap is `kb_not_rebuilt`.
6. The read model is built to a staged path, gated there, and moved into place
   with `os.replace` only when every gate is green. Gates: sqlite integrity,
   the stamped build, the KB's own sha256, non-empty counts, and the report's
   removed ids absent from the staged rows. That last one is the card's promise:
   a build that removes rows shows up as a diff, never as a dead link a week
   later.

Exit codes: 0 unchanged or promoted, 10 gap (nothing promoted), 20 unreachable,
2 usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client_build_probe as probe_mod  # noqa: E402
import client_build_report as report_mod  # noqa: E402

ROOT = probe_mod.ROOT
SCRIPTS = Path(__file__).resolve().parent
READ_BUILD = SCRIPTS / "wow_read_build.py"
TABLES_ROOT = report_mod.TABLES_ROOT
KB_SYSTEM = report_mod.KB_SYSTEM
STATE = ROOT / "wow-sync" / "state"


class PipelineError(RuntimeError):
    """A step could not run for a reason the caller must see."""


# ------------------------------------------------------------------- snapshots

def read_model_build(read_db) -> str | None:
    """The build the read model *serves*, from its own meta stamp."""
    path = Path(read_db)
    if not path.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            row = con.execute(
                "SELECT value FROM read_model_meta WHERE key='build'").fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def _version_key(name: str) -> tuple:
    import re
    return tuple(int(part) for part in re.findall(r"\d+", name))


def build_dir_for(tables_root, build) -> Path | None:
    """The export directory whose name ends in `build`'s number, newest."""
    root = Path(tables_root)
    if not root.is_dir():
        return None
    wanted = probe_mod.build_number(build)
    matches = [d for d in root.iterdir()
               if d.is_dir() and probe_mod.build_number(d.name) == wanted]
    if not matches:
        return None
    return max(matches, key=lambda d: _version_key(d.name))


# ---------------------------------------------------------------------- decision

def decide(report: dict, kb_meta: dict) -> tuple:
    """(promote, gaps). Pure: this is the whole policy, in one place."""
    gaps = list(report.get("gaps") or [])
    kb_build = kb_meta.get("build")
    if probe_mod.build_number(kb_build) != probe_mod.build_number(report["new_build"]):
        gaps.append(f"kb_not_rebuilt:{kb_build or 'unknown'}")
    return (not gaps), gaps


def gate_failures(read_db: Path, kb: Path, build: str, removed_ids) -> list:
    """Every reason a staged read model must not replace the live one."""
    failures = []
    read_db, kb = Path(read_db), Path(kb)
    if not read_db.is_file():
        return ["read_model_missing"]
    try:
        con = sqlite3.connect(f"file:{read_db}?mode=ro", uri=True, timeout=30)
    except sqlite3.Error as exc:
        return [f"read_model_unreadable:{exc}"]
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            failures.append(f"integrity:{integrity[:120]}")
        try:
            meta = dict(con.execute("SELECT key, value FROM read_model_meta").fetchall())
        except sqlite3.Error as exc:
            return failures + [f"read_model_meta_unreadable:{exc}"]
        if probe_mod.build_number(meta.get("build")) != probe_mod.build_number(build):
            failures.append(f"staged_build:{meta.get('build')}")
        expected = probe_mod.sha256_file(kb) if kb.is_file() else ""
        if not expected:
            failures.append("kb_missing")
        elif meta.get("source_sha256") != expected:
            failures.append("staged_source_sha256")
        for table in ("r_items", "r_quests"):
            try:
                count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.Error as exc:
                failures.append(f"{table}_unreadable:{exc}")
                continue
            if not count:
                failures.append(f"{table}_empty")
        if removed_ids:
            placeholders = ",".join("?" for _ in removed_ids)
            try:
                alive = [row[0] for row in con.execute(
                    f"SELECT id FROM r_items WHERE id IN ({placeholders})",
                    list(removed_ids))]
            except sqlite3.Error as exc:
                failures.append(f"dead_link_check_unreadable:{exc}")
            else:
                if alive:
                    failures.append(f"dead_links:{len(alive)}")
    finally:
        con.close()
    return failures


def gap_record(document: dict, gaps, report_paths=None) -> dict:
    """The durable gap: what the build is, why it was not promoted, no clock."""
    record = {
        "build": document["build"],
        "build_id": document["build_id"],
        "seqn": document["seqn"],
        "keyring": document.get("keyring", ""),
        "gaps": list(gaps),
    }
    if report_paths:
        record["report"] = {name: str(path) for name, path in report_paths.items()}
    return record


def write_gap(record: dict, state=STATE) -> tuple:
    """(path, changed). Idempotent: the same gap is written once."""
    path = Path(state) / f"client-build-gap-{record['build']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
    changed = probe_mod.write_if_changed(path, blob)
    return path, changed


# ---------------------------------------------------------------------- pipeline

def promote(staged: Path, live: Path) -> None:
    if not Path(staged).is_file():
        raise PipelineError(f"staged read model missing at {staged}")
    os.replace(staged, live)


def run(args) -> int:
    probe_mod.BUILDS = Path(args.client_builds)
    try:
        document = probe_mod.probe(
            response=args.response, region=args.region,
            build_dir=None, timeout=args.timeout, record=not args.no_record)
    except probe_mod.ProbeError as exc:
        print(f"CLIENT BUILD PROBE UNREACHABLE: {exc}", file=sys.stderr)
        return 20

    # The trigger is what the read model *serves*, not the KB stamp. The KB can
    # move in the same tick as the client, and a probe-vs-KB comparison would
    # then see "unchanged" and never promote the very build that made the KB
    # move. Comparing against the served build is idempotent: once promoted,
    # the read model names the new build and the tick goes quiet.
    served = read_model_build(args.read_db)
    if served is not None and probe_mod.build_number(served) == document["build_id"]:
        if args.verbose:
            print(f"client build unchanged: {document['build']} (served, "
                  f"seqn {document['seqn']})")
        return 0
    kb_build = args.stamped if args.stamped is not None else probe_mod.stamped_from_kb(args.kb)
    print(f"CLIENT BUILD CHANGED: {document['build']} (seqn {document['seqn']}) "
          f"!= served {served or 'none'} (kb {kb_build or 'none'})")

    # The baseline is what the read model serves, else the KB's build; never
    # "whatever directory sorts first", because a report against the wrong
    # baseline invents removals.
    baseline = served if served is not None else kb_build
    new_dir = build_dir_for(args.tables_root, document["build"])
    old_dir = build_dir_for(args.tables_root, baseline) if baseline else None
    gaps = []
    report = None
    report_paths = {}
    if old_dir is None:
        gaps.append(f"no_baseline_export:{baseline or 'none'}")
    if new_dir is None:
        gaps.append("exports_missing")
    if new_dir is not None and old_dir is not None:
        try:
            report = report_mod.build_report(old_dir, new_dir,
                                             args.kb if Path(args.kb).is_file() else None)
        except (report_mod.ReportError, OSError) as exc:
            print(f"CLIENT BUILD REPORT FAILED: {exc}", file=sys.stderr)
            return 20
        json_path, md_path = report_mod.write_report(
            report, Path(args.client_builds) / document["build"])
        report_paths = {"json": json_path, "markdown": md_path}
        print(report_mod.summary_line(report))
        print(f"report: {md_path} (json: {json_path})")
        gaps += report["gaps"]

    if gaps:
        path, changed = write_gap(gap_record(document, gaps, report_paths), args.state)
        if changed:
            print(f"CLIENT BUILD GAP: {document['build']} not promoted "
                  f"({', '.join(gaps)}); filed at {path}")
        return 10
    if report is None or old_dir is None:
        print("CLIENT BUILD REPORT FAILED: no baseline export to diff", file=sys.stderr)
        return 20

    # The decision is pure and cheap, so a dry run evaluates all of it: a dry
    # run that says "would promote" while the KB is stale would be a lie.
    promote_ok, decision_gaps = decide(report, {"build": kb_build})
    if not promote_ok:
        path, changed = write_gap(gap_record(document, decision_gaps, report_paths), args.state)
        if changed:
            print(f"CLIENT BUILD GAP: {document['build']} not promoted "
                  f"({', '.join(decision_gaps)}); filed at {path}")
        return 10
    if args.dry_run:
        print(f"CLIENT BUILD DRY RUN: {document['build']} would promote "
              f"from {old_dir.name}; nothing rebuilt")
        return 0

    # Stage: the read model builds beside the live one, never over it.
    live = Path(args.read_db)
    staged = Path(args.staged) if args.staged else live.with_name(live.name + ".staged")
    if staged.exists():
        staged.unlink()
    env = dict(os.environ)
    env["WOW_READ_DB"] = str(staged)
    env["NOTTHOTT_HOME"] = str(ROOT)
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    run_build = subprocess.run([sys.executable, str(READ_BUILD), "--force"],
                               capture_output=True, text=True, env=env,
                               timeout=args.build_timeout)
    if run_build.returncode != 0:
        gaps = [f"read_model_build_failed:{run_build.returncode}"]
        path, changed = write_gap(gap_record(document, gaps, report_paths), args.state)
        if changed:
            print(f"CLIENT BUILD GAP: {document['build']} not promoted "
                  f"({gaps[0]}): {(run_build.stderr or run_build.stdout).strip()[-300:]}")
        return 10
    print(run_build.stdout.strip())

    removed = sorted({ident for entry in report["db_ids_gone"].values()
                      for ident in entry["in_db_no_longer_in_client"]})
    failures = gate_failures(staged, args.kb, document["build"], removed)
    if failures:
        if staged.exists():
            staged.unlink()
        gaps = [f"read_model_gate_failed:{name}" for name in failures]
        path, changed = write_gap(gap_record(document, gaps, report_paths), args.state)
        if changed:
            print(f"CLIENT BUILD GAP: {document['build']} not promoted "
                  f"({', '.join(gaps)}); staged model discarded")
        return 10

    promote(staged, live)
    print(f"CLIENT BUILD PROMOTED: {document['build']} (seqn {document['seqn']}) "
          f"read model {live}")
    gap = Path(args.state) / f"client-build-gap-{document['build']}.json"
    if gap.is_file():
        gap.unlink()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Probe the client build, report the change, promote on green.")
    ap.add_argument("--region", default="us")
    ap.add_argument("--response", help="replay a recorded versions body (CI)")
    ap.add_argument("--stamped", help="build to compare against (else the KB's meta.build)")
    ap.add_argument("--kb", default=str(KB_SYSTEM / "wow_forever.db"))
    ap.add_argument("--tables-root", default=str(TABLES_ROOT))
    ap.add_argument("--client-builds", default=str(probe_mod.BUILDS))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--read-db", default=str(KB_SYSTEM / "wow_read.db"))
    ap.add_argument("--staged", help="staged read model path (default <live>.staged)")
    ap.add_argument("--dry-run", action="store_true",
                    help="report and decide, never rebuild or promote")
    ap.add_argument("--no-record", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--timeout", type=int, default=probe_mod.TIMEOUT)
    ap.add_argument("--build-timeout", type=int, default=600)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    return run(args)


# ---------------------------------------------------------------------- self-test

def _staged_db(path: Path, build: str, source_sha: str, items=(1, 2), quests=(10,)):
    con = sqlite3.connect(path)
    try:
        con.executescript(
            "CREATE TABLE read_model_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);"
            "CREATE TABLE r_items(id INTEGER PRIMARY KEY, name TEXT);"
            "CREATE TABLE r_quests(id INTEGER PRIMARY KEY, name TEXT);")
        con.executemany("INSERT INTO r_items VALUES(?, 'x')", [(i,) for i in items])
        con.executemany("INSERT INTO r_quests VALUES(?, 'x')", [(i,) for i in quests])
        con.executemany("INSERT INTO read_model_meta VALUES(?,?)",
                        [("build", build), ("source_sha256", source_sha)])
        con.commit()
    finally:
        con.close()


def self_test() -> int:
    failures = []

    def check(name, condition, detail=""):
        if condition:
            print(f"PASS {name}")
        else:
            print(f"FAIL {name}" + (f": {detail}" if detail else ""))
            failures.append(name)

    with tempfile.TemporaryDirectory(prefix="client-build-promote-") as tmp:
        tmp = Path(tmp)
        kb = tmp / "wow_forever.db"
        con = sqlite3.connect(kb)
        try:
            con.executescript("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);"
                              "CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT);")
            con.execute("INSERT INTO meta VALUES('build', '1.60.1.71139')")
            con.execute("INSERT INTO meta VALUES('placeholder', 'x')")
            con.commit()
        finally:
            con.close()
        digest = probe_mod.sha256_file(kb)

        good = {"old_build": "1.60.1.71139", "new_build": "1.60.1.71140",
                "gaps": []}
        ok, gaps = decide(good, {"build": "1.60.1.71140"})
        check("decide-promotes-when-kb-moved", ok and gaps == [], str(gaps))
        ok, gaps = decide(good, {"build": "1.60.1.71139"})
        check("decide-refuses-stale-kb", not ok and gaps == ["kb_not_rebuilt:1.60.1.71139"],
              str(gaps))
        ok, gaps = decide({**good, "gaps": ["encrypted_rows_grew:ItemSparse"]},
                          {"build": "1.60.1.71140"})
        check("decide-carries-report-gaps", not ok
              and "encrypted_rows_grew:ItemSparse" in gaps, str(gaps))

        # Gates: a green staged model, then one defect at a time.
        staged = tmp / "wow_read.db.staged"
        _staged_db(staged, "1.60.1.71140", digest, items=(1, 2), quests=(10,))
        check("gate-green", gate_failures(staged, kb, "1.60.1.71140", []) == [],
              str(gate_failures(staged, kb, "1.60.1.71140", [])))
        check("gate-dead-link", gate_failures(staged, kb, "1.60.1.71140", [2]) ==
              ["dead_links:1"], str(gate_failures(staged, kb, "1.60.1.71140", [2])))
        check("gate-stale-build", gate_failures(staged, kb, "1.60.1.71141", []) ==
              ["staged_build:1.60.1.71140"],
              str(gate_failures(staged, kb, "1.60.1.71141", [])))
        stale = tmp / "stale.db"
        _staged_db(stale, "1.60.1.71140", "0" * 64)
        check("gate-source-sha", gate_failures(stale, kb, "1.60.1.71140", []) ==
              ["staged_source_sha256"], str(gate_failures(stale, kb, "1.60.1.71140", [])))
        empty = tmp / "empty.db"
        _staged_db(empty, "1.60.1.71140", digest, items=(), quests=())
        check("gate-empty-counts", gate_failures(empty, kb, "1.60.1.71140", []) ==
              ["r_items_empty", "r_quests_empty"],
              str(gate_failures(empty, kb, "1.60.1.71140", [])))
        check("gate-missing-model", gate_failures(tmp / "nope.db", kb, "1.60.1.71140", []) ==
              ["read_model_missing"])
        # A read model whose rows were never gated must not be promotable: the
        # canary for a gate() that returns [] unconditionally.
        check("canary-gate-is-not-blind",
              gate_failures(empty, kb, "1.60.1.71140", []) != [])

        # Promotion is an atomic replace of the staged file, and only the
        # staged bytes end up live.
        live39 = tmp / "wow_read.db"
        _staged_db(live39, "1.60.1.71139", digest, items=(1, 2), quests=(10,))
        check("read-model-build-read", read_model_build(live39) == "1.60.1.71139",
              str(read_model_build(live39)))
        check("read-model-build-absent", read_model_build(tmp / "nope.db") is None)
        live40 = tmp / "promote.db"
        _staged_db(live40, "1.60.1.71140", digest, items=(1, 2), quests=(10,))
        promote(live40, live39)
        check("promote-replaces-live", read_model_build(live39) == "1.60.1.71140")
        _staged_db(tmp / "served.db", "1.60.1.71139", digest, items=(1, 2), quests=(10,))
        live = tmp / "served.db"
        live_before = live.read_bytes()

        # A gap is filed once. A second identical observation is silent.
        record = gap_record({"build": "1.60.1.71140", "build_id": 71140, "seqn": 4173200,
                             "keyring": ""}, ["encrypted_rows_grew:ItemSparse"])
        path, changed = write_gap(record, tmp / "state")
        check("gap-written", changed and path.is_file())
        second = json.loads(path.read_text())
        check("gap-has-no-clock",
              not re.search(r"\d{4}-\d\d-\d\dT\d\d:", path.read_text()),
              path.read_text()[:200])
        check("gap-names-the-canary", second["gaps"] == ["encrypted_rows_grew:ItemSparse"])
        path, changed = write_gap(record, tmp / "state")
        check("gap-idempotent", changed is False)

        # End to end over a doctored response with no export for the new build:
        # a report-shaped gap, exit 10, nothing promoted. This is acceptance 2
        # minus the fixture exports, and it must not touch the live read model.
        tables = tmp / "client-tables"
        (tables / "1.60.1.71139").mkdir(parents=True)
        (tables / "1.60.1.71139" / "ItemSparse.csv").write_text(
            "ID,Display_lang,SellPrice\n1,Copper Cog,100\n", encoding="utf-8")
        recorded = tmp / "versions-71140.txt"
        recorded.write_bytes(
            b"Region!STRING:0|BuildConfig!HEX:16|CDNConfig!HEX:16|KeyRing!HEX:16|"
            b"BuildId!DEC:4|VersionsName!String:0|ProductConfig!HEX:16\n"
            b"## seqn = 4173200\nus|aa|bb||71140|1.60.1.71140|cc\n")
        recorded39 = tmp / "versions-71139.txt"
        recorded39.write_bytes(
            b"Region!STRING:0|BuildConfig!HEX:16|CDNConfig!HEX:16|KeyRing!HEX:16|"
            b"BuildId!DEC:4|VersionsName!String:0|ProductConfig!HEX:16\n"
            b"## seqn = 4173199\nus|aa|bb||71139|1.60.1.71139|cc\n")
        cli = Path(__file__).resolve()
        run = subprocess.run(
            [sys.executable, str(cli), "--response", str(recorded39), "--stamped", "71139",
             "--tables-root", str(tables), "--client-builds", str(tmp / "builds0"),
             "--state", str(tmp / "state0"), "--kb", str(kb), "--read-db", str(live)],
            capture_output=True, text=True)
        check("cli-served-is-silent-exit-0", run.returncode == 0 and run.stdout.strip() == "",
              f"rc={run.returncode} {run.stdout.strip()}")
        check("cli-served-did-not-promote", live.read_bytes() == live_before)

        run = subprocess.run(
            [sys.executable, str(cli), "--response", str(recorded), "--stamped", "71139",
             "--tables-root", str(tables), "--client-builds", str(tmp / "builds"),
             "--state", str(tmp / "state"), "--kb", str(kb), "--read-db", str(live),
             "--dry-run"],
            capture_output=True, text=True)
        check("cli-changed-no-exports-exit-10", run.returncode == 10,
              f"rc={run.returncode} {run.stderr.strip()} {run.stdout.strip()}")
        check("cli-says-gap", "CLIENT BUILD GAP" in run.stdout, run.stdout)
        check("cli-did-not-promote", live.read_bytes() == live_before)
        check("cli-filed-the-gap",
              (tmp / "state" / "client-build-gap-1.60.1.71140.json").is_file())

        # With an export for the new build that diffs clean, the stale KB is
        # what stops promotion — and it must stop it in a dry run too, not
        # print "would promote" and exit 0.
        new_export = tables / "1.60.1.71140"
        new_export.mkdir(parents=True)
        (new_export / "ItemSparse.csv").write_text(
            "ID,Display_lang,SellPrice\n1,Copper Cog,100\n", encoding="utf-8")
        (new_export / "source.json").write_text(
            json.dumps({"product": "wowf", "build": "1.60.1.71140", "tables": ["ItemSparse"],
                        "notes": []}), encoding="utf-8")
        run = subprocess.run(
            [sys.executable, str(cli), "--response", str(recorded), "--stamped", "71139",
             "--tables-root", str(tables), "--client-builds", str(tmp / "builds2"),
             "--state", str(tmp / "state2"), "--kb", str(kb), "--read-db", str(live),
             "--dry-run"],
            capture_output=True, text=True)
        check("cli-stale-kb-exit-10", run.returncode == 10,
              f"rc={run.returncode} {run.stdout.strip()}")
        check("cli-stale-kb-names-the-gap", "kb_not_rebuilt" in run.stdout, run.stdout)
        check("cli-stale-kb-did-not-promote", live.read_bytes() == live_before)

    print(f"client_build_promote: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
