#!/usr/bin/env python3
"""vendor_gate.py — third-party code in this tree stays pinned, licensed and counted.

This gate is the other half of the rule `chat_gates.py` enforces. That one says
which imports the site may write; this one says which copies it may carry. The
pair replaces "stdlib only" with "nothing installed": a dependency may live in
`vendor/`, but only as a copy that names its version, its licence and its
upstream, and whose bytes are hashed here.

What this refuses:

  manifest-parses   vendor/MANIFEST.json exists with an entries list
  covered           every file under vendor/ is claimed by exactly one entry
  hash-matches      every claimed file exists and hashes to the recorded sha256
  named             every entry names a version, a licence and an upstream URL
  licence-allowed   the licence is one an AGPL project can carry in-tree

Run by hand after adding anything to vendor/; CI runs it with the rest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ALLOWED = {
    "MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib", "Apache-2.0",
    "MPL-2.0", "LGPL-2.1", "LGPL-3.0", "GPL-2.0", "GPL-3.0", "AGPL-3.0",
}
SKIP = {"README.md", "MANIFEST.json"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(root: Path) -> list[str]:
    """Every problem with the vendor tree, or an empty list."""
    manifest_path = root / "MANIFEST.json"
    if not manifest_path.is_file():
        return ["manifest-parses: no vendor/MANIFEST.json"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"manifest-parses: {exc}"]

    entries = manifest.get("entries")
    if not isinstance(entries, list):
        return ["manifest-parses: no entries list"]

    problems: list[str] = []
    claimed: dict[str, str] = {}
    for index, entry in enumerate(entries):
        label = entry.get("name") or f"entry {index}"
        for field in ("name", "version", "licence", "upstream"):
            if not str(entry.get(field) or "").strip():
                problems.append(f"named: {label} has no {field}")
        licence = str(entry.get("licence") or "").strip()
        if licence and licence not in ALLOWED:
            problems.append(f"licence-allowed: {label} is {licence}")
        for item in entry.get("files") or []:
            rel = str(item.get("path") or "")
            if not rel:
                problems.append(f"covered: {label} lists a file with no path")
                continue
            if rel in claimed:
                problems.append(f"covered: {rel} claimed by {claimed[rel]} and {label}")
            claimed[rel] = label
            target = root / rel
            if not target.is_file():
                problems.append(f"hash-matches: {rel} does not exist")
                continue
            actual = _sha256(target)
            if actual != item.get("sha256"):
                problems.append(f"hash-matches: {rel} is {actual[:12]}, manifest says "
                                f"{str(item.get('sha256'))[:12]}")

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel in SKIP:
            continue
        if rel not in claimed:
            problems.append(f"covered: {rel} is not in the manifest")
    return problems


def _write(root: Path, rel: str, text: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def self_test() -> int:
    """Plant each defect in a copy of a clean tree; every one must go red."""
    good = {
        "about": "self-test",
        "entries": [{
            "name": "tiny", "version": "1.0.0", "licence": "MIT",
            "upstream": "https://example.invalid/tiny",
            "python_module": "tiny",
            "files": [],
        }],
    }

    def fresh() -> Path:
        root = Path(tempfile.mkdtemp(prefix="vendor-gate-"))
        _write(root, "tiny/tiny.py", "VALUE = 1\n")
        good["entries"][0]["files"] = [
            {"path": "tiny/tiny.py", "sha256": _sha256(root / "tiny/tiny.py")}
        ]
        _write(root, "MANIFEST.json", json.dumps(good, indent=2))
        return root

    def plant(name: str, mutate) -> None:
        root = fresh()
        try:
            mutate(root)
            if not check(root):
                raise SystemExit(f"self-test: {name} did not turn the gate red")
            print(f"PASS {name}")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    root = fresh()
    try:
        problems = check(root)
        if problems:
            raise SystemExit(f"self-test: the clean tree is red: {problems}")
        print("PASS clean")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    def tamper(root: Path) -> None:
        _write(root, "tiny/tiny.py", "VALUE = 2\n")

    def unlisted(root: Path) -> None:
        _write(root, "tiny/extra.py", "OTHER = 1\n")

    def rename(root: Path) -> None:
        manifest = json.loads((root / "MANIFEST.json").read_text())
        manifest["entries"][0].pop("upstream")
        _write(root, "MANIFEST.json", json.dumps(manifest))

    def proprietary(root: Path) -> None:
        manifest = json.loads((root / "MANIFEST.json").read_text())
        manifest["entries"][0]["licence"] = "Proprietary"
        _write(root, "MANIFEST.json", json.dumps(manifest))

    plant("tampered-bytes", tamper)
    plant("unlisted-file", unlisted)
    plant("missing-upstream", rename)
    plant("licence-not-allowed", proprietary)
    print("PASS self-test: every planted defect turned the gate red (4)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="vendor_gate — third-party copies stay pinned and licensed")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent / "vendor"))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    problems = check(Path(args.root))
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        print(f"FAIL — {len(problems)} vendor problem(s)")
        return 1
    print("PASS — every vendored file is pinned, licensed and counted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
