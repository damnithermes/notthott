#!/usr/bin/env python3
"""reputation_standing_gate.py — the named consumer of the faction-standing capability.

TELEMETRY.md's rule: a field ships only when a named gate consumes it and a
finding is written from it. `reputation_standing.py --json` prints every
(character, faction) standing, the tiers and the derived distances; this gate
runs that document and asserts EVERY field a player reads, so an unconsumed
field cannot ship. CI runs it from `testing/capability_gate.py` (its
CONSUMING_GATES list), not from a `ci.yml` step: `ci.yml` is pinned by
`testing/trust_root.py`, and a pull request cannot re-pin the root manifest a
gate is measured against.

The finding it produces: `reputation:<assertion>` — an invented age, a row
dropping any of its ten fields, a derived value that disagrees with
ceiling/value/floor, a value outside its tier bounds, a fabricated standing on
an unobserved faction, unsorted rows, or a pinned count drifting from the five
committed captures. `--self-test` plants defects in a hand-constructed
document (never borrowing a row that happens to exist in the live data) and
requires the live assertions to go red, so a blinded gate cannot pass. The
check is hermetic: it re-runs the reader by subprocess, never imports a
neighbour's `router/`.

    python3 testing/reputation_standing_gate.py
    python3 testing/reputation_standing_gate.py --self-test
    python3 testing/reputation_standing_gate.py --attack dropped-field

Exit 0 clean (or a self-test/attack that passed), 1 a finding, 2 usage/harness error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "wow-leveling" / "router" / "scripts" / "reputation_standing.py"

# Every field the reader prints travels beside the field it came from. This is
# the consuming contract, held here independently of the reader's declaration.
ROW_FIELDS = ("dataset", "faction", "standing", "value", "ceiling", "floor",
              "to_next", "into_tier", "tier_span", "observed")
NUMERIC_FIELDS = ("value", "ceiling", "floor", "to_next", "into_tier", "tier_span")
UNOBSERVED = "not observed on this dump"

# Pinned against the five committed <given>-reputations.json captures,
# hand-read 2026-12-07, re-read 2026-12-10 after live play moved Argent Dawn
# to Friendly, Stormwind to 20048, and surfaced the Barkskin Burrow faction
# (see the fixture's own provenance line).
PINNED_COUNTS = {
    "captures": 5, "faction_union": 25, "rows": 125,
    "observed": 38, "unobserved": 87, "negative_value": 3,
    "at_tier_ceiling": 0,
}
PINNED_UNION = [
    "Argent Dawn", "Azeroth Commerce Authority", "Barkskin Burrow", "Bloodsail Buccaneers",
    "Booty Bay", "Brotherhood of the Horse", "Cenarion Circle",
    "Darkmoon Faire", "Darkspear Trolls", "Darnassus", "Everlook",
    "Gadgetzan", "Gnomeregan Exiles", "High Order", "Ironforge",
    "Kirin Tor", "Nightclaw Druids", "Orgrimmar", "Powderfuse", "Ratchet",
    "Stormwind", "Thorium Brotherhood", "Thunder Bluff", "Timbermaw Hold",
    "Undercity",
]
PINNED_STANDINGS = ["Friendly", "Hated", "Honored", "Neutral", "Unfriendly"]
PINNED_BY_STANDING = {"Friendly": 20, "Hated": 1, "Honored": 2,
                      "Neutral": 13, "Unfriendly": 2}
PINNED_DERIVATIONS = {
    "to_next": "ceiling - value (points until the next standing tier)",
    "into_tier": "value - floor (points into the current tier)",
    "tier_span": "ceiling - floor (the tier's width)",
}


def _row(ds, faction, standing, value, ceiling, floor):
    return {"dataset": ds, "faction": faction, "standing": standing,
            "value": value, "ceiling": ceiling, "floor": floor,
            "to_next": ceiling - value, "into_tier": value - floor,
            "tier_span": ceiling - floor, "observed": True}


def _unobserved(ds, faction):
    return {"dataset": ds, "faction": faction, "standing": UNOBSERVED,
            "value": None, "ceiling": None, "floor": None,
            "to_next": None, "into_tier": None, "tier_span": None,
            "observed": False}


# Rows read by hand from the raw captures: two negative tiers, an Honored
# city, a zero value, an unobserved faction and a second character's Stormwind.
SPOT_CHECKS = (
    _row("douglas-falcon", "Argent Dawn", "Friendly", 3140, 9000, 3000),
    _row("douglas-falcon", "Bloodsail Buccaneers", "Hated", -7250, -6000, -42000),
    _row("douglas-falcon", "Stormwind", "Honored", 20048, 21000, 9000),
    _row("douglas-falcon", "Timbermaw Hold", "Unfriendly", -2670, 0, -3000),
    _unobserved("douglas-falcon", "Darkspear Trolls"),
    _row("money-bananastand", "Nightclaw Druids", "Neutral", 0, 3000, 0),
    _row("internal-cooldown", "Stormwind", "Friendly", 3225, 9000, 3000),
    _row("say-vandelay", "Undercity", "Neutral", 500, 3000, 0),
)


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
    """Findings for one document. Empty list == every field consumed and true."""
    findings: list[str] = []
    header = doc.get("header") or {}
    if header.get("build") != "reputation-standing/1":
        findings.append("reputation:header-build: header.build != reputation-standing/1")
    age = str(header.get("age_basis") or "")
    if "unrecorded" not in age or "clock" not in age:
        findings.append("reputation:age-basis: age must be unrecorded and disown a clock")
    if header.get("capture_age") != "unrecorded":
        findings.append("reputation:invented-age: the capture age was invented, not unrecorded")
    if header.get("derivations") != PINNED_DERIVATIONS:
        findings.append("reputation:derivations: a derived field lost its basis")
    rows = doc.get("standing_rows") or []
    if not rows:
        findings.append("reputation:empty: no standing rows to consume")
        return findings

    # Every printed value travels beside the field it came from. A row that
    # loses any of its ten fields is a finding, not a number the site draws.
    for r in rows:
        missing = [f for f in ROW_FIELDS if f not in r]
        if missing:
            findings.append(f"reputation:unlabelled: {r.get('dataset')}/"
                            f"{r.get('faction')} dropped {','.join(missing)}")
            break
    # An observed row must sit inside its tier and every derived value must be
    # the arithmetic of the fields it names. An unobserved row must claim no
    # standing and no number: a missing capture is unknown, never "no standing".
    for r in rows:
        if r.get("observed") is True:
            v, c, f = r.get("value"), r.get("ceiling"), r.get("floor")
            if not all(isinstance(x, int) for x in (v, c, f)):
                findings.append(f"reputation:unlabelled: observed {r.get('faction')} "
                                "has non-numeric tier fields")
                break
            if not (f <= v <= c):
                findings.append(f"reputation:tier-inconsistent: {r.get('faction')} "
                                f"value {v} is outside [{f},{c}]")
                break
            if (r.get("to_next") != c - v or r.get("into_tier") != v - f
                    or r.get("tier_span") != c - f):
                findings.append(f"reputation:derivation: {r.get('faction')} derived "
                                "value disagrees with ceiling/value/floor")
                break
        else:
            if (r.get("standing") != UNOBSERVED or r.get("observed") is not False
                    or any(r.get(k) is not None for k in NUMERIC_FIELDS)):
                findings.append(f"reputation:fabricated-standing: {r.get('faction')} "
                                "claims a standing or a number without a capture")
                break
    # Deterministic ordering: exact dataset, then casefolded faction, then name.
    keys = [(r.get("dataset"), (r.get("faction") or "").casefold(),
             r.get("faction") or "") for r in rows]
    if keys != sorted(keys):
        findings.append("reputation:unordered: standing rows are not in dataset/faction order")
    if not any(r.get("observed") is False for r in rows):
        findings.append("reputation:no-coverage-row: no unobserved row, so the unknown is invisible")

    if pinned:
        if header.get("counts") != PINNED_COUNTS:
            findings.append(f"reputation:counts: {header.get('counts')} != "
                            f"hand-checked {PINNED_COUNTS}")
        if header.get("faction_union") != PINNED_UNION:
            findings.append("reputation:union: faction union drifted from the raw captures")
        if header.get("standings_observed") != PINNED_STANDINGS:
            findings.append("reputation:standings: standing labels drifted")
        if header.get("by_standing") != PINNED_BY_STANDING:
            findings.append("reputation:by-standing: the standing mix drifted")
        by_key = {(r.get("dataset"), r.get("faction")): r for r in rows}
        for want in SPOT_CHECKS:
            got = by_key.get((want["dataset"], want["faction"]))
            if got != want:
                findings.append(f"reputation:spot-{want['faction']}: "
                                "drifted from the raw dump")
                break
    return findings


def _base_doc() -> dict:
    """A correct, hand-constructed document; each defect mutates a fresh copy."""
    return {
        "header": {
            "build": "reputation-standing/1",
            "age_basis": "captured_from; the capture age is unrecorded, never a clock",
            "capture_age": "unrecorded",
            "counts": {"captures": 1, "faction_union": 2, "rows": 2,
                       "observed": 1, "unobserved": 1, "negative_value": 0,
                       "at_tier_ceiling": 0},
            "by_standing": {"Honored": 1},
            "derivations": dict(PINNED_DERIVATIONS),
            "faction_union": ["Darkspear Trolls", "Stormwind"],
            "standings_observed": ["Honored"],
        },
        "standing_rows": [
            _unobserved("subject-one", "Darkspear Trolls"),
            _row("subject-one", "Stormwind", "Honored", 18441, 21000, 9000),
        ],
    }


def self_test() -> int:
    checks = 0
    defects = 0
    live = evaluate(read_document(None), pinned=True)
    assert not live, f"live capture should be clean: {live}"
    checks += 1
    # Every planted defect is synthetic, so the self-test keeps working when
    # the live data changes. The clean synthetic doc must itself be clean.
    assert not evaluate(_base_doc(), pinned=False), "clean synthetic doc raised a finding"
    checks += 1

    # Defect 1: a row loses a consumed field, named by the finding.
    d = _base_doc()
    d["standing_rows"][1].pop("to_next")
    planted = evaluate(d, pinned=False)
    assert any("to_next" in f for f in planted), \
        f"a dropped to_next field passed the gate: {planted}"
    checks += 1; defects += 1
    # Defect 2: an unobserved faction is given a standing it never captured.
    d = _base_doc()
    d["standing_rows"][0]["standing"] = "Neutral"
    planted = evaluate(d, pinned=False)
    assert any("fabricated-standing" in f for f in planted), \
        f"a fabricated standing passed the gate: {planted}"
    checks += 1; defects += 1
    # Defect 3: a wrong schema build.
    d = _base_doc()
    d["header"]["build"] = "wrong/1"
    planted = evaluate(d, pinned=False)
    assert any("header-build" in f for f in planted), \
        f"a wrong build passed the gate: {planted}"
    checks += 1; defects += 1
    # Defect 4: an invented age (the reader must never read a clock).
    d = _base_doc()
    d["header"]["capture_age"] = "2026-12-07T16:43:00+00:00"
    planted = evaluate(d, pinned=False)
    assert any("invented-age" in f for f in planted), \
        f"an invented capture age passed the gate: {planted}"
    checks += 1; defects += 1
    # Defect 5: a derived number drifts from its basis fields.
    d = _base_doc()
    d["standing_rows"][1]["to_next"] = 999
    planted = evaluate(d, pinned=False)
    assert any("derivation" in f for f in planted), \
        f"a wrong derived value passed the gate: {planted}"
    checks += 1; defects += 1
    # Defect 6: a value outside its tier bounds.
    d = _base_doc()
    d["standing_rows"][1]["value"] = 99999
    planted = evaluate(d, pinned=False)
    assert any("tier-inconsistent" in f for f in planted), \
        f"a value outside its tier passed the gate: {planted}"
    checks += 1; defects += 1
    # Defect 7: rows out of order.
    d = _base_doc()
    d["standing_rows"].reverse()
    planted = evaluate(d, pinned=False)
    assert any("unordered" in f for f in planted), \
        f"unsorted rows passed the gate: {planted}"
    checks += 1; defects += 1
    # Defect 8: the pinned count drifts on a copy of the live document.
    drift = read_document(None)
    drift["header"]["counts"]["rows"] = 999
    planted = evaluate(drift, pinned=True)
    assert any("counts" in f for f in planted), \
        f"a drifted pinned count passed the gate: {planted}"
    checks += 1; defects += 1
    print(f"reputation_standing_gate --self-test: {checks} checks passed; "
          f"{defects} planted defects died (dropped field, fabricated standing, "
          f"wrong build, invented age, wrong derivation, tier escape, unordered, "
          f"drifted count)")
    return 0


def attack(kind: str) -> int:
    """Plant a named defect in a synthetic document and print the finding."""
    doc = _base_doc()
    if kind == "dropped-field":
        doc["standing_rows"][1].pop("to_next")
    elif kind == "fabricated-standing":
        doc["standing_rows"][0]["standing"] = "Neutral"
    elif kind == "invented-age":
        doc["header"]["capture_age"] = "2026-12-01T00:00:00Z"
    elif kind == "bad-derivation":
        doc["standing_rows"][1]["to_next"] = 999
    elif kind == "unordered":
        doc["standing_rows"].reverse()
    else:
        print(f"unknown attack: {kind}", file=sys.stderr)
        return 2
    findings = evaluate(doc, pinned=False)
    for f in findings:
        print(f)
    if not findings:
        print("attack: BLIND - the gate produced no finding for the planted defect")
        return 1
    print(f"attack: refused - {len(findings)} finding(s) named")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "gate")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--state-root", help="override the capture root (used by --self-test)")
    ap.add_argument("--attack", help="plant a defect and show the finding")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.attack:
        return attack(args.attack)
    try:
        doc = read_document(Path(args.state_root) if args.state_root else None)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"reputation_standing_gate: harness error: {exc}", file=sys.stderr)
        return 2
    findings = evaluate(doc, pinned=True)
    for f in findings:
        print(f, file=sys.stderr)
    if findings:
        print(f"reputation_standing_gate: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    c = doc["header"]["counts"]
    print(f"reputation_standing_gate: PASS — consumed {c['rows']} standing row(s) "
          f"over {c['captures']} committed capture(s); {c['observed']} observed, "
          f"{c['unobserved']} not observed on this dump; every derived value "
          f"checked against ceiling/value/floor; capture age unrecorded, never a clock")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
