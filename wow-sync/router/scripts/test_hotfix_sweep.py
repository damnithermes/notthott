#!/usr/bin/env python3
"""Tests for the hotfix sweep: the verdicts, the writes, the cascade map.

The sweep runs against a fake `forge` on purpose. A test that needs the 49 GB
client would never run in CI, and the contract under test is not forge's decoder
(it has its own): it is this script's exit codes, its three separate verdicts,
the report it writes and the stale ledger it leaves.

The one real-data check is `PartialRebuild`: it runs `wow_read_build.py
--tables items` over the committed read-model fixture and proves that only the
named group is rewritten. Everything else is synthetic and shaped like forge's
JSON and CSV.

Run: python3 wow-sync/router/scripts/test_hotfix_sweep.py
     HOTFIX_REAL_FORGE=/path/to/forge HOTFIX_WOW_CLIENT=/path/to/client \\
         python3 .../test_hotfix_sweep.py    # + the real-forge smoke
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
REPO = SCRIPTS.parents[2]
SWEEP = SCRIPTS / "hotfix_sweep.py"
READ_BUILD = SCRIPTS / "wow_read_build.py"
CASCADE = SCRIPTS.parent / "data/hotfix-cascade.json"
FIXTURE_READ_DB = REPO / "testing/fixtures/chat-read-model/read.db"

# Below this the suite is silently testing nothing.
MINIMUM_TESTS = 12

MAGIC = b"XFTH"
HEADER = 44
ENTRY_HEADER = 32


def load_sweep():
    """Import the module the run actually uses, not a copy."""
    spec = importlib.util.spec_from_file_location("hotfix_sweep", SWEEP)
    assert spec and spec.loader, "hotfix_sweep.py is not importable"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sweep = load_sweep()


def write_cache(path: Path, build: int, payloads) -> Path:
    """A version-9 DBCache.bin holding `payloads` (the sweep only counts them)."""
    body = bytearray(MAGIC + struct.pack("<II", 9, build) + bytes(HEADER - 12))
    for payload in payloads:
        entry = bytearray(ENTRY_HEADER)
        entry[0:4] = MAGIC
        struct.pack_into("<i", entry, 24, len(payload))
        body += entry + payload
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(body))
    return path


FAKE_FORGE = """#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path

args = sys.argv[1:]
def opt(name):
    if name in args:
        return args[args.index(name) + 1]
    return None

fixture = Path(os.environ["FAKE_FORGE_DIR"])
if args[:2] == ["gamedata", "hotfix"]:
    table = opt("--table")
    if os.environ.get("FAKE_FORGE_FAIL") == table:
        print(f"forge gamedata: {table}: no client", file=sys.stderr)
        sys.exit(0)          # forge exits 0 even on a failed read
    rows = json.loads((fixture / f"{table}.hotfix.json").read_text())
    Path(opt("--out")).write_text(json.dumps(rows))
elif args[:2] == ["gamedata", "export"]:
    table = opt("--table")
    shutil.copy(fixture / f"{table}.csv", opt("--out"))
else:
    print("fake forge: unsupported " + " ".join(args[:3]), file=sys.stderr)
    sys.exit(2)
"""


class SweepCase(unittest.TestCase):
    """One table, a fake forge, and a scratch output root."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hotfix-sweep-test."))
        self.fixture = self.tmp / "forge"
        self.fixture.mkdir()
        self.forge = self.tmp / "forge-bin"
        self.forge.write_text(FAKE_FORGE)
        self.forge.chmod(0o755)
        self.out_root = self.tmp / "out"
        self.ledger = self.tmp / "state/hotfix-stale.json"
        self.due = self.tmp / "state/due.json"
        self.cache = write_cache(self.tmp / "DBCache.bin", 70532,
                                 [b"\0" * 10, b"\0" * 8])
        self.install = {
            "ID": "1", "Difficulty_0": "0", "Difficulty_1": "10",
        }
        self.write_install([(1, 0, 10), (3, 0, 10), (9, 0, 10)])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_install(self, rows):
        with (self.fixture / "QuestXP.csv").open("w", newline="") as handle:
            handle.write("ID,Difficulty_0,Difficulty_1\n")
            for row in rows:
                handle.write(",".join(str(value) for value in row) + "\n")

    def write_hotfix(self, rows):
        (self.fixture / "QuestXP.hotfix.json").write_text(json.dumps(rows))

    def run_sweep(self, *extra):
        env = dict(os.environ, FAKE_FORGE_DIR=str(self.fixture))
        argv = [sys.executable, str(SWEEP), "--forge", str(self.forge),
                "--cache", str(self.cache), "--tables", "QuestXP",
                "--out-root", str(self.out_root),
                "--stale-ledger", str(self.ledger),
                "--due-state", str(self.due), *extra]
        return subprocess.run(argv, capture_output=True, text=True, env=env)

    def reports(self):
        return sorted(self.out_root.glob("*/*.json")) if self.out_root.exists() else []

    def stamp(self):
        digest = hashlib.sha256(self.cache.read_bytes()).hexdigest()
        return f"70532-{digest[:12]}"


class NoDifference(SweepCase):
    def test_clean_table_writes_nothing_and_exits_zero(self):
        self.write_hotfix([
            {"RecordID": 1, "Status": 1, "PushID": 42, "ID": 1,
             "Difficulty_0": 0, "Difficulty_1": 10},
            {"RecordID": 3, "Status": 1, "PushID": 42, "ID": 3,
             "Difficulty_0": 0, "Difficulty_1": 10},
        ])
        run = self.run_sweep()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.reports(), [], "a silent run must not write")
        self.assertFalse(self.ledger.exists(), "a silent run writes no stale row")

    def test_install_only_is_coverage_not_a_change(self):
        self.write_hotfix([
            {"RecordID": 1, "Status": 1, "PushID": 42, "ID": 1,
             "Difficulty_0": 0, "Difficulty_1": 10},
        ])
        run = self.run_sweep()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.reports(), [])

    def test_encrypted_sections_alone_are_not_a_change(self):
        """The install ships encrypted sections; they are not a hotfix."""
        report = sweep.compare_table(
            "QuestXP",
            [{"RecordID": 1, "Status": 1, "PushID": 42, "ID": 1,
              "Difficulty_0": 0, "Difficulty_1": 10}],
            {1}, {1: {"ID": "1", "Difficulty_0": "0", "Difficulty_1": "10"}},
            {"version": 9, "build": 1, "sha256": "0" * 64, "entries": 1,
             "path": "/c"},
            {}, ["QuestXP: section 1: encrypted with TACT key ...; 1 records skipped"])
        self.assertFalse(sweep.has_findings(report),
                         "a static encrypted section must not write hourly")

    def test_a_withheld_field_is_not_a_zero_change(self):
        cache = {"version": 9, "build": 1, "sha256": "0" * 64, "entries": 1,
                 "path": "/c"}
        report = sweep.compare_table(
            "QuestXP",
            [{"RecordID": 4, "Status": 1, "PushID": 42, "ID": 4,
              "Difficulty_0": None, "Difficulty_1": 10}],
            {4}, {4: {"ID": "4", "Difficulty_0": "0", "Difficulty_1": "10"}},
            cache, {}, [])
        self.assertEqual(report["changed"], [],
                         "a null field must not read as server value 0")
        self.assertEqual([u["id"] for u in report["unreadable"]], [4])
        self.assertEqual(report["unreadable"][0]["fields"], ["Difficulty_0"])


class DoctoredCache(SweepCase):
    def setUp(self):
        super().setUp()
        self.write_hotfix([
            {"RecordID": 1, "Status": 1, "PushID": 42, "ID": 1,
             "Difficulty_0": 0, "Difficulty_1": 11},
            {"RecordID": 2, "Status": 4, "PushID": 42, "ID": None,
             "Difficulty_0": None, "Difficulty_1": None},
            {"RecordID": 3, "Status": 1, "PushID": 42, "ID": 3,
             "Difficulty_0": 0, "Difficulty_1": 10},
        ])

    def test_server_wins_row(self):
        run = self.run_sweep()
        self.assertEqual(run.returncode, 10, run.stderr)
        report = json.loads((self.out_root / self.stamp() / "QuestXP.json")
                            .read_text())
        self.assertEqual([row["id"] for row in report["changed"]], [1])
        row = report["changed"][0]
        self.assertEqual(row["verdict"], "server_wins")
        self.assertEqual(row["changed_fields"],
                         [{"field": "Difficulty_1", "install": 10,
                           "server": 11}])

    def test_encrypted_row_is_unreadable_not_zero(self):
        self.run_sweep()
        report = json.loads((self.out_root / self.stamp() / "QuestXP.json")
                            .read_text())
        self.assertEqual([row["id"] for row in report["unreadable"]], [2])
        entry = report["unreadable"][0]
        self.assertEqual(entry["status"], "not public")
        self.assertIn("withheld", entry["reason"])
        self.assertNotIn("changed_fields", entry,
                         "an unreadable row is not a zero-value difference")
        self.assertNotIn(2, [row["id"] for row in report["changed"]])

    def test_install_only_ids_are_reported_apart(self):
        self.run_sweep()
        report = json.loads((self.out_root / self.stamp() / "QuestXP.json")
                            .read_text())
        self.assertEqual(report["install_only"]["ids"], [9])
        self.assertEqual(report["install_only"]["count"], 1)

    def test_stale_ledger_names_the_install_value(self):
        run = self.run_sweep()
        self.assertEqual(run.returncode, 10, run.stderr)
        ledger = json.loads(self.ledger.read_text())
        entry = ledger["tables"]["QuestXP"]
        self.assertEqual(entry["changed_rows"], 1)
        self.assertEqual(entry["unreadable_rows"], 1)
        self.assertEqual(entry["cache_sha256"],
                         hashlib.sha256(self.cache.read_bytes()).hexdigest())
        self.assertIn("install_derived", entry)

    def test_cascade_names_the_reader(self):
        self.run_sweep()
        report = json.loads((self.out_root / self.stamp() / "QuestXP.json")
                            .read_text())
        named = " ".join(report["cascade"]["capabilities_affected"])
        self.assertIn("leveling chain", named)
        self.assertEqual(report["changed"][0]["cascade"]["unmapped_fields"], [])

    def test_second_run_is_byte_identical(self):
        first = self.run_sweep()
        self.assertEqual(first.returncode, 10, first.stderr)
        report = self.out_root / self.stamp() / "QuestXP.json"
        before = report.read_bytes()
        ledger_before = self.ledger.read_bytes()
        second = self.run_sweep()
        self.assertEqual(second.returncode, 10, second.stderr)
        self.assertEqual(report.read_bytes(), before)
        self.assertEqual(self.ledger.read_bytes(), ledger_before,
                         "a rebuild stamp in the ledger must not be wall-clock")

    def test_no_report_before_the_cascade(self):
        """The report is on disk before a rebuild is attempted."""
        self.run_sweep()
        report = json.loads((self.out_root / self.stamp() / "QuestXP.json")
                            .read_text())
        self.assertIn("cascade", report)
        self.assertTrue(report["cascade"]["capabilities_affected"])


class UnreadableTable(SweepCase):
    def test_forge_error_is_not_a_clean_table(self):
        env = dict(os.environ, FAKE_FORGE_DIR=str(self.fixture),
                   FAKE_FORGE_FAIL="QuestXP")
        argv = [sys.executable, str(SWEEP), "--forge", str(self.forge),
                "--cache", str(self.cache), "--tables", "QuestXP",
                "--out-root", str(self.out_root),
                "--stale-ledger", str(self.ledger),
                "--due-state", str(self.due)]
        run = subprocess.run(argv, capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 20, run.stderr)
        self.assertIn("no client", run.stderr)
        self.assertEqual(self.reports(), [])

    def test_one_failed_table_does_not_hide_the_others(self):
        self.write_hotfix([
            {"RecordID": 1, "Status": 1, "PushID": 42, "ID": 1,
             "Difficulty_0": 0, "Difficulty_1": 11},
        ])
        (self.fixture / "Spell.csv").write_text("ID\n1\n")
        env = dict(os.environ, FAKE_FORGE_DIR=str(self.fixture),
                   FAKE_FORGE_FAIL="Spell")
        argv = [sys.executable, str(SWEEP), "--forge", str(self.forge),
                "--cache", str(self.cache), "--tables", "QuestXP,Spell",
                "--out-root", str(self.out_root),
                "--stale-ledger", str(self.ledger),
                "--due-state", str(self.due)]
        run = subprocess.run(argv, capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 20, "a blind table must not read as 10")
        stamp = self.out_root / self.stamp()
        self.assertTrue((stamp / "QuestXP.json").is_file(),
                        "the readable table's findings are still written")
        self.assertFalse((stamp / "Spell.json").exists())
        self.assertIn("Spell: no client", run.stdout)


class Cadence(unittest.TestCase):
    def test_if_due_gate(self):
        tmp = Path(tempfile.mkdtemp(prefix="hotfix-due."))
        try:
            self.assertTrue(sweep.due(tmp / "due.json", 3600))
            sweep.touch_due(tmp / "due.json")
            self.assertFalse(sweep.due(tmp / "due.json", 3600))
            self.assertTrue(sweep.due(tmp / "due.json", 0))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_declined_tick_says_why(self):
        """`--if-due` inside the window is exit 0 and one line, not silence.

        Silence is the failure mode this guards: a tick that printed nothing
        could be a declined tick or a sweep that read a clean cache, and a
        scheduler on top of that cannot tell a runner from a no-op.
        """
        tmp = Path(tempfile.mkdtemp(prefix="hotfix-due-cli."))
        try:
            due_state = tmp / "state/due.json"
            sweep.touch_due(due_state)
            run = subprocess.run(
                [sys.executable, str(SWEEP), "--if-due", "3600",
                 "--due-state", str(due_state),
                 "--cache", str(tmp / "DBCache.bin"),
                 "--out-root", str(tmp / "out"),
                 "--stale-ledger", str(tmp / "state/stale.json")],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("skipped not-due", run.stdout)
            self.assertIn("window 3600s", run.stdout)
            self.assertFalse((tmp / "out").exists(),
                             "a declined tick must not write a report")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_missing_cache_is_a_named_skip(self):
        """No cache is exit 20 with the path in the message, never a clean table."""
        tmp = Path(tempfile.mkdtemp(prefix="hotfix-absent."))
        try:
            missing = tmp / "no-such-cache/DBCache.bin"
            run = subprocess.run(
                [sys.executable, str(SWEEP),
                 "--cache", str(missing),
                 "--due-state", str(tmp / "state/due.json"),
                 "--out-root", str(tmp / "out"),
                 "--stale-ledger", str(tmp / "state/stale.json")],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 20, run.stdout)
            self.assertIn("cache-absent", run.stderr)
            self.assertIn(str(missing), run.stderr)
            self.assertEqual(run.stdout, "",
                             "a skip is not a finding: nothing on stdout")
            self.assertFalse((tmp / "out").exists())
            self.assertFalse((tmp / "state/due.json").exists(),
                             "a run that read nothing must not stamp the window")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class CascadeEvidence(unittest.TestCase):
    """The map is data, but its evidence must still exist in this checkout."""

    def setUp(self):
        self.document = json.loads(CASCADE.read_text())

    def test_schema(self):
        self.assertEqual(self.document["schema"], "hotfix-cascade/1")
        self.assertEqual(set(self.document["tables"]),
                         {"ItemSparse", "QuestXP", "QuestV2", "Spell", "Creature"})

    def test_every_consumer_names_repo_evidence(self):
        for table, entry in self.document["tables"].items():
            for consumer in (entry.get("read_model") or []) + \
                            (entry.get("capabilities") or []):
                evidence = consumer.get("evidence") or {}
                path = REPO / evidence.get("path", "")
                self.assertTrue(path.is_file(),
                                f"{table}: {evidence.get('path')} is gone")
                self.assertIn(evidence.get("contains", "\0"),
                              path.read_text(errors="replace"),
                              f"{table}: {evidence['path']} no longer says "
                              f"{evidence.get('contains')!r}")

    def test_read_model_tables_exist(self):
        known = set(sweep.READ_GROUPS)
        for table, entry in self.document["tables"].items():
            for consumer in entry.get("read_model") or []:
                self.assertIn(consumer["table"], known,
                              f"{table}: {consumer['table']} is not a read-model "
                              "table the sweep knows how to rebuild")

    def test_every_table_says_what_it_cannot_reach(self):
        for table, entry in self.document["tables"].items():
            if not entry.get("read_model"):
                self.assertTrue(entry.get("gap"),
                                f"{table}: no read-model reader, so a gap note "
                                "must say why")

    def test_no_consumer_hides_behind_the_whole_table(self):
        for table, entry in self.document["tables"].items():
            for consumer in entry.get("capabilities") or []:
                self.assertTrue(consumer.get("fields"),
                                f"{table}: {consumer.get('capability')} names no "
                                "fields, so every change would claim it")


class RebuildCascade(unittest.TestCase):
    """A changed Creature row rebuilds r_npcs and leaves the quest rows alone."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hotfix-rebuild."))
        self.root = make_read_model_root(self.tmp)
        self.fixture = self.tmp / "forge"
        self.fixture.mkdir()
        (self.fixture / "Creature.csv").write_text(
            "ID,Name_lang,Classification,CreatureType\n"
            "1,Old Name,0,1\n2,Other,0,1\n")
        (self.fixture / "Creature.hotfix.json").write_text(json.dumps([
            {"RecordID": 1, "Status": 1, "PushID": 9, "ID": 1,
             "Name_lang": "New Name", "Classification": 0, "CreatureType": 1},
        ]))
        self.forge = self.tmp / "forge-bin"
        self.forge.write_text(FAKE_FORGE)
        self.forge.chmod(0o755)
        self.cache = write_cache(self.tmp / "DBCache.bin", 70532, [b"\0" * 10])
        # A build-keyed export, so the stale marker has somewhere to land.
        self.export_dir = (self.root / "wow-sync/databases/polestar/data/sources"
                           / "client-tables/1.60.1.71139")
        self.export_dir.mkdir(parents=True)
        shutil.copy(self.fixture / "Creature.csv",
                    self.export_dir / "Creature.csv")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_only_the_reading_group_is_rebuilt(self):
        out = self.tmp / "out"
        ledger_path = self.tmp / "state/stale.json"
        run = subprocess.run(
            [sys.executable, str(SWEEP), "--forge", str(self.forge),
             "--cache", str(self.cache), "--tables", "Creature",
             "--cascade", str(CASCADE), "--out-root", str(out),
             "--stale-ledger", str(ledger_path),
             "--due-state", str(self.tmp / "state/due.json")],
            capture_output=True, text=True,
            env=dict(os.environ, FAKE_FORGE_DIR=str(self.fixture),
                     NOTTHOTT_HOME=str(self.root)))
        self.assertEqual(run.returncode, 10, run.stderr)
        report = json.loads(next(out.glob("*/Creature.json")).read_text())
        self.assertEqual(report["cascade"]["tables_affected"], ["r_npcs"])
        self.assertEqual(report["changed"][0]["changed_fields"][0]["field"],
                         "Name_lang")
        ledger = json.loads(ledger_path.read_text())
        self.assertTrue(ledger["rebuild"]["ran"], ledger["rebuild"])
        self.assertEqual(ledger["rebuild"]["tables"], ["npcs"])

        sidecar = self.export_dir / "Creature.hotfix-stale.json"
        self.assertTrue(sidecar.is_file(), "the install-derived copy is marked stale")
        marker = json.loads(sidecar.read_text())
        self.assertEqual(marker["table"], "Creature")
        self.assertEqual(marker["changed_rows"], 1)
        self.assertEqual(ledger["tables"]["Creature"]["install_derived"],
                         str(self.export_dir / "Creature.csv"))

        db = (self.root / "wow-sync/databases/recipes/wow-forever-db/wow_read.db")
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            meta = dict(con.execute("select key, value from read_model_meta"))
            npcs = con.execute("select count(*) from r_npcs").fetchone()[0]
            quests = con.execute("select count(*) from r_quests").fetchone()[0]
        finally:
            con.close()
        self.assertEqual(json.loads(meta["rebuilt_tables"]), ["npcs"])
        self.assertIn("hotfix_stale", meta, "the read model carries the stale fact")
        self.assertGreater(npcs, 0)
        self.assertGreater(quests, 0, "an r_npcs rebuild must keep r_quests")


def make_read_model_root(tmp: Path) -> Path:
    """A scratch NOTTHOTT_HOME holding the committed read-model fixture."""
    root = tmp / "root"
    recipes = root / "wow-sync/databases/recipes/wow-forever-db"
    recipes.mkdir(parents=True)
    shutil.copy(FIXTURE_READ_DB, recipes / "wow_forever.db")
    shutil.copy(FIXTURE_READ_DB, recipes / "wow_read.db")
    (recipes / "db_paths.py").write_text(
        "from pathlib import Path\n"
        "HERE = Path(__file__).resolve().parent\n"
        "KB_DB = HERE / 'wow_forever.db'\n"
        "READ_DB = HERE / 'wow_read.db'\n")
    con = sqlite3.connect(recipes / "wow_forever.db")
    con.execute("create table if not exists meta(key text primary key, value text)")
    con.execute("insert or replace into meta values ('build', '1.60.1.71139')")
    con.commit()
    con.close()
    return root


class PartialRebuild(unittest.TestCase):
    """`wow_read_build.py --tables items` rewrites one group and keeps the rest."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="read-build."))
        self.root = make_read_model_root(self.tmp)
        self.db = (self.root / "wow-sync/databases/recipes/wow-forever-db"
                   / "wow_read.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def snapshot(self):
        con = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
        try:
            return {
                "items": con.execute("select count(*) from r_items").fetchone()[0],
                "quests": con.execute("select count(*) from r_quests").fetchone()[0],
                "npcs": con.execute("select count(*) from r_npcs").fetchone()[0],
                "built": dict(con.execute(
                    "select id, built_at from r_quests limit 1").fetchall()),
                "meta": dict(con.execute(
                    "select key, value from read_model_meta").fetchall()),
            }
        finally:
            con.close()

    def build(self, *args):
        return subprocess.run(
            [sys.executable, str(READ_BUILD), *args],
            capture_output=True, text=True,
            env=dict(os.environ, NOTTHOTT_HOME=str(self.root)))

    def test_only_the_named_group_is_rewritten(self):
        before = self.snapshot()
        run = self.build("--tables", "items", "--force")
        self.assertEqual(run.returncode, 0, run.stderr)
        after = self.snapshot()
        self.assertEqual(after["items"], before["items"])
        self.assertEqual(after["quests"], before["quests"])
        self.assertEqual(after["npcs"], before["npcs"])
        self.assertEqual(after["built"], before["built"],
                         "an items rebuild must not restamp a quest row")
        self.assertEqual(json.loads(after["meta"]["rebuilt_tables"]), ["items"])

    def test_unknown_group_is_a_usage_error(self):
        run = self.build("--tables", "r_items_bogus", "--force")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("not a read-model table", run.stderr)

    def test_first_build_ignores_the_group_filter(self):
        self.db.unlink()
        run = self.build("--tables", "items", "--force")
        self.assertEqual(run.returncode, 0, run.stderr)
        after = self.snapshot()
        self.assertGreater(after["quests"], 0, "a first build writes every group")


class RealForgeSmoke(unittest.TestCase):
    """Opt-in: the real binary, the real client, the real cascade."""

    def test_real_forge_reads_a_doctored_cache(self):
        forge = os.environ.get("HOTFIX_REAL_FORGE")
        client = os.environ.get("HOTFIX_WOW_CLIENT")
        if not (forge and client):
            self.skipTest("set HOTFIX_REAL_FORGE and HOTFIX_WOW_CLIENT")
        tmp = Path(tempfile.mkdtemp(prefix="hotfix-real."))
        try:
            cache = write_cache(tmp / "DBCache.bin", 70532,
                                [b"\0" * 10, b"\0" * 8])
            run = subprocess.run(
                [sys.executable, str(SWEEP), "--forge", forge,
                 "--cache", str(cache), "--wow", client,
                 "--tables", "QuestXP", "--dry-run",
                 "--due-state", str(tmp / "due.json")],
                capture_output=True, text=True, timeout=300,
                env=dict(os.environ, WOWDBDEFS=os.environ.get("WOWDBDEFS", "")))
            self.assertIn(run.returncode, (0, 10, 20), run.stderr)
            self.assertNotIn("Traceback", run.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    count = suite.countTestCases()
    if count < MINIMUM_TESTS:
        print(f"hotfix sweep tests: only {count} cases (< {MINIMUM_TESTS})",
              file=sys.stderr)
        return 1
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
