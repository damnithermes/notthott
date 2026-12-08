#!/usr/bin/env python3
"""price_supply_gate.py — the named consumer of the price/supply capability.

TELEMETRY.md's rule: a field ships only when a named gate consumes it and a
finding is written from it. `wow_price_supply.py --json` prints one item's
cheapest listed unit price in the single current snapshot, the listing
sample behind it, the snapshot stamp and age, and the market scope; this
gate runs that document over the committed snapshot canary and asserts
EVERY field a player reads, so an unconsumed field cannot ship. CI runs it
from `testing/capability_gate.py` (its CONSUMING_GATES list), not from a
`ci.yml` step: `ci.yml` is pinned by `testing/trust_root.py`, and a pull
request cannot re-pin the root manifest a gate is measured against.

The findings it produces: `price-supply:<assertion>` — a cheapest price
drifting from the hand-checked canary, a listing count that drops the
sample behind a price, a scope or age field lost, series vocabulary a
single window cannot support, or a zero-listing item handed a price
instead of the named `zero_listings` refusal. `--self-test` plants two
defects (a corrupted cheapest price in the canary cache and a dropped
`listings` field) and requires the live assertions to go red, so a blinded
gate cannot pass. `--attack dropped-field` re-measures the second one
against the live document. The check is hermetic: it materialises the
committed canary through `ah_contract.py --fixture-db` and runs the reader
by subprocess, never importing a neighbour's `router/`.

    python3 testing/price_supply_gate.py
    python3 testing/price_supply_gate.py --self-test
    python3 testing/price_supply_gate.py --attack dropped-field

Exit 0 clean (or a self-test/attack that passed), 1 a finding, 2 usage/harness error.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "wow-auction" / "router" / "scripts" / "wow_price_supply.py"
CONTRACT = ROOT / "wow-auction" / "router" / "scripts" / "ah_contract.py"
CANARY_SETTINGS = ROOT / "testing" / "fixtures" / "auction-settings" / "settings-canary.json"
NOW = "2026-12-03T00:10:00Z"

# Every field the reader prints, held here independently of its BINDINGS.
DOC_FIELDS = ("ok", "schema", "item_id", "min_unit_copper", "min_unit",
              "listings", "units", "snapshot", "scope")
SNAPSHOT_FIELDS = ("retrieved_at", "retrieved_at_stamp", "age_seconds", "now",
                   "oldest_source", "market_key")
SCOPE_FIELDS = ("region", "faction", "ruleset", "house", "realm", "market_key")
BANNED = re.compile(r"\b(?:trend\w*|rising|stable|average)\b|\bsold\s+for\b",
                    re.IGNORECASE)


def _env():
    import os
    env = {k: v for k, v in os.environ.items() if not k.startswith("WOW_AUCTION_")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def materialise(tmp: Path) -> Path:
    db = tmp / "canary.db"
    done = subprocess.run([sys.executable, str(CONTRACT), "--fixture-db", str(db)],
                          cwd=str(ROOT), capture_output=True, text=True,
                          env=_env(), timeout=120)
    if done.returncode != 0:
        raise RuntimeError(f"ah_contract --fixture-db exited {done.returncode}: "
                           f"{(done.stdout + done.stderr).strip()[-240:]}")
    return db


def read_document(db: Path, item_id: int = 1000):
    cmd = [sys.executable, str(READER), str(item_id), "--json",
           "--settings", str(CANARY_SETTINGS), "--db", str(db), "--now", NOW]
    done = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                          env=_env(), timeout=120)
    return done.returncode, done.stdout, done.stderr


def evaluate(doc, raw: str, pinned: bool) -> list[str]:
    """Findings for one document. Empty list == the field is consumed and true."""
    findings: list[str] = []
    if doc.get("schema") != "wow-auction-price-supply/1":
        findings.append("price-supply:header-build: schema != wow-auction-price-supply/1")
    for field in DOC_FIELDS:
        if field not in doc:
            findings.append(f"price-supply:unlabelled: document dropped {field}")
            break
    snap = doc.get("snapshot") or {}
    for field in SNAPSHOT_FIELDS:
        if field not in snap:
            findings.append(f"price-supply:unlabelled: snapshot dropped {field}")
            break
    scope = doc.get("scope") or {}
    for field in SCOPE_FIELDS:
        if field not in scope:
            findings.append(f"price-supply:unlabelled: scope dropped {field}")
            break
    if BANNED.search(raw):
        m = BANNED.search(raw)
        findings.append(f"price-supply:series-language: output carries {m.group(0)!r}, "
                        "which a single window cannot support")
    if pinned:
        # Hand-checked from testing/fixtures/ah-contract/snapshot-canary.json:
        # item 1000 unit_price 300/400/500/600 over qty 1/1/9/9.
        want = {"min_unit_copper": 300, "listings": 4, "units": 20}
        for field, value in want.items():
            if doc.get(field) != value:
                findings.append(
                    f"price-supply:item-1000: {field} {doc.get(field)} != hand-checked {value}")
        if snap.get("retrieved_at") != "2026-12-03T00:00:00+00:00" \
                or snap.get("age_seconds") != 600:
            findings.append("price-supply:age: snapshot stamp/age drifted from the canary")
        want_scope = {"region": "us", "faction": "Horde", "ruleset": 2,
                      "house": 113, "realm": "CanaryRealm",
                      "market_key": "us:horde:2:113"}
        if scope != want_scope:
            findings.append(f"price-supply:scope: {scope} != hand-checked {want_scope}")
    else:
        # Structural only: every price must still travel with its sample,
        # its stamp and its scope, whatever the window is.
        if doc.get("ok") is True:
            if not (doc.get("listings") or 0) > 0:
                findings.append("price-supply:sample: a stated price has no listings behind it")
            if not snap.get("retrieved_at") or not scope.get("market_key"):
                findings.append("price-supply:provenance: price printed without stamp or scope")
    return findings


def evaluate_zero(rc: int, out: str, err: str) -> list[str]:
    findings: list[str] = []
    blob = out + err
    try:
        doc = json.loads(out) if out.strip() else {}
    except ValueError:
        doc = {}
    if rc != 3 or doc.get("refused") != "zero_listings" or doc.get("listings") != 0:
        findings.append("price-supply:zero-listings: an item absent from the window did "
                        "not refuse zero_listings with a zero count")
    if "min_unit_copper" in doc:
        findings.append("price-supply:zero-listings: a zero-listing item was handed a price")
    if "listings=0" not in blob:
        findings.append("price-supply:zero-listings: refusal does not state the zero count")
    if BANNED.search(blob):
        findings.append("price-supply:series-language: refusal carries series vocabulary")
    return findings


def run_pinned(db: Path):
    rc, out, _err = read_document(db)
    if rc != 0:
        raise RuntimeError(f"reader exited {rc} on the canary: {out[-240:]}")
    return json.loads(out), out


def self_test() -> int:
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = materialise(root)
        doc, raw = run_pinned(db)
        live = evaluate(doc, raw, pinned=True)
        assert not live, f"canary should be clean: {live}"
        checks += 1
        rc, out, err = read_document(db, 9999)
        assert not evaluate_zero(rc, out, err), "zero-listing refusal is not clean"
        checks += 1
        # Planted defect 1: corrupt the cheapest price in the canary cache.
        # The pinned item-1000 assertion must go red by name.
        bad = root / "corrupt.db"
        shutil.copyfile(db, bad)
        con = sqlite3.connect(str(bad))
        con.execute("UPDATE ah_listings SET unit_price = 999999 WHERE item_id = 1000")
        con.commit()
        con.close()
        bdoc, braw = run_pinned(bad)
        plated = evaluate(bdoc, braw, pinned=True)
        assert any("item-1000" in f and "min_unit_copper" in f for f in plated), \
            f"planted defect went red for the wrong reason: {plated}"
        checks += 1
    # Planted defect 2: a document loses a consumed field. The field-presence
    # assertion must go red by name, not silently pass a blinded document.
    with tempfile.TemporaryDirectory() as tmp:
        db = materialise(Path(tmp))
        doc, raw = run_pinned(db)
    doc.pop("listings", None)
    blind = evaluate(doc, raw, pinned=False)
    assert any("listings" in f for f in blind), \
        f"a dropped listings field passed the gate (blinded gate): {blind}"
    checks += 1
    print(f"price_supply_gate --self-test: {checks} checks passed; "
          "2 planted defects died (corrupted cheapest price, dropped listings named)")
    return 0


def attack(kind: str) -> int:
    if kind != "dropped-field":
        print(f"unknown attack: {kind}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        doc, raw = run_pinned(materialise(Path(tmp)))
    doc.pop("listings", None)
    findings = evaluate(doc, raw, pinned=False)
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
    ap.add_argument("--attack", help="plant a defect and show the finding (dropped-field)")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.attack:
        return attack(args.attack)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            db = materialise(Path(tmp))
            doc, raw = run_pinned(db)
            rc, out, err = read_document(db, 9999)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"price_supply_gate: harness error: {exc}", file=sys.stderr)
        return 2
    findings = evaluate(doc, raw, pinned=True) + evaluate_zero(rc, out, err)
    for f in findings:
        print(f, file=sys.stderr)
    if findings:
        print(f"price_supply_gate: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print(f"price_supply_gate: PASS — consumed item 1000 ({doc['min_unit_copper']}c behind "
          f"{doc['listings']} listings, {doc['units']} units) and the zero-listings "
          "refusal; ages from meta.retrieved_at")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
