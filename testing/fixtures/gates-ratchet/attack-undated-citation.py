#!/usr/bin/env python3
"""attack-undated-citation.py — the loose direction, proved by planting.

The permit this PR adds is a citation, and a citation is only a permit if it
carries a date. This script strikes the date from the committed citation, runs
`--check`, and restores the file. It exits 0 only when the ratchet went RED and
named the witness_lanes fold as an unpermitted loosen.

Run from the repository root:

    python3 testing/fixtures/gates-ratchet/attack-undated-citation.py
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

BASELINE = pathlib.Path("testing/fixtures/gates-ratchet/baseline.json")
KEY = "semantics::witness_lanes"
DATE = re.compile(r"^\d{4}-\d\d-\d\d: ?")


def main() -> int:
    original = BASELINE.read_text()
    try:
        document = json.loads(original)
        citations = document.get("citations", {})
        if KEY not in citations:
            print(f"attack: no citation for {KEY} — nothing to strike", file=sys.stderr)
            return 2
        citations[KEY] = DATE.sub("", str(citations[KEY]))
        BASELINE.write_text(json.dumps(document, indent=2) + "\n")

        run = subprocess.run(
            [sys.executable, "testing/gates_ratchet.py", "--check"],
            capture_output=True,
            text=True,
        )
        output = run.stdout + run.stderr
        named = any(
            line.startswith("LOOSEN") and "witness_lanes" in line
            for line in output.splitlines()
        )
        red = "RATCHET: RED" in output and "1 loosen" in output
        if run.returncode != 0 and named and red:
            print("attack: HELD — an undated citation is refused as an unpermitted loosen")
            print(f"  exit {run.returncode}, {KEY} named")
            return 0
        print("attack: FAILED — the ratchet accepted an undated citation", file=sys.stderr)
        print(output[-1200:], file=sys.stderr)
        return 1
    finally:
        BASELINE.write_text(original)


if __name__ == "__main__":
    raise SystemExit(main())
