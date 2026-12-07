#!/usr/bin/env python3
"""price_history_gate.py — the named consumer of the price-history capability.

TELEMETRY.md's rule: a field ships only when a named gate consumes it and a
finding is written from it. `ah_history.py --json` prints the price series and
own-sale outcomes; this gate runs that document and asserts EVERY field a
player reads, so an unconsumed field cannot ship. CI runs it from
`testing/capability_gate.py` (its CONSUMING_GATES list), not from a `ci.yml`
step: `ci.yml` is pinned by `testing/trust_root.py`, and a pull request cannot
re-pin the root manifest a gate is measured against.

The finding it produces: `price-history:<assertion>` — e.g. the observed series
for item 4601 drifting from the hand-checked capture, an own-sale outcome
losing its `sold` flag, or a row dropping `listings`, `quantity`, `source` or a
timestamp. `--self-test` plants two defects (a corrupted price and a dropped
field) and requires the live assertions to go red, so a blinded gate cannot
pass. `--attack dropped-field` re-measures the second one against the live
capture. The check is hermetic: it re-runs the reader by subprocess, never
imports a neighbour's `router/`.

    python3 testing/price_history_gate.py
    python3 testing/price_history_gate.py --self-test
    python3 testing/price_history_gate.py --attack dropped-field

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
READER = ROOT / "wow-auction" / "router" / "scripts" / "ah_history.py"
CAPTURE = ROOT / "wow-character" / "douglas-falcon" / "douglas-auctions.json"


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
    if header.get("build") != "wow-auction-price-history/1":
        findings.append("price-history:header-build: header.build != wow-auction-price-history/1")
    age = str(header.get("age_basis") or "")
    if "capturedAt" not in age or "clock" not in age:
        findings.append("price-history:age-basis: age must name capturedAt and disown a clock")
    prices = doc.get("price_rows") or []
    outcomes = doc.get("outcome_rows") or []
    if not any(len(r.get("seen") or []) > 1 and r.get("window_seconds", 0) > 0
               for r in prices):
        findings.append("price-history:no-series: no price row carries a measured observation series")
    if not any(r.get("sold") is True for r in outcomes):
        findings.append("price-history:no-sale: no own-sale outcome carries sold=true")
    for r in prices:
        if r.get("age_field") != "capturedAt":
            findings.append(f"price-history:age-field: item {r.get('item_id')} age is not from capturedAt")
            break
    # Every printed value travels beside the field it came from, so the reader
    # must name the raw fields on the row, not just a formatted number.
    for r in prices:
        if "minBuyout_copper" not in r or "seen" not in r:
            findings.append("price-history:unlabelled: a price row dropped minBuyout_copper/seen")
            break
    # Every field the reader prints must be consumed (TELEMETRY.md). A row that
    # loses listings/quantity/source or a timestamp is a finding, not a number
    # the site happens to draw.
    PRICE_FIELDS = ("listings", "quantity", "source", "observed_at",
                    "first_seen_at", "last_seen_at")
    for r in prices:
        missing = [f for f in PRICE_FIELDS if f not in r]
        if missing:
            findings.append(f"price-history:unlabelled: item {r.get('item_id')} dropped {','.join(missing)}")
            break
    OUTCOME_FIELDS = ("count", "timeLeftSeconds")
    for r in outcomes:
        missing = [f for f in OUTCOME_FIELDS if f not in r]
        if missing:
            findings.append(f"price-history:unlabelled: own-sale {r.get('item_id')} dropped {','.join(missing)}")
            break
    if pinned:
        counts = header.get("counts") or {}
        want = {"price_items": 400, "owned_rows": 11, "sold": 6, "multi_seen": 16}
        if counts != want:
            findings.append(f"price-history:counts: {counts} != hand-checked {want}")
        by_id = {r.get("item_id"): r for r in prices}
        row = by_id.get(4601)
        if not row or row.get("minBuyout_copper") != 114 or row.get("window_seconds") != 7074 \
                or [s.get("minBuyout") for s in row.get("seen")] != [115, 114]:
            findings.append("price-history:item-4601: observed series 115 -> 114 over 7074s drifted")
        oby = {r.get("item_id"): r for r in outcomes}
        sale = oby.get(7067)
        if not sale or sale.get("sold") is not True or sale.get("buyout_copper") != 3299:
            findings.append("price-history:item-7067: own-sale outcome sold=true buyout 3299c drifted")
    return findings


def self_test() -> int:
    checks = 0
    live = evaluate(read_document(None), pinned=True)
    assert not live, f"live capture should be clean: {live}"
    checks += 1
    # Plant the defect the gate exists to catch: corrupt one observed price in a
    # scratch state root. The pinned assertion on item 4601 must go red.
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "wow-character"
        dest = state / "douglas-falcon" / "douglas-auctions.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        doc = json.loads(CAPTURE.read_text(encoding="utf-8"))
        doc["prices"]["Soft Banana Bread"]["minBuyout"] = 999999
        dest.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        plated = evaluate(read_document(state), pinned=True)
        assert plated, "a corrupted capture passed the pinned check (blinded gate)"
        assert any("item-4601" in f for f in plated), \
            f"planted defect went red for the wrong reason: {plated}"
        checks += 1
    # Second planted defect: a row loses a consumed field. The field-presence
    # assertion must go red by name, not silently pass a blinded row.
    dropped = read_document(None)
    for r in dropped.get("price_rows") or []:
        r.pop("listings", None)
    blind = evaluate(dropped, pinned=False)
    assert any("listings" in f for f in blind), \
        f"a dropped listings field passed the gate (blinded gate): {blind}"
    checks += 1
    print(f"price_history_gate --self-test: {checks} checks passed; "
          f"2 planted defects died (corrupted item 4601, dropped listings named)")
    return 0


def attack(kind: str) -> int:
    """Plant a defect in the live document and report what the gate consumes."""
    if kind != "dropped-field":
        print(f"unknown attack: {kind}", file=sys.stderr)
        return 2
    doc = read_document(None)
    for r in doc.get("price_rows") or []:
        r.pop("listings", None)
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
        print(f"price_history_gate: harness error: {exc}", file=sys.stderr)
        return 2
    findings = evaluate(doc, pinned=True)
    for f in findings:
        print(f, file=sys.stderr)
    if findings:
        print(f"price_history_gate: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    c = doc["header"]["counts"]
    print(f"price_history_gate: PASS — consumed {c['price_items']} price row(s) "
          f"({c['multi_seen']} with a series) and {c['owned_rows']} own-sale outcome(s) "
          f"({c['sold']} sold); ages from capturedAt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
