#!/usr/bin/env python3
"""smoke_check.py — verify one drafted guide folder against its fixture.

No model, no arithmetic by hand: this is what a subagent should run instead of
reading evidence.json field by field and comparing numbers in prose.

    smoke_check.py --dir out/douglas-falcon --fixture douglas-falcon
    smoke_check.py --dir out/douglas-falcon --record        # (re)write the fixture
    smoke_check.py --dir out/x --json                       # machine output only

Checks: ok flag, guide count, distinct quests, steps, combined guide sha256, empty
unknown / completed-leak lists, every guide id prefixed by the character slug, and the
playtest verdict (None when the oracle was skipped). With no fixture it still checks the
structural invariants and prints the values.

Exit 0 pass, 1 fail, 2 usage.
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

TESTS = Path("/home/ian/wow-forever/wow-leveling/tests")


def combined_sha(guides):
    h = hashlib.sha256()
    for path in sorted(guides):
        h.update(hashlib.sha256(path.read_bytes()).hexdigest().encode())
    return h.hexdigest()


def collect(directory):
    directory = Path(directory)
    evidence_path = directory / "evidence.json"
    if not evidence_path.exists():
        raise SystemExit(f"FAIL: no evidence.json in {directory}")
    ev = json.loads(evidence_path.read_text(encoding="utf-8"))
    guides = sorted((directory / "guides").glob("*.guide"))
    draft = ev.get("draft") or {}
    ids = [g.get("id") for g in draft.get("guides") or []]
    return {
        "ok": ev.get("ok"),
        "guides": len(guides),
        "evidence_guides": len(ids),
        "distinct_quests": draft.get("distinct_quests"),
        "steps": draft.get("steps"),
        "sha256": combined_sha(guides),
        "unknown": draft.get("unknown") or [],
        "completed_leaks": draft.get("completed_leaks") or [],
        "playtest_fails": (ev.get("playtest") or {}).get("fails"),
        "prefix_ok": all(str(i).startswith(evidence_character(ev) + "/") for i in ids),
        "character": evidence_character(ev),
    }


def evidence_character(ev):
    return ev.get("character") or ""


def check(values, fixture):
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    add("ok is true", values["ok"] is True)
    add("guide files match evidence entries",
        values["guides"] == values["evidence_guides"],
        f"{values['guides']} files / {values['evidence_guides']} entries")
    add("guide ids carry the character prefix", values["prefix_ok"])
    add("no unknown ids", not values["unknown"], str(values["unknown"][:5]))
    add("no completed leaks", not values["completed_leaks"], str(values["completed_leaks"][:5]))
    add("playtest verdict is null or a count",
        values["playtest_fails"] is None or isinstance(values["playtest_fails"], int))

    if fixture:
        for key in ("guides", "distinct_quests", "steps", "sha256"):
            if key not in fixture:
                continue
            actual = values[key]
            expected = fixture[key]
            if key == "sha256":
                ok = actual.startswith(str(expected)) if expected else True
            else:
                ok = actual == expected
            add(f"{key} == fixture", ok, f"{actual} vs {expected}")
        if "playtest_fails" in fixture:
            add("playtest fails == fixture",
                values["playtest_fails"] == fixture["playtest_fails"],
                f"{values['playtest_fails']} vs {fixture['playtest_fails']}")
    return checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="drafted guide folder (holds evidence.json)")
    ap.add_argument("--fixture", help="fixture name under tests/fixtures/, or a path")
    ap.add_argument("--record", action="store_true", help="write/refresh the fixture from this run")
    ap.add_argument("--json", action="store_true", help="print JSON only")
    args = ap.parse_args()

    values = collect(args.dir)
    fixture = None
    fixture_path = None
    if args.record:
        fixture_path = TESTS / "fixtures" / f"{values['character']}.json"
        fixture_path.parent.mkdir(parents=True, exist_ok=True)
        fixture = {k: values[k] for k in ("guides", "distinct_quests", "steps",
                                          "sha256", "playtest_fails")}
        fixture_path.write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")
    elif args.fixture:
        fixture_path = (Path(args.fixture) if os.sep in args.fixture
                        else TESTS / "fixtures" / f"{args.fixture}.json")
        fixture = json.loads(Path(fixture_path).read_text(encoding="utf-8"))

    checks = check(values, fixture)
    passed = all(c["ok"] for c in checks)
    result = {"pass": passed, "dir": str(args.dir), "fixture": str(fixture_path) if fixture_path else None,
              "values": values, "checks": checks}

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(("PASS" if passed else "FAIL") + f" — {args.dir}")
        for c in checks:
            if not c["ok"] or not passed:
                print(f"  {'ok ' if c['ok'] else 'BAD'} {c['check']}: {c['detail']}")
        print(f"  guides={values['guides']} quests={values['distinct_quests']} "
              f"steps={values['steps']} sha={values['sha256'][:16]}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
