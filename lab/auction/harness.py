#!/usr/bin/env python3
"""harness.py — run the real auction CLI against a forged lab root.

The lab never reimplements the planner: it shells out to
`wow-auction/router/scripts/auction_plan.py` with `NOTTHOTT_HOME` pointing at a
forged root, so what is under test is the shipped entry point, including its
argument handling, refusals and exit codes.

Every call fixes `--now`, so freshness arithmetic is deterministic and a
snapshot forged at 00:00:00Z is exactly ten minutes old.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLANNER = ROOT / "wow-auction/router/scripts/auction_plan.py"
FLIPS = ROOT / "wow-auction/router/scripts/all_recipe_flips.py"
REPORT = ROOT / "wow-auction/router/scripts/auction_report.py"
NOW = "2026-12-03T00:10:00Z"
SETTINGS_TAIL = Path("testing/fixtures/auction-settings/settings-canary.json")


def environment(scene: Path) -> dict:
    env = dict(os.environ)
    env["NOTTHOTT_HOME"] = str(scene)
    env.pop("WOW_KB_TARGET", None)
    env.pop("WOW_AH_DB", None)
    return env


def run(scene: Path, script: Path = PLANNER, extra=(), timeout: int = 180):
    """(returncode, parsed json or None, stdout, stderr) for one CLI call."""
    scene = Path(scene)
    command = [sys.executable, str(script),
               "--settings", str(scene / SETTINGS_TAIL),
               "--now", NOW, "--json", *extra]
    done = subprocess.run(command, cwd=str(scene), env=environment(scene),
                          capture_output=True, text=True, timeout=timeout)
    doc = None
    if done.stdout.strip():
        try:
            doc = json.loads(done.stdout)
        except ValueError:
            doc = None
    return done.returncode, doc, done.stdout, done.stderr


def plan(scene: Path, budget_g=None, allow_cooldown=False, timeout: int = 180):
    extra = []
    if budget_g is not None:
        extra += ["--budget-g", str(budget_g)]
    if allow_cooldown:
        extra += ["--allow-cooldown"]
    return run(scene, PLANNER, extra, timeout=timeout)


def is_traceback(stderr: str) -> bool:
    """A refusal is a message; a stack trace means an unguarded path."""
    return "Traceback (most recent call last)" in (stderr or "")
