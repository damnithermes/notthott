#!/usr/bin/env python3
"""Replay verified player reports against the offline GPS router."""

import json
import os
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPF = HERE.parent / "shortest-path-forever"
CASES = HERE / "cases.json"

LEG_RE = re.compile(r"^\s*\d+\.\s+(\w+)\s+", re.MULTILINE)


def run_case(case):
    env = dict(os.environ, GPS_SPEED=str(case.get("speed_yds", 11.2)))
    proc = subprocess.run(
        ["luajit", str(HERE / "route.lua"), case["scenario"]],
        cwd=SPF,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())

    legs = LEG_RE.findall(proc.stdout)
    time_match = re.search(r"total\s+([\d.]+)\s+s", proc.stdout)
    seconds = float(time_match.group(1)) if time_match else None
    return legs, seconds


def main():
    cases = json.loads(CASES.read_text())["cases"]
    failures = []
    checked = 0
    for case in cases:
        if "scenario" not in case:
            print(f"{case['id']}: SKIP (narrative case, no router scenario)")
            continue
        legs, seconds = run_case(case)
        legs_ok = legs == case["predicted_legs"]
        seconds_ok = seconds is not None and abs(seconds - case["predicted_seconds"]) <= 0.1
        print(
            f"{case['id']}: legs={'OK' if legs_ok else 'MISMATCH'} "
            f"({','.join(legs)}) predicted={case['predicted_seconds']}s actual={seconds}s "
            f"observed={','.join(case['observed_legs'])}"
        )
        checked += 1
        if not legs_ok or not seconds_ok:
            detail = (" legs" if not legs_ok else "") + (" seconds" if not seconds_ok else "")
            failures.append(case["id"] + detail)
    if checked == 0:
        print("FAIL: no routable cases")
        return 1
    print("PASS" if not failures else "FAIL: " + ", ".join(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
