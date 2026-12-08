#!/usr/bin/env python3
"""item_repair_cost_gate.py — the named consumer of the item-repair-cost capability.

TELEMETRY.md's rule: a field ships only when a named gate consumes it and a
finding is written from it. `wow-auction/router/scripts/item_repair_cost.py
--json` prints, for each pinned item, the vendor's full-repair bill in copper
with every input named (cost field, cost, max durability, quality multiplier)
and a provenance header. This gate runs that document and asserts EVERY field a
player reads, so an unconsumed field cannot ship. CI runs it from
`testing/capability_gate.py` (its CONSUMING_GATES list), not from a `ci.yml`
step: `ci.yml` is pinned by `testing/trust_root.py`, and a pull request cannot
re-pin the root manifest a gate is measured against.

The findings it produces: `item-repair-cost:<assertion>` — a copper figure that
drifts from the hand-checked bill, an input field dropped from a row, a header
without a source and an age, a refused item handed a fabricated bill, or a
priced item whose bill does not equal floor(cost * max_durability *
quality_multiplier). `--self-test` plants three defects (a corrupted cost in a
temporary pricing table, a dropped input field, an invented bill on a refused
item) and requires the live assertions to go red by name, so a blinded gate
cannot pass. `--attack dropped-field` re-measures the second one against the
live document. The check is hermetic: it runs the reader by subprocess over the
committed pricing table, never imports a neighbour's `router/`.

    python3 testing/item_repair_cost_gate.py
    python3 testing/item_repair_cost_gate.py --self-test
    python3 testing/item_repair_cost_gate.py --attack dropped-field

Exit 0 clean (or a self-test/attack that passed), 1 a finding, 2 usage/harness error.
"""
from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "wow-auction" / "router" / "scripts" / "item_repair_cost.py"
CASES = ROOT / "testing" / "fixtures" / "item-repair-cost" / "cases.json"
EXPECTED = ROOT / "testing" / "fixtures" / "item-repair-cost" / "expected.json"

# Every field the reader prints travels beside the field it came from. This is
# the consuming contract, held here independently of the reader's BINDINGS.
ROW_FIELDS = ("item_id", "name", "max_durability", "cost_field", "cost",
              "quality_multiplier", "copper", "copper_text", "status")
REFUSED_FIELDS = ("item_id", "name", "status", "reason")
HEADER_FIELDS = ("source", "build", "generated_at", "content_checked_at", "bindings")
SCHEMA = "item-repair-cost/1"


def read_document(cases=CASES, item=None):
    cmd = [sys.executable, str(READER), "--json", "--cases", str(cases)]
    if item is not None:
        cmd += ["--item", str(item)]
    done = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                          timeout=120)
    return done.returncode, done.stdout, done.stderr


def evaluate(doc, raw, pinned=True):
    """Findings for one document. Empty list == the field is consumed and true."""
    findings = []
    if doc.get("schema") != SCHEMA:
        findings.append("item-repair-cost:header-build: schema != item-repair-cost/1")
    header = doc.get("header") or {}
    for field in HEADER_FIELDS:
        if field not in header:
            findings.append(f"item-repair-cost:unlabelled: header dropped {field}")
            break
    if not header.get("source") or not header.get("content_checked_at"):
        findings.append("item-repair-cost:provenance: header names no source and age")

    rows = doc.get("rows")
    if not isinstance(rows, list) or not rows:
        findings.append("item-repair-cost:no-rows: document carries no item rows")
        return findings
    for row in rows:
        if row.get("status") == "refused":
            for field in REFUSED_FIELDS:
                if field not in row:
                    findings.append(f"item-repair-cost:unlabelled: refused row dropped {field}")
                    break
            if "copper" in row or not row.get("reason"):
                findings.append("item-repair-cost:fabricated: a refused item carries a bill or no reason")
            continue
        for field in ROW_FIELDS:
            if field not in row:
                findings.append(f"item-repair-cost:unlabelled: priced row dropped {field}")
                break
        if row.get("status") != "priced":
            findings.append("item-repair-cost:status: a priced row is not labelled priced")
        # Independent recomputation from the named inputs, never the reader's own value.
        try:
            want = int(Fraction(str(row["cost"])) * int(row["max_durability"])
                       * Fraction(str(row["quality_multiplier"])))
        except (KeyError, ValueError, ZeroDivisionError):
            findings.append("item-repair-cost:uncomputable: a row's inputs cannot be recomputed")
            continue
        if row.get("copper") != want:
            findings.append(f"item-repair-cost:copper: item {row.get('item_id')} "
                            f"printed {row.get('copper')} but its inputs give {want}")
        if not row.get("cost_field") or not row.get("copper_text"):
            findings.append(f"item-repair-cost:unlabelled: item {row.get('item_id')} "
                            "lost its cost field or copper text")

    if pinned:
        exp = json.loads(EXPECTED.read_text(encoding="utf-8"))
        by_id = {r["item_id"]: r for r in rows}
        for case in exp["cases"]:
            row = by_id.get(int(case["item_id"]))
            if row is None:
                findings.append(f"item-repair-cost:missing: item {case['item_id']} absent")
                continue
            if case.get("refused"):
                if row.get("status") != "refused" or case["refused"] not in str(row.get("reason", "")):
                    findings.append(f"item-repair-cost:refusal: item {case['item_id']} lost its named refusal")
            elif row.get("copper") != case["expected_copper"]:
                findings.append(f"item-repair-cost:hand-check: item {case['item_id']} "
                                f"{row.get('copper')} != {case['expected_copper']}")
    return findings


def run_clean():
    rc, out, err = read_document()
    if rc != 0:
        raise RuntimeError(f"reader exited {rc}: {(out + err).strip()[-240:]}")
    return json.loads(out), out


def _planted_cases(mutate):
    doc = json.loads(CASES.read_text(encoding="utf-8"))
    mutate(doc)
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False,
                                      encoding="utf-8")
    json.dump(doc, tmp)
    tmp.close()
    return Path(tmp.name)


def self_test():
    checks = 0
    doc, raw = run_clean()
    live = evaluate(doc, raw, pinned=True)
    assert not live, f"clean document should be green: {live}"
    checks += 1

    # Defect 1: a corrupted cost in the pricing table must move a copper hand-check.
    def corrupt(d):
        for c in d["cases"]:
            if int(c["item_id"]) == 868:
                c["cost"] = c["cost"] + 100
    bad = _planted_cases(corrupt)
    rc, out, _ = read_document(cases=bad)
    assert rc == 0
    plated = evaluate(json.loads(out), out, pinned=True)
    assert any("hand-check" in f or "copper" in f for f in plated), \
        f"corrupted cost did not turn an assertion red: {plated}"
    bad.unlink()
    checks += 1

    # Defect 2: a row stripped of an input field must be named as unlabelled.
    dropped = copy.deepcopy(doc)
    del dropped["rows"][0]["max_durability"]
    plated = evaluate(dropped, json.dumps(dropped), pinned=True)
    assert any("unlabelled" in f for f in plated), \
        f"a dropped field did not turn an assertion red: {plated}"
    checks += 1

    # Defect 3: a refused item handed a bill must be named as fabricated.
    fabricated = copy.deepcopy(doc)
    for r in fabricated["rows"]:
        if r.get("status") == "refused":
            r["copper"] = 12345
            break
    plated = evaluate(fabricated, json.dumps(fabricated), pinned=True)
    assert any("fabricated" in f for f in plated), \
        f"an invented bill did not turn an assertion red: {plated}"
    checks += 1

    # An unknown item refuses by name, never a fabricated zero-bill page.
    rc, out, _ = read_document(item=987654321)
    assert rc == 1 and "item_not_priced" in out, "unknown item was not refused"
    checks += 1

    print(f"item_repair_cost_gate --self-test: {checks} checks passed; "
          "corrupted cost, dropped field, invented bill and unknown item all named")
    return 0


def attack_dropped_field():
    doc, raw = run_clean()
    dropped = copy.deepcopy(doc)
    del dropped["rows"][0]["cost_field"]
    plated = evaluate(dropped, raw, pinned=True)
    assert any("unlabelled" in f for f in plated), "attack did not bite"
    print("item_repair_cost_gate --attack dropped-field: planted defect caught "
          f"({sum('unlabelled' in f for f in plated)} unlabelled finding)")
    return 0


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--attack", choices=["dropped-field"])
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.attack == "dropped-field":
        return attack_dropped_field()
    try:
        doc, raw = run_clean()
        findings = evaluate(doc, raw, pinned=True)
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"item_repair_cost_gate: harness error: {exc}", file=sys.stderr)
        return 2
    if findings:
        for f in findings:
            print(f"item_repair_cost_gate: {f}", file=sys.stderr)
        return 1
    priced = sum(1 for r in doc["rows"] if r["status"] == "priced")
    print(f"item_repair_cost_gate: PASS — consumed {priced} priced item(s) "
          f"and {len(doc['rows']) - priced} named refusal(s); every field and "
          "every copper figure matches its named inputs and the hand-check")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
