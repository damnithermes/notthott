#!/usr/bin/env python3
"""repair_cost_gate.py — the named consumer of the repair-cost capability.

TELEMETRY.md's rule: a field ships only when a named gate consumes it and a
finding is written from it. `repair_cost.py --json` prints each vendor window's
repair bill and where to repair; this gate runs that document and asserts
EVERY field a player reads, so an unconsumed field cannot ship. CI runs it from
`testing/capability_gate.py` (its CONSUMING_GATES list), not from a `ci.yml`
step: `ci.yml` is pinned by `testing/trust_root.py`, and a pull request cannot
re-pin the root manifest a gate is measured against.

The finding it produces: `repair-cost:<assertion>` — e.g. a zero bill read as
"free" instead of "no damage at capture", a real bill drifting from the
hand-checked capture, a cannot-repair vendor handed an invented bill, or a row
dropping any of its nine fields. `--self-test` plants two defects (a corrupted
bill and a dropped field) and requires the live assertions to go red, so a
blinded gate cannot pass. `--attack dropped-field` re-measures the second one
against the live capture. The check is hermetic: it re-runs the reader by
subprocess, never imports a neighbour's `router/`.

    python3 testing/repair_cost_gate.py
    python3 testing/repair_cost_gate.py --self-test
    python3 testing/repair_cost_gate.py --attack dropped-field

Exit 0 clean (or a self-test/attack that passed), 1 a finding, 2 usage/harness error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "wow-auction" / "router" / "scripts" / "repair_cost.py"
CAPTURE = ROOT / "wow-character" / "douglas-falcon" / "douglas-vendors.json"

# Every field the reader prints travels beside the field it came from. This is
# the consuming contract, held here independently of the reader's BINDINGS.
ROW_FIELDS = ("dataset", "npc", "canRepair", "repairCostCopper", "repair_status",
              "itemCount", "observed_at", "dumped_at", "age_field")


def read_document(state_root: Path | None) -> dict:
    cmd = [sys.executable, str(READER), "--json"]
    if state_root is not None:
        cmd += ["--state-root", str(state_root)]
    done = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                          timeout=120)
    if done.returncode != 0:
        raise RuntimeError(f"reader exited {done.returncode}: "
                           f"{(done.stdout + done.stderr).strip()[-240:]}")
    return json.loads(done.stdout)


def evaluate(doc: dict, pinned: bool) -> list[str]:
    """Findings for one document. Empty list == the field is consumed and true."""
    findings: list[str] = []
    header = doc.get("header") or {}
    if header.get("build") != "wow-repair-cost/1":
        findings.append("repair-cost:header-build: header.build != wow-repair-cost/1")
    age = str(header.get("age_basis") or "")
    if "capturedAt" not in age or "clock" not in age:
        findings.append("repair-cost:age-basis: age must name capturedAt and disown a clock")
    if not str(header.get("dumped_at") or ""):
        findings.append("repair-cost:two-ages: header does not label the block's dumpedAt apart")
    rows = doc.get("repair_rows") or []
    # A zero bill is "no damage at capture", never "free".
    if not any(r.get("repair_status") == "no-damage-at-capture"
               and r.get("repairCostCopper") == 0 for r in rows):
        findings.append("repair-cost:no-damage: no zero bill is rendered as no damage at capture")
    if not any(r.get("repair_status") == "bill-due" and (r.get("repairCostCopper") or 0) > 0
               for r in rows):
        findings.append("repair-cost:no-bill: no repair-capable vendor carries a real bill")
    if not any(r.get("repair_status") == "cannot-repair"
               and r.get("repairCostCopper") is None for r in rows):
        findings.append("repair-cost:invented-bill: no cannot-repair vendor is shown without an invented bill")
    for r in rows:
        if r.get("age_field") != "capturedAt":
            findings.append(f"repair-cost:age-field: {r.get('npc')} age is not from capturedAt")
            break
    # Every printed value travels beside the field it came from. A row that
    # loses any of its nine fields is a finding, not a number the site draws.
    for r in rows:
        missing = [f for f in ROW_FIELDS if f not in r]
        if missing:
            findings.append(f"repair-cost:unlabelled: {r.get('npc')} dropped {','.join(missing)}")
            break
    if pinned:
        counts = header.get("counts") or {}
        want = {"vendors": 10, "repairable": 5, "bill_due": 3, "no_damage": 2,
                "cannot_repair": 5, "no_bill": 0, "total_bill_copper": 11933}
        if counts != want:
            findings.append(f"repair-cost:counts: {counts} != hand-checked {want}")
        by_npc = {r.get("npc"): r for r in rows}
        checks = (
            ("Krinkle Goodsteel", 1830, "bill-due"),
            ("Mylini Frostmoon", 35, "bill-due"),
            ("Nixxrak", 10068, "bill-due"),
            ("Gibbert", 0, "no-damage-at-capture"),
            ("Mangorn Flinthammer", 0, "no-damage-at-capture"),
        )
        for npc, bill, status in checks:
            row = by_npc.get(npc)
            if not row or row.get("repairCostCopper") != bill \
                    or row.get("repair_status") != status:
                findings.append(f"repair-cost:{npc.replace(' ', '-')}: "
                                f"bill {bill}c / {status} drifted from the raw Lua")
        # The KB-absent vendor proves the capture reports stock identity the
        # static catalog cannot; it is repair-absent here, with no invented bill.
        z = by_npc.get("Zippie Fizzbolt")
        if not z or z.get("canRepair") is not False or z.get("repairCostCopper") is not None:
            findings.append("repair-cost:zippie: KB-absent vendor lost or given a bill")
    return findings


def self_test() -> int:
    checks = 0
    live = evaluate(read_document(None), pinned=True)
    assert not live, f"live capture should be clean: {live}"
    checks += 1
    # Plant the defect the gate exists to catch: corrupt one real bill in a
    # scratch state root. The pinned Krinkle assertion must go red.
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "wow-character"
        dest = state / "douglas-falcon" / "douglas-vendors.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        doc = json.loads(CAPTURE.read_text(encoding="utf-8"))
        for entry in doc["vendors"]:
            if entry["npc"] == "Krinkle Goodsteel":
                entry["repairCostCopper"] = 999999
        dest.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        plated = evaluate(read_document(state), pinned=True)
        assert plated, "a corrupted capture passed the pinned check (blinded gate)"
        assert any("Krinkle-Goodsteel" in f for f in plated), \
            f"planted defect went red for the wrong reason: {plated}"
        checks += 1
    # Second planted defect: a row loses a consumed field. The field-presence
    # assertion must go red by name, not silently pass a blinded row.
    dropped = read_document(None)
    for r in dropped.get("repair_rows") or []:
        r.pop("itemCount", None)
    blind = evaluate(dropped, pinned=False)
    assert any("itemCount" in f for f in blind), \
        f"a dropped itemCount field passed the gate (blinded gate): {blind}"
    checks += 1
    print(f"repair_cost_gate --self-test: {checks} checks passed; "
          f"2 planted defects died (corrupted Krinkle bill, dropped itemCount named)")
    return 0


def attack(kind: str) -> int:
    """Plant a defect in the live document and report what the gate consumes."""
    if kind != "dropped-field":
        print(f"unknown attack: {kind}", file=sys.stderr)
        return 2
    doc = read_document(None)
    for r in doc.get("repair_rows") or []:
        r.pop("itemCount", None)
    findings = evaluate(doc, pinned=False)
    for f in findings:
        print(f)
    if not findings:
        print("attack: BLIND - the gate produced no finding for the dropped field")
        return 1
    print(f"attack: refused - {len(findings)} finding(s) named")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "gate")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--state-root", help="override the capture root (used by --self-test)")
    ap.add_argument("--attack", help="plant a defect and show the finding (dropped-field)")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.attack:
        return attack(args.attack)
    try:
        doc = read_document(Path(args.state_root) if args.state_root else None)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"repair_cost_gate: harness error: {exc}", file=sys.stderr)
        return 2
    findings = evaluate(doc, pinned=True)
    for f in findings:
        print(f, file=sys.stderr)
    if findings:
        print(f"repair_cost_gate: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    c = doc["header"]["counts"]
    print(f"repair_cost_gate: PASS — consumed {c['vendors']} vendor window(s) "
          f"({c['repairable']} repair-capable, {c['bill_due']} with a bill, "
          f"{c['no_damage']} with no damage at capture); ages from capturedAt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
