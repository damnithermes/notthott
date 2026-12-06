#!/usr/bin/env python3
"""avatar_geoset.py — a drawn geoset set must be closed under adjacency.

The renderer suppresses some geoset groups and keeps their neighbours, and an
M2 has **no geometry behind a suppressed section**: a drawn bracer with a
suppressed forearm is a hand in space, and a drawn chest shell over a suppressed
torso is armour over a hole. The rule this gate enforces is therefore not "draw
the set the look names" but:

    if a geoset is drawn, every geoset it physically joins is drawn too,
    or the render names the gap instead of shipping a floating part.

Two faults are named, because they are the two ways a set of ids can contradict
a mesh (`avatar_armour.joins` owns the table, `closure_problems` the judgement):

* ``geoset-open`` — a drawn group joins a group this model presents and the set
  does not draw. The drawn part has nothing to attach to.
* ``geoset-doubled`` — two variants of one group drawn at once. A group's
  numbers are alternatives (``22**: torso {1: regular, 2: armored}``), so both
  is one hollow shell inside another.

A join whose partner the model does not present is vacuous: there is no section
to draw, so nothing floats.

Usage:
    testing/avatar_geoset.py --self-test      # the canaries below must go red
    testing/avatar_geoset.py --scan           # the committed bake report
    testing/avatar_geoset.py --scan --report PATH

Exit status: 0 clean, 1 findings, 2 usage or a named gap.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AVATARS = ROOT / "wow-sync" / "router" / "scripts" / "avatars"
REPORT = ROOT / "wow-sync" / "router" / "data" / "comment-avatars.json"
sys.path.insert(0, str(AVATARS))

import avatar_armour  # noqa: E402  (same tree, imported after the path is set)


# A tauren male presents groups 0 (hands and feet), 4 (the arm shell), 8
# (sleeves), 10 (chest doublet) and 22 (torso). Both shells are named by a
# dressed look's ranges, which is what every bake before this one drew.
PRESENT = [0, 401, 402, 801, 802, 1002, 2201, 2202]
CLOSED = [0, 401, 801, 1002, 2201]

# Each canary is one way a set of ids contradicts that mesh. `--self-test`
# requires the named fault, not just a non-empty answer: a gate that refuses
# everything is as useless as one that refuses nothing.
CANARIES = (
    ("open: a sleeve with no arm under it", [0, 801, 1002, 2201], "geoset-open"),
    ("open: hands with no arm above them", [0, 801, 1002, 2201], "geoset-open"),
    ("doubled: both torso variants at once", [0, 401, 2201, 2202], "geoset-doubled"),
    ("doubled: both torso variants, nothing else", [2201, 2202], "geoset-doubled"),
)


def problems_for(drawn, present=PRESENT, stem="taurenmale"):
    return avatar_armour.closure_problems(drawn, present, stem)


def self_test() -> int:
    """Every planted defect goes red by name; the closed set and the table pass."""
    failures = []

    def check(ok, what):
        if not ok:
            failures.append(what)

    for label, drawn, code in CANARIES:
        found = problems_for(drawn)
        check(any(problem.startswith(code + ":") for problem in found),
              f"canary did not go {code}: {label} -> {found or 'no finding'}")
        print(f"  {'red' if found else 'GREEN'} {label}: {found}")

    clean = problems_for(CLOSED)
    check(not clean, f"the closed set was refused: {clean}")
    print(f"  {'green' if not clean else 'RED'} closed set: {clean or 'passes'}")

    # A join the model cannot satisfy must not fire. A human's arm is inside the
    # body group, so a sleeve that names group 0 is not an open set there.
    human = problems_for([0, 801, 1002, 2201], present=[0, 801, 1002, 2201], stem="humanmale")
    check(not human, f"a human's sleeve was refused: {human}")
    print(f"  {'green' if not human else 'RED'} human sleeve (arm in group 0): {human or 'passes'}")

    # The closure adds the arm for a sleeve, and adds nothing twice.
    ranges, added = avatar_armour.close([0, 100], [[800, 900], [1000, 1100]], "taurenmale")
    check(4 in added, f"close() did not add the tauren's arm shell: added {added}")
    ranged, again = avatar_armour.close([0, 100], ranges, "taurenmale")
    check(not again and ranged == ranges, f"close() is not idempotent: {again} {ranged}")
    human_ranges, human_added = avatar_armour.close([0, 100], [[800, 900]], "humanmale")
    check(not human_added, f"close() invented a group for a human sleeve: {human_added}")
    print(f"  green close(): tauren adds group {added}, human adds {human_added}")

    # The table is only honest if it covers every model the resolver can serve:
    # a missing stem falls back to "arm in group 0" and silently reopens every
    # sleeve on that race.
    import avatar_look
    stems = {f"{avatar_look.RACES[rkey]}{gender}".lower()
             for rkey in avatar_look.RACES for gender in ("male", "female")}
    missing = sorted(stems - set(avatar_armour.ARM_SHELL))
    check(not missing, f"ARM_SHELL does not cover: {missing}")
    print(f"  {'green' if not missing else 'RED'} ARM_SHELL covers {len(stems)} models"
          + (f", missing {missing}" if missing else ""))

    for what in failures:
        print(f"FAIL {what}")
    print(f"{'PASS' if not failures else 'FAIL'} — {len(CANARIES)} canaries, "
          f"{len(failures)} failure(s)")
    return 0 if not failures else 1


def scan(report: Path) -> int:
    """Every committed render's drawn set, judged without the client or node."""
    try:
        document = json.loads(report.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"no report at {report}: nothing has been baked", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"cannot read {report}: {exc}", file=sys.stderr)
        return 2
    lines = [line for line in document.get("members") or [] if isinstance(line, dict)]
    drew, named = 0, []
    for line in lines:
        member = line.get("id")
        state = line.get("state")
        if state in ("rendered", "cached"):
            drew += 1
            drawn = line.get("drawn")
            if drawn is None:
                # A cached render predates the manifest field. It is not evidence
                # of a floating part, and it is not evidence of a closed set.
                named.append(f"{member}: cached with no drawn list")
                continue
            groups = {}
            for gid in drawn:
                groups.setdefault(int(gid) // 100, []).append(int(gid))
            for group, ids in sorted(groups.items()):
                if len(ids) > 1:
                    named.append(f"{member}: geoset-doubled: group {group:02d} draws "
                                 f"variants {sorted(ids)}")
        elif state in ("failed", "refused"):
            why = str(line.get("why") or "")
            if "geoset-open" in why or "geoset-doubled" in why:
                named.append(f"{member}: {why}")
    if not drew and not named:
        print(f"no render in {report} to check — a bake that drew nothing is not a "
              "closed cast", file=sys.stderr)
        return 2
    for one in named:
        print(f"FAIL {one}")
    print(f"{'PASS' if not named else 'FAIL'} — {drew} render(s) checked, "
          f"{len(named)} not closed")
    return 0 if not named else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true",
                    help="plant both faults and require each to be refused by name")
    ap.add_argument("--scan", action="store_true", help="judge the committed bake report")
    ap.add_argument("--report", type=Path, default=REPORT)
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.scan:
        return scan(args.report)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
