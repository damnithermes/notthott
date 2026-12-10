#!/usr/bin/env python3
"""mirror_fetch.py — prove the mirror fetch is load-bearing, not ceremony.

The gate reads main's commit objects from the root-owned mirror. If a merge
lands on GitHub and nothing fetches it, the mirror's main is behind the API's
main, the advance cannot be enumerated, and `verify` refuses
`trust-root-advance-unreadable` — which halts the lane on a tree that is fine.
That is what happened live on 2026-12-09: PR #337 merged at 07:37Z, the guard
ran at 07:45Z against a mirror nobody had fetched, and the gate halted.

This probe builds a repository with the pinned paths, clones it as a bare
"mirror", advances origin by one commit without fetching, and runs the real
`verify` before and after the fetch. Exit 0 only when the unfetched read is
refused by that name and the fetched read gets past the object lookup.

    python3 ops/trustgate/probes/mirror_fetch.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import trustgate as tg  # noqa: E402


def main() -> int:
    root = Path(tempfile.mkdtemp())
    origin = tg._make_repo(root)
    base = tg.resolve(origin, "HEAD")
    if base is None:
        raise SystemExit("the fixture repository has no HEAD")
    mirror = root / "mirror"
    subprocess.run(["git", "clone", "-q", "--bare", str(origin), str(mirror)],
                   check=True)
    advanced = tg._commit(origin, "docs/advance.md", "advance\n", "advance")
    fingerprint = "a" * 64
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps(
        tg.build_manifest(origin, "x/y", version=2, main_sha=base,
                          api=tg.FakeApi(main=base, ruleset=fingerprint))))
    api = tg.FakeApi(main=advanced, ruleset=fingerprint, pulls={}, runs=[])

    try:
        tg.verify(mirror, manifest, root / "state", api=api, check_timer=False)
        print("before fetch: NOT REFUSED — the probe proves nothing")
        return 1
    except tg.Refusal as exc:
        before = exc.code
    print(f"before fetch: REFUSED {before}")

    subprocess.run(["git", "-C", str(mirror), "fetch", "-q", "origin",
                    "+refs/heads/main:refs/heads/main"], check=True)
    try:
        tg.verify(mirror, manifest, root / "state", api=api, check_timer=False)
        after = "verified"
    except tg.Refusal as exc:
        after = exc.code
    print(f"after fetch: {after}")

    if before != "trust-root-advance-unreadable":
        print("the unfetched read was refused for the wrong reason")
        return 1
    if after == "trust-root-advance-unreadable":
        print("the fetch did not make the advance readable")
        return 1
    print("probe: the mirror fetch is the difference between a halt and a verdict")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
