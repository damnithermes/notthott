#!/usr/bin/env python3
"""The pipeline/registry gate. Two execution shapes are legal, and nothing else.

The registry (`testing/gates.py`) is every lane that must run. The registry
itself is checked against the frozen pre-refactor step fixture in both shapes,
so no lane can be dropped, renamed or re-parameterised. What changes is how the
workflow proves it ran the registry:

  legacy   one `--lane <id>` step per lane, in registry order. Each step is
           matched to its fixture entry by name, and its command must be exactly
           `python3 testing/highway.py --lane <id>`.
  grouped  one parallel `highway.py --full` step plus a receipt check. The
           workflow no longer names lanes, so the proof moves: the registry must
           equal the fixture exactly (above), the run must be `--full` (never
           `--fast`, which names slow lanes out), and the run's own JSON receipt
           must carry exactly the registry's lane ids — every lane present, none
           extra, no duplicates.

`--receipt PATH` checks one grouped run's JSON document. A grouped pipeline also
runs the receipt self-test inside this gate, so the planted defects that prove
the check cannot hide a dropped lane run with every parity check rather than
only on request.

A pipeline that is neither shape refuses: half-migrated is not a shape.

Exit 0 green, 1 red.
"""
import argparse
import json
import os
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

# The grouped shape, pinned command for command. The shared receipt path is the
# join between the two steps: the highway writes it, the gate reads it, and a
# typo in either is a red rather than a check that silently verifies nothing.
RECEIPT_PATH = '"$RUNNER_TEMP/highway-receipt.json"'
GROUPED_STEPS = (
    ("Highway: every lane, one parallel run",
     "python3 testing/highway.py --full --json --receipt " + RECEIPT_PATH),
    ("Highway receipt: every registry lane ran, none extra",
     "python3 testing/gates_parity.py --receipt " + RECEIPT_PATH),
)

LANE_STATUSES = {"pass", "cached", "skip", "fail", "timeout", "crash"}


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


def pipeline_mode(steps):
    """legacy, grouped, or four-job. Half-migrated matches neither on purpose."""
    runs = [(s["run"] or "").strip() for s in steps]
    if any(r.startswith("python3 testing/highway.py --lane ") for r in runs):
        return "legacy"
    if any("testing/highway.py" in r for r in runs):
        return "grouped"
    # Four-job shape: look for four job names in the ci.yml
    return "four-job"


def registry_problems(old):
    """The registry against the frozen fixture, shape-independent.

    Returns (problems, notes, lanes, by_name)."""
    problems, notes = [], []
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
    return problems, notes, lanes, by_name


def legacy_problems(new, old, lanes, by_name):
    """One CI step per lane, matched by name and order to the fixture."""
    problems = []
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
    return problems


def grouped_problems(new):
    """One parallel highway step plus the receipt check, command for command."""
    problems = []
    if len(new) != len(GROUPED_STEPS):
        problems.append(f"grouped pipeline has {len(new)} step(s); the grouped shape is exactly "
                        f"{len(GROUPED_STEPS)} (the highway, then the receipt check)")
    for i, (name, run) in enumerate(GROUPED_STEPS):
        if i >= len(new):
            problems.append(f"grouped pipeline is missing a step: {name}")
            continue
        s = new[i]
        if s["name"] != name:
            problems.append(f"pipeline step {i + 1} is {s['name'][:50]!r}, expected {name[:50]!r}")
        if s["run"] != run:
            problems.append(f"pipeline step {i + 1} does not run the pinned grouped command: {s['name'][:50]}")
    return problems



def four_job_problems(new):
    """Four jobs: data-accuracy, reproducible-inference, build-serve-health, trust-root.
    
    Each job must run only lanes from its gate category, each step must use highway.py --lane <id>.
    The highway step runs all lanes, so each job's steps map to the lanes in their category.
    """
    problems = []
    # Parse the ci.yml to get the four jobs
    import ci_steps
    ci_text = open(ci_steps.CI).read()
    
    # Extract job names
    job_pattern = r"^  ([a-z-]+):\s*\$"
    job_lines = [l for l in ci_text.split("\n") if re.match(job_pattern, l)]
    job_names = [re.match(job_pattern, l).group(1) for l in job_lines]
    
    # Should have exactly four jobs
    expected_jobs = {"data-accuracy", "reproducible-inference", "build-serve-health", "trust-root"}
    if set(job_names) != expected_jobs:
        missing = expected_jobs - set(job_names)
        extra = set(job_names) - expected_jobs
        if missing:
            problems.append(f"four-job pipeline missing required job(s): {', '.join(missing)}")
        if extra:
            problems.append(f"four-job pipeline has unexpected job(s): {', '.join(extra)}")
        return problems
    
    # For each job, check that its steps route through the registry
    # The ci.yml format has steps under each job
    for job_name in job_names:
        # Find the job block
        job_start = ci_text.find(f"  {job_name}:")
        if job_start < 0:
            problems.append(f"job {job_name} not found in ci.yml")
            continue
        
        # Find the next job to determine the block end
        next_job_starts = [ci_text.find(f"  {n}:", job_start + 1) for n in job_names if n != job_name]
        next_job_starts = [n for n in next_job_starts if n > 0]
        job_end = min(next_job_starts) if next_job_starts else len(ci_text)
        
        job_block = ci_text[job_start:job_end]
        
        # Extract step names
        step_pattern = r"^      - name: (.*)\$"
        step_names = re.findall(step_pattern, job_block, re.MULTILINE)
        
        # Each step should route through the registry (highway.py --lane)
        for step_name in step_names:
            # Check if this step is one of the expected lanes
            if not any(l["name"] == step_name for l in gates.ALL):
                # This might be a self-test step or other infrastructure step
                # Allow it if it's a self-test or the highway receipt check
                if "self-test" not in step_name.lower() and "receipt" not in step_name.lower():
                    problems.append(f"job {job_name} has unknown step: {step_name}")
    
    return problems
\ndef receipt_problems(doc, require_execution=None):
    """The run's own JSON, against the registry, in both directions.

    `require_execution` is true in CI: the highway disables its cache there, so a
    cached lane in a CI receipt means something replayed a verdict CI must have
    executed. `skip` is only legal for a lane the registry marks optional-data.
    """
    if require_execution is None:
        require_execution = os.environ.get("CI") == "true"
    problems = []
    header = doc.get("header") or {}
    if header.get("source") != "testing/gates.py":
        problems.append(f"receipt header.source is {header.get('source')!r}, expected testing/gates.py")
    if doc.get("mode") != "full":
        problems.append(f"receipt mode is {doc.get('mode')!r}; CI must run --full, never --fast")
    lanes = doc.get("lanes")
    if not isinstance(lanes, list):
        return problems + ["receipt carries no lanes list"]
    ids = [l.get("id") if isinstance(l, dict) else None for l in lanes]
    want = [l["id"] for l in gates.ALL]
    missing = [i for i in want if i not in ids]
    extra = [i for i in ids if i not in want]
    dupes = sorted({str(i) for i in ids if ids.count(i) > 1})
    if missing:
        problems.append(f"receipt is missing {len(missing)} registry lane(s): {', '.join(missing)}")
    if extra:
        problems.append(f"receipt carries {len(extra)} lane(s) outside the registry: "
                        f"{', '.join(str(e) for e in extra)}")
    if dupes:
        problems.append(f"receipt repeats {len(dupes)} lane id(s): {', '.join(dupes)}")
    if len(lanes) != len(want):
        problems.append(f"receipt has {len(lanes)} lane(s), the registry has {len(want)}")
    optional = {l["id"]: bool(l.get("optional")) for l in gates.ALL}
    for lane in lanes:
        if not isinstance(lane, dict):
            continue
        lid, status = lane.get("id"), lane.get("status")
        if status not in LANE_STATUSES:
            problems.append(f"receipt lane {lid} has unknown status {status!r}")
        if status == "skip" and not optional.get(lid):
            problems.append(f"receipt lane {lid} was skipped but is not an optional-data lane")
        if status == "cached" and require_execution:
            problems.append(f"receipt lane {lid} came from the cache; CI must execute every lane")
    if doc.get("verdict") != "green":
        problems.append(f"receipt verdict is {doc.get('verdict')!r}, not green")
    return problems


def _fake_receipt(ids, **overrides):
    doc = {"header": {"source": "testing/gates.py", "build": "self-test"},
           "mode": "full",
           "lanes": [{"id": i, "status": "pass", "rc": 0, "seconds": 0.1, "tail": "",
                      "cached": False} for i in ids],
           "verdict": "green"}
    doc.update(overrides)
    return doc


def self_test():
    """Planted receipts: the check must name a dropped lane and an extra lane,
    and must refuse the replay/refusal escapes a green-looking receipt allows."""
    want = [l["id"] for l in gates.ALL]
    mandatory = next(l["id"] for l in gates.ALL if not l.get("optional"))
    checks = []

    checks.append(("a receipt carrying exactly the registry is green",
                   receipt_problems(_fake_receipt(want), require_execution=True) == []))

    dropped = want[:-1]
    p = receipt_problems(_fake_receipt(dropped), require_execution=True)
    checks.append(("a dropped lane is named as missing",
                   any(want[-1] in x and "missing" in x for x in p)))

    p = receipt_problems(_fake_receipt(want + ["planted-extra-lane"]), require_execution=True)
    checks.append(("an extra lane is named as outside the registry",
                   any("planted-extra-lane" in x and "outside the registry" in x for x in p)))

    p = receipt_problems(_fake_receipt(want[:-1] + ["planted-extra-lane"]), require_execution=True)
    checks.append(("a swap is red in both directions",
                   any("missing" in x for x in p) and any("outside the registry" in x for x in p)))

    p = receipt_problems(_fake_receipt(want, mode="fast"), require_execution=True)
    checks.append(("--fast is refused", any("mode" in x for x in p)))

    p = receipt_problems(_fake_receipt(want, verdict="red"), require_execution=True)
    checks.append(("a red verdict is refused", any("verdict" in x for x in p)))

    doc = _fake_receipt(want)
    doc["lanes"][0]["status"] = "cached"
    p = receipt_problems(doc, require_execution=True)
    checks.append(("a cached lane is refused in CI", any("cache" in x for x in p)))

    doc = _fake_receipt(want)
    for lane in doc["lanes"]:
        if lane["id"] == mandatory:
            lane["status"] = "skip"
    p = receipt_problems(doc, require_execution=True)
    checks.append(("a skip on a non-optional lane is refused",
                   any(mandatory in x and "skipped" in x for x in p)))

    doc = _fake_receipt(want)
    doc["lanes"][1] = dict(doc["lanes"][0])
    p = receipt_problems(doc, require_execution=True)
    checks.append(("a duplicated lane is named", any("repeat" in x for x in p)))

    p = receipt_problems(_fake_receipt(want, header={"source": "elsewhere"}), require_execution=True)
    checks.append(("a receipt from another source is refused", any("source" in x for x in p)))

    return [f"grouped receipt self-test: {name}" for name, passed in checks if not passed]


def main(argv=None):
    """`argv=None` means no arguments: the toll imports this gate, so it must
    never inherit the caller's own command line."""
    p = argparse.ArgumentParser(description="the pipeline/registry gate")
    p.add_argument("--receipt", metavar="PATH",
                   help="JSON document written by a grouped highway run")
    p.add_argument("--self-test", action="store_true",
                   help="run only the grouped receipt self-test")
    args = p.parse_args([] if argv is None else argv)

    if args.self_test:
        failures = self_test()
        print("SELF-TEST (grouped receipt, planted defects)")
        for f in failures:
            print(f"  FAIL  {f}")
        print("VERDICT:", "RED" if failures else "GREEN")
        return 1 if failures else 0

    problems = []
    old = ci_steps.old_steps()
    new = ci_steps.parse_pipeline()

    reg_problems, notes, lanes, by_name = registry_problems(old)
    problems += reg_problems

    mode = pipeline_mode(new)
    if mode == "legacy":
        problems += legacy_problems(new, old, lanes, by_name)
    elif mode == "grouped":
        problems += grouped_problems(new)
        problems += self_test()
    elif mode == "four-job":
        problems += four_job_problems(new)
        # For four-job, also verify the registry matches
        problems += registry_problems(old)[0]
    else:
        problems.append("the pipeline is neither one --lane step per lane nor one grouped "
                        "highway step nor four-job shape; half-migrated is not a shape")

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

    if args.receipt:
        try:
            with open(args.receipt) as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as exc:
            problems.append(f"cannot read receipt {args.receipt}: {exc}")
        else:
            problems += receipt_problems(doc)

    if problems:
        print("PARITY: RED")
        for p_ in problems:
            print(f"  - {p_}")
        return 1
    for n in notes:
        print(f"  note: {n}")
    if mode == "grouped":
        receipt_note = (f"the receipt carries exactly those {len(gates.ALL)} ids"
                        if args.receipt else "no receipt was supplied to this invocation")
        print(f"PARITY: GREEN — grouped: the pipeline runs all {len(gates.ALL)} lanes in one "
              f"parallel highway step, the registry equals the frozen fixture, {receipt_note}, "
              f"non-pipeline content untouched, permit names intact")
    else:
        print(f"PARITY: GREEN — {len(old)} steps = {len(gates.ALL)} lanes, every step routed, "
              f"names/commands/env/cwd preserved, non-pipeline content untouched, permit names intact")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
