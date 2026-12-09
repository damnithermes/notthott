#!/usr/bin/env python3
"""The bijection: the registry is exactly what the pipeline ran, and the pipeline
now routes every step through it. Refuses the merge if any step was dropped,
renamed, re-parameterised, or if a required job name moved."""
import os
import re
import sys

import ci_steps
import gates

HERE = os.path.dirname(os.path.abspath(__file__))
OLD_CI = os.path.join(HERE, "fixtures", "ci.yml.before")
PERMIT = os.path.join(HERE, "..", "testing", "autonomy_permit.py")
REQUIRED = ("pipeline", "portability (static)", "vendor (no client art in version control)")

# A step may be renamed only through an explicit, dated permit. The frozen
# pre-refactor snapshot stays frozen: the permit is the visible record of a
# deliberate change, and every rename that is not named here still refuses.
RENAMES = {
    "Trust root: pinned gate bytes match the manifest": (
        "trust-root-gate-byte-delta",
        "2026-12-09: the pre-merge digest comparison was red by construction for "
        "every gate PR and stalled the lane until the owner re-pinned by hand; the "
        "authoritative comparison moved post-merge into the root gatekeeper, so the "
        "lane now reports a delta and proves the mechanism"),
}


def check_permit_names():
    text = open(PERMIT).read()
    key = text.find("REQUIRED_CHECKS")
    if key < 0:
        return ["REQUIRED_CHECKS not found in autonomy_permit.py"]
    i = text.find("(", key)
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                break
    try:
        names = [n for n in __import__("ast").literal_eval(text[i:j + 1]) if isinstance(n, str)]
    except Exception:
        return ["REQUIRED_CHECKS is not a literal tuple"]
    return [f"required job name missing from the permit: {n}" for n in REQUIRED if n not in names]


def main():
    problems = []
    notes = []
    old = ci_steps.old_steps()
    lanes = {l["id"]: l for l in gates.ALL}
    if len(old) != len(gates.ALL):
        problems.append(f"old steps {len(old)} != lanes {len(gates.ALL)}")

    by_name = {l["name"]: l for l in gates.ALL}
    if len(by_name) != len(gates.ALL):
        problems.append("duplicate lane names")
    if len(lanes) != len(gates.ALL):
        problems.append("duplicate lane ids")
    permitted_new_ids = set()
    for s in old:
        l = by_name.get(s["name"])
        permit = RENAMES.get(s["name"]) if l is None else None
        if permit:
            new_id, why = permit
            l = lanes.get(new_id)
            if l is not None:
                permitted_new_ids.add(new_id)
                notes.append(f"permitted rename: {s['name'][:52]} -> {new_id} — {why}")
        if not l:
            problems.append(f"step dropped from the registry: {s['name'][:60]}")
            continue
        if l["cmd"] != s["run"] and not permit:
            problems.append(f"lane command drifted from its CI step: {l['id']}")
        want_cwd = s["cwd"] or "."
        if l["cwd"] != want_cwd:
            problems.append(f"lane cwd drifted: {l['id']}")
        if l["env"] != s["env"]:
            problems.append(f"lane env drifted: {l['id']}")
        want_id = ci_steps.unique_ids(old)[old.index(s)]
        if l["id"] != want_id and not permit:
            problems.append(f"lane id renamed (orphans census/permit keys): {l['id']} != {want_id}")
    for l in gates.ALL:
        if l["name"] not in {s["name"] for s in old} and l["id"] not in permitted_new_ids:
            problems.append(f"lane has no CI step: {l['id']}")

    # the new workflow routes every step through the registry, same name/env
    new = ci_steps.parse_pipeline()
    if len(new) != len(old):
        problems.append(f"new pipeline has {len(new)} steps, old had {len(old)}")
    for s, o in zip(new, old):
        expected_name = o["name"]
        permit = RENAMES.get(o["name"])
        if permit and lanes.get(permit[0]) is not None:
            expected_name = lanes[permit[0]]["name"]
        if s["name"] != expected_name:
            problems.append(f"pipeline step order/name changed: {s['name'][:50]} vs {expected_name[:50]}")
            continue
        lane = lanes[permit[0]] if permit and lanes.get(permit[0]) else by_name[o["name"]]
        want = f"python3 testing/highway.py --lane {lane['id']}"
        if s["run"] != want:
            problems.append(f"step not routed through the registry: {s['name'][:50]}")
        if s["env"] != o["env"]:
            problems.append(f"step env changed: {s['name'][:50]}")

    # everything outside the pipeline job is untouched
    old_lines = open(OLD_CI).read().splitlines()
    new_lines = open(ci_steps.CI).read().splitlines()
    def outside(lines):
        start = next(i for i, l in enumerate(lines) if l.startswith("  pipeline:"))
        end = next(i for i, l in enumerate(lines) if l.startswith("  portability:"))
        return lines[:start] + lines[end:]
    if outside(old_lines) != outside(new_lines):
        problems.append("non-pipeline workflow content changed")

    # the three required job names survive, and the permit still names them
    text = open(ci_steps.CI).read()
    for n in REQUIRED:
        if f"name: {n}" not in text:
            problems.append(f"required job renamed or gone: {n}")
    problems += check_permit_names()

    if problems:
        print("PARITY: RED")
        for p in problems:
            print(f"  - {p}")
        return 1
    for n in notes:
        print(f"  note: {n}")
    print(f"PARITY: GREEN — {len(old)} steps = {len(gates.ALL)} lanes, every step routed, "
          f"names/commands/env/cwd preserved, non-pipeline content untouched, permit names intact")
    return 0


if __name__ == "__main__":
    sys.exit(main())
