"""Regenerate testing/fixtures/trustprobes/manifest-refusals.json from the
gatekeeper's own PINNED/SCHEMA surface.

Each case plants exactly one defect in an otherwise complete manifest, so the
replay proves the validator reaches the planted defect instead of
short-circuiting on the structural check.

Usage: python3 testing/regen_trustprobe_fixtures.py [--check]
"""

from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "testing/fixtures/trustprobes/manifest-refusals.json"


def load_gate():
    spec = importlib.util.spec_from_file_location("tg", ROOT / "ops/trustgate/trustgate.py")
    assert spec is not None and spec.loader is not None, "gatekeeper module not loadable"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def utcnow() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def build(gate) -> dict:
    pins = {rel: "a" * 64 for rel in gate.PINNED}

    def manifest(**over) -> dict:
        body = {
            "schema": gate.SCHEMA,
            "version": gate.SCHEMA,
            "generated_at": utcnow(),
            "repo": "x/y",
            "main_sha": "b" * 40,
            "ruleset": "c" * 64,
            "files": dict(pins),
            "gatekeeper_sha256": None,
        }
        body.update(over)
        return body

    absent = dict(pins)
    absent["testing/land.py"] = "absent"
    foreign = dict(pins)
    foreign["testing/foreign-probe.py"] = "a" * 64

    cases = [
        {"id": "clean", "expect": "ok", "manifest": manifest()},
        {"id": "empty-pins", "expect": "trust-root-manifest-incomplete",
         "manifest": manifest(files={})},
        {"id": "absent-bytes", "expect": "trust-root-manifest-absent-bytes",
         "manifest": manifest(files=absent)},
        {"id": "null-ruleset", "expect": "trust-root-ruleset-unpinned",
         "manifest": manifest(ruleset=None)},
        {"id": "version-rollback", "expect": "trust-root-version",
         "manifest": manifest(version=1)},
        {"id": "foreign-pin", "expect": "trust-root-manifest-foreign",
         "manifest": manifest(files=foreign)},
        {"id": "bad-main", "expect": "trust-root-main-unrecorded",
         "manifest": manifest(main_sha="unknown")},
        {"id": "no-timestamp", "expect": "trust-root-timestamp",
         "manifest": manifest(generated_at=None)},
    ]
    return {
        "fixture": "manifest-refusals",
        "derived_by": f"regenerated against the shipped four-check/{len(gate.PINNED)}-file surface",
        "note": (
            "Each case plants one defect in an otherwise complete manifest. "
            "validate_manifest is the structural contract; verify() adds the latch/tree "
            "checks no case here exercises. gatekeeper_sha256 is null because "
            "validate_manifest does not read it and the fixtures replay the validator only."
        ),
        "cases": cases,
        "source": "ops/trustgate/trustgate.py PINNED/SCHEMA",
    }


def code_for(gate, manifest: dict) -> str:
    try:
        gate.validate_manifest(manifest, Path("/dev/null"))
    except gate.Refusal as exc:
        return exc.code
    return "ok"


def main() -> int:
    gate = load_gate()
    doc = build(gate)
    # Prove every case reaches its expectation before writing anything.
    bad = [c["id"] for c in doc["cases"]
           if code_for(gate, c["manifest"]) != c["expect"]]
    if bad:
        print(f"refusing to write: {len(bad)} case(s) do not reproduce: {bad}")
        return 1
    OUT.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} — {len(doc['cases'])}/{len(doc['cases'])} cases agree "
          f"with the live validator over {len(gate.PINNED)} pinned files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
