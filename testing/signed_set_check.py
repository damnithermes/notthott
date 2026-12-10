#!/usr/bin/env python3
"""signed_set_check.py — verify the Stage-1 signed set against the landed files.

The Stage-1 signed set is the ci.yml, ruleset.json, and adaptation diffs.
This gate verifies:
  1. ci.yml has exactly the four jobs defined in ruleset.json
  2. Each job has steps that match the Gate Script Mapping
  3. Every script with a registry self-test form runs it
  4. trustprobes.py and signed_set_check.py present in trust-root

Run:
  python3 testing/signed_set_check.py --self-test    planted defects
  python3 testing/signed_set_check.py --check CI RULESET    compare CI.yml and ruleset

Exit: 0 green, 1 red.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI_PATH = ROOT / "docs" / "intent" / "ci-rebuild" / "ci.yml"
RULESET_PATH = ROOT / "docs" / "intent" / "ci-rebuild" / "ruleset.json"


def parse_ci(path):
    """Parse the ci.yml without a YAML dependency."""
    lines = open(path).read().splitlines()
    jobs = {}
    current_job = None
    current_step = None
    in_jobs_section = False
    for line in lines:
        # Detect start of jobs section
        if re.match(r"^jobs:\s*$", line):
            in_jobs_section = True
            continue
        if not in_jobs_section:
            continue
        # End of jobs section (another top-level key)
        if re.match(r"^[a-zA-Z]", line):
            in_jobs_section = False
            continue
        # Match job names (2-space indented)
        match = re.match(r"^  ([a-z-]+):\s*$", line)
        if match:
            current_job = match.group(1)
            jobs[current_job] = {"steps": []}
            current_step = None
            continue
        if current_job is None:
            continue
        # Capture step name (6-space indented)
        if re.match(r"^      - name: ", line):
            name = re.match(r"^      - name: (.*)\s*$", line).group(1).strip()
            current_step = {"name": name, "run": ""}
            jobs[current_job]["steps"].append(current_step)
            continue
        # Capture run field if we're in a step
        if current_step is not None:
            run_match = re.match(r"^        run:\s*(.*)$", line)
            if run_match:
                current_step["run"] = run_match.group(1).strip()
            # Handle multiline run (indented with 10 spaces)
            elif re.match(r"^          ", line) and current_step.get("run"):
                current_step["run"] += "\n" + line[10:]
    return jobs


def parse_ruleset(path):
    """Parse the ruleset.json."""
    with open(path) as f:
        return json.load(f)


def check_jobs_match_ruleset(jobs, ruleset):
    """Verify the four required jobs are present and no others."""
    required = set(ruleset.get("required_checks", []))
    actual = set(jobs.keys())
    problems = []
    if required != actual:
        missing = required - actual
        extra = actual - required
        if missing:
            problems.append(f"missing required job(s): {', '.join(missing)}")
        if extra:
            problems.append(f"unexpected job(s): {', '.join(extra)}")
    return problems


def check_self_tests(jobs, gates):
    """Verify every script with a registry self-test form runs it."""
    problems = []
    # Build a map of script basename to whether it has --self-test in registry
    scripts_with_self_test = {}
    for lane in gates:
        cmd = lane.get("cmd", "")
        if "--self-test" in cmd:
            # Extract the script basename
            match = re.search(r"python(?:3)?\s+testing/(\S+?)(?:\.py)?", cmd)
            if match:
                script_name = match.group(1)
                scripts_with_self_test[script_name] = True
    
    # Check each step in jobs
    for job_name, job in jobs.items():
        for step in job["steps"]:
            run = step.get("run", "")
            # Check each script that has self-test in registry
            for script in scripts_with_self_test:
                # Look for "python3 testing/script.py" but NOT "--self-test"
                if re.search(rf"python3\s+testing/{script}(\.py)?\s", run):
                    if "--self-test" not in run:
                        problems.append(f"testing/{script}.py should have --self-test step in {job_name}")
    
    return problems


def check_trust_root(jobs):
    """Verify trustprobes.py and signed_set_check.py present in trust-root."""
    problems = []
    trust_root = jobs.get("trust-root", {})
    trust_steps = " ".join(s.get("run", "") for s in trust_root.get("steps", []))
    
    if "trustprobes.py" not in trust_steps:
        problems.append("trustprobes.py missing from trust-root")
    if "signed_set_check.py" not in trust_steps:
        problems.append("signed_set_check.py missing from trust-root")
    
    return problems


def check_coverage(jobs):
    """Verify every script in the Gate Script Mapping has a step."""
    # Gate Script Mapping from ci-rebuild.md
    MAPPING = {
        "data-accuracy": [
            "absence_gate.py", "card_contract.py", "census.py", "capability_gate.py",
            "claims.py", "coverage_gate.py", "data_census.py", "design_gate.py",
            "layout_gate.py", "docs_gate.py", "no_model_gate.py", "numbers_gate.py",
            "portability.py", "style_gate.py", "precedence_gate.py", "refusal_census.py",
            "roadmap_gate.py", "roadmap_snapshot.py", "vendor_gate.py", "worker_env_gate.py",
        ],
        "reproducible-inference": [
            "auction_stress.py", "autonomy_check.py", "determinism.py", "import_stress.py",
            "corpus_intake.py", "torture_loop.py", "issue_links.py", "learning_gate.py",
            "search_eval.py", "autonomy_runner.py", "hand_step_ledger.py",
            "queue_watchdog.py", "stale_card_reaper.py", "process_watchdog.py",
            "agy_verdict.py", "agy_packet.py", "pr_preflight.py", "pr_triage.py",
            "torture_probe.py", "money_contract.py", "question_gate.py", "ask_eval.py",
            "loop_export.py", "loop_watchdog.py", "highway.py", "gates_parity.py",
        ],
        "build-serve-health": [
            "addon_release.py", "avatar_geoset.py", "changelog.py", "link_gate.py",
            "map_gate.py", "mapping_gate.py", "serve_gate.py", "site_gates.py",
            "serve.py", "provenance_gate.py", "price_history_gate.py", "price_supply_gate.py",
            "quest_log_coverage_gate.py", "trainer_services_gate.py", "reputation_standing_gate.py",
            "item_repair_cost_gate.py",
        ],
        "trust-root": [
            "autonomy_permit.py", "land.py", "merge_pr.py", "promote.py",
            "triage.py", "trust_root.py", "trustprobes.py", "signed_set_check.py",
        ],
    }
    
    problems = []
    for job_name, expected_scripts in MAPPING.items():
        job = jobs.get(job_name, {})
        job_steps = " ".join(s.get("run", "") for s in job.get("steps", []))
        for script in expected_scripts:
            # Check for both "script.py" and "testing/script.py" patterns
            if script not in job_steps and f"testing/{script}" not in job_steps:
                problems.append(f"missing {script} in {job_name}")
    
    return problems


def planted_failures():
    """Planted defects for self-test; each must go red naming its reason."""
    failures = []
    
    # 1. Missing required job - check for trust-root in jobs
    tmp = Path(tempfile.mkdtemp(prefix="signed-set-check-test-"))
    try:
        ci_bad = tmp / "ci-bad.yml"
        ci_bad.write_text("""name: ci
jobs:
  data-accuracy:
    steps:
      - name: test
        run: echo test
  reproducible-inference:
    steps:
      - name: test
        run: echo test
  build-serve-health:
    steps:
      - name: test
        run: echo test
""")
        ruleset = {"required_checks": ["data-accuracy", "reproducible-inference", 
                                       "build-serve-health", "trust-root"]}
        jobs = parse_ci(str(ci_bad))
        p = check_jobs_match_ruleset(jobs, ruleset)
        failures.append(("missing trust-root job", "trust-root" in str(p)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    
    # 2. Extra unexpected job
    tmp = Path(tempfile.mkdtemp(prefix="signed-set-check-test-"))
    try:
        ci_bad = tmp / "ci-bad.yml"
        ci_bad.write_text("""name: ci
jobs:
  data-accuracy:
    steps:
      - name: test
        run: echo test
  reproducible-inference:
    steps:
      - name: test
        run: echo test
  build-serve-health:
    steps:
      - name: test
        run: echo test
  trust-root:
    steps:
      - name: test
        run: echo test
  extra-job:
    steps:
      - name: test
        run: echo test
""")
        ruleset = {"required_checks": ["data-accuracy", "reproducible-inference",
                                       "build-serve-health", "trust-root"]}
        jobs = parse_ci(str(ci_bad))
        p = check_jobs_match_ruleset(jobs, ruleset)
        failures.append(("extra unexpected job", "unexpected" in str(p)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    
    # 3. Missing trustprobes.py in trust-root
    tmp = Path(tempfile.mkdtemp(prefix="signed-set-check-test-"))
    try:
        ci_bad = tmp / "ci-bad.yml"
        ci_bad.write_text("""name: ci
jobs:
  data-accuracy:
    steps:
      - name: test
        run: echo test
  reproducible-inference:
    steps:
      - name: test
        run: echo test
  build-serve-health:
    steps:
      - name: test
        run: echo test
  trust-root:
    steps:
      - name: test
        run: python3 testing/trust_root.py --self-test
""")
        jobs = parse_ci(str(ci_bad))
        p = check_trust_root(jobs)
        failures.append(("missing trustprobes.py", "trustprobes.py" in str(p)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    
    # 4. Missing signed_set_check.py in trust-root
    tmp = Path(tempfile.mkdtemp(prefix="signed-set-check-test-"))
    try:
        ci_bad = tmp / "ci-bad.yml"
        ci_bad.write_text("""name: ci
jobs:
  data-accuracy:
    steps:
      - name: test
        run: echo test
  reproducible-inference:
    steps:
      - name: test
        run: echo test
  build-serve-health:
    steps:
      - name: test
        run: echo test
  trust-root:
    steps:
      - name: test
        run: python3 testing/trustprobes.py --self-test
""")
        jobs = parse_ci(str(ci_bad))
        p = check_trust_root(jobs)
        failures.append(("missing signed_set_check.py", "signed_set_check.py" in str(p)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    
    return failures


def self_test():
    """Run planted defects; each must go red naming its reason."""
    failures = planted_failures()
    
    print("SELF-TEST (planted defects)")
    all_passed = True
    for name, passed in failures:
        status = "PASS" if passed else "FAIL"
        print(f"  {status}: {name}")
        if not passed:
            all_passed = False
    
    print("VERDICT:", "GREEN" if all_passed else "RED")
    return 0 if all_passed else 1


def check_ci_ruleset(ci_path, ruleset_path):
    """Check that ci.yml and ruleset.json are consistent."""
    import gates
    
    problems = []
    jobs = parse_ci(ci_path)
    ruleset = parse_ruleset(ruleset_path)
    
    p = check_jobs_match_ruleset(jobs, ruleset)
    problems.extend(p)
    
    p = check_trust_root(jobs)
    problems.extend(p)
    
    p = check_coverage(jobs)
    problems.extend(p)
    
    # Load gates registry
    import gates as gates_mod
    gates_all = gates_mod.ALL
    
    p = check_self_tests(jobs, gates_all)
    problems.extend(p)
    
    if problems:
        print("CHECK: RED")
        for prob in problems:
            print(f"  - {prob}")
        return 1
    
    print("CHECK: GREEN")
    print(f"  ci.yml has {len(jobs)} jobs")
    print(f"  ruleset.json has {len(ruleset.get('required_checks', []))} required checks")
    print("  All checks consistent")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="verify the Stage-1 signed set")
    p.add_argument("--self-test", action="store_true", help="run self-test")
    p.add_argument("--check", nargs=2, metavar=("CI", "RULESET"),
                   help="check CI.yml and ruleset.json")
    args = p.parse_args(argv)
    
    if args.self_test:
        return self_test()
    if args.check:
        return check_ci_ruleset(args.check[0], args.check[1])
    
    print("Usage: python3 testing/signed_set_check.py --self-test | --check CI RULESET")
    return 2


if __name__ == "__main__":
    sys.exit(main())
