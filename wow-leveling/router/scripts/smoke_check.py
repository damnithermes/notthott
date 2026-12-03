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
import re
import shutil
import sys
import tempfile
from pathlib import Path

TESTS = Path(os.environ.get("WOW_FOREVER_HOME") or Path(__file__).resolve().parents[3]) / "wow-leveling/tests"


def combined_sha(guides):
    h = hashlib.sha256()
    for path in sorted(guides):
        h.update(hashlib.sha256(path.read_bytes()).hexdigest().encode())
    return h.hexdigest()


PLAN_DRAFTED = re.compile(r"drafted: (\d+) quests in (\d+) steps across (\d+) guides")
PLAN_COMPLETED = re.compile(r"completed ids: (\d+)")
PLAN_LEVEL = re.compile(r"^- level (\d+) ", re.MULTILINE)


def plan_numbers(directory):
    """Numbers the plan claims in prose, so they can be compared with evidence."""
    path = Path(directory) / "plan.md"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    drafted = PLAN_DRAFTED.search(text)
    completed = PLAN_COMPLETED.search(text)
    level = PLAN_LEVEL.search(text)
    return {
        "quests": int(drafted.group(1)) if drafted else None,
        "steps": int(drafted.group(2)) if drafted else None,
        "guides": int(drafted.group(3)) if drafted else None,
        "completed": int(completed.group(1)) if completed else None,
        "level": int(level.group(1)) if level else None,
    }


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
        "evidence_sha256": ev.get("guide_sha256"),
        "plan": plan_numbers(directory),
        "evidence_completed": (ev.get("gate") or {}).get("completed"),
        "evidence_level": ev.get("level"),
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
    add("guide hash matches evidence",
        bool(values["evidence_sha256"]) and values["sha256"] == values["evidence_sha256"],
        f"{values['sha256'][:16]} vs {str(values['evidence_sha256'])[:16]}")
    plan = values.get("plan")
    add("plan.md present", plan is not None)
    if plan:
        add("plan drafted numbers match evidence",
            plan["quests"] == values["distinct_quests"]
            and plan["steps"] == values["steps"]
            and plan["guides"] == values["evidence_guides"],
            f"plan {plan['quests']}/{plan['steps']}/{plan['guides']} vs evidence "
            f"{values['distinct_quests']}/{values['steps']}/{values['evidence_guides']}")
        add("plan completed ids match evidence",
            plan["completed"] == values["evidence_completed"],
            f"{plan['completed']} vs {values['evidence_completed']}")
        add("plan level matches evidence",
            plan["level"] == values["evidence_level"],
            f"{plan['level']} vs {values['evidence_level']}")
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


def self_test(directory):
    """Plant known defects in copies and require this checker to fail on each.

    Two-sided by construction: the clean copy must pass, and every planted
    defect must fail on a named check. A checker that only ever sees good input
    has proven nothing.
    """
    base = Path(tempfile.mkdtemp(prefix="smoke-selftest-"))

    def append_step(work):
        guide = sorted((work / "guides").glob("*.guide"))[0]
        guide.write_text(guide.read_text(encoding="utf-8")
                         + "\nstep 999 | turn in a quest that does not exist\n",
                         encoding="utf-8", newline="")

    def plan_count(work):
        plan = work / "plan.md"
        plan.write_text(re.sub(r"drafted: \d+ quests",
                               "drafted: 999 quests",
                               plan.read_text(encoding="utf-8")), encoding="utf-8", newline="")

    def evidence_sha(work):
        path = work / "evidence.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["guide_sha256"] = "0" * 64
        path.write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="")

    def drop_plan(work):
        (work / "plan.md").unlink()

    cases = [
        ("baseline", lambda work: None, None),
        ("appended_step", append_step, "guide hash matches evidence"),
        ("plan_count", plan_count, "plan drafted numbers match evidence"),
        ("evidence_sha", evidence_sha, "guide hash matches evidence"),
        ("no_plan", drop_plan, "plan.md present"),
    ]
    rows = []
    for name, mutate, expected in cases:
        work = base / name
        shutil.copytree(directory, work)
        mutate(work)
        checks = check(collect(work), None)
        failed = {c["check"] for c in checks if not c["ok"]}
        if expected is None:
            ok, note = not failed, "clean" if not failed else f"unexpected: {sorted(failed)}"
        else:
            ok = expected in failed
            note = "caught" if ok else f"missed; failed={sorted(failed) or 'nothing'}"
        rows.append({"case": name, "ok": ok, "note": note})

    print("self-test: does the checker fail when it should?")
    for row in rows:
        print(f"  {'ok ' if row['ok'] else 'BAD'} {row['case']}: {row['note']}")
    shutil.rmtree(base, ignore_errors=True)
    return 0 if all(row["ok"] for row in rows) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", help="drafted guide folder (holds evidence.json)")
    ap.add_argument("--fixture", help="fixture name under tests/fixtures/, or a path")
    ap.add_argument("--record", action="store_true", help="write/refresh the fixture from this run")
    ap.add_argument("--json", action="store_true", help="print JSON only")
    ap.add_argument("--self-test", action="store_true",
                    help="plant known defects in copies of --dir and require each to fail")
    args = ap.parse_args()
    if not args.dir:
        ap.error("--dir is required")
    if args.self_test:
        return self_test(args.dir)

    values = collect(args.dir)
    fixture = None
    fixture_path = None
    if args.record:
        fixture_path = TESTS / "fixtures" / f"{values['character']}.json"
        fixture_path.parent.mkdir(parents=True, exist_ok=True)
        fixture = {k: values[k] for k in ("guides", "distinct_quests", "steps",
                                          "sha256", "playtest_fails")}
        fixture_path.write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8", newline="")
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
