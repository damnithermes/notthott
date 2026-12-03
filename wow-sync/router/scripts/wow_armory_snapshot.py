#!/usr/bin/env python3
"""Hourly no-agent snapshot of Douglas Falcon's Forever armory page.

Writes a dated JSON snapshot plus a one-line log, and prints a compact
status line. Parsing lives in `armory_parse.py` next to this script, the same
module the character importer uses, so the page mapping cannot drift.
"""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import armory_parse  # noqa: E402

SLUG = "douglas-falcon"
STATE_DIR = Path(os.environ.get(
    "WOW_ARMORY_STATE_DIR", str(Path.home() / ".hermes/scripts/state")))
LATEST = STATE_DIR / f"wow-armory-{SLUG}.json"
LOG = STATE_DIR / f"wow-armory-{SLUG}.log"


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    snapshot, url, sha = armory_parse.snapshot_for(SLUG)
    snapshot["page_sha256"] = sha
    atomic_write(LATEST, json.dumps(snapshot, indent=2, sort_keys=True) + "\n")

    identity = snapshot["identity"]
    spec_line = " / ".join(f"{s['name']} {s['points']}" for s in identity["specsByPoints"])
    line = (
        f"{identity['name']} lvl {identity['level']} · {spec_line} · "
        f"outdated={identity['isOutdated']} · "
        f"armory {identity['lastUpdated']} · "
        f"snapshot {datetime.now(armory_parse.ET).isoformat(timespec='seconds')}"
    )
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    print(line)


if __name__ == "__main__":
    main()
