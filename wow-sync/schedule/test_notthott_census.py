#!/usr/bin/env python3
"""Tests for the census cron adapter: the one translation, and nothing else.

The adapter under test is `notthott_census.py` in this directory, the in-tree
source of the host cron wrapper. The contract under test is its exit-code
vocabulary, because the scheduler (`hermes cron`) records the adapter's exit
code as the job's status and `testing/loop_watchdog.py` reads a non-ok status
as `job-failed`: the census's exit 1 (findings filed) is success and must leave
as 0; 2 (usage) and 3 (could not run) keep their meaning and must still fail
the job; a missing census is named and exits 3. A regression here pages the
owner on a healthy census (#418).

The census is stubbed by a fake tree: `NOTTHOTT_HOME` points at a directory
holding `testing/census.py`, a stub that exits with the code under test, writes
the stub's streams, and records its argv and cwd. `HOME` points at a directory
with no `~/notthott` under it, so tree selection is decided by the stub. No
network, no GitHub, no board, no real census.

Run: python3 wow-sync/schedule/test_notthott_census.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCHEDULE = Path(__file__).resolve().parent
ADAPTER = SCHEDULE / "notthott_census.py"

# Below this the suite is silently testing nothing.
MINIMUM_TESTS = 8

STUB_CENSUS = '''#!/usr/bin/env python3
"""A census stub: exits with STUB_CENSUS_EXIT, writes the stub's streams, and
records how the adapter invoked it."""
import json
import os
import sys
from pathlib import Path

Path(os.environ["STUB_RECORD"]).write_text(json.dumps(
    {"argv": sys.argv[1:], "cwd": os.getcwd()}))
sys.stdout.write(os.environ.get("STUB_STDOUT", ""))
sys.stderr.write(os.environ.get("STUB_STDERR", ""))
sys.exit(int(os.environ.get("STUB_CENSUS_EXIT", "0")))
'''

WORKING_TREE_STUB = '''#!/usr/bin/env python3
import sys
sys.stdout.write("working-tree census ran\\n")
sys.exit(0)
'''


def run_adapter(tree: Path, home: Path, **stub_env: str):
    """Run the adapter against a stubbed census; return the completed process."""
    env = dict(os.environ,
               NOTTHOTT_HOME=str(tree),
               HOME=str(home),
               STUB_RECORD=str(tree / "stub-record.json"))
    env.update(stub_env)
    return subprocess.run(
        [sys.executable, str(ADAPTER)],
        capture_output=True, text=True, timeout=60, env=env)


class CensusAdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.tree = root / "deploy"
        (self.tree / "testing").mkdir(parents=True)
        (self.tree / "testing" / "census.py").write_text(STUB_CENSUS)
        self.home = root / "home"  # no ~/notthott under it
        self.home.mkdir()

    def record(self) -> dict:
        return json.loads((self.tree / "stub-record.json").read_text())

    # --- the translation: 1 is success, everything else is not ---

    def test_findings_filed_leaves_as_zero(self):
        """The card's whole point: filing is the census working, not failing."""
        run = run_adapter(self.tree, self.home, STUB_CENSUS_EXIT="1",
                          STUB_STDOUT="2 finding(s) in 2 class(es); 2 filed\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("2 filed", run.stdout)

    def test_clean_census_passes_through(self):
        run = run_adapter(self.tree, self.home, STUB_CENSUS_EXIT="0")
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_usage_error_still_fails_the_job(self):
        run = run_adapter(self.tree, self.home, STUB_CENSUS_EXIT="2")
        self.assertEqual(run.returncode, 2, run.stderr)

    def test_could_not_run_still_fails_the_job(self):
        run = run_adapter(self.tree, self.home, STUB_CENSUS_EXIT="3")
        self.assertEqual(run.returncode, 3, run.stderr)

    # --- the report is never lost, the enforcement flags arrive ---

    def test_stdout_and_stderr_are_passed_through(self):
        run = run_adapter(self.tree, self.home, STUB_CENSUS_EXIT="1",
                          STUB_STDOUT="report line", STUB_STDERR="warn line")
        self.assertIn("report line", run.stdout)
        self.assertIn("warn line", run.stderr)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_enforcement_flags_reach_the_census(self):
        run_adapter(self.tree, self.home, STUB_CENSUS_EXIT="0")
        rec = self.record()
        self.assertEqual(rec["argv"],
                         ["--live", "--file-issues", "--close-fixed"])
        self.assertEqual(rec["cwd"], str(self.tree))

    def test_deploy_checkout_wins_over_working_tree(self):
        working = self.home / "notthott" / "testing"
        working.mkdir(parents=True)
        (working / "census.py").write_text(WORKING_TREE_STUB)
        run = run_adapter(self.tree, self.home, STUB_CENSUS_EXIT="0",
                          STUB_STDOUT="deploy census ran")
        self.assertIn("deploy census ran", run.stdout)
        self.assertNotIn("working-tree census ran", run.stdout)

    # --- a missing census is named, not silent ---

    def test_missing_census_exits_three_naming_the_condition(self):
        empty = Path(tempfile.mkdtemp())  # no testing/census.py anywhere
        self.addCleanup(shutil.rmtree, empty, True)
        run = run_adapter(empty, self.home)
        self.assertEqual(run.returncode, 3)
        self.assertIn("no census at", run.stdout + run.stderr)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    count = suite.countTestCases()
    if count < MINIMUM_TESTS:
        print(f"census adapter tests: only {count} cases (< {MINIMUM_TESTS})",
              file=sys.stderr)
        return 1
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
