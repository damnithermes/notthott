#!/usr/bin/env python3
"""The hourly no-agent cron wrapper for the Notthott census — the in-tree source.

`hermes cron create --script` takes a bare filename relative to
`~/.hermes/scripts/`; an absolute path is rejected. That constraint used to make
this wrapper the one piece of the census outside the repository, and a piece
that lived on one host only: a rebuilt host registers the census job without
the wrapper, a healthy census that files findings exits 1, the scheduler
records any non-zero exit as a failed job, and `testing/loop_watchdog.py`
reads a non-ok `last_status` as `job-failed` — paging the owner on every hour
the census does its job. The translation now lives in the tree, reviewable in
a diff, and installs under the bare name the job already references:

    install -m 0755 wow-sync/schedule/notthott_census.py ~/.hermes/scripts/

It holds no URL, no repo and no policy: everything is in `testing/census.toml`,
and the checks are the gate modules' own functions. Its whole job is to run the
census with the enforcement flags and hand back its exit code.

Which tree: the deploy checkout that serves the site, so the census measures the
same code a visitor gets. `~/notthott` is a working tree and may be sitting on
any branch. `NOTTHOTT_HOME` overrides both.

Exit codes are the census's: 0 clean or nothing new, 1 findings filed, 2 usage,
3 could not run. The cron job delivers stdout on success and on failure, so a
census report is never lost and a silent hour means a clean one.

One translation happens here and nowhere else: `exit 1` (findings filed) leaves
as 0. The census's success includes filing, but the scheduler records any
non-zero as a failed job, and `testing/loop_watchdog.py` reads that as
`job-failed` — so an unchanged exit code would page on every hour the census
does its job. The findings themselves are already durable (GitHub issue plus
board card) and the report is in stdout, so nothing is lost by the translation;
2 and 3 keep their meaning and still fail the job.

The test that stubs the census's exits: `wow-sync/schedule/test_notthott_census.py`.
"""
import os
import subprocess
import sys
from pathlib import Path

DEPLOY = Path(os.environ.get("NOTTHOTT_HOME", "~/notthott-live")).expanduser()
WORKING = Path("~/notthott").expanduser()
ROOT = DEPLOY if (DEPLOY / "testing" / "census.py").is_file() else WORKING
CENSUS = ROOT / "testing" / "census.py"

if not CENSUS.is_file():
    print(f"census wrapper: no census at {CENSUS} (neither the deploy checkout "
          f"nor the working tree carries one)")
    sys.exit(3)

done = subprocess.run(
    [sys.executable, str(CENSUS), "--live", "--file-issues", "--close-fixed"],
    cwd=str(ROOT), text=True, capture_output=True)
if done.stdout:
    sys.stdout.write(done.stdout)
if done.stderr:
    sys.stderr.write(done.stderr)
# 1 = findings filed: the census worked. Everything else passes through.
sys.exit(0 if done.returncode == 1 else done.returncode)
