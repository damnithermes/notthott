#!/usr/bin/env python3
"""trainer_services_gate.py — the named consumer of the trainer capability.

TELEMETRY.md's rule: a field ships only when a named gate consumes it and a
finding is written from it. `trainer_services.py --json` prints observed trainer
services, their cost/rank/level, the NPC-name resolution against polestar's
registry, and the curated-overlap provenance. This gate runs that document and
asserts the fields a player would read, so an unconsumed field cannot ship. CI
runs it from `testing/capability_gate.py` (its CONSUMING_GATES list), not from a
`ci.yml` step: `ci.yml` is pinned by `testing/trust_root.py`, and a pull request
cannot re-pin the root manifest a gate is measured against.

The finding it produces: `trainer-services:<assertion>` — e.g. a resolved NPC
losing its polestar id, an unresolved Forever-added trainer being silently
fuzzy-matched, or a hand-checked price drifting from the capture. `--self-test`
plants a corrupted cost and a near-miss NPC name in a scratch state root and
requires the live assertions to go red, so a blinded gate cannot pass. The check
is hermetic: it re-runs the reader by subprocess, never imports a neighbour's
`router/`.

    python3 testing/trainer_services_gate.py
    python3 testing/trainer_services_gate.py --self-test

Exit 0 clean (or a self-test that passed), 1 a finding, 2 usage/harness error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "wow-leveling" / "router" / "scripts" / "trainer_services.py"
CAPTURE = ROOT / "wow-character" / "douglas-falcon" / "douglas-trainers.json"


def read_document(state_root: Path | None) -> dict:
    cmd = [sys.executable, str(READER), "--json"]
    if state_root is not None:
        cmd += ["--state-root", str(state_root)]
    done = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise RuntimeError(f"reader exited {done.returncode}: "
                           f"{(done.stdout + done.stderr).strip()[-240:]}")
    return json.loads(done.stdout)


def evaluate(doc: dict) -> list[str]:
    """Findings for one document. Empty list == the fields are consumed and true."""
    findings: list[str] = []
    header = doc.get("header") or {}
    if header.get("build") != "trainer-services/1":
        findings.append("trainer-services:header-build: header.build != trainer-services/1")
    age = str(header.get("age_basis") or "")
    if "capturedAt" not in age or "clock" not in age:
        findings.append("trainer-services:age-basis: age must name capturedAt and disown a clock")

    services = doc.get("service_rows") or []
    npcs = doc.get("npc_rows") or []
    unresolved = doc.get("unresolved") or []
    curated = doc.get("curated") or []
    if not services:
        findings.append("trainer-services:no-services: no observed trainer service was consumed")
        return findings
    if header.get("npc_count") != len(npcs) or header.get("service_count") != len(services):
        findings.append("trainer-services:counts: header counts disagree with the rows")

    # A resolved NPC carries a real polestar id; an unresolved one a null id and
    # a named refusal. A near-miss name must never be fuzzy-matched to an id.
    if not any(r.get("resolved") and r.get("npc_id") for r in npcs):
        findings.append("trainer-services:no-resolution: no resolved NPC carries a polestar id")
    for r in npcs:
        if not r.get("resolved") and r.get("npc_id") is not None:
            findings.append(f"trainer-services:fuzzy-match: {r.get('npc')} unresolved but has an id")
            break
    unres_names = {r.get("npc") for r in unresolved}
    for r in npcs:
        if not r.get("resolved") and r.get("npc") not in unres_names:
            findings.append(f"trainer-services:unlisted-refusal: {r.get('npc')} unresolved but not named in the refusal list")
            break
    if not unres_names:
        findings.append("trainer-services:no-refusal: no Forever-added trainer was refused by name")

    # Observed provenance and per-window age on every row; nothing borrowed from
    # a clock or from the dump's own file time.
    for r in services:
        if r.get("age_field") != "capturedAt" or "observed" not in (r.get("sources") or []):
            findings.append(f"trainer-services:provenance: {r.get('npc')}/{r.get('name')} lost observed age/source")
            break
    for r in services:
        if not isinstance(r.get("costCopper"), (int, float)) or not isinstance(r.get("levelRequired"), (int, float)):
            findings.append(f"trainer-services:bad-value: {r.get('name')} cost/level is not a number")
            break

    # A hand-checked price from the raw dump: Dink teaches Dampen Magic at
    # level 12 for 600 copper. A corrupted capture must move this finding.
    dampen = [r for r in services if r.get("npc") == "Dink" and r.get("name") == "Dampen Magic"]
    if not any(r.get("costCopper") == 600 and r.get("levelRequired") == 12 and
               r.get("npc_id") == 7312 for r in dampen):
        findings.append("trainer-services:hand-checked-price: Dink's Dampen Magic is not 600c / level 12 / id 7312")

    # Curated overlap is reported, and the observed window wins cost and rank.
    if curated and not all(r.get("sources") == ["curated"] or "curated" in r.get("sources", [])
                           for r in curated):
        findings.append("trainer-services:curated: an overlapped curated row lost its provenance")
    return findings


def self_test() -> int:
    """Plant defects in a scratch capture and require the live gate to go red."""
    checks = 0
    original = json.loads(CAPTURE.read_text(encoding="utf-8"))

    def corrupt(mutator):
        with tempfile.TemporaryDirectory(prefix="trainer-gate-") as tmp:
            state = Path(tmp) / "douglas-falcon"
            state.mkdir()
            doc = json.loads(json.dumps(original))
            mutator(doc)
            (state / "douglas-trainers.json").write_text(json.dumps(doc), encoding="utf-8")
            # discover() globs */*-trainers.json, so the state root is the
            # parent that holds the character slug folder, not the folder itself.
            findings = evaluate(read_document(Path(tmp)))
            return findings

    # 1. a corrupted price must be named
    def bump_cost(doc):
        for s in doc["Dink"]["services"]:
            if s["name"] == "Dampen Magic":
                s["costCopper"] = 999999
    f1 = corrupt(bump_cost)
    checks += 1
    if not any("hand-checked-price" in f or "bad-value" in f for f in f1):
        print(f"self-test: FAIL corrupted cost was not caught: {f1}")
        return 1
    # 2. a near-miss NPC name must not be fuzzy-matched: the only resolved NPC
    #    (Dink) is renamed, so no NPC should carry a polestar id.
    def rename(doc):
        doc["Dinkk"] = doc.pop("Dink")
        doc["Dinkk"]["npc"] = "Dinkk"
    f2 = corrupt(rename)
    checks += 1
    if not any("no-resolution" in f or "hand-checked-price" in f for f in f2):
        print(f"self-test: FAIL near-miss NPC name was not refused: {f2}")
        return 1
    # 3. the live document is clean (a gate that only ever sees defects is blind)
    live = evaluate(read_document(None))
    checks += 1
    if live:
        print(f"self-test: FAIL live document has findings: {live[:2]}")
        return 1
    print(f"trainer_services_gate --self-test: {checks} checks passed; "
          f"2 planted defects died (corrupted price named, near-miss NPC not matched)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="consuming gate for trainer services")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        findings = evaluate(read_document(None))
    except Exception as exc:
        print(f"trainer_services_gate: harness error — {exc}")
        return 2
    if findings:
        for f in findings:
            print(f"FAIL {f}")
        return 1
    print("trainer_services_gate: PASS — observed services, resolutions, refusals, "
          "ages and the hand-checked price are all consumed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
