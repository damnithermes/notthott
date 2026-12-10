#!/usr/bin/env python3
"""signed_set_check.py — verify the Stage-1 signed set against the landed files.

The Stage-1 signed set consists of:
  - the workflow file (landed at `.github/workflows/ci.yml` in Stage-3;
    drafted at `docs/intent/ci-rebuild/ci.yml` during branch rehearsal)
  - the GitHub Rulesets API payload (`docs/intent/ci-rebuild/ruleset.json`)
  - every adaptation patch in `docs/intent/ci-rebuild/signed-adaptations/`
  - this verifier (`testing/signed_set_check.py`) itself
  - the signed sha256 digest manifest (`docs/intent/ci-rebuild/signed-manifest.json`)
    whose digests the owner's Stage-1 signature covers.

On `--check`, this gate verifies:
  1. sha256 binding against `signed-manifest.json`:
       - this verifier's OWN bytes (`Path(__file__).resolve()`)
       - the target workflow file (`.github/workflows/ci.yml` in Stage-3)
       - the ruleset payload (`ruleset.json`)
       - every adaptation patch in `signed-adaptations/` (no mismatch, no missing,
         no unlisted patches)
       - `git apply --check` of every adaptation patch against a scratch worktree
         of `base_commit`, verifying the post-patch digest matches the manifest
       - every LANDED target file's sha256 in the repository against the signed
         post-patch digest in the manifest
  2. `ruleset.json` is a valid GitHub Rulesets API payload:
       - target=branch, enforcement=active, conditions on refs/heads/main
       - `conditions.ref_name.exclude` does not include or pattern-match
         `refs/heads/main`
       - NO admin bypass (`bypass_actors` absent or empty)
       - rules: required_status_checks (strict, 4 contexts), pull_request
         (0 approvals, no code-owner review), non_fast_forward, deletion
  3. The workflow has exactly the four jobs named by `ruleset.json`
  4. Every script in the canonical Gate Script Mapping is present in its job
     and no unmapped scripts appear (including unnamed `- run:` steps and
     chained `&&` / `||` / `;` commands)
  5. Every script invoked in the workflow whose registry lane defines
     `--self-test` has a `--self-test` step in that job (without falsely
     flagging valid flagged invocations alongside it, and without letting a
     chained command credit another script's `--self-test`)
  6. `testing/trustprobes.py` (both live invocation without `--self-test` AND
     `--self-test`) and `testing/signed_set_check.py` (`--self-test` AND
     `--check` targeting `.github/workflows/ci.yml`) are present in `trust-root`

Usage:
  python3 testing/signed_set_check.py --self-test
  python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json
  # Pre-Stage-3 branch rehearsal (pass draft path explicitly):
  python3 testing/signed_set_check.py --check docs/intent/ci-rebuild/ci.yml docs/intent/ci-rebuild/ruleset.json

Exit: 0 green, 1 red, 2 usage.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LANDED_CI = ROOT / ".github" / "workflows" / "ci.yml"
DEFAULT_RULESET = ROOT / "docs" / "intent" / "ci-rebuild" / "ruleset.json"
DEFAULT_MANIFEST = ROOT / "docs" / "intent" / "ci-rebuild" / "signed-manifest.json"
DEFAULT_ADAPTATIONS = ROOT / "docs" / "intent" / "ci-rebuild" / "signed-adaptations"

MANIFEST_SCHEMA = "ci-rebuild-signed-set/1"

# Matches `python` / `python3` followed by a repo-relative `.py` script path.
SCRIPT_RE = re.compile(r"\bpython3?\s+([^\s'\"`]+\.py)\b(.*)")
CHAIN_SPLIT_RE = re.compile(r"(?:&&|\|\||;)")
SELF_TEST_FLAG_RE = re.compile(r"(?:^|\s)--self-test(?:\s|$)")
NON_LIVE_PROBES_FLAG_RE = re.compile(
    r"(?:^|\s)(?:--self-test|--replay|--header|--check-bindings|--help|-h)(?:\s|$)"
)
STEP_MAPPING_KEYS = frozenset({
    "name", "id", "if", "uses", "with", "run", "shell", "env",
    "working-directory", "continue-on-error", "timeout-minutes",
})

# Canonical Gate Script Mapping — aligned exactly with docs/intent/ci-rebuild.md
# and docs/intent/ci-rebuild/ci.yml (including the 10 non-testing scripts and
# trustprobes.py + signed_set_check.py in trust-root).
MAPPING: dict[str, tuple[str, ...]] = {
    "data-accuracy": (
        "testing/absence_gate.py",
        "testing/capability_gate.py",
        "testing/card_contract.py",
        "testing/census.py",
        "testing/claims.py",
        "testing/coverage_gate.py",
        "testing/data_census.py",
        "testing/design_capture.py",
        "testing/design_gate.py",
        "testing/docs_gate.py",
        "testing/layout_gate.py",
        "testing/no_model_gate.py",
        "testing/numbers_gate.py",
        "testing/portability.py",
        "testing/precedence_gate.py",
        "testing/refusal_census.py",
        "testing/roadmap_gate.py",
        "testing/roadmap_snapshot.py",
        "testing/style_gate.py",
        "testing/vendor_gate.py",
        "testing/worker_env_gate.py",
        "wow-sync/router/scripts/client_build_probe.py",
        "wow-sync/router/scripts/fetch_pages.py",
        "wow-sync/router/scripts/test_item_source_overlay.py",
    ),
    "reproducible-inference": (
        "lab/auction/forge.py",
        "testing/agy_packet.py",
        "testing/agy_verdict.py",
        "testing/ask_eval.py",
        "testing/auction_stress.py",
        "testing/autonomy_check.py",
        "testing/autonomy_runner.py",
        "testing/corpus_intake.py",
        "testing/determinism.py",
        "testing/gates_parity.py",
        "testing/hand_step_ledger.py",
        "testing/highway.py",
        "testing/import_stress.py",
        "testing/issue_links.py",
        "testing/learning_gate.py",
        "testing/loop_export.py",
        "testing/loop_watchdog.py",
        "testing/money_contract.py",
        "testing/pr_preflight.py",
        "testing/pr_triage.py",
        "testing/process_watchdog.py",
        "testing/question_gate.py",
        "testing/queue_watchdog.py",
        "testing/search_eval.py",
        "testing/stale_card_reaper.py",
        "testing/torture_loop.py",
        "testing/torture_probe.py",
        "wow-auction/router/scripts/ah_settings.py",
        "wow-leveling/router/scripts/char_guide.py",
        "wow-leveling/router/scripts/gps/forge_plan.py",
        "wow-leveling/router/scripts/quest_endpoints.py",
        "wow-leveling/router/scripts/smoke_check.py",
        "wow-timeline/tests/test_ledger.py",
    ),
    "build-serve-health": (
        "testing/addon_release.py",
        "testing/avatar_geoset.py",
        "testing/changelog.py",
        "testing/item_repair_cost_gate.py",
        "testing/link_gate.py",
        "testing/map_gate.py",
        "testing/mapping_gate.py",
        "testing/price_history_gate.py",
        "testing/price_supply_gate.py",
        "testing/provenance_gate.py",
        "testing/quest_log_coverage_gate.py",
        "testing/reputation_standing_gate.py",
        "testing/serve.py",
        "testing/serve_gate.py",
        "testing/site_gates.py",
        "testing/trainer_services_gate.py",
    ),
    "trust-root": (
        "testing/autonomy_permit.py",
        "testing/land.py",
        "testing/merge_pr.py",
        "testing/promote.py",
        "testing/signed_set_check.py",
        "testing/triage.py",
        "testing/trust_root.py",
        "testing/trustprobes.py",
    ),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strip_outer_quotes(text: str) -> str:
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    return text


def parse_ci(path: str | Path) -> dict[str, dict]:
    """Parse workflow jobs and steps without a YAML dependency.

    Recognizes named steps (`- name:`), unnamed `- run:` steps (single-line and
    multiline block scalars), and steps opened by other keys (`- id:`, `- env:`,
    `- if:`) that carry a subsequent `run:` key.
    """
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    jobs: dict[str, dict] = {}
    current_job = None
    current_step = None
    in_jobs_section = False
    in_multiline_run = False
    multiline_min_indent = 10
    multiline_allow_eight = False
    multiline_block_indent: int | None = None
    multiline_buf: list[str] = []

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
            in_jobs_section = True
            continue
        if not in_jobs_section:
            continue
        if re.match(r"^[a-zA-Z_]", line):
            in_jobs_section = False
            current_job = None
            current_step = None
            continue

        match = re.match(r"^  ([a-zA-Z0-9_-]+):\s*$", line)
        if match:
            current_job = match.group(1)
            jobs[current_job] = {"name": current_job, "steps": []}
            current_step = None
            continue
        if current_job is None:
            continue

        jname = re.match(r"^    name:\s*(.+?)\s*$", line)
        if jname:
            jobs[current_job]["name"] = _strip_outer_quotes(jname.group(1))
            continue

        step_name = re.match(r"^      - name:\s*(.+?)\s*$", line)
        if step_name:
            current_step = {
                "name": _strip_outer_quotes(step_name.group(1)),
                "run": "",
            }
            jobs[current_job]["steps"].append(current_step)
            continue

        if re.match(r"^      - run:\s*\|[-+]?\s*$", line):
            current_step = {"name": "", "run": ""}
            jobs[current_job]["steps"].append(current_step)
            in_multiline_run = True
            multiline_min_indent = 9
            multiline_allow_eight = True
            multiline_block_indent = None
            multiline_buf = []
            continue

        unnamed_run = re.match(r"^      - run:\s*(.+?)\s*$", line)
        if unnamed_run:
            current_step = {
                "name": "",
                "run": _strip_outer_quotes(unnamed_run.group(1)),
            }
            jobs[current_job]["steps"].append(current_step)
            continue

        if re.match(r"^      - uses:\s*", line):
            current_step = None
            continue

        if re.match(r"^      - [a-zA-Z_][a-zA-Z0-9_-]*:\s*", line):
            current_step = {"name": "", "run": ""}
            jobs[current_job]["steps"].append(current_step)
            continue

        if current_step is not None:
            sub_name = re.match(r"^        name:\s*(.+?)\s*$", line)
            if sub_name and not current_step["name"]:
                current_step["name"] = _strip_outer_quotes(sub_name.group(1))
                continue
            if re.match(r"^        run:\s*\|[-+]?\s*$", line):
                in_multiline_run = True
                multiline_min_indent = 9
                multiline_allow_eight = False
                multiline_block_indent = None
                multiline_buf = []
                continue
            run_match = re.match(r"^        run:\s*(.+?)\s*$", line)
            if run_match:
                current_step["run"] = _strip_outer_quotes(run_match.group(1))

    finish_multiline()
    return jobs


def parse_ruleset(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def extract_required_checks(ruleset: dict) -> list[str]:
    """Extract required status check contexts from a GitHub Rulesets API payload."""
    for rule in ruleset.get("rules") or []:
        if isinstance(rule, dict) and rule.get("type") == "required_status_checks":
            params = rule.get("parameters") or {}
            checks = params.get("required_status_checks") or []
            return [c["context"] for c in checks if isinstance(c, dict) and isinstance(c.get("context"), str)]
    return []


def _exclude_matches_main(pattern: str) -> bool:
    """Return True if a GitHub ruleset ref_name.exclude entry excludes refs/heads/main."""
    if pattern in ("refs/heads/main", "~DEFAULT_BRANCH", "~ALL"):
        return True
    if fnmatch.fnmatchcase("refs/heads/main", pattern):
        return True
    if "/" not in pattern and fnmatch.fnmatchcase("main", pattern):
        return True
    return False


def check_ruleset_payload(ruleset: dict) -> list[str]:
    """Verify ruleset.json is a valid GitHub Rulesets API payload with NO admin bypass."""
    problems = []
    if ruleset.get("target") != "branch":
        problems.append(f"ruleset target is {ruleset.get('target')!r}, expected 'branch'")
    if ruleset.get("enforcement") != "active":
        problems.append(f"ruleset enforcement is {ruleset.get('enforcement')!r}, expected 'active'")

    conditions = ruleset.get("conditions") or {}
    ref_name = conditions.get("ref_name") or {}
    includes = ref_name.get("include") or []
    if "refs/heads/main" not in includes:
        problems.append("ruleset conditions.ref_name.include must contain 'refs/heads/main'")

    excludes = ref_name.get("exclude")
    if excludes is not None:
        if not isinstance(excludes, list):
            problems.append(
                f"ruleset conditions.ref_name.exclude must be a list, got {type(excludes).__name__}"
            )
        else:
            for pat in excludes:
                if not isinstance(pat, str):
                    problems.append(
                        f"ruleset conditions.ref_name.exclude entry must be a string, got {pat!r}"
                    )
                elif _exclude_matches_main(pat):
                    problems.append(
                        f"ruleset conditions.ref_name.exclude pattern {pat!r} excludes refs/heads/main"
                    )

    bypass = ruleset.get("bypass_actors")
    if bypass:
        problems.append(f"ruleset must not define bypass_actors (no admin bypass); got {bypass!r}")

    rules = ruleset.get("rules")
    if not isinstance(rules, list) or not rules:
        return problems + ["ruleset has no rules list"]

    by_type = {r.get("type"): r for r in rules if isinstance(r, dict)}
    for required_type in ("deletion", "non_fast_forward", "pull_request", "required_status_checks"):
        if required_type not in by_type:
            problems.append(f"ruleset missing required rule type: {required_type}")

    pr_rule = by_type.get("pull_request")
    if pr_rule:
        params = pr_rule.get("parameters") or {}
        if params.get("require_code_owner_review") is not False:
            problems.append("ruleset pull_request rule must set require_code_owner_review: false")
        if params.get("required_approving_review_count") != 0:
            problems.append("ruleset pull_request rule must set required_approving_review_count: 0")

    rsc_rule = by_type.get("required_status_checks")
    if rsc_rule:
        params = rsc_rule.get("parameters") or {}
        if params.get("strict_required_status_checks_policy") is not True:
            problems.append("ruleset required_status_checks must set strict_required_status_checks_policy: true")
        contexts = extract_required_checks(ruleset)
        if not contexts:
            problems.append("ruleset required_status_checks defines no contexts")

    return problems


def check_manifest_digests(
    ci_path: Path,
    ruleset_path: Path,
    manifest_path: Path,
    adaptations_dir: Path,
    verifier_path: Path | None = None,
    repo_root: Path | None = None,
) -> list[str]:
    """Compare sha256 of verifier, workflow, ruleset, patches, and LANDED target files.

    Before trusting post-patch target digests, checks out `base_commit` from the
    manifest into a scratch worktree, verifies every patch with `git apply --check`,
    applies it to compute the exact post-patch bytes, verifies the manifest's
    post-patch digest matches those bytes, and verifies the landed target file in
    `repo_root` matches that exact digest.
    """
    problems = []
    root = (repo_root if repo_root is not None else ROOT).resolve()
    if not manifest_path.is_file():
        return [f"signed manifest missing: {manifest_path}"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"cannot read signed manifest {manifest_path}: {exc}"]

    if manifest.get("schema") != MANIFEST_SCHEMA:
        problems.append(
            f"signed manifest schema is {manifest.get('schema')!r}, expected {MANIFEST_SCHEMA!r}"
        )

    # 1. Verifier's OWN bytes must match the signed manifest.
    self_file = verifier_path if verifier_path is not None else Path(__file__).resolve()
    verifier_entry = manifest.get("verifier") or {}
    want_self = verifier_entry.get("sha256")
    if not want_self:
        problems.append("signed manifest omits verifier.sha256 for testing/signed_set_check.py")
    elif not self_file.is_file():
        problems.append(f"verifier file missing: {self_file}")
    else:
        got_self = sha256_file(self_file)
        if got_self != want_self:
            problems.append(
                f"testing/signed_set_check.py sha256 mismatch: got {got_self}, manifest pins {want_self}"
            )

    # 2. Target workflow file bytes.
    want_ci = manifest.get("workflow_sha256")
    if not want_ci:
        problems.append("signed manifest omits workflow_sha256")
    elif not ci_path.is_file():
        problems.append(f"workflow file missing: {ci_path}")
    else:
        got_ci = sha256_file(ci_path)
        if got_ci != want_ci:
            problems.append(
                f"workflow ({ci_path}) sha256 mismatch: got {got_ci}, manifest pins {want_ci}"
            )

    # 3. Ruleset payload bytes.
    want_ruleset = manifest.get("ruleset_sha256")
    if not want_ruleset:
        problems.append("signed manifest omits ruleset_sha256")
    elif not ruleset_path.is_file():
        problems.append(f"ruleset file missing: {ruleset_path}")
    else:
        got_ruleset = sha256_file(ruleset_path)
        if got_ruleset != want_ruleset:
            problems.append(
                f"ruleset ({ruleset_path}) sha256 mismatch: got {got_ruleset}, manifest pins {want_ruleset}"
            )

    # 4. Every adaptation patch (exact set + patch sha256 + base_commit apply check + landed target sha256).
    expected_patches = manifest.get("adaptations")
    if not isinstance(expected_patches, dict) or not expected_patches:
        problems.append("signed manifest has empty or missing adaptations map")
        return problems

    if not adaptations_dir.is_dir():
        problems.append(f"adaptations directory missing: {adaptations_dir}")
        return problems

    actual_patch_files = {p.name: p for p in sorted(adaptations_dir.glob("*.patch"))}
    parsed_entries: dict[str, dict] = {}
    for name, raw_entry in sorted(expected_patches.items()):
        pfile = actual_patch_files.get(name)
        if pfile is None:
            problems.append(f"signed adaptation patch missing: {name}")
            continue
        if not isinstance(raw_entry, dict):
            problems.append(
                f"adaptation entry {name} must be an object with patch_sha256 and targets"
            )
            continue
        want_patch = raw_entry.get("patch_sha256")
        targets = raw_entry.get("targets")
        if not isinstance(want_patch, str) or not want_patch:
            problems.append(f"adaptation entry {name} omits patch_sha256")
        else:
            got_digest = sha256_file(pfile)
            if got_digest != want_patch:
                problems.append(
                    f"adaptation patch {name} sha256 mismatch: got {got_digest}, manifest pins {want_patch}"
                )
        if not isinstance(targets, dict) or not targets:
            problems.append(f"adaptation entry {name} omits post-patch targets digest map")
            continue
        parsed_entries[name] = raw_entry

    for name in sorted(set(actual_patch_files) - set(expected_patches)):
        problems.append(f"unlisted adaptation patch outside signed manifest: {name}")

    # 5. Read base_commit and verify every patch applies cleanly onto a scratch
    #    worktree of base_commit, reproduces the manifest's post-patch target
    #    digests, and matches the LANDED target files in repo_root.
    base_commit = manifest.get("base_commit")
    if not isinstance(base_commit, str) or not base_commit.strip():
        problems.append("signed manifest omits base_commit")
        return problems
    base_commit = base_commit.strip()

    rev = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", f"{base_commit}^{{commit}}"],
        capture_output=True, text=True, timeout=60,
    )
    if rev.returncode != 0:
        problems.append(
            f"signed manifest base_commit {base_commit!r} not found in repo {root}: "
            f"{(rev.stderr or rev.stdout).strip()}"
        )
        return problems

    wt_parent = Path(tempfile.mkdtemp(prefix="signed-set-base-"))
    wt_dir = wt_parent / "tree"
    wt_created = False
    try:
        add_proc = subprocess.run(
            ["git", "-C", str(root), "worktree", "add", "--detach", str(wt_dir), base_commit],
            capture_output=True, text=True, timeout=120,
        )
        if add_proc.returncode != 0:
            problems.append(
                f"cannot create scratch worktree for base_commit {base_commit}: "
                f"{(add_proc.stderr or add_proc.stdout).strip()}"
            )
            return problems
        wt_created = True

        for name, entry in sorted(parsed_entries.items()):
            pfile = actual_patch_files[name]
            patch_abs = str(pfile.resolve())
            targets = entry["targets"]

            chk = subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--check", patch_abs],
                capture_output=True, text=True, timeout=60,
            )
            if chk.returncode != 0:
                problems.append(
                    f"adaptation patch {name} fails git apply --check on base_commit {base_commit}: "
                    f"{(chk.stderr or chk.stdout).strip()}"
                )
                continue

            app = subprocess.run(
                ["git", "-C", str(wt_dir), "apply", patch_abs],
                capture_output=True, text=True, timeout=60,
            )
            if app.returncode != 0:
                problems.append(
                    f"adaptation patch {name} failed git apply on base_commit {base_commit}: "
                    f"{(app.stderr or app.stdout).strip()}"
                )
                continue

            try:
                st = subprocess.run(
                    ["git", "-C", str(wt_dir), "status", "--porcelain", "-z", "-uall"],
                    capture_output=True, timeout=60,
                )
                touched: set[str] = set()
                for rec in st.stdout.split(b"\0"):
                    if len(rec) > 3:
                        touched.add(rec[3:].decode("utf-8"))

                declared = set(targets.keys())
                for rel in sorted(touched - declared):
                    problems.append(
                        f"adaptation patch {name} touches undeclared target file not in manifest: {rel}"
                    )
                for rel in sorted(declared - touched):
                    problems.append(
                        f"manifest target {rel} for {name} was not modified or created by the patch"
                    )

                for rel, want_target_sha in sorted(targets.items()):
                    if not isinstance(want_target_sha, str) or not want_target_sha:
                        problems.append(
                            f"manifest target {rel} for {name} has empty or invalid sha256"
                        )
                        continue
                    if rel not in touched:
                        continue
                    patched_file = wt_dir / rel
                    if not patched_file.is_file():
                        problems.append(
                            f"post-patch target {rel} from {name} is missing after git apply"
                        )
                        continue
                    expected_from_patch = sha256_file(patched_file)
                    if expected_from_patch != want_target_sha:
                        problems.append(
                            f"manifest post-patch digest stale for {rel} ({name}): "
                            f"patch on {base_commit} produces {expected_from_patch}, manifest pins {want_target_sha}"
                        )
                    landed_file = root / rel
                    if not landed_file.is_file():
                        problems.append(
                            f"landed target file missing for {name}: {rel}"
                        )
                    else:
                        got_landed = sha256_file(landed_file)
                        if got_landed != want_target_sha:
                            problems.append(
                                f"landed target file {rel} ({name}) sha256 mismatch: "
                                f"got {got_landed}, manifest pins {want_target_sha}"
                            )
            finally:
                subprocess.run(
                    ["git", "-C", str(wt_dir), "checkout", "--", "."],
                    capture_output=True, timeout=60,
                )
                subprocess.run(
                    ["git", "-C", str(wt_dir), "clean", "-fd"],
                    capture_output=True, timeout=60,
                )
    finally:
        if wt_created:
            subprocess.run(
                ["git", "-C", str(root), "worktree", "remove", "--force", str(wt_dir)],
                capture_output=True, timeout=60,
            )
        shutil.rmtree(wt_parent, ignore_errors=True)

    return problems


def check_jobs_match_ruleset(jobs: dict[str, dict], ruleset: dict) -> list[str]:
    """Verify the four required jobs are present, named consistently, and no others."""
    required = set(extract_required_checks(ruleset))
    actual = set(jobs.keys())
    problems = []
    if required != actual:
        missing = sorted(required - actual)
        extra = sorted(actual - required)
        if missing:
            problems.append(f"missing required job(s): {', '.join(missing)}")
        if extra:
            problems.append(f"unexpected job(s): {', '.join(extra)}")
    for jid, job in jobs.items():
        if job.get("name") and job["name"] != jid:
            problems.append(f"job {jid} display name {job['name']!r} != job key {jid!r}")
    return problems


def extract_invoked_commands(run_text: str) -> list[tuple[str, str]]:
    """Return [(script_path, args_text), ...] from a step's `run:` command.

    Splits each line on `&&`, `||`, and `;` before matching SCRIPT_RE so chained
    commands credit each script only with its own flags and drop nothing.
    """
    found: list[tuple[str, str]] = []
    for line in run_text.splitlines():
        stripped_line = line.strip()
        if not stripped_line or stripped_line.startswith("#"):
            continue
        for segment in CHAIN_SPLIT_RE.split(line):
            seg = segment.strip()
            if not seg or seg.startswith("#"):
                continue
            m = SCRIPT_RE.search(seg)
            if m:
                found.append((m.group(1), m.group(2).strip()))
    return found


def extract_invoked_scripts(run_text: str) -> list[tuple[str, bool]]:
    """Return [(script_path, has_self_test), ...] from a step's `run:` command."""
    return [
        (script_path, bool(SELF_TEST_FLAG_RE.search(rest)))
        for script_path, rest in extract_invoked_commands(run_text)
    ]


def registry_self_test_scripts(gates_list) -> set[str]:
    """Return every script path whose registry lane command runs `--self-test`."""
    scripts: set[str] = set()
    for lane in gates_list:
        cmd = lane.get("cmd", "")
        for script_path, has_st in extract_invoked_scripts(cmd):
            if has_st:
                scripts.add(script_path)
    return scripts


def check_self_tests(jobs: dict[str, dict], gates_list) -> list[str]:
    """Require a `--self-test` step for every script whose registry lane defines one.

    Does NOT flag valid flagged invocations (e.g. `--replay`, `--check-doc`,
    `--scan`, `--strict`) when a `--self-test` step for that script exists in
    the job.
    """
    problems = []
    scripts_with_self_test = registry_self_test_scripts(gates_list)

    for job_name, job in jobs.items():
        invoked: set[str] = set()
        self_tested: set[str] = set()
        for step in job.get("steps", []):
            for script_path, has_st in extract_invoked_scripts(step.get("run", "")):
                invoked.add(script_path)
                if has_st:
                    self_tested.add(script_path)
        for script_path in sorted(invoked):
            if script_path in scripts_with_self_test and script_path not in self_tested:
                problems.append(
                    f"missing --self-test step for {script_path} in {job_name}"
                )

    return problems


def check_trust_root(jobs: dict[str, dict]) -> list[str]:
    """Verify trustprobes.py (live + --self-test) and signed_set_check.py (--self-test + --check landed ci.yml) in trust-root."""
    problems = []
    trust_root = jobs.get("trust-root", {})
    commands: list[tuple[str, str]] = []
    for step in trust_root.get("steps", []):
        commands.extend(extract_invoked_commands(step.get("run", "")))

    probes_cmds = [rest for script, rest in commands if script == "testing/trustprobes.py"]
    has_probes_self_test = any(SELF_TEST_FLAG_RE.search(rest) for rest in probes_cmds)
    has_probes_live = any(not NON_LIVE_PROBES_FLAG_RE.search(rest) for rest in probes_cmds)

    if not probes_cmds:
        problems.append("testing/trustprobes.py missing from trust-root")
    else:
        if not has_probes_self_test:
            problems.append("testing/trustprobes.py --self-test step missing from trust-root")
        if not has_probes_live:
            problems.append(
                "testing/trustprobes.py live invocation (without --self-test) missing from trust-root"
            )

    ssc_cmds = [rest for script, rest in commands if script == "testing/signed_set_check.py"]
    if not ssc_cmds:
        problems.append("testing/signed_set_check.py missing from trust-root")
    else:
        if not any(SELF_TEST_FLAG_RE.search(rest) for rest in ssc_cmds):
            problems.append("testing/signed_set_check.py --self-test step missing from trust-root")
        if not any(
            "--check" in rest.split() and ".github/workflows/ci.yml" in rest.split()
            for rest in ssc_cmds
        ):
            problems.append(
                "trust-root must invoke testing/signed_set_check.py --check against landed .github/workflows/ci.yml"
            )

    return problems


def check_coverage(jobs: dict[str, dict]) -> list[str]:
    """Verify every script in MAPPING is executed in its job, and no unmapped script appears."""
    problems = []
    for job_name, expected_scripts in MAPPING.items():
        job = jobs.get(job_name, {})
        invoked: set[str] = set()
        for step in job.get("steps", []):
            for script_path, _ in extract_invoked_scripts(step.get("run", "")):
                invoked.add(script_path)
        expected_set = set(expected_scripts)
        for script in sorted(expected_set - invoked):
            problems.append(f"missing {script} in {job_name}")
        for script in sorted(invoked - expected_set):
            problems.append(f"unmapped script {script} in {job_name}")

    return problems


def _sample_ruleset(bypass_actors=None, exclude=None) -> dict:
    doc = {
        "name": "main protection",
        "target": "branch",
        "enforcement": "active",
        "bypass_actors": [] if bypass_actors is None else bypass_actors,
        "conditions": {
            "ref_name": {
                "include": ["refs/heads/main"],
                "exclude": [] if exclude is None else exclude,
            }
        },
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 0,
                    "require_code_owner_review": False,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": True,
                    "required_status_checks": [
                        {"context": "data-accuracy"},
                        {"context": "reproducible-inference"},
                        {"context": "build-serve-health"},
                        {"context": "trust-root"},
                    ],
                },
            },
        ],
    }
    return doc


def _build_full_jobs_from_mapping() -> dict[str, dict]:
    """Synthesize a clean jobs structure covering every script in MAPPING."""
    jobs = {}
    for job_name, scripts in MAPPING.items():
        steps = []
        for s in scripts:
            steps.append({"name": f"{s} self-test", "run": f"python3 {s} --self-test"})
            if s == "testing/trustprobes.py":
                steps.append({"name": "trust probes live", "run": "python3 testing/trustprobes.py"})
            if s == "testing/signed_set_check.py":
                steps.append({
                    "name": "signed set check",
                    "run": "python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json",
                })
        jobs[job_name] = {"name": job_name, "steps": steps}
    return jobs


def _init_selftest_git_repo(repo_dir: Path) -> str:
    """Create a minimal git repo with one base commit and return its sha."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    env = {
        "GIT_AUTHOR_NAME": "selftest",
        "GIT_AUTHOR_EMAIL": "selftest@example.invalid",
        "GIT_COMMITTER_NAME": "selftest",
        "GIT_COMMITTER_EMAIL": "selftest@example.invalid",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
    }
    subprocess.run(["git", "-C", str(repo_dir), "init", "-q"], check=True, env=env, timeout=30)
    target = repo_dir / "testing" / "gates_parity.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# base gates_parity v0\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "testing/gates_parity.py"], check=True, env=env, timeout=30)
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-q", "-m", "base"], check=True, env=env, timeout=30)
    rev = subprocess.run(
        ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True, env=env, timeout=30,
    )
    return rev.stdout.strip()


def planted_failures() -> list[tuple[str, bool]]:
    """Planted defects for self-test; every rule must go red naming its reason."""
    failures: list[tuple[str, bool]] = []
    ruleset = _sample_ruleset()

    tmp = Path(tempfile.mkdtemp(prefix="signed-set-check-test-"))
    try:
        # 1. Missing required job
        ci_bad = tmp / "ci-bad.yml"
        ci_bad.write_text(
            "name: ci\njobs:\n"
            "  data-accuracy:\n    steps:\n      - name: t\n        run: python3 testing/portability.py\n"
            "  reproducible-inference:\n    steps:\n      - name: t\n        run: python3 testing/highway.py\n"
            "  build-serve-health:\n    steps:\n      - name: t\n        run: python3 testing/site_gates.py\n",
            encoding="utf-8",
        )
        p = check_jobs_match_ruleset(parse_ci(ci_bad), ruleset)
        failures.append(("missing trust-root job", any("trust-root" in x for x in p)))

        # 2. Extra unexpected job
        ci_extra = tmp / "ci-extra.yml"
        ci_extra.write_text(
            ci_bad.read_text(encoding="utf-8")
            + "  trust-root:\n    steps:\n      - name: t\n        run: python3 testing/trust_root.py\n"
            + "  extra-job:\n    steps:\n      - name: t\n        run: python3 testing/portability.py\n",
            encoding="utf-8",
        )
        p = check_jobs_match_ruleset(parse_ci(ci_extra), ruleset)
        failures.append(("extra unexpected job", any("unexpected" in x and "extra-job" in x for x in p)))

        # 3. Ruleset admin bypass and ref_name.exclude (both directions)
        p = check_ruleset_payload(_sample_ruleset(bypass_actors=[{"actor_id": 5, "actor_type": "RepositoryRole"}]))
        failures.append(("ruleset bypass_actors refused (no admin bypass)", any("bypass_actors" in x for x in p)))

        p = check_ruleset_payload(_sample_ruleset(exclude=["refs/heads/main"]))
        failures.append(("ruleset exclude exact refs/heads/main refused", any("exclude" in x and "refs/heads/main" in x for x in p)))

        p = check_ruleset_payload(_sample_ruleset(exclude=["refs/heads/*"]))
        failures.append(("ruleset exclude glob pattern matching refs/heads/main refused", any("exclude" in x and "refs/heads/*" in x for x in p)))

        p = check_ruleset_payload(_sample_ruleset(exclude=["~DEFAULT_BRANCH"]))
        failures.append(("ruleset exclude ~DEFAULT_BRANCH refused", any("exclude" in x and "~DEFAULT_BRANCH" in x for x in p)))

        p = check_ruleset_payload(_sample_ruleset(exclude=["refs/heads/release/*"]))
        failures.append(("ruleset exclude unrelated branch pattern allowed", p == []))

        # 4. trust-root checks: missing, self-test-only, replay-only, live-only, and clean
        jobs_no_probes = {
            "trust-root": {
                "name": "trust-root",
                "steps": [
                    {"name": "ssc st", "run": "python3 testing/signed_set_check.py --self-test"},
                    {"name": "ssc", "run": "python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json"},
                ],
            }
        }
        p = check_trust_root(jobs_no_probes)
        failures.append(("missing trustprobes.py", any("trustprobes.py" in x for x in p)))

        jobs_probes_selftest_only = {
            "trust-root": {
                "name": "trust-root",
                "steps": [
                    {"name": "probes st", "run": "python3 testing/trustprobes.py --self-test"},
                    {"name": "probes replay", "run": "python3 testing/trustprobes.py --replay testing/fixtures/trustprobes/manifest-refusals.json"},
                    {"name": "ssc st", "run": "python3 testing/signed_set_check.py --self-test"},
                    {"name": "ssc", "run": "python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json"},
                ],
            }
        }
        p = check_trust_root(jobs_probes_selftest_only)
        failures.append((
            "trustprobes.py --self-test without live invocation refused",
            any("trustprobes.py" in x and "live invocation" in x for x in p),
        ))

        jobs_probes_live_only = {
            "trust-root": {
                "name": "trust-root",
                "steps": [
                    {"name": "probes live", "run": "python3 testing/trustprobes.py"},
                    {"name": "ssc st", "run": "python3 testing/signed_set_check.py --self-test"},
                    {"name": "ssc", "run": "python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json"},
                ],
            }
        }
        p = check_trust_root(jobs_probes_live_only)
        failures.append((
            "trustprobes.py live without --self-test refused",
            any("trustprobes.py" in x and "--self-test" in x for x in p),
        ))

        jobs_probes_both = {
            "trust-root": {
                "name": "trust-root",
                "steps": [
                    {"name": "probes st", "run": "python3 testing/trustprobes.py --self-test"},
                    {"name": "probes live", "run": "python3 testing/trustprobes.py"},
                    {"name": "ssc st", "run": "python3 testing/signed_set_check.py --self-test"},
                    {"name": "ssc", "run": "python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json"},
                ],
            }
        }
        failures.append(("trust-root clean when trustprobes live + --self-test both present", check_trust_root(jobs_probes_both) == []))

        # 5. Missing signed_set_check.py in trust-root
        jobs_no_ssc = {
            "trust-root": {
                "name": "trust-root",
                "steps": [
                    {"name": "probes st", "run": "python3 testing/trustprobes.py --self-test"},
                    {"name": "probes live", "run": "python3 testing/trustprobes.py"},
                ],
            }
        }
        p = check_trust_root(jobs_no_ssc)
        failures.append(("missing signed_set_check.py", any("signed_set_check.py" in x for x in p)))

        # 6. extract_invoked_scripts command chaining (&&, ||, ;) and check_self_tests
        chained = extract_invoked_scripts("python3 testing/a.py && python3 testing/b.py --self-test")
        failures.append((
            "chained && credits b.py --self-test and NOT a.py",
            chained == [("testing/a.py", False), ("testing/b.py", True)],
        ))
        chained_multi = extract_invoked_scripts(
            "python3 testing/a.py || python3 testing/b.py --self-test; python3 testing/c.py"
        )
        failures.append((
            "chained || and ; split scripts with per-command flags",
            chained_multi == [("testing/a.py", False), ("testing/b.py", True), ("testing/c.py", False)],
        ))

        fake_chained_gates = [
            {"id": "a", "cmd": "python3 testing/a.py --self-test"},
            {"id": "b", "cmd": "python3 testing/b.py --self-test"},
        ]
        jobs_chained = {
            "data-accuracy": {
                "name": "data-accuracy",
                "steps": [
                    {"name": "chained", "run": "python3 testing/a.py && python3 testing/b.py --self-test"},
                ],
            }
        }
        p = check_self_tests(jobs_chained, fake_chained_gates)
        failures.append((
            "check_self_tests rejects uncredited a.py in chained line while crediting b.py",
            any("testing/a.py" in x for x in p) and not any("testing/b.py" in x for x in p),
        ))

        fake_gates = [
            {"id": "portability", "cmd": "python testing/portability.py --self-test\npython testing/portability.py"},
            {"id": "data-census", "cmd": "python testing/data_census.py --self-test\npython testing/data_census.py --check-doc"},
        ]
        jobs_missing_st = {
            "data-accuracy": {
                "name": "data-accuracy",
                "steps": [
                    {"name": "portability scan", "run": "python3 testing/portability.py"},
                    {"name": "data census self-test", "run": "python3 testing/data_census.py --self-test"},
                    {"name": "data census", "run": "python3 testing/data_census.py --check-doc"},
                ],
            }
        }
        p = check_self_tests(jobs_missing_st, fake_gates)
        failures.append((
            "check_self_tests catches missing --self-test (full script path)",
            any("testing/portability.py" in x and "--self-test" in x for x in p),
        ))
        failures.append((
            "check_self_tests does not flag valid flagged invocation when --self-test exists",
            not any("data_census.py" in x for x in p),
        ))

        # 7. parse_ci recognizes unnamed `- run:` steps (single-line and multiline)
        ci_unnamed = tmp / "ci-unnamed.yml"
        ci_unnamed.write_text(
            "name: ci\njobs:\n"
            "  trust-root:\n"
            "    name: trust-root\n"
            "    steps:\n"
            "      - run: python3 testing/rogue_unnamed.py\n"
            "      - run: |\n"
            "          python3 testing/rogue_multiline.py --self-test\n",
            encoding="utf-8",
        )
        parsed_unnamed = parse_ci(ci_unnamed)
        unnamed_scripts = [
            s for step in parsed_unnamed["trust-root"]["steps"]
            for s in extract_invoked_scripts(step.get("run", ""))
        ]
        failures.append((
            "parse_ci captures unnamed single-line and multiline - run: steps",
            unnamed_scripts == [
                ("testing/rogue_unnamed.py", False),
                ("testing/rogue_multiline.py", True),
            ],
        ))
        p = check_coverage(parsed_unnamed)
        failures.append((
            "check_coverage catches unmapped script hidden in unnamed - run: step",
            any("unmapped script testing/rogue_unnamed.py" in x for x in p),
        ))

        # 8. check_coverage: missing mapped testing script, missing non-testing script, and unmapped extra script
        full_jobs = _build_full_jobs_from_mapping()
        failures.append(("check_coverage clean on full MAPPING", check_coverage(full_jobs) == []))

        dropped_testing = _build_full_jobs_from_mapping()
        dropped_testing["data-accuracy"]["steps"] = [
            s for s in dropped_testing["data-accuracy"]["steps"]
            if "testing/numbers_gate.py" not in s["run"]
        ]
        p = check_coverage(dropped_testing)
        failures.append((
            "check_coverage catches missing mapped script (testing/numbers_gate.py)",
            any("testing/numbers_gate.py" in x for x in p),
        ))

        dropped_nontesting = _build_full_jobs_from_mapping()
        dropped_nontesting["reproducible-inference"]["steps"] = [
            s for s in dropped_nontesting["reproducible-inference"]["steps"]
            if "wow-timeline/tests/test_ledger.py" not in s["run"]
        ]
        p = check_coverage(dropped_nontesting)
        failures.append((
            "check_coverage catches missing non-testing script (wow-timeline/tests/test_ledger.py)",
            any("wow-timeline/tests/test_ledger.py" in x for x in p),
        ))

        extra_script_jobs = _build_full_jobs_from_mapping()
        extra_script_jobs["trust-root"]["steps"].append(
            {"name": "rogue", "run": "python3 testing/rogue_unmapped.py"}
        )
        p = check_coverage(extra_script_jobs)
        failures.append((
            "check_coverage catches unmapped script added to job",
            any("unmapped script" in x and "rogue_unmapped.py" in x for x in p),
        ))

        # 9. sha256 manifest binding defects: workflow, ruleset, patch, unlisted patch,
        #    own bytes, LANDED target tamper (patch untouched), stale post-patch digest,
        #    and unapplicable patch against base_commit.
        repo_dir = tmp / "repo"
        base_sha = _init_selftest_git_repo(repo_dir)
        landed_target = repo_dir / "testing" / "gates_parity.py"
        patched_body = "# patched gates_parity v1\n"
        landed_target.write_text(patched_body, encoding="utf-8")
        diff_proc = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", base_sha, "--", "testing/gates_parity.py"],
            check=True, capture_output=True, text=True, timeout=30,
        )

        wf_file = tmp / "ci.yml"
        wf_file.write_text("workflow-v1\n", encoding="utf-8")
        rs_file = tmp / "ruleset.json"
        rs_file.write_text(json.dumps(ruleset), encoding="utf-8")
        ver_file = tmp / "signed_set_check.py"
        ver_file.write_text("# verifier v1\n", encoding="utf-8")
        patch_dir = tmp / "adaptations"
        patch_dir.mkdir()
        p1 = patch_dir / "gates_parity-4job-shape.patch"
        p1.write_text(diff_proc.stdout, encoding="utf-8")
        manifest_file = tmp / "signed-manifest.json"
        manifest_doc = {
            "schema": MANIFEST_SCHEMA,
            "base_commit": base_sha,
            "workflow_sha256": sha256_file(wf_file),
            "ruleset_sha256": sha256_file(rs_file),
            "verifier": {"path": "testing/signed_set_check.py", "sha256": sha256_file(ver_file)},
            "adaptations": {
                p1.name: {
                    "patch_sha256": sha256_file(p1),
                    "targets": {
                        "testing/gates_parity.py": sha256_file(landed_target),
                    },
                }
            },
        }
        manifest_file.write_text(json.dumps(manifest_doc), encoding="utf-8")

        failures.append((
            "manifest sha256 + base_commit apply + landed target clean when all match",
            check_manifest_digests(
                wf_file, rs_file, manifest_file, patch_dir,
                verifier_path=ver_file, repo_root=repo_dir,
            ) == [],
        ))

        # Tamper LANDED target file while leaving its .patch untouched
        landed_target.write_text("# TAMPERED landed gates_parity\n", encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append((
            "manifest catches tampered landed target file (testing/gates_parity.py) while .patch is untouched",
            any("landed target file testing/gates_parity.py" in x and "sha256 mismatch" in x for x in p),
        ))
        landed_target.write_text(patched_body, encoding="utf-8")

        # Stale post-patch digest in manifest (even if landed file also carries stale bytes)
        stale_manifest = json.loads(json.dumps(manifest_doc))
        stale_manifest["adaptations"][p1.name]["targets"]["testing/gates_parity.py"] = "0" * 64
        manifest_file.write_text(json.dumps(stale_manifest), encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append((
            "manifest catches stale post-patch target digest against base_commit",
            any("manifest post-patch digest stale" in x and "testing/gates_parity.py" in x for x in p),
        ))
        manifest_file.write_text(json.dumps(manifest_doc), encoding="utf-8")

        # Patch that does not apply cleanly onto base_commit
        bad_patch = (
            "diff --git a/testing/gates_parity.py b/testing/gates_parity.py\n"
            "--- a/testing/gates_parity.py\n"
            "+++ b/testing/gates_parity.py\n"
            "@@ -1 +1 @@\n"
            "-# nonexistent context line\n"
            "+# patched\n"
        )
        p1.write_text(bad_patch, encoding="utf-8")
        bad_apply_manifest = json.loads(json.dumps(manifest_doc))
        bad_apply_manifest["adaptations"][p1.name]["patch_sha256"] = sha256_file(p1)
        manifest_file.write_text(json.dumps(bad_apply_manifest), encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append((
            "manifest refuses patch that fails git apply --check on base_commit",
            any("fails git apply --check" in x and p1.name in x for x in p),
        ))
        p1.write_text(diff_proc.stdout, encoding="utf-8")
        manifest_file.write_text(json.dumps(manifest_doc), encoding="utf-8")

        # Tamper workflow bytes
        wf_file.write_text("workflow-tampered\n", encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append(("manifest catches tampered workflow bytes", any("workflow" in x and "sha256 mismatch" in x for x in p)))
        wf_file.write_text("workflow-v1\n", encoding="utf-8")

        # Tamper ruleset bytes
        rs_file.write_text("{}", encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append(("manifest catches tampered ruleset bytes", any("ruleset" in x and "sha256 mismatch" in x for x in p)))
        rs_file.write_text(json.dumps(ruleset), encoding="utf-8")

        # Tamper adaptation patch bytes
        p1.write_text(diff_proc.stdout + "\n# tampered\n", encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append(("manifest catches tampered adaptation patch", any(p1.name in x and "sha256 mismatch" in x for x in p)))
        p1.write_text(diff_proc.stdout, encoding="utf-8")

        # Add unlisted adaptation patch
        p2 = patch_dir / "rogue.patch"
        p2.write_text("diff --git a/y b/y\n", encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append(("manifest catches unlisted adaptation patch", any("unlisted" in x and "rogue.patch" in x for x in p)))
        p2.unlink()

        # Tamper verifier's OWN bytes
        ver_file.write_text("# verifier TAMPERED\n", encoding="utf-8")
        p = check_manifest_digests(
            wf_file, rs_file, manifest_file, patch_dir,
            verifier_path=ver_file, repo_root=repo_dir,
        )
        failures.append(("manifest catches tampered signed_set_check.py own bytes", any("signed_set_check.py" in x and "sha256 mismatch" in x for x in p)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    return failures


def self_test() -> int:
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


def check_ci_ruleset(
    ci_path: Path,
    ruleset_path: Path,
    manifest_path: Path = DEFAULT_MANIFEST,
    adaptations_dir: Path = DEFAULT_ADAPTATIONS,
) -> int:
    """Verify signed manifest sha256 bindings, ruleset payload, workflow shape, self-tests, and coverage."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import gates as gates_mod
    finally:
        sys.path.pop(0)

    problems: list[str] = []

    # 1. Cryptographic sha256 binding against the signed manifest (including own bytes).
    problems.extend(
        check_manifest_digests(ci_path, ruleset_path, manifest_path, adaptations_dir)
    )

    jobs = parse_ci(ci_path)
    ruleset = parse_ruleset(ruleset_path)

    # 2. Ruleset payload conforms to real GitHub Rulesets API with no admin bypass.
    problems.extend(check_ruleset_payload(ruleset))

    # 3. Workflow jobs match ruleset required status checks.
    problems.extend(check_jobs_match_ruleset(jobs, ruleset))

    # 4. trust-root contains trustprobes.py and signed_set_check.py (targeting landed ci.yml).
    problems.extend(check_trust_root(jobs))

    # 5. Canonical Gate Script Mapping coverage (both directions).
    problems.extend(check_coverage(jobs))

    # 6. Every script whose registry lane defines --self-test runs it.
    problems.extend(check_self_tests(jobs, gates_mod.ALL))

    if problems:
        print("CHECK: RED")
        for prob in problems:
            print(f"  - {prob}")
        return 1

    contexts = extract_required_checks(ruleset)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    adaptations = manifest.get("adaptations", {})
    total_targets = sum(
        len(v.get("targets", {})) for v in adaptations.values() if isinstance(v, dict)
    )
    print("CHECK: GREEN")
    print(f"  workflow: {ci_path} (sha256={sha256_file(ci_path)[:16]}...)")
    print(f"  ruleset:  {ruleset_path} (sha256={sha256_file(ruleset_path)[:16]}..., {len(contexts)} required contexts, bypass_actors=[])")
    print(f"  verifier: {Path(__file__).resolve()} (sha256={sha256_file(Path(__file__).resolve())[:16]}...)")
    print(
        f"  adaptations: {len(adaptations)} patch(es) and {total_targets} landed target file(s) "
        f"verified against base_commit {manifest.get('base_commit')} and {manifest_path}"
    )
    print(f"  jobs: {len(jobs)} ({', '.join(jobs.keys())}), all self-tests and {sum(len(v) for v in MAPPING.values())} mapped scripts verified")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="verify the Stage-1 signed set")
    p.add_argument("--self-test", action="store_true", help="run planted-defect self-test")
    p.add_argument(
        "--check",
        nargs="*",
        metavar="PATH",
        help="verify [CI RULESET] against the signed manifest (defaults to landed .github/workflows/ci.yml and docs/intent/ci-rebuild/ruleset.json)",
    )
    p.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST),
        help="path to signed-manifest.json",
    )
    p.add_argument(
        "--adaptations-dir",
        default=str(DEFAULT_ADAPTATIONS),
        help="directory containing signed adaptation patches",
    )
    args = p.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.check is not None:
        if len(args.check) == 0:
            ci_path, ruleset_path = DEFAULT_LANDED_CI, DEFAULT_RULESET
        elif len(args.check) == 2:
            ci_path, ruleset_path = Path(args.check[0]), Path(args.check[1])
        else:
            p.error("--check takes either 0 arguments (defaults) or 2 arguments: CI RULESET")
        return check_ci_ruleset(
            ci_path,
            ruleset_path,
            manifest_path=Path(args.manifest),
            adaptations_dir=Path(args.adaptations_dir),
        )

    p.print_usage()
    return 2


if __name__ == "__main__":
    sys.exit(main())
