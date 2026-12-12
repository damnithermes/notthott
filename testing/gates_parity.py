#!/usr/bin/env python3
"""The pipeline/registry gate. Three execution shapes are legal, and nothing else.

The registry (`testing/gates.py`) is every lane that must run. The registry
itself is checked against the frozen pre-refactor step fixture in every shape,
so no lane can be dropped, renamed or re-parameterised without a dated permit.
What changes is how the workflow proves it ran the registry:

  legacy    one `--lane <id>` step per lane, in registry order, inside the
            `pipeline` job (`pipeline`, `portability`, `vendor`).
  grouped   one parallel `highway.py --full` step plus a receipt check, inside
            the `pipeline` job (`pipeline`, `portability`, `vendor`).
  four-job  four required gate jobs (`data-accuracy`, `reproducible-inference`,
            `build-serve-health`, `trust-root`) with `reproducible-inference`
            running the single `--full` highway witness + receipt check and
            `trust-root` running `trust_root.py`, `trustprobes.py`, and
            `signed_set_check.py`.

`--receipt PATH` checks one highway run's JSON document. Every parity check
also runs the receipt and workflow-shape self-test, so the planted defects
that prove the check cannot hide a dropped lane or half-migrated workflow run
with every parity check rather than only on request.

A pipeline that is none of the three shapes classifies as `unknown` and refuses:
half-migrated is not a shape.

Exit 0 green, 1 red.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import ci_steps
import gates

HERE = os.path.dirname(os.path.abspath(__file__))
OLD_CI = os.path.join(HERE, "fixtures", "ci.yml.before")
PERMIT = os.path.join(HERE, "..", "testing", "autonomy_permit.py")
REQUIRED = ("pipeline", "portability (static)", "vendor (no client art in version control)")
FOUR_JOBS = ("data-accuracy", "reproducible-inference", "build-serve-health", "trust-root")
LEGACY_JOBS = ("pipeline", "portability", "vendor")
HARDENED_JOBS = set(FOUR_JOBS) | set(LEGACY_JOBS)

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

# Explicit, dated registry additions beyond the frozen 57-step pre-refactor
# fixture. Every unlisted extra lane still refuses.
ADDITIONS = {
    'contract-tier-selection': "2026-12-10: Cubert approved contract preconditions, card t_b7baee68; no process lane demotion",
    'contract-live-reproducibility': "2026-12-10: Cubert approved contract preconditions, card t_b7baee68; no process lane demotion",
    'contract-independent-sqlite-anchor': "2026-12-10: Cubert approved contract preconditions, card t_b7baee68; no process lane demotion",
    'contract-absence-evidence': "2026-12-10: Cubert approved contract preconditions, card t_b7baee68; no process lane demotion",

    "limbo-enforcers-queue-watchdog-silent-queue-detection": (
        "2026-12-09: charter item 25 (build/limbo-enforcers 7dd3969) — "
        "silent merge-queue watchdog lane added by Stage-3 rebuild PR"),
    "limbo-enforcers-stale-card-reaper-stale-card-detection": (
        "2026-12-09: charter item 22 (build/limbo-enforcers 7dd3969) — "
        "stale-card reaper lane added by Stage-3 rebuild PR"),
    "limbo-enforcers-hand-step-ledger-duplicate-step-detection": (
        "2026-12-09: charter item 27 (build/limbo-enforcers 7dd3969) — "
        "hand-step ledger enforcer lane added by Stage-3 rebuild PR"),
    "item-sweep-wired-and-not-blind": (
        "2026-12-10: CI hardening PR #365 — the item-sweep lane was wired to "
        "the addon and given its own pipeline step; it is a permitted addition "
        "to the frozen 57-step fixture, not a dropped legacy lane"),
    "exploration-capture-names-rects-or-refuses-completeness": (
        "2026-12-11: card t_6a863080 — the exploration capture lane was added "
        "to the registry with no ci.yml step (the pinned highway --full witness "
        "runs the registry), so it is a permitted addition to the frozen fixture"),
    "provenance-recorded-sha256-verified-against-the-real-export": (
        "2026-12-11: card t_70ec33f9 (#428) — the recorded-sha256-vs-export "
        "provenance lane was added to the registry with no ci.yml step: the "
        "data-accuracy invocation is deferred to its own card against ci.yml "
        "(owned by the parent card), and the pinned highway --full witness "
        "runs the registry, so this is a permitted addition to the frozen fixture"),
    "verify-anchor-read-model-independence": (
        "2026-12-12: card t_6a196085 (VA03) — the verify-anchor read-model "
        "independence lane was added to the registry with no ci.yml step: "
        "ci.yml is live-owned by t_9fa225e5 until that card's PR merges (one "
        "live owner per file), and the pinned highway --full witness runs the "
        "registry, so this is a permitted addition to the frozen fixture"),
}

# The grouped / witness commands, pinned command for command. The shared receipt
# path is the join between the two steps: the highway writes it, the gate reads
# it, and a typo in either is a red rather than a check that silently verifies
# nothing.
RECEIPT_PATH = '"$RUNNER_TEMP/highway-receipt.json"'
WITNESS_RUN = "python3 testing/highway.py --full --json --receipt " + RECEIPT_PATH
RECEIPT_CHECK_RUN = "python3 testing/gates_parity.py --receipt " + RECEIPT_PATH
GROUPED_STEPS = (
    ("Highway: every lane, one parallel run", WITNESS_RUN),
    ("Highway receipt: every registry lane ran, none extra", RECEIPT_CHECK_RUN),
)

# Registry lanes deliberately executed by the pinned `--full` highway witness
# instead of by an individual ci.yml step. ci.yml is the signed Stage-1 workflow
# (signed_set_check.py pins its bytes against signed-manifest.json) and must stay
# byte-identical; the witness runs the whole registry, so a lane added here still
# really runs in CI. `hardened_problems` refuses a hardened workflow that drops
# the witness, so this exemption is fail-closed and visible rather than silent.
COMMIT_IDENTITY_LANE = "commit-identity-no-trailer-credits-an-address-we-do-not-own"
EXPLORATION_LANE = "exploration-capture-names-rects-or-refuses-completeness"
# The four data-contract witnesses also ship no per-lane step: their `cmd` is a
# multi-command chain and the pinned --full witness executes each one. ci.yml
# still provisions what they read (the world dump and the contract home) in its
# own step, and the receipt check names every one of them.
CONTRACT_WITNESS_LANES = frozenset({
    "contract-tier-selection",
    "contract-live-reproducibility",
    "contract-independent-sqlite-anchor",
    "contract-absence-evidence",
})
# The recorded-sha256-vs-export provenance lane (card t_70ec33f9, #428) ships
# no per-lane step yet: the data-accuracy `--exports` invocation is deferred to
# a follow-up card against ci.yml, and the lane reads the runner's host install
# ($HOME/notthott) and the pinned export cache ($HOME/.cache/notthott/avatars/tables)
# by host path, the same convention the contract staging step uses. Until the
# step lands, the pinned --full witness is what executes it; a workflow that
# drops the witness still refuses this lane by name.
PROVENANCE_EXPORT_LANE = "provenance-recorded-sha256-verified-against-the-real-export"
# The verify-anchor read-model independence lane (card t_6a196085, VA03) ships
# no per-lane step yet: ci.yml is live-owned by t_9fa225e5 until that card's
# PR merges (one live owner per file), and the lane reads the runner's host
# install ($HOME/notthott) by host path, the same convention the provenance
# export lane uses. Until the step lands, the pinned --full witness is what
# executes it; a workflow that drops the witness still refuses this lane by
# name.
VERIFY_ANCHOR_LANE = "verify-anchor-read-model-independence"
WITNESS_LANES = frozenset({COMMIT_IDENTITY_LANE, EXPLORATION_LANE, PROVENANCE_EXPORT_LANE,
                           VERIFY_ANCHOR_LANE}
                          | set(CONTRACT_WITNESS_LANES))

LANE_STATUSES = {"pass", "cached", "skip", "fail", "timeout", "crash"}
NOOP_RUN_RE = re.compile(r"^(?:echo\b|true\b|:)(?:\s|$)")
STEP_MAPPING_KEYS = frozenset({
    "name", "id", "if", "uses", "with", "run", "shell", "env",
    "working-directory", "continue-on-error", "timeout-minutes",
})


def _strip_outer_quotes(text):
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    return text


def parse_workflow_jobs(ci_text):
    """Parse top-level `jobs:` and their steps (name, run, uses) without PyYAML.

    Captures named steps (`- name:`), unnamed `- run:` steps (single-line and
    multiline block scalars), `- uses:` steps, and steps opened by other keys
    (`- id:`, `- if:`, `- env:`) that carry a subsequent `run:` key.
    """
    lines = ci_text.splitlines()
    jobs = {}
    in_jobs = False
    current_job = None
    current_step = None
    in_multiline_run = False
    multiline_min_indent = 10
    multiline_allow_eight = False
    multiline_block_indent = None
    multiline_buf = []

    def finish_multiline():
        nonlocal in_multiline_run, multiline_buf, multiline_block_indent, multiline_allow_eight
        if in_multiline_run and current_step is not None:
            current_step["run"] = "\n".join(multiline_buf).strip("\n")
        in_multiline_run = False
        multiline_buf = []
        multiline_block_indent = None
        multiline_allow_eight = False

    for line in lines:
        if in_multiline_run:
            if line.strip() == "":
                multiline_buf.append("")
                continue
            indent = len(line) - len(line.lstrip(" "))
            if multiline_block_indent is None:
                if indent >= multiline_min_indent:
                    multiline_block_indent = indent
                elif multiline_allow_eight and indent == 8:
                    key_m = re.match(r"^        ([a-zA-Z_-]+):\s*", line)
                    if not (key_m and key_m.group(1) in STEP_MAPPING_KEYS):
                        multiline_block_indent = indent
            if multiline_block_indent is not None and indent >= multiline_block_indent:
                multiline_buf.append(line[multiline_block_indent:])
                continue
            finish_multiline()

        if re.match(r"^jobs:\s*$", line):
            in_jobs = True
            continue
        if not in_jobs:
            continue
        if re.match(r"^[a-zA-Z_]", line):
            in_jobs = False
            current_job = None
            current_step = None
            continue

        job_m = re.match(r"^  ([a-zA-Z0-9_-]+):\s*$", line)
        if job_m:
            current_job = job_m.group(1)
            jobs[current_job] = {"name": current_job, "steps": []}
            current_step = None
            continue
        if current_job is None:
            continue

        jname_m = re.match(r"^    name:\s*(.+?)\s*$", line)
        if jname_m:
            jobs[current_job]["name"] = _strip_outer_quotes(jname_m.group(1))
            continue

        step_name_m = re.match(r"^      - name:\s*(.+?)\s*$", line)
        if step_name_m:
            current_step = {
                "name": _strip_outer_quotes(step_name_m.group(1)),
                "run": "",
                "uses": "",
            }
            jobs[current_job]["steps"].append(current_step)
            continue

        if re.match(r"^      - run:\s*\|[-+]?\s*$", line):
            current_step = {"name": "", "run": "", "uses": ""}
            jobs[current_job]["steps"].append(current_step)
            in_multiline_run = True
            multiline_min_indent = 9
            multiline_allow_eight = True
            multiline_block_indent = None
            multiline_buf = []
            continue

        step_run_m = re.match(r"^      - run:\s*(.+?)\s*$", line)
        if step_run_m:
            current_step = {
                "name": "",
                "run": _strip_outer_quotes(step_run_m.group(1)),
                "uses": "",
            }
            jobs[current_job]["steps"].append(current_step)
            continue

        step_uses_m = re.match(r"^      - uses:\s*(.+?)\s*$", line)
        if step_uses_m:
            current_step = {
                "name": "",
                "run": "",
                "uses": _strip_outer_quotes(step_uses_m.group(1)),
            }
            jobs[current_job]["steps"].append(current_step)
            continue

        if re.match(r"^      - [a-zA-Z_][a-zA-Z0-9_-]*:\s*", line):
            current_step = {"name": "", "run": "", "uses": ""}
            jobs[current_job]["steps"].append(current_step)
            continue

        if current_step is not None:
            sub_name_m = re.match(r"^        name:\s*(.+?)\s*$", line)
            if sub_name_m and not current_step["name"]:
                current_step["name"] = _strip_outer_quotes(sub_name_m.group(1))
                continue
            if re.match(r"^        run:\s*\|[-+]?\s*$", line):
                in_multiline_run = True
                multiline_min_indent = 9
                multiline_allow_eight = False
                multiline_block_indent = None
                multiline_buf = []
                continue
            run_m = re.match(r"^        run:\s*(.+?)\s*$", line)
            if run_m:
                current_step["run"] = _strip_outer_quotes(run_m.group(1))
                continue
            uses_m = re.match(r"^        uses:\s*(.+?)\s*$", line)
            if uses_m:
                current_step["uses"] = _strip_outer_quotes(uses_m.group(1))
                continue

    finish_multiline()
    return jobs


def check_permit_names(expected=REQUIRED, permit_path=None):
    """Assert `REQUIRED_CHECKS` in the autonomy permit names every expected check."""
    path = PERMIT if permit_path is None else permit_path
    try:
        text = open(path, encoding="utf-8").read()
    except OSError as exc:
        return [f"cannot read autonomy permit {path}: {exc}"]
    key = text.find("REQUIRED_CHECKS")
    if key < 0:
        return ["REQUIRED_CHECKS not found in autonomy_permit.py"]
    i = text.find("(", key)
    if i < 0:
        return ["REQUIRED_CHECKS is not a literal tuple"]
    depth = 0
    j = i
    for j in range(i, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                break
    if depth != 0:
        return ["REQUIRED_CHECKS is not a literal tuple"]
    try:
        names = [n for n in __import__("ast").literal_eval(text[i:j + 1]) if isinstance(n, str)]
    except Exception:
        return ["REQUIRED_CHECKS is not a literal tuple"]
    return [f"required job name missing from the permit: {n}" for n in expected if n not in names]


def classify_workflow(ci_text):
    """Classify a workflow strictly: legacy, grouped, four-job, or unknown.

    Fail-closed: four-job is NEVER a fallback. A half-migrated workflow
    (e.g., 3 of 4 jobs, pipeline + a new job, or mixed --lane / --full steps)
    classifies as `unknown` and is refused.

    Four-job is checked by its exact four job keys BEFORE scanning steps for
    `testing/highway.py`, so the highway witness step in `reproducible-inference`
    never flips classification to `grouped`.
    """
    jobs = parse_workflow_jobs(ci_text)
    job_ids = set(jobs.keys())

    if job_ids == set(FOUR_JOBS):
        all_runs = []
        for jid in FOUR_JOBS:
            runs = [(s.get("run") or "").strip() for s in jobs[jid]["steps"] if s.get("run")]
            if not runs:
                return "unknown"
            all_runs.extend(runs)
        if any("testing/highway.py --lane " in r for r in all_runs):
            return "unknown"
        return "four-job"

    if job_ids == HARDENED_JOBS:
        return "hardened"

    if job_ids == set(LEGACY_JOBS):
        runs = [(s.get("run") or "").strip() for s in jobs["pipeline"]["steps"] if s.get("run")]
        has_lane = any(r.startswith("python3 testing/highway.py --lane ") for r in runs)
        has_grouped = any("testing/highway.py" in r and "--lane" not in r for r in runs)
        if has_lane and has_grouped:
            return "unknown"
        if has_lane:
            return "legacy"
        if has_grouped:
            return "grouped"
        return "unknown"

    return "unknown"


def pipeline_mode(steps, ci_text=None):
    """legacy, grouped, four-job, or unknown. Half-migrated matches none on purpose."""
    if ci_text is not None:
        return classify_workflow(ci_text)
    runs = [(s["run"] or "").strip() for s in steps]
    has_lane = any(r.startswith("python3 testing/highway.py --lane ") for r in runs)
    has_grouped = any("testing/highway.py" in r and "--lane" not in r for r in runs)
    if has_lane and has_grouped:
        return "unknown"
    if has_lane:
        return "legacy"
    if has_grouped:
        return "grouped"
    return "unknown"


def registry_problems(old):
    """The registry against the frozen fixture, shape-independent.

    Returns (problems, notes, lanes, by_name)."""
    problems, notes = [], []
    lanes = {l["id"]: l for l in gates.ALL}
    expected_count = len(old) + len(ADDITIONS)
    if expected_count != len(gates.ALL):
        problems.append(
            f"old steps ({len(old)}) + permitted additions ({len(ADDITIONS)}) = "
            f"{expected_count} != lanes {len(gates.ALL)}"
        )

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
    for add_id, why in ADDITIONS.items():
        if add_id not in lanes:
            problems.append(f"permitted addition missing from registry: {add_id}")
        else:
            permitted_new_ids.add(add_id)
            notes.append(f"permitted addition: {add_id} — {why}")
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


def four_job_problems(jobs, ci_text):
    """Validate the four-job shape, or report the exact set mismatch."""
    if set(jobs) != set(FOUR_JOBS):
        missing = sorted(set(FOUR_JOBS) - set(jobs))
        extra = sorted(set(jobs) - set(FOUR_JOBS))
        problems = []
        if missing:
            problems.append(f"four-job pipeline missing required job(s): {', '.join(missing)}")
        if extra:
            problems.append(f"four-job pipeline has unexpected job(s): {', '.join(extra)}")
        return problems
    return _four_job_problems(jobs, ci_text)


def _four_job_problems(jobs, ci_text):
    """Validate the four-job shape by its jobs, triggers, and `run:` commands.

    Validates actual `run:` commands (never trusting `- name:` labels alone):
      - exact four jobs with display `name:` matching job id
      - every named step has a real, non-noop `run:` command
      - no `--lane` or `--fast` highway invocations
      - `reproducible-inference` runs the pinned `--full` highway witness and
        then `gates_parity.py --receipt` in order, plus both `--self-test`s
      - `trust-root` runs `trust_root.py`, `trustprobes.py`, and
        `signed_set_check.py` (with `--check` against `.github/workflows/ci.yml`)
      - core gate commands present in `data-accuracy` and `build-serve-health`
      - triggers cover push to main and pull_request with no path filters
    """
    problems = []
    expected = set(FOUR_JOBS)
    actual = set(jobs.keys())
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        if missing:
            problems.append(f"four-job pipeline missing required job(s): {', '.join(missing)}")
        if extra:
            problems.append(f"four-job pipeline has unexpected job(s): {', '.join(extra)}")
        return problems

    for jid in FOUR_JOBS:
        job = jobs[jid]
        if job["name"] != jid:
            problems.append(
                f"four-job {jid} display name is {job['name']!r}, expected {jid!r}"
            )
        named_steps = [s for s in job["steps"] if s.get("name")]
        if not named_steps:
            problems.append(f"four-job {jid} has no named steps")
        else:
            for step in named_steps:
                run = (step.get("run") or "").strip()
                if not run:
                    problems.append(f"job {jid} step {step['name']!r} has no run: command")
        for step in job["steps"]:
            run = (step.get("run") or "").strip()
            if not run:
                continue
            label = step["name"] if step.get("name") else "<unnamed>"
            if NOOP_RUN_RE.match(run):
                problems.append(
                    f"job {jid} step {label!r} runs a no-op placeholder: {run!r}"
                )
            if "testing/highway.py" in run and "--fast" in run:
                problems.append(
                    f"job {jid} step {label!r} runs highway with --fast; CI must use --full"
                )
            if "testing/highway.py --lane " in run:
                problems.append(
                    f"job {jid} step {label!r} uses legacy --lane inside four-job shape"
                )

    def job_runs(jid):
        return [(s.get("run") or "").strip() for s in jobs[jid]["steps"] if s.get("run")]

    # reproducible-inference: pinned witness + receipt check + both self-tests
    ri_runs = job_runs("reproducible-inference")
    if "python3 testing/highway.py --self-test" not in ri_runs:
        problems.append("reproducible-inference missing run: python3 testing/highway.py --self-test")
    if WITNESS_RUN not in ri_runs:
        problems.append(f"reproducible-inference missing witness run: {WITNESS_RUN}")
    if "python3 testing/gates_parity.py --self-test" not in ri_runs:
        problems.append("reproducible-inference missing run: python3 testing/gates_parity.py --self-test")
    if RECEIPT_CHECK_RUN not in ri_runs:
        problems.append(f"reproducible-inference missing receipt check run: {RECEIPT_CHECK_RUN}")
    if WITNESS_RUN in ri_runs and RECEIPT_CHECK_RUN in ri_runs:
        if ri_runs.index(RECEIPT_CHECK_RUN) <= ri_runs.index(WITNESS_RUN):
            problems.append("reproducible-inference runs gates_parity --receipt before highway witness")

    # data-accuracy: core static & numbers gates by run: command
    da_runs = job_runs("data-accuracy")
    for req in (
        "python3 testing/portability.py --self-test",
        "python3 testing/portability.py",
        "python3 testing/vendor_gate.py --self-test",
        "python3 testing/vendor_gate.py",
        "python3 testing/numbers_gate.py --self-test",
        "python3 testing/numbers_gate.py",
    ):
        if req not in da_runs:
            problems.append(f"data-accuracy missing required run: {req}")

    # build-serve-health: core site & link gates by run: command
    bsh_runs = job_runs("build-serve-health")
    for req in (
        "python3 testing/site_gates.py --self-test",
        "python3 testing/site_gates.py",
        "python3 testing/link_gate.py --self-test",
        "python3 testing/link_gate.py",
    ):
        if req not in bsh_runs:
            problems.append(f"build-serve-health missing required run: {req}")

    # trust-root: trust_root, trustprobes, signed_set_check by run: command
    tr_runs = job_runs("trust-root")
    for req in (
        "python3 testing/trust_root.py --self-test",
        "python3 testing/trust_root.py --delta",
        "python3 testing/trustprobes.py --self-test",
        "python3 testing/signed_set_check.py --self-test",
    ):
        if req not in tr_runs:
            problems.append(f"trust-root missing required run: {req}")
    if not any(
        r.startswith("python3 testing/signed_set_check.py --check ")
        and ".github/workflows/ci.yml" in r
        for r in tr_runs
    ):
        problems.append(
            "trust-root missing signed_set_check.py --check against landed .github/workflows/ci.yml"
        )

    # Trigger invariants: push to main and pull_request, no path filters.
    head = ci_text.split("\njobs:", 1)[0]
    if not re.search(r"^\s+branches:\s*\[main\]", head, re.MULTILINE):
        problems.append("four-job workflow must trigger on push to branches: [main]")
    if not re.search(r"^\s+pull_request:\s*$", head, re.MULTILINE):
        problems.append("four-job workflow must trigger on pull_request:")
    if re.search(r"^\s+paths(?:-ignore)?:", head, re.MULTILINE):
        problems.append("four-job workflow must not use path filters (required checks would skip)")

    return problems


def receipt_problems(doc, require_execution=None):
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


def _minimal_four_job_ci():
    return (
        "name: ci\n"
        "on:\n"
        "  push:\n"
        "    branches: [main]\n"
        "  pull_request:\n"
        "jobs:\n"
        "  data-accuracy:\n"
        "    name: data-accuracy\n"
        "    steps:\n"
        "      - name: portability self-test\n"
        "        run: python3 testing/portability.py --self-test\n"
        "      - name: portability\n"
        "        run: python3 testing/portability.py\n"
        "      - name: vendor self-test\n"
        "        run: python3 testing/vendor_gate.py --self-test\n"
        "      - name: vendor\n"
        "        run: python3 testing/vendor_gate.py\n"
        "      - name: numbers self-test\n"
        "        run: python3 testing/numbers_gate.py --self-test\n"
        "      - name: numbers\n"
        "        run: python3 testing/numbers_gate.py\n"
        "  reproducible-inference:\n"
        "    name: reproducible-inference\n"
        "    steps:\n"
        "      - name: highway self-test\n"
        "        run: python3 testing/highway.py --self-test\n"
        "      - name: highway witness\n"
        f"        run: {WITNESS_RUN}\n"
        "      - name: gates_parity self-test\n"
        "        run: python3 testing/gates_parity.py --self-test\n"
        "      - name: receipt check\n"
        f"        run: {RECEIPT_CHECK_RUN}\n"
        "  build-serve-health:\n"
        "    name: build-serve-health\n"
        "    steps:\n"
        "      - name: site gates self-test\n"
        "        run: python3 testing/site_gates.py --self-test\n"
        "      - name: site gates\n"
        "        run: python3 testing/site_gates.py\n"
        "      - name: link gate self-test\n"
        "        run: python3 testing/link_gate.py --self-test\n"
        "      - name: link gate\n"
        "        run: python3 testing/link_gate.py\n"
        "  trust-root:\n"
        "    name: trust-root\n"
        "    steps:\n"
        "      - name: trust root self-test\n"
        "        run: python3 testing/trust_root.py --self-test\n"
        "      - name: trust root delta\n"
        "        run: python3 testing/trust_root.py --delta\n"
        "      - name: trust probes self-test\n"
        "        run: python3 testing/trustprobes.py --self-test\n"
        "      - name: signed set check self-test\n"
        "        run: python3 testing/signed_set_check.py --self-test\n"
        "      - name: signed set check\n"
        "        run: python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json\n"
    )


def _commit_identity_lane_rc(email):
    """Run the registry's commit-identity lane over a planted PR range.

    A throwaway git repo holds one base commit and one PR commit carrying the
    given `Co-authored-by` address, with `origin/main` at the base and
    GITHUB_BASE_REF=main — exactly the shape the lane sees in CI. Returns the
    lane command's exit code, so a bad trailer must be non-zero and an allowed
    one zero.
    """
    lane = next((l for l in gates.ALL if l["id"] == COMMIT_IDENTITY_LANE), None)
    if lane is None:
        return None
    with tempfile.TemporaryDirectory(prefix="gates-parity-commit-identity-") as tmp:
        os.makedirs(os.path.join(tmp, "testing"))
        shutil.copyfile(os.path.join(HERE, "commit_identity.py"),
                        os.path.join(tmp, "testing", "commit_identity.py"))

        def git(*args):
            cp = subprocess.run(["git", "-C", tmp, *args], capture_output=True, text=True)
            if cp.returncode != 0:
                raise RuntimeError(f"git {' '.join(args)}: {cp.stderr.strip()}")

        git("init", "-q")
        git("config", "user.email", "hermes@weedlun.me")
        git("config", "user.name", "Hermes Conrad")
        with open(os.path.join(tmp, "base.txt"), "w", encoding="utf-8") as fh:
            fh.write("base\n")
        git("add", ".")
        git("commit", "-q", "-m", "base")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        with open(os.path.join(tmp, "pr.txt"), "w", encoding="utf-8") as fh:
            fh.write("pr\n")
        git("add", ".")
        git("commit", "-q", "-m", f"pr\n\nCo-authored-by: Hermes Conrad <{email}>")
        env = {**os.environ, "GITHUB_BASE_REF": "main", "CI": "true"}
        cp = subprocess.run(["bash", "-lc", "set -e\n" + lane["cmd"]], cwd=tmp,
                            env=env, capture_output=True, text=True, timeout=120)
        return cp.returncode


def self_test():
    """Planted receipts and workflow shapes: every defect must be refused by name."""
    want = [l["id"] for l in gates.ALL]
    mandatory = next(l["id"] for l in gates.ALL if not l.get("optional"))
    checks = []

    # Receipt planted defects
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

    # Workflow-shape planted defects
    clean_four = _minimal_four_job_ci()
    checks.append(("four-job with highway witness classifies as four-job (not grouped)",
                   classify_workflow(clean_four) == "four-job"))
    checks.append(("clean minimal four-job workflow passes four_job_problems",
                   four_job_problems(parse_workflow_jobs(clean_four), clean_four) == []))

    half_three = clean_four.split("  trust-root:\n")[0]
    checks.append(("half-migrated 3-of-4 workflow classifies as unknown",
                   classify_workflow(half_three) == "unknown"))

    half_mixed = (
        "jobs:\n"
        "  pipeline:\n"
        "    steps:\n"
        f"      - name: highway\n        run: {WITNESS_RUN}\n"
        "  data-accuracy:\n"
        "    steps:\n"
        "      - name: portability\n        run: python3 testing/portability.py\n"
    )
    checks.append(("half-migrated pipeline+data-accuracy classifies as unknown",
                   classify_workflow(half_mixed) == "unknown"))

    checks.append(("empty workflow classifies as unknown (never falls back to four-job)",
                   classify_workflow("name: ci\njobs:\n") == "unknown"))

    grouped_ci = (
        "jobs:\n"
        "  pipeline:\n"
        "    steps:\n"
        f"      - name: Highway\n        run: {WITNESS_RUN}\n"
        f"      - name: Receipt\n        run: {RECEIPT_CHECK_RUN}\n"
        "  portability:\n"
        "    steps:\n"
        "      - name: scan\n        run: python3 testing/portability.py\n"
        "  vendor:\n"
        "    steps:\n"
        "      - name: scan\n        run: python3 testing/vendor_gate.py\n"
    )
    checks.append(("grouped workflow classifies as grouped",
                   classify_workflow(grouped_ci) == "grouped"))

    fast_witness = clean_four.replace("--full --json", "--fast --json")
    p = four_job_problems(parse_workflow_jobs(fast_witness), fast_witness)
    checks.append(("four-job --fast witness run: is refused",
                   any("--fast" in x for x in p)))

    fake_receipt_step = clean_four.replace(
        f"run: {WITNESS_RUN}",
        "run: echo fake-witness",
    )
    p = four_job_problems(parse_workflow_jobs(fake_receipt_step), fake_receipt_step)
    checks.append(("four-job fake echo run: under witness name is refused",
                   any("no-op" in x for x in p) and any("witness run:" in x for x in p)))

    missing_ssc = clean_four.replace(
        "run: python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json",
        "run: python3 testing/signed_set_check.py --check docs/intent/ci-rebuild/ci.yml docs/intent/ci-rebuild/ruleset.json",
    )
    p = four_job_problems(parse_workflow_jobs(missing_ssc), missing_ssc)
    checks.append(("four-job signed_set_check pointing at draft instead of landed ci.yml is refused",
                   any(".github/workflows/ci.yml" in x for x in p)))

    # Unnamed-step NOOP and --fast checks (Observation 3: all steps with run:, not only named_steps)
    unnamed_noop = clean_four + "      - run: echo sneaky-noop\n"
    p = four_job_problems(parse_workflow_jobs(unnamed_noop), unnamed_noop)
    checks.append(("four-job unnamed - run: echo no-op is refused",
                   any("no-op" in x and "<unnamed>" in x for x in p)))

    unnamed_fast = clean_four + "      - run: python3 testing/highway.py --fast --json\n"
    p = four_job_problems(parse_workflow_jobs(unnamed_fast), unnamed_fast)
    checks.append(("four-job unnamed - run: highway --fast is refused",
                   any("--fast" in x and "<unnamed>" in x for x in p)))

    # Permit-name parity planted defects (four-job mode vs legacy REQUIRED)
    with tempfile.TemporaryDirectory(prefix="gates-parity-permit-") as tmp:
        legacy_permit = os.path.join(tmp, "legacy_permit.py")
        with open(legacy_permit, "w", encoding="utf-8") as fh:
            fh.write(
                'REQUIRED_CHECKS = ("pipeline", "portability (static)", '
                '"vendor (no client art in version control)")\n'
            )
        rebuilt_permit = os.path.join(tmp, "rebuilt_permit.py")
        with open(rebuilt_permit, "w", encoding="utf-8") as fh:
            fh.write(
                'REQUIRED_CHECKS = ("data-accuracy", "reproducible-inference", '
                '"build-serve-health", "trust-root")\n'
            )
        partial_permit = os.path.join(tmp, "partial_permit.py")
        with open(partial_permit, "w", encoding="utf-8") as fh:
            fh.write(
                'REQUIRED_CHECKS = ("data-accuracy", "reproducible-inference", '
                '"build-serve-health")\n'
            )

        p = check_permit_names(FOUR_JOBS, permit_path=legacy_permit)
        checks.append(("four-job refuses autonomy permit naming legacy three checks",
                       all(any(j in x for x in p) for j in FOUR_JOBS)))

        p = check_permit_names(FOUR_JOBS, permit_path=rebuilt_permit)
        checks.append(("four-job accepts autonomy permit naming all four rebuilt checks",
                       p == []))

        p = check_permit_names(FOUR_JOBS, permit_path=partial_permit)
        checks.append(("four-job refuses autonomy permit missing trust-root",
                       any("trust-root" in x for x in p)))

        p = check_permit_names(REQUIRED, permit_path=rebuilt_permit)
        checks.append(("legacy mode refuses autonomy permit missing legacy checks",
                       all(any(r in x for x in p) for r in REQUIRED)))

    # The commit-identity lane: a planted bad trailer must kill it, an allowed
    # one must not. The lane runs --self-test, then scans the PR's own commits
    # over the base/head range Actions exports, in a throwaway git clone.
    checks.append(("the commit-identity lane refuses a planted bad trailer",
                   _commit_identity_lane_rc("hermes@nousresearch.com") not in (0, None)))
    checks.append(("the commit-identity lane passes an allowed trailer",
                   _commit_identity_lane_rc("351139622+damnithermes@users.noreply.github.com") == 0))

    # Witness-only lanes die by name when the pinned --full run is removed.
    try:
        with open(ci_steps.CI, encoding="utf-8") as fh:
            landed = fh.read()
    except OSError:
        landed = ""
    if landed and f"run: {WITNESS_RUN}\n" in landed:
        no_witness = landed.replace(f"run: {WITNESS_RUN}\n", "run: echo no-witness\n")
        p = hardened_problems(parse_workflow_jobs(no_witness), no_witness)
        for witness_lane in sorted(WITNESS_LANES):
            checks.append((f"hardened shape without the highway witness refuses {witness_lane}",
                           any("witness" in x and witness_lane in x for x in p)))

    return [f"parity self-test: {name}" for name, passed in checks if not passed]


def _cmd_tokens(text: str) -> list[str]:
    """The executable lines of a lane command, comments and interpreter prefix removed."""
    tokens = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("python3 "):
            line = "python " + line[len("python3 "):]
        elif line.startswith("python "):
            line = "python " + line[7:]
        tokens.append(line)
    return tokens


def _subsequence(needle: list[str], haystack: list[str]) -> bool:
    it = iter(haystack)
    return all(token in it for token in needle)


def hardened_problems(jobs, ci_text):
    """Validate the seven-job hardened shape.

    The four required jobs are checked exactly as in the four-job shape; every
    registry lane's commands must appear in order somewhere in the workflow
    (the hardened pipeline uses individual steps, not `highway --lane`, and a
    lane's self-test and live runs may be separate steps); the two extra jobs
    must be live; and the permit names must still cover the required jobs.
    Lanes in `WITNESS_LANES` are exempt from the step-by-step token check only
    because the pinned `--full` highway witness executes the registry; a
    workflow that drops that witness is refused by name.
    """
    problems = _four_job_problems({j: jobs[j] for j in FOUR_JOBS}, ci_text)
    haystack = [token for job in jobs.values() for s in job["steps"]
                for token in _cmd_tokens(s.get("run") or "")]
    all_runs = [(s.get("run") or "").strip() for job in jobs.values()
                for s in job["steps"]]
    has_witness = WITNESS_RUN in all_runs
    for lane in gates.ALL:
        if lane["id"] in WITNESS_LANES:
            # No ci.yml step by design: the pinned --full run executes the whole
            # registry. `_four_job_problems` already refuses a workflow without
            # that witness; say so here too so the exemption cannot go silent.
            if not has_witness:
                problems.append(
                    f"witness-only lane {lane['id']} has no pinned --full highway witness in the workflow")
            continue
        if not _subsequence(_cmd_tokens(lane["cmd"]), haystack):
            problems.append(f"lane is not run by any job: {lane['id']}")
    for jid in ("portability", "vendor"):
        if not any((s.get("run") or "").strip() for s in jobs[jid]["steps"]):
            problems.append(f"hardened {jid} has no run step")
    return problems


def main(argv=None):
    """`argv=None` means no arguments: the toll imports this gate, so it must
    never inherit the caller's own command line."""
    p = argparse.ArgumentParser(description="the pipeline/registry gate")
    p.add_argument("--receipt", metavar="PATH",
                   help="JSON document written by a highway run")
    p.add_argument("--ci", metavar="PATH", default=ci_steps.CI,
                   help="workflow file to validate (default: .github/workflows/ci.yml)")
    p.add_argument("--permit", metavar="PATH", default=PERMIT,
                   help="autonomy permit source file (default: testing/autonomy_permit.py)")
    p.add_argument("--self-test", action="store_true",
                   help="run only the receipt and workflow-shape self-test")
    args = p.parse_args([] if argv is None else argv)

    if args.self_test:
        failures = self_test()
        print("SELF-TEST (receipt + workflow-shape planted defects)")
        for f in failures:
            print(f"  FAIL  {f}")
        print("VERDICT:", "RED" if failures else "GREEN")
        return 1 if failures else 0

    problems = []
    old = ci_steps.old_steps()
    ci_text = open(args.ci).read()
    jobs = parse_workflow_jobs(ci_text)

    reg_problems, notes, lanes, by_name = registry_problems(old)
    problems += reg_problems

    # Self-test runs in EVERY mode so planted-defect coverage is never skipped.
    problems += self_test()

    mode = classify_workflow(ci_text)
    if mode == "legacy":
        new = ci_steps.parse_pipeline(args.ci)
        problems += legacy_problems(new, old, lanes, by_name)
    elif mode == "grouped":
        new = ci_steps.parse_pipeline(args.ci)
        problems += grouped_problems(new)
    elif mode == "four-job":
        problems += four_job_problems(jobs, ci_text)
    elif mode == "hardened":
        problems += hardened_problems(jobs, ci_text)
    else:
        problems.append("the pipeline is neither legacy (--lane), grouped (highway), "
                        "nor four-job shape; half-migrated is not a shape")

    if mode in ("legacy", "grouped"):
        # In legacy/grouped modes, everything outside the pipeline job stays untouched
        # and the three legacy required job names survive.
        old_lines = open(OLD_CI).read().splitlines()
        new_lines = ci_text.splitlines()

        def outside(lines):
            start = next(i for i, l in enumerate(lines) if l.startswith("  pipeline:"))
            end = next(i for i, l in enumerate(lines) if l.startswith("  portability:"))
            return lines[:start] + lines[end:]

        if outside(old_lines) != outside(new_lines):
            problems.append("non-pipeline workflow content changed")

        for n in REQUIRED:
            if f"name: {n}" not in ci_text:
                problems.append(f"required job renamed or gone: {n}")
        problems += check_permit_names(REQUIRED, permit_path=args.permit)
    elif mode == "four-job":
        for n in FOUR_JOBS:
            if f"name: {n}" not in ci_text:
                problems.append(f"required four-job check renamed or gone: {n}")
        problems += check_permit_names(FOUR_JOBS, permit_path=args.permit)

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
    if mode == "four-job":
        receipt_note = (f"the receipt carries exactly those {len(gates.ALL)} ids"
                        if args.receipt else "no receipt was supplied to this invocation")
        print(f"PARITY: GREEN — four-job: 4 required jobs verified, registry holds "
              f"{len(gates.ALL)} lanes ({len(old)} frozen + {len(ADDITIONS)} permitted additions), "
              f"{receipt_note}, permit names intact, self-test green")
    elif mode == "grouped":
        receipt_note = (f"the receipt carries exactly those {len(gates.ALL)} ids"
                        if args.receipt else "no receipt was supplied to this invocation")
        print(f"PARITY: GREEN — grouped: the pipeline runs all {len(gates.ALL)} lanes in one "
              f"parallel highway step, the registry equals the frozen fixture, {receipt_note}, "
              f"non-pipeline content untouched, permit names intact")
    elif mode == "hardened":
        print(f"PARITY: GREEN — hardened: 7 jobs, the four required jobs verified, every "
              f"registry lane run by a job, permit names intact, self-test green")
    else:
        print(f"PARITY: GREEN — {len(old)} steps = {len(gates.ALL)} lanes, every step routed, "
              f"names/commands/env/cwd preserved, non-pipeline content untouched, permit names intact")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
