"""Decide whether installing a new gatekeeper invalidates the current pin.

`install.sh` replaces /usr/local/lib/notthott/trustgate.py and, on the next
guard tick, verify() refuses `trust-root-gatekeeper-changed` because the
manifest names the digest of the gatekeeper that wrote it and that is no longer
the file root runs. The installer already knows the new digest before it
writes, so it has to re-pin in the same act or leave the host in a halt that
only a hand-written reseed clears.

This module is the decision on its own so it can be tested without root: the
caller passes the manifest (or a path to it, or a missing path) and the digest
of the gatekeeper about to be installed.

Exit status: 0 when the manifest must be reseeded, 1 when the current pin still
describes the gatekeeper being installed. The reseed reason goes to stdout so
the audit row names both digests.

Usage: python3 reseed_needed.py <manifest-path-or-json> <source-sha256>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCHEMA = 2


def needs_reseed(manifest: dict | None, source_sha: str) -> tuple[bool, str]:
    """(reseed?, reason) for a manifest that would precede `source_sha`."""
    if not isinstance(manifest, dict) or not manifest:
        return True, "no readable manifest; the first install seeds one"
    if manifest.get("schema") != SCHEMA:
        return True, (f"the manifest carries schema {manifest.get('schema')!r}, not {SCHEMA}; "
                      f"an unverifiable pin cannot be continued")
    pinned = manifest.get("gatekeeper_sha256")
    if not isinstance(pinned, str) or not pinned:
        return True, ("the manifest names no gatekeeper digest, so the installed gate "
                      "cannot be told apart from a swap; it is re-pinned by this install")
    if pinned != source_sha:
        return True, (f"the pin names gatekeeper {pinned[:12]} but root is installing "
                      f"{source_sha[:12]}; a pin naming a gatekeeper that will not run "
                      f"cannot verify, so this install re-pins it")
    return False, f"the pin already names gatekeeper {source_sha[:12]}"


def load(path_or_json: str) -> dict | None:
    try:
        is_file = Path(path_or_json).is_file()
    except OSError:  # a JSON document is not a path
        is_file = False
    if is_file:
        try:
            doc = json.loads(Path(path_or_json).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return doc if isinstance(doc, dict) else None
    try:
        doc = json.loads(path_or_json)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: reseed_needed.py <manifest-path-or-json> <source-sha256>", file=sys.stderr)
        return 2
    reseed, reason = needs_reseed(load(argv[1]), argv[2].strip().lower())
    print(reason)
    return 0 if reseed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
