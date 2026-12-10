#!/usr/bin/env python3
"""autonomy_permit.py — the executor a permit needs to be a permit, not a note.

A class may merge unattended only when its fix is a function of its finding:
a detector that reproduces the finding, a fixer that rewrites exactly what the
detector named, a captured red-before/green-after pair, and a revert main can
take without the owner awake. `docs/qa/autonomy/CLOSED-LOOP.md` states the
partition and the four conditions; this script is what makes each of them a
command instead of a sentence.

Modes:

    --detect <class> --root . --json     the class's findings, exit 1 if any
    --fix <class> --root .               fix every finding, exit 1 if refused
    --check-permits [--root .]           validate docs/qa/autonomy/permits/*.json
    --rate <class> [--now ISO]           merges in the last hour for the class
    --revert-plan <class> <merge-sha>    the owner-free revert, as commands
    --run [--run-dir DIR]                the whole cycle, from a scheduled tick
    --self-test                          every check above, with planted defects

Two classes are implemented, both from 2026-12-05's board:

    stale-ruleset-paragraph
                            a frozen, byte-identical comment block that claims
                            the repository's plan cannot require checks. The
                            fixer swaps the whole block for a frozen
                            replacement; it never splices a sentence into
                            free-form prose. The `main protection` ruleset and
                            `.github/workflows/ci.yml` are the source of truth
                            for the replacement.
    stale-ruleset-clause    the broad detector for the same false claim in any
                            wording. It cards the finding; agy refused it as an
                            auto-fix class because a phrase-only gate cannot
                            prove the surrounding sentence stayed grammatical.
    crlf-in-generated-artifact
                            a committed guide, plan or evidence file under
                            `out/` or `tests/golden/` carries CRLF. The detector
                            is `testing/portability.py`'s own check, imported
                            and filtered by reason, not re-implemented here; the
                            fixer is a byte rewrite of the file it named. agy
                            refused it as an auto-fix class because reverting
                            the fix re-reds a required check, so no owner-free
                            revert exists.

A class that needs a choice this script cannot make stays on a card with
`auto_merge: false` and the missing condition named. `--check-permits` refuses
the whole set if an `auto_merge: true` permit is missing any of the four, if
agy ruled it not deterministic, or if it allows a path no unattended fix may
touch.

Exit codes: 0 clean/merged-clean, 1 findings or a refused permit, 2 usage or a
failed self-test. `--json` prints one document with `source`, `build`,
`generated_at` and `content_checked_at` in its header, so a number travels with
its origin and age.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERMITS = ROOT / "docs" / "qa" / "autonomy" / "permits"
SCHEMA = "autonomy-permit/1"
# The ruleset's four required checks, read by `testing/merge_pr.py` and defined
# by `.github/workflows/ci.yml`. This constant is why the stale sentence is
# detectable at all: the policy is a closed set of four names.
REQUIRED_CHECKS = ("data-accuracy", "reproducible-inference",
                   "build-serve-health", "trust-root")

# A line that claims CI cannot be required. The true half of the paragraph
# ("`gh pr merge` does not read CI") is not matched: only the false claim is.
# Detection is the bare clause, so a variant is still a finding; the fixer
# consumes the possessive before it, or the replacement reads as
# "this repository's the ...".
STALE_RULESET_CLAIM = re.compile(
    r"\bplan\s+cannot\s+require\s+checks\b", re.IGNORECASE)
STALE_RULESET_SPAN = re.compile(
    r"\b(?:(?:this|the)\s+repository's|the|a)\s+plan\s+cannot\s+require\s+checks\b",
    re.IGNORECASE)
CANONICAL_RULESET_CLAIM = (
    "the `main protection` ruleset requires `data-accuracy`, "
    "`reproducible-inference`, `build-serve-health` and `trust-root`")

# The paragraph class is the safe form of the same defect. agy refused the
# clause class because splicing one sentence into free-form prose can leave a
# comment ungrammatical while a phrase-only gate still passes. This class never
# splices: it recognises one frozen, byte-identical comment block (the retired
# paragraph at 655c1b2) and replaces the whole block with a frozen replacement.
# A different wording is not this class; the clause detector cards it instead.
STALE_PARAGRAPH_SHA256 = (
    "61474fc652d49350cc660c5ba71a7d61c92418449a6c7ef2ff956969f434b64d")
CANONICAL_PARAGRAPH = """\
# A card that claims a merge has to quote the evidence `testing/merge_pr.py`
# printed. `AGENTS.md` makes that script the only merge path: `gh pr merge`
# does not read CI, and the `main protection` ruleset requires `data-accuracy`,
# `reproducible-inference`, `build-serve-health` and `trust-root` on
# the exact head sha (see `.github/workflows/ci.yml`). A card saying "merged
# as #170" without the line is a merge nobody can point at a green head for.
# The claim form is the one workers already write ("squash-merged as #168"); a
# mention of history ("#161 merged with a failing check") is prose, not a
# claim, and does not match."""

FINDING_KINDS = ("stale-ruleset-clause", "stale-ruleset-paragraph",
                 "crlf-in-generated-artifact")
# No unattended class may rewrite the things that judge it. A permit naming one
# of these is refused outright, whatever its proof says.
FORBIDDEN_PATHS = (
    "testing/merge_pr.py", "testing/autonomy_permit.py",
    ".github/workflows/*", "AGENTS.md", "*/AGENTS.md",
    "wow-site/absence.py", "docs/qa/autonomy/permits/*",
)
PROOF_KEYS = ("red_before", "green_after", "captured_at", "commit")
GLOBAL_MERGES_PER_HOUR = 4


def _now(stamp=None):
    if stamp:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def live_check_names(root, ci_path=None):
    """The four required checks, as the files that enforce them spell them.

    agy's enrolment ruling was `deterministic with this change`: the permit's
    four names must be re-read from the live ruleset sources, not trusted from
    a constant. A renamed check is a drift, and a drift refuses the class.
    """
    workflow = Path(ci_path) if ci_path is not None else (
        Path(root) / ".github" / "workflows" / "ci.yml")
    sources = (workflow, Path(root) / "testing" / "merge_pr.py")
    texts = {}
    for path in sources:
        if not path.exists():
            return [f"missing {path}"]
        texts[path] = path.read_text(encoding="utf-8")
    missing = [name for name in REQUIRED_CHECKS
               if not all(name in text for text in texts.values())]
    return [f"check name drift: {name!r} is not in both ci.yml and merge_pr.py"
            for name in missing]


def _repo_relative(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


# --- detectors -------------------------------------------------------------


def detect_stale_ruleset_clause(root):
    """Every comment line that still makes the retired claim.

    This is the broad detector: it finds the defect whatever the surrounding
    prose, which is why its fixer needs a human card. The permit's auto-fix
    class is the frozen-paragraph one below.
    """
    findings = []
    for path in sorted((Path(root) / "testing").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.lstrip().startswith("#"):
                continue
            if STALE_RULESET_CLAIM.search(line):
                findings.append({
                    "class": "stale-ruleset-clause",
                    "key": f"stale-ruleset-clause:"
                           f"{_repo_relative(path, root)}:{lineno}",
                    "path": _repo_relative(path, root),
                    "line": lineno,
                    "text": line.strip(),
                })
    return findings


def _comment_blocks(lines):
    """Contiguous runs of column-0 comment lines, as (start, end) 1-based."""
    start = None
    for index, line in enumerate(lines, 1):
        if line.startswith("#"):
            if start is None:
                start = index
        elif start is not None:
            yield start, index - 1
            start = None
    if start is not None:
        yield start, len(lines)


def detect_stale_paragraph(root):
    """The frozen false paragraph, byte for byte, wherever it still sits."""
    findings = []
    for path in sorted((Path(root) / "testing").glob("*.py")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for start, end in _comment_blocks(lines):
            block = "\n".join(lines[start - 1:end])
            digest = hashlib.sha256(block.encode("utf-8")).hexdigest()
            if digest == STALE_PARAGRAPH_SHA256:
                findings.append({
                    "class": "stale-ruleset-paragraph",
                    "key": f"stale-ruleset-paragraph:"
                           f"{_repo_relative(path, root)}:{start}-{end}",
                    "path": _repo_relative(path, root),
                    "line": start,
                    "end_line": end,
                    "text": f"frozen stale paragraph sha256 {digest[:12]}",
                })
    return findings


def detect_crlf(root):
    """CRLF files the canonical portability check already refuses.

    `testing/portability.py` owns the rule and the path patterns. Calling its
    `run_checks` and keeping the CRLF rows means there is one detector, not two
    that drift.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import portability  # noqa: E402  (local sibling, loaded by path)

    findings = []
    for violation in portability.run_checks(Path(root)):
        if not violation.endswith(": CRLF line endings"):
            continue
        rel = violation[: -len(": CRLF line endings")]
        findings.append({
            "class": "crlf-in-generated-artifact",
            "key": f"crlf-in-generated-artifact:{rel}",
            "path": rel,
            "line": None,
            "text": violation,
        })
    return findings


DETECTORS = {
    "stale-ruleset-clause": detect_stale_ruleset_clause,
    "stale-ruleset-paragraph": detect_stale_paragraph,
    "crlf-in-generated-artifact": detect_crlf,
}


# --- fixers ----------------------------------------------------------------


def _within(rel, patterns):
    """Positive globs minus `!`-prefixed exclusions."""
    positives = [p for p in patterns if not p.startswith("!")]
    negatives = [p[1:] for p in patterns if p.startswith("!")]
    return (any(fnmatch.fnmatch(rel, pattern) for pattern in positives)
            and not any(fnmatch.fnmatch(rel, pattern) for pattern in negatives))


def fix_stale_ruleset_clause(root, findings):
    changed = []
    for finding in findings:
        path = Path(root) / finding["path"]
        text = path.read_text(encoding="utf-8")
        # One occurrence per finding: the detector counts lines, and a line can
        # only carry the claim once. Replacing the first occurrence on that line
        # keeps the finding -> edit mapping exact.
        lines = text.splitlines(keepends=True)
        index = finding["line"] - 1
        line = lines[index]
        if not STALE_RULESET_CLAIM.search(line):
            raise RuntimeError(
                f"finding moved: {finding['path']}:{finding['line']}")
        match = STALE_RULESET_SPAN.search(line)
        if not match:
            raise RuntimeError(
                f"finding is not replaceable by the canonical sentence: "
                f"{finding['key']}")
        replacement = CANONICAL_RULESET_CLAIM
        if match.group(0)[:1].isupper():
            replacement = replacement[:1].upper() + replacement[1:]
        lines[index] = line[:match.start()] + replacement + line[match.end():]
        path.write_text("".join(lines), encoding="utf-8", newline="")
        changed.append(finding["path"])
    return changed


def fix_stale_paragraph(root, findings):
    """Replace the frozen block with the frozen replacement; never splice."""
    changed = []
    per_file = {}
    for finding in findings:
        per_file.setdefault(finding["path"], []).append(finding)
    for rel, rows in sorted(per_file.items()):
        path = Path(root) / rel
        lines = path.read_text(encoding="utf-8").splitlines()
        for finding in sorted(rows, key=lambda row: row["line"], reverse=True):
            start, end = finding["line"], finding["end_line"]
            block = "\n".join(lines[start - 1:end])
            digest = hashlib.sha256(block.encode("utf-8")).hexdigest()
            if digest != STALE_PARAGRAPH_SHA256:
                raise RuntimeError(
                    f"block moved or edited: {finding['key']}")
            lines[start - 1:end] = CANONICAL_PARAGRAPH.splitlines()
            changed.append(rel)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
        if CANONICAL_PARAGRAPH not in path.read_text(encoding="utf-8"):
            raise RuntimeError(f"replacement missing after write: {rel}")
    return changed


def fix_crlf(root, findings):
    changed = []
    for finding in findings:
        path = Path(root) / finding["path"]
        data = path.read_bytes()
        fixed = data.replace(b"\r\n", b"\n")
        if fixed == data:
            continue
        path.write_bytes(fixed)
        changed.append(finding["path"])
    return changed


FIXERS = {
    "stale-ruleset-clause": fix_stale_ruleset_clause,
    "stale-ruleset-paragraph": fix_stale_paragraph,
    "crlf-in-generated-artifact": fix_crlf,
}
# The blast radius bound: a class fixes what its detector named and nothing
# else. A finding outside the allowed paths is a refusal, not a wider sweep.
ALLOWED_PATHS = {
    "stale-ruleset-clause": ("testing/*.py", "!testing/merge_pr.py",
                             "!testing/autonomy_permit.py"),
    "stale-ruleset-paragraph": ("testing/*.py", "!testing/merge_pr.py",
                                "!testing/autonomy_permit.py"),
    "crlf-in-generated-artifact": ("*/out/*", "*/tests/golden/*"),
}
MAX_FINDINGS = {
    "stale-ruleset-clause": 5,
    "stale-ruleset-paragraph": 2,
    "crlf-in-generated-artifact": 5,
}


def _guard(class_name, findings):
    allowed = ALLOWED_PATHS[class_name]
    for finding in findings:
        if not _within(finding["path"], allowed):
            raise PermissionError(
                f"{finding['key']} is outside the class's allowed paths "
                f"{allowed}; refusing")
        if any(_within(finding["path"], (p,)) for p in FORBIDDEN_PATHS):
            raise PermissionError(
                f"{finding['path']} is a judging file; no permit may touch it")
    if len(findings) > MAX_FINDINGS[class_name]:
        raise PermissionError(
            f"{len(findings)} findings exceeds the class cap "
            f"{MAX_FINDINGS[class_name]}; card it instead")


# --- permits ---------------------------------------------------------------


def load_permits(permits_dir=PERMITS):
    out = []
    for path in sorted(Path(permits_dir).glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            out.append((path, None, f"unparseable: {exc}"))
            continue
        out.append((path, doc, None))
    return out


def check_permit(doc, path, root=None, ci_path=None):
    errors = []
    required = ("class", "detector", "fixer", "proof", "auto_merge",
                "rate_limit", "revert", "owner_gate", "enrolled_by",
                "enrolled_at", "agy", "allowed_paths", "max_findings",
                "status")
    for key in required:
        if key not in doc:
            errors.append(f"missing field {key!r}")
    if errors:
        return errors
    if doc["status"] not in ("A", "B"):
        errors.append("status must be A or B")
    agy = doc["agy"]
    if not isinstance(agy, dict) or not agy.get("ruling"):
        errors.append("agy.ruling is required at enrolment")
    elif agy["ruling"] == "not deterministic" and doc["auto_merge"]:
        errors.append("auto_merge true under an agy ruling of not deterministic")
    elif not agy.get("objection") or not agy.get("rebuttal"):
        errors.append("agy.objection and agy.rebuttal are required")
    if not isinstance(doc["rate_limit"], dict) or \
            not isinstance(doc["rate_limit"].get("merges_per_hour"), int):
        errors.append("rate_limit.merges_per_hour must be an integer")
    allowed = doc["allowed_paths"]
    if not isinstance(allowed, list):
        errors.append("allowed_paths must be a list")
    else:
        if doc["auto_merge"] and not allowed:
            errors.append("auto_merge true but allowed_paths is empty")
        positives = [p for p in allowed if isinstance(p, str)
                     and not p.startswith("!")]
        negatives = [p[1:] for p in allowed if isinstance(p, str)
                     and p.startswith("!")]
        for forbidden in FORBIDDEN_PATHS:
            covered = any(fnmatch.fnmatch(forbidden, pattern)
                          for pattern in positives)
            excluded = any(fnmatch.fnmatch(forbidden, pattern)
                           for pattern in negatives)
            if covered and not excluded:
                errors.append(
                    f"allowed_paths reaches a judging file ({forbidden}) "
                    f"without an exclusion")
    if not isinstance(doc["max_findings"], int) or doc["max_findings"] < 0:
        errors.append("max_findings must be a non-negative integer")
    elif doc["auto_merge"] and doc["max_findings"] < 1:
        errors.append("auto_merge true but max_findings is 0")
    proof = doc["proof"]
    if not isinstance(proof, dict):
        errors.append("proof must be an object")
    elif doc["auto_merge"]:
        for key in PROOF_KEYS:
            if not proof.get(key):
                errors.append(f"auto_merge true but proof.{key} is empty")
        for side, want in (("red_before", "nonzero"), ("green_after", "zero")):
            entry = proof.get(side)
            if not isinstance(entry, dict):
                errors.append(f"proof.{side} must be a captured run")
                continue
            if not entry.get("output"):
                errors.append(f"proof.{side}.output is empty")
            code = entry.get("exit_code")
            if want == "nonzero" and not (isinstance(code, int) and code != 0):
                errors.append(f"proof.{side}.exit_code must be nonzero (red)")
            if want == "zero" and code != 0:
                errors.append(f"proof.{side}.exit_code must be 0 (green)")
        if not doc.get("revert"):
            errors.append("auto_merge true but revert is empty")
    if doc["auto_merge"] and doc["class"] not in FINDING_KINDS:
        errors.append(f"{doc['class']!r} has no implemented detector/fixer")
    if doc["class"] in FINDING_KINDS and doc["auto_merge"]:
        want = ALLOWED_PATHS[doc["class"]]
        if tuple(allowed) != want:
            errors.append(
                f"allowed_paths must match the implemented binder {want}")
        if doc["max_findings"] > MAX_FINDINGS[doc["class"]]:
            errors.append(
                f"max_findings exceeds the implemented cap "
                f"{MAX_FINDINGS[doc['class']]}")
    if doc["auto_merge"] and doc["class"] == "stale-ruleset-paragraph" \
            and root is not None:
        errors.extend(live_check_names(root, ci_path=ci_path))
    return errors


def check_permits(root=ROOT, ci_path=None):
    results = []
    for path, doc, error in load_permits(Path(root) / "docs" / "qa" /
                                         "autonomy" / "permits"):
        if error:
            results.append({"permit": path.name, "ok": False, "errors": [error]})
            continue
        errs = check_permit(doc, path, root, ci_path=ci_path)
        results.append({"permit": path.name, "ok": not errs, "errors": errs})
    ok = bool(results) and all(row["ok"] for row in results)
    return ok, results


# --- rate limit ------------------------------------------------------------


def count_permits(messages, class_name):
    """Merges attributed to a class, from commit bodies.

    The trailer is the attribution: a squash commit that a permit produced says
    `Permit-Class: <class>`. Counting bodies keeps the limit readable from the
    repository itself, with no second ledger to drift.
    """
    needle = f"Permit-Class: {class_name}"
    return sum(1 for body in messages if needle in body)


def git_commit_bodies(root, since):
    proc = subprocess.run(
        ["git", "-C", str(root), "log", f"--since={since.isoformat()}",
         "--format=%B%x00"],
        capture_output=True, text=True)
    if proc.returncode != 0:
        return None
    return [chunk for chunk in proc.stdout.split("\x00") if chunk.strip()]


def count_permits_any(messages):
    return sum(1 for body in messages
               if any(line.startswith("Permit-Class: ")
                      for line in body.splitlines()))


def rate_state(class_name, root, now, limit):
    since = now - timedelta(hours=1)
    bodies = git_commit_bodies(root, since)
    if bodies is None:
        return None
    used = count_permits(bodies, class_name)
    return {"class": class_name, "merges_last_hour": used, "limit": limit,
            "allowed": used < limit, "since": since.isoformat(),
            "now": now.isoformat()}


def rate_all_state(root, now, limit):
    since = now - timedelta(hours=1)
    bodies = git_commit_bodies(root, since)
    if bodies is None:
        return None
    used = count_permits_any(bodies)
    return {"class": "all", "merges_last_hour": used, "limit": limit,
            "allowed": used < limit, "since": since.isoformat(),
            "now": now.isoformat()}


# --- revert ----------------------------------------------------------------


def revert_plan(class_name, merge_sha):
    branch = f"revert/{class_name}-{merge_sha[:7]}"
    return [
        "git fetch origin",
        f"git switch -c {branch} origin/main",
        f"git revert --no-edit {merge_sha}",
        f"# set \"auto_merge\": false in "
        f"docs/qa/autonomy/permits/{class_name}.json (same commit)",
        f"git add docs/qa/autonomy/permits/{class_name}.json",
        "git commit --amend --no-edit",
        f"git push -u origin {branch}",
        f"gh pr create --base main --head {branch} "
        f"--title 'revert: {class_name} ({merge_sha[:7]})' "
        f"--body 'Owner-free revert of an enrolled class: {class_name}. "
        f"Refs {merge_sha}.'",
        "python3 testing/merge_pr.py <pr-number>",
    ]


# --- the scheduled runner ---------------------------------------------------
#
# `--run` is what the hourly tick calls. It is the executor end to end, not a
# second implementation of any part: the detector, the guard, the fixer, the
# rate counter and `testing/merge_pr.py` all stay where they are. What this
# adds is the order — detect, refuse or fix, branch, commit, PR, merge on green
# checks, receipt keyed by the tick's run id — and the rule that a step which
# cannot be done stops the cycle instead of widening it.
#
# A receipt is `receipts/<class>-<merge7>.json`. It cannot ride in the fix's
# own PR: the merge sha does not exist until the fix has merged. So the receipt
# is a second, trailer-free commit whose PR says what it is, and it is the only
# evidence `autonomy_check.py` condition (2) can read — a receipt that never
# landed is a receipt nobody else can see.

RECEIPTS = ROOT / "docs" / "qa" / "autonomy" / "receipts"
# The one evidence line `testing/merge_pr.py` prints. `autonomy_check.py`
# imports it, so a receipt's shape and the gate that validates the receipt
# cannot drift apart.
MERGE_EVIDENCE = re.compile(
    r"merge_pr:\s*pr=#(?P<pr>\d+)\s+head=(?P<head>[0-9a-f]{7,40})\s+"
    r"merge=(?P<merge>[0-9a-f]{7,40})\s+checks=(?P<checks>\S.*)")
# A refusal a later read clears on its own: a check still running, a state
# GitHub has not computed yet. Anything else — a red check, a duplicate patch, a
# BEHIND base, an UNSTABLE rollup — is a person's call or the lander's job, and
# waiting on it only spends the tick.
#
# The spellings are merge_pr's own: a check's status is `IN_PROGRESS` (the
# underscore is why "in progress" alone failed to match on the first live run),
# and an uncomputed merge state is `UNKNOWN`.
TRANSIENT_REFUSAL = re.compile(
    r"(?i)in[ _-]?progress|pending|queued|waiting|expected|UNKNOWN|"
    r"not finished computing|still evaluating|no check has run")


def transient(refusal):
    """True when re-asking `merge_pr` could turn this refusal into a merge."""
    return bool(TRANSIENT_REFUSAL.search(refusal or ""))
COMMIT_SUBJECT = {
    "stale-ruleset-paragraph":
        "fix(testing): replace the frozen stale ruleset paragraph",
    "stale-ruleset-clause": "fix(testing): replace the stale ruleset claim",
    "crlf-in-generated-artifact":
        "fix: normalise CRLF in a generated artifact",
}
DEFAULT_WAIT_SECONDS = 900
# The one class agy enrolled with a run-time condition: its three check names are
# re-read at fix time, not trusted from the permit.
LIVE_CHECK_CLASSES = ("stale-ruleset-paragraph",)


def _run(argv, cwd=None, stdin=None):
    return subprocess.run(argv, cwd=None if cwd is None else str(cwd),
                          input=stdin, capture_output=True, text=True)


def _git(root, *args):
    return _run(["git", "-C", str(root), *args])


def _gh(*args):
    return _run(["gh", *args])


def _stamp(run_at):
    return datetime.fromisoformat(
        run_at.replace("Z", "+00:00")).strftime("%Y%m%dT%H%M%SZ")


def _run_id(run_at):
    return hashlib.sha256(f"{run_at}|permit".encode("utf-8")).hexdigest()[:16]


def record_run(run_dir, run_id, run_at, class_name):
    """The tick's record of the run that acts, written before the merge.

    `autonomy_check.py` attributes a receipt to a cycle only when its run id is
    one of the tick's `run-*.json` files, so the run that acts writes one here.
    Written first, on purpose: a refused merge then leaves a sighting instead of
    an unattributable claim.
    """
    if run_dir is None:
        return None
    directory = Path(run_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"run-{_stamp(run_at)}-permit.json"
    path.write_text(json.dumps({"run_id": run_id, "run_at": run_at,
                                "surface": "permit", "class": class_name,
                                "cadence": "tick"}, indent=1) + "\n",
                    encoding="utf-8")
    return path


def _first_line(proc):
    text = (proc.stdout or proc.stderr or "").strip().splitlines()
    return text[0] if text else f"exit {proc.returncode} with no output"


def _compiles(root, rel):
    if not rel.endswith(".py"):
        return ""
    try:
        compile((Path(root) / rel).read_text(encoding="utf-8"), rel, "exec")
    except SyntaxError as exc:
        return f"the fixed file does not compile: {rel}:{exc.lineno}: {exc.msg}"
    return ""


def _merge_with_wait(root, pr, wait):
    """Call `merge_pr.py` until it merges, refuses hard, or the wait runs out.

    The merge decision stays `merge_pr`'s: this only re-asks a refusal that
    said the checks were still running. It never merges anything itself.
    """
    script = Path(root) / "testing" / "merge_pr.py"
    deadline = time.monotonic() + max(0, wait)
    while True:
        proc = _run([sys.executable, str(script), str(pr)], cwd=root)
        if proc.returncode == 0:
            return proc, ""
        text = (proc.stdout + proc.stderr).strip()
        if not transient(text) or time.monotonic() >= deadline:
            return proc, text
        time.sleep(min(30, max(1, deadline - time.monotonic())))


def _pr_body(doc, keys, run_id, base="origin/main"):
    class_name = doc["class"]
    return "\n".join([
        f"The permit `{class_name}` detected {keys} on `{base}` and the",
        "fixer rewrote exactly what the detector named. This PR was opened and",
        "merged by the scheduled tick; no person ran or read it.",
        "",
        f"Detector: {keys}",
        f"Base: {base}",
        f"Permit-Class: {class_name}",
        f"Proof: docs/qa/autonomy/permits/{class_name}.json",
        f"Cron-Run: {run_id}",
        "",
        "No issue: the enrolled permit produced this fix from the scheduled",
        "tick, so there is no filed issue to close.",
        "",
    ])


def _receipt(doc, keys, run_id, run_at, pr, head, merge, message, evidence,
             base="origin/main"):
    return {
        "class": doc["class"],
        "base": base,
        "detector": doc.get("detector"),
        "finding_keys": keys,
        "cron_run": {"run_id": run_id, "run_at": run_at},
        "merge": {"pr": pr, "head": head, "merge": merge,
                  "evidence_line": evidence, "message": message},
    }


def cycle(doc, root, run_id, run_at, *, run_dir=None, dry_run=False,
          wait=DEFAULT_WAIT_SECONDS, base="origin/main"):
    """One class, one pass. A clean pass returns quietly and touches nothing."""
    class_name = str(doc["class"])
    root = Path(root)
    findings = DETECTORS[class_name](root)
    if not findings:
        return {"class": class_name, "findings": 0, "acted": False}
    keys = ", ".join(str(finding["key"]) for finding in findings)
    try:
        _guard(class_name, findings)
    except PermissionError as exc:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": f"the guard refused: {exc}"}
    now = _now(run_at)
    class_rate = rate_state(class_name, root, now,
                            doc["rate_limit"]["merges_per_hour"])
    all_rate = rate_all_state(root, now, GLOBAL_MERGES_PER_HOUR)
    if class_rate is None or all_rate is None:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": "the merge history cannot be read from git"}
    if not class_rate["allowed"] or not all_rate["allowed"]:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": (f"over the rate limit: {class_rate['merges_last_hour']}"
                            f"/{class_rate['limit']} merge(s) for the class, "
                            f"{all_rate['merges_last_hour']}/{all_rate['limit']} "
                            f"overall in the last hour")}
    if class_name in LIVE_CHECK_CLASSES:
        # agy's enrolment ruling: the three names are re-read at run time, and a
        # drift refuses the class rather than rewriting a comment against a
        # ruleset that changed underneath it.
        drift = live_check_names(root)
        if drift:
            return {"class": class_name, "findings": len(findings),
                    "acted": False, "refused": "check-name drift: "
                                               + "; ".join(drift)}

    if dry_run:
        fixed = FIXERS[class_name](root, findings)
        left = DETECTORS[class_name](root)
        bad = next((msg for rel in fixed
                    if (msg := _compiles(root, rel))), "")
        return {"class": class_name, "findings": len(findings), "acted": True,
                "dry_run": True, "fixed": fixed, "keys": keys,
                "remaining": len(left), "refused": bad}

    dirty = _git(root, "status", "--porcelain")
    if dirty.returncode or dirty.stdout.strip():
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": "the checkout is not clean at origin/main; refusing "
                           "to commit a tree somebody else is holding"}
    fixed = FIXERS[class_name](root, findings)
    remaining = DETECTORS[class_name](root)
    if remaining:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": f"the fixer left {len(remaining)} finding(s); "
                           f"a partial fix is not a fix"}
    if not fixed:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": "the fixer changed no file"}
    bad = next((msg for rel in fixed if (msg := _compiles(root, rel))), "")
    if bad:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": bad}

    record_run(run_dir, run_id, run_at, class_name)
    subject = COMMIT_SUBJECT[class_name]
    branch = f"autonomy/{class_name}-{_stamp(run_at)}"
    switched = _git(root, "switch", "-C", branch, base)
    if switched.returncode:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": f"cannot cut {branch}: {_first_line(switched)}"}
    added = _git(root, "add", "--", *fixed)
    if added.returncode:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": f"cannot stage the fix: {_first_line(added)}"}
    message = "\n".join([f"Permit-Class: {class_name}", f"Detector: {keys}",
                         f"Proof: docs/qa/autonomy/permits/{class_name}.json",
                         f"Cron-Run: {run_id}"])
    committed = _git(root, "commit", "-q", "-m", subject, "-m", message)
    if committed.returncode:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": f"cannot commit: {_first_line(committed)}"}
    pushed = _git(root, "push", "-q", "-u", "origin", branch)
    if pushed.returncode:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": f"cannot push {branch}: {_first_line(pushed)}"}
    created = _gh("pr", "create", "--base", "main", "--head", branch,
                  "--title", subject,
                  "--body", _pr_body(doc, keys, run_id, base))
    found = re.search(r"/pull/(\d+)", created.stdout or "")
    if created.returncode or not found:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "refused": f"cannot open the PR: {_first_line(created)}"}
    pr = int(found.group(1))
    merged, refusal = _merge_with_wait(root, pr, wait)
    if merged.returncode != 0:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "pr": pr, "refused": f"merge_pr refused #{pr}: {refusal[:300]}"}
    evidence = MERGE_EVIDENCE.search(merged.stdout or "")
    if not evidence:
        return {"class": class_name, "findings": len(findings), "acted": False,
                "pr": pr, "refused": f"#{pr} merged with no evidence line"}
    view = _gh("pr", "view", str(pr), "--json", "headRefOid,mergeCommit")
    try:
        doc_view = json.loads(view.stdout or "{}")
        head_full = str(doc_view.get("headRefOid") or "")
        merge_full = str((doc_view.get("mergeCommit") or {}).get("oid") or "")
    except ValueError:
        head_full = merge_full = ""
    if view.returncode or not (head_full and merge_full):
        return {"class": class_name, "findings": len(findings), "acted": False,
                "pr": pr, "refused": f"#{pr} merged but its shas cannot be read"}
    _git(root, "fetch", "-q", "origin", "main")
    commit_message = _git(root, "show", "-s", "--format=%B",
                          merge_full).stdout or ""
    receipt = _receipt(doc, keys.split(", "), run_id, run_at, pr, head_full,
                       merge_full, commit_message, evidence.group(0).strip(),
                       base)
    result = {"class": class_name, "findings": len(findings), "acted": True,
              "pr": pr, "merge": merge_full, "head": head_full, "keys": keys,
              "receipt": None}
    landed, why = _land_receipt(root, receipt, wait)
    result["receipt"] = landed
    if why:
        result["refused"] = why
    return result


def _land_receipt(root, receipt, wait):
    """Commit the receipt on main, through the same merge path as the fix."""
    class_name = receipt["class"]
    merge7 = receipt["merge"]["merge"][:7]
    name = f"{class_name}-{merge7}.json"
    rel = (Path("docs") / "qa" / "autonomy" / "receipts" / name).as_posix()
    if _git(root, "cat-file", "-e", f"origin/main:{rel}").returncode == 0:
        return rel, ""
    branch = f"receipt/{class_name}-{merge7}"
    switched = _git(root, "switch", "-C", branch, "origin/main")
    if switched.returncode:
        return None, f"cannot cut {branch}: {_first_line(switched)}"
    target = Path(root) / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    body = "\n".join([
        f"The merge receipt for `{class_name}` `{merge7}`: the tick run id, the",
        "detector's keys, the merge_pr evidence line and the merge commit.",
        "`autonomy_check.py` condition (2) reads this file and nothing else,",
        "so a receipt that is not on main is not evidence.",
        "",
        "No issue: a receipt for a merge the permit already made.",
        "",
    ])
    staged = _git(root, "add", "--", rel)
    committed = _git(root, "commit", "-q", "-m",
                     f"chore(autonomy): receipt for {class_name} {merge7}",
                     "-m", f"Receipt-Of: {receipt['merge']['merge']}\n"
                           f"Cron-Run: {receipt['cron_run']['run_id']}")
    if staged.returncode or committed.returncode:
        return None, f"cannot commit the receipt: {_first_line(committed)}"
    pushed = _git(root, "push", "-q", "-u", "origin", branch)
    if pushed.returncode:
        return None, f"cannot push the receipt: {_first_line(pushed)}"
    created = _gh("pr", "create", "--base", "main", "--head", branch,
                  "--title", f"chore(autonomy): receipt for {class_name} {merge7}",
                  "--body", body)
    found = re.search(r"/pull/(\d+)", created.stdout or "")
    if created.returncode or not found:
        return None, f"cannot open the receipt PR: {_first_line(created)}"
    merged, refusal = _merge_with_wait(root, int(found.group(1)), wait)
    if merged.returncode != 0:
        return None, (f"the receipt PR #{found.group(1)} was refused: "
                      f"{refusal[:300]}")
    return rel, ""


def run_cycles(root, run_dir=None, dry_run=False, wait=DEFAULT_WAIT_SECONDS,
               only=None, base="origin/main", log=print):
    """Every enrolled class, in name order. Quiet when there is nothing to do."""
    root = Path(root).resolve()
    ok, results = check_permits(root)
    if not ok:
        bad = [f"{row['permit']}: {'; '.join(row['errors'])}"
               for row in results if not row["ok"]]
        log("autonomy: the permit set is refused — " + "; ".join(bad))
        return 1
    permits = root / "docs" / "qa" / "autonomy" / "permits"
    docs = [doc for _, doc, error in load_permits(permits)
            if error is None and doc and doc.get("auto_merge") is True]
    if only:
        docs = [doc for doc in docs if doc.get("class") == only]
    if not docs:
        return 0
    run_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_id = _run_id(run_at)
    code = 0
    for doc in sorted(docs, key=lambda item: str(item.get("class"))):
        try:
            result = cycle(doc, root, run_id, run_at, run_dir=run_dir,
                           dry_run=dry_run, wait=wait, base=base)
        except Exception as exc:  # a fixer that raises is a refusal, not a crash
            result = {"class": doc.get("class"), "acted": False,
                      "refused": f"the pass raised {type(exc).__name__}: {exc}"}
        if result.get("refused"):
            code = 1
            log(f"autonomy: {result['class']} refused — {result['refused']}")
            continue
        if not result.get("acted"):
            continue
        if result.get("dry_run"):
            log(f"autonomy: {result['class']} would fix "
                f"{len(result['fixed'])} file(s) for {result['keys']}; "
                f"{result['remaining']} finding(s) left after the fix")
            continue
        receipt = result.get("receipt") or "(no receipt landed)"
        log(f"autonomy: {result['class']} {result['keys']} → PR #{result['pr']} "
            f"merge {result['merge'][:7]}; receipt {receipt}")
    return code


# --- self-test -------------------------------------------------------------


def _selftest_tree(base):
    """A throwaway tree with one planted defect per implemented class."""
    root = Path(base)
    (root / "testing").mkdir(parents=True)
    (root / "wow-leveling" / "out" / "demo").mkdir(parents=True)
    (root / "testing" / "sample.py").write_text(
        "# A plan cannot require checks, so a merge is unproven.\n"
        "VALUE = 1\n", encoding="utf-8", newline="")
    (root / "wow-leveling" / "out" / "demo" / "plan.md").write_bytes(
        b"# plan\r\nstep one\r\n")
    # The canonical detector is imported from the real tree; a copy of the
    # module is enough because it resolves its own root only for its CLI.
    (root / "testing" / "portability.py").write_text(
        Path(__file__).resolve().parent.joinpath("portability.py").read_text(
            encoding="utf-8"), encoding="utf-8", newline="")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text(
        "name: data-accuracy\n"
        "name: reproducible-inference\n"
        "name: build-serve-health\n"
        "name: trust-root\n",
        encoding="utf-8", newline="")
    (root / "testing" / "merge_pr.py").write_text(
        "REQUIRED = ('data-accuracy', 'reproducible-inference',\n"
        "            'build-serve-health', 'trust-root')\n",
        encoding="utf-8", newline="")
    return root


# The retired paragraph, byte for byte (`STALE_PARAGRAPH_SHA256`). Written from
# `git show 655c1b2:testing/card_contract.py`, and the self-test asserts the
# digest rather than trusting the copy.
STALE_PARAGRAPH_TEXT = "\n".join([
    "# A card that claims a merge has to quote the evidence `testing/merge_pr.py`",
    "# printed. `AGENTS.md` makes that script the only merge path because `gh pr",
    "# merge` does not read CI and this repository's plan cannot require checks, so",
    "# a card saying \"merged as #170\" without the line is a merge nobody can point",
    "# at a green head for. The claim form is the one workers already write",
    "# (\"squash-merged as #168\"); a mention of history (\"#161 merged with a failing",
    "# check\") is prose, not a claim, and does not match.",
])


def _git_fixture(root, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    return subprocess.run(["git", "-C", str(root), *args], env=env,
                          capture_output=True, text=True)


def _runner_commit(root, body):
    """A commit carrying a `Permit-Class` trailer, dated now for the rate check."""
    _git_fixture(root, "add", "-A")
    _git_fixture(root, "commit", "-q", "--allow-empty", "-m", "fixture move",
                 "-m", body)


def _runner_tree(base):
    """A throwaway repo: the real permit set, the live-check files, no defect."""
    root = _selftest_tree(base)
    permits = ROOT / "docs" / "qa" / "autonomy" / "permits"
    dest = root / "docs" / "qa" / "autonomy" / "permits"
    dest.mkdir(parents=True, exist_ok=True)
    for path in sorted(permits.glob("*.json")):
        dest.joinpath(path.name).write_text(path.read_text(encoding="utf-8"),
                                            encoding="utf-8")
    _git_fixture(root, "init", "-q", "-b", "main")
    _git_fixture(root, "add", "-A")
    _git_fixture(root, "commit", "-q", "-m", "fixture")
    _git_fixture(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def self_test():
    failures = []

    def check(name, condition, detail=""):
        if not condition:
            failures.append(f"{name}: {detail}")
        return condition

    with tempfile.TemporaryDirectory(prefix="autonomy-selftest-") as tmp:
        root = _selftest_tree(tmp)

        stale = detect_stale_ruleset_clause(root)
        check("stale clause detected", len(stale) == 1, str(stale))
        check("the planted paragraph is the frozen block",
              hashlib.sha256(STALE_PARAGRAPH_TEXT.encode("utf-8")).hexdigest()
              == STALE_PARAGRAPH_SHA256)
        (root / "testing" / "paragraph.py").write_text(
            STALE_PARAGRAPH_TEXT + "\nVALUE = 2\n",
            encoding="utf-8", newline="")
        paragraph = detect_stale_paragraph(root)
        check("stale paragraph detected", len(paragraph) == 1, str(paragraph))
        crlf = detect_crlf(root)
        check("crlf detected", len(crlf) == 1, str(crlf))

        try:
            _guard("stale-ruleset-clause", [dict(stale[0],
                   path="wow-site/view.py")])
            check("guard refuses outside path", False, "no refusal")
        except PermissionError:
            check("guard refuses outside path", True)

        try:
            _guard("stale-ruleset-clause",
                   [dict(stale[0], key=f"k{i}", path="testing/sample.py")
                    for i in range(MAX_FINDINGS["stale-ruleset-clause"] + 1)])
            check("guard refuses over cap", False, "no refusal")
        except PermissionError:
            check("guard refuses over cap", True)

        fix_stale_ruleset_clause(root, stale)
        fix_stale_paragraph(root, paragraph)
        fix_crlf(root, crlf)
        check("stale clause gone after fix",
              detect_stale_ruleset_clause(root) == [])
        check("stale paragraph gone after fix",
              detect_stale_paragraph(root) == [])
        check("crlf gone after fix", detect_crlf(root) == [])
        text = (root / "testing" / "sample.py").read_text(encoding="utf-8")
        check("canonical sentence inserted",
              CANONICAL_RULESET_CLAIM in text.lower(), text)
        para = (root / "testing" / "paragraph.py").read_text(encoding="utf-8")
        check("canonical paragraph inserted",
              CANONICAL_PARAGRAPH in para, para)

        # A bad permit: auto_merge true with no captured proof.
        bad = {
            "class": "stale-ruleset-paragraph", "detector": "x", "fixer": "y",
            "proof": {}, "auto_merge": True, "rate_limit": {"merges_per_hour": 2},
            "revert": "z", "owner_gate": "none", "enrolled_by": "test",
            "enrolled_at": "2026-12-05T00:00:00+00:00",
            "agy": {"ruling": "deterministic", "objection": "o",
                    "rebuttal": "r"},
            "allowed_paths": ["testing/*.py"], "max_findings": 5, "status": "A",
        }
        errors = check_permit(bad, Path("bad.json"))
        check("bad permit refused", any("proof" in e for e in errors), str(errors))

        # A judge-file allowlist is refused.
        bad2 = dict(bad)
        bad2["proof"] = {
            "red_before": {"exit_code": 1, "output": "x"},
            "green_after": {"exit_code": 0, "output": "y"},
            "captured_at": "t", "commit": "abc"}
        bad2["allowed_paths"] = ["testing/merge_pr.py"]
        errors = check_permit(bad2, Path("bad2.json"))
        check("judge file refused",
              any("judging file" in e for e in errors), str(errors))

        # A not-deterministic ruling cannot auto-merge.
        bad3 = dict(bad2)
        bad3["allowed_paths"] = ["testing/*.py"]
        bad3["agy"] = {"ruling": "not deterministic", "objection": "o",
                       "rebuttal": "r"}
        errors = check_permit(bad3, Path("bad3.json"))
        check("not-deterministic refused",
              any("not deterministic" in e for e in errors), str(errors))

        check("rate counts trailers",
              count_permits(["Permit-Class: a\nmore",
                             "Permit-Class: b",
                             "no trailer"], "a") == 1)

        check("live check names clean", live_check_names(root) == [],
              str(live_check_names(root)))
        (root / ".github" / "workflows" / "ci.yml").write_text(
            "name: pipeline\n"
            "name: portability (static)\n"
            "name: vendor (no client art in version control)\n",
            encoding="utf-8", newline="")
        check("legacy three-check workflow detected as drift",
              len(live_check_names(root)) == 4, str(live_check_names(root)))
        (root / ".github" / "workflows" / "ci.yml").write_text(
            "name: data-accuracy\n", encoding="utf-8", newline="")
        check("live check name drift detected", bool(live_check_names(root)))

        # 13. The scheduled runner. Quiet on a clean tree; one cycle on a
        #     planted instance, refusing to cut a branch in a dry run; over the
        #     rate limit it refuses instead of queueing a second merge; a
        #     finding in a judging file is refused before any fix.
        run_root = _runner_tree(Path(tmp) / "runner")
        lines: list[str] = []
        code = run_cycles(run_root, dry_run=True, log=lines.append)
        check("the runner is quiet on a clean tree", code == 0 and not lines,
              str(lines))

        (run_root / "testing" / "sample.py").write_text(
            STALE_PARAGRAPH_TEXT + "\n", encoding="utf-8", newline="")
        lines = []
        code = run_cycles(run_root, dry_run=True, log=lines.append)
        check("a planted paragraph yields one cycle line",
              code == 0 and len(lines) == 1 and "would fix 1 file(s)" in lines[0]
              and "0 finding(s) left" in lines[0], str(lines))
        check("the dry run applied the fixer",
              CANONICAL_PARAGRAPH in (run_root / "testing" /
                                      "sample.py").read_text(encoding="utf-8"))
        branches = subprocess.run(
            ["git", "-C", str(run_root), "branch", "--list", "autonomy/*"],
            capture_output=True, text=True).stdout.strip()
        check("the dry run cut no branch", branches == "", branches)

        # The permit allows 2 merges/hour, so the third asks for a refusal.
        for _ in range(2):
            _runner_commit(run_root, "Permit-Class: stale-ruleset-paragraph")
        (run_root / "testing" / "sample.py").write_text(
            STALE_PARAGRAPH_TEXT + "\n", encoding="utf-8", newline="")
        lines = []
        code = run_cycles(run_root, dry_run=True, log=lines.append)
        check("a running check is transient",
              transient("REFUSED: #134 check 'pipeline' is IN_PROGRESS, "
                        "not SUCCESS [check]"))
        check("an uncomputed merge state is transient",
              transient("mergeStateStatus is UNKNOWN: GitHub has not finished "
                        "computing the merge state [merge-state]"))
        check("a red check is not transient",
              not transient("REFUSED: #134 check 'pipeline' is FAILURE, "
                            "not SUCCESS [check]"))
        check("an already-landed refusal is not transient",
              not transient("REFUSED: #134 already landed [ancestor]"))
        check("the PR body names the base it started from",
              "Base: plant/x" in _pr_body({"class": "stale-ruleset-paragraph"},
                                          "key", "run", "plant/x"))
        check("the rate limit refuses a second merge",
              code == 1 and any("over the rate limit" in line for line in lines),
              str(lines))

        (run_root / "testing" / "merge_pr.py").write_text(
            STALE_PARAGRAPH_TEXT + "\n"
            "REQUIRED = ('data-accuracy', 'reproducible-inference',\n"
            "            'build-serve-health', 'trust-root')\n",
            encoding="utf-8", newline="")
        (run_root / "testing" / "sample.py").write_text(
            "VALUE = 1\n", encoding="utf-8", newline="")
        lines = []
        code = run_cycles(run_root, dry_run=True, log=lines.append)
        check("a judging-file finding is refused before the fix",
              code == 1 and any("refused" in line and "merge_pr.py" in line
                                for line in lines), str(lines))
        check("the refused judging file was left alone",
              (run_root / "testing" / "merge_pr.py").read_text(
                  encoding="utf-8").startswith("# A card that claims"))

    if failures:
        print(f"FAIL - {len(failures)} self-test failure(s)")
        for line in failures:
            print(f"  {line}")
        return 1
    print("PASS - detectors reproduce, fixers are functions, guards refuse, "
          "permits are checked")
    return 0


# --- CLI -------------------------------------------------------------------


def _document(mode, class_name, payload, exit_code):
    return {
        "header": {
            "source": "testing/autonomy_permit.py",
            "build": SCHEMA,
            "generated_at": _now().isoformat(),
            "content_checked_at": payload.pop("checked_at", None),
            "mode": mode,
            "class": class_name,
        },
        "exit_code": exit_code,
        "payload": payload,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--detect", metavar="CLASS")
    parser.add_argument("--fix", metavar="CLASS")
    parser.add_argument("--check-permits", action="store_true")
    parser.add_argument("--check-live", action="store_true")
    parser.add_argument("--rate", metavar="CLASS")
    parser.add_argument("--rate-all", action="store_true")
    parser.add_argument("--revert-plan", nargs=2, metavar=("CLASS", "SHA"))
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--run", action="store_true",
                        help="the whole cycle from a scheduled tick")
    parser.add_argument("--run-dir", default=None,
                        help="where the tick keeps its run files ($TORTURE_OUT)")
    parser.add_argument("--only", default=None, metavar="CLASS",
                        help="restrict --run to one class")
    parser.add_argument("--base", default="origin/main", metavar="REF",
                        help="the ref a cycle starts from (the tick: origin/main)")
    parser.add_argument("--dry-run", action="store_true",
                        help="detect and fix, but cut no branch and open no PR")
    parser.add_argument("--wait", type=int, default=DEFAULT_WAIT_SECONDS,
                        help="seconds to re-ask merge_pr while checks run")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--ci", default=None, metavar="PATH",
                        help="workflow file for --check-live / --check-permits "
                             "(default: <root>/.github/workflows/ci.yml)")
    parser.add_argument("--now", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.run:
        collected: list[str] = []
        code = run_cycles(args.root, run_dir=args.run_dir,
                          dry_run=args.dry_run, wait=args.wait,
                          only=args.only, base=args.base, log=collected.append)
        for line in collected:
            print(line)
        return code

    if args.self_test:
        return self_test()

    if args.detect:
        if args.detect not in DETECTORS:
            print(f"unknown class {args.detect!r}; implemented: "
                  f"{', '.join(FINDING_KINDS)}", file=sys.stderr)
            return 2
        findings = DETECTORS[args.detect](args.root)
        if args.json:
            print(json.dumps(_document("detect", args.detect,
                                        {"findings": findings},
                                        1 if findings else 0), indent=1))
        else:
            for finding in findings:
                print(f"RED {finding['key']}: {finding['text']}")
            print(f"{len(findings)} finding(s) for {args.detect}")
        return 1 if findings else 0

    if args.fix:
        if args.fix not in FIXERS:
            print(f"unknown class {args.fix!r}", file=sys.stderr)
            return 2
        findings = DETECTORS[args.fix](args.root)
        try:
            _guard(args.fix, findings)
        except PermissionError as exc:
            print(f"REFUSED {exc}", file=sys.stderr)
            return 1
        changed = FIXERS[args.fix](args.root, findings)
        remaining = DETECTORS[args.fix](args.root)
        payload = {"fixed": changed, "remaining": remaining}
        if args.json:
            print(json.dumps(_document("fix", args.fix, payload,
                                        0 if not remaining else 1), indent=1))
        else:
            for rel in changed:
                print(f"FIXED {rel}")
            print(f"{len(changed)} file(s) fixed, {len(remaining)} finding(s) left")
        return 0 if not remaining else 1

    if args.check_live:
        drift = live_check_names(args.root, ci_path=args.ci)
        if args.json:
            print(json.dumps(_document("check-live", None,
                                        {"required": list(REQUIRED_CHECKS),
                                         "drift": drift}, 1 if drift else 0),
                             indent=1))
        else:
            for line in drift:
                print(f"DRIFT {line}")
            print("live four-check names match ci.yml and merge_pr.py"
                  if not drift else "drift: the permit's names are stale")
        return 1 if drift else 0

    if args.check_permits:
        ok, results = check_permits(args.root, ci_path=args.ci)
        if args.json:
            print(json.dumps(_document("check-permits", None,
                                        {"results": results, "ok": ok},
                                        0 if ok else 1), indent=1))
        else:
            for row in results:
                print(f"{'PASS' if row['ok'] else 'FAIL'} {row['permit']}"
                      + ("" if row["ok"] else ": " + "; ".join(row["errors"])))
            print(f"{len(results)} permit(s), "
                  f"{'all valid' if ok else 'refused'}")
        return 0 if ok else 1

    if args.rate:
        now = _now(args.now)
        permit = next((doc for _, doc, _ in load_permits()
                       if doc and doc.get("class") == args.rate), None)
        if permit is None:
            print(f"no permit for {args.rate!r}", file=sys.stderr)
            return 2
        state = rate_state(args.rate, args.root, now,
                           permit["rate_limit"]["merges_per_hour"])
        if state is None:
            print("cannot read git history", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(_document("rate", args.rate, state,
                                        0 if state["allowed"] else 1),
                             indent=1))
        else:
            print(f"{state['class']}: {state['merges_last_hour']}/"
                  f"{state['limit']} merges in the last hour - "
                  f"{'allowed' if state['allowed'] else 'REFUSED'}")
        return 0 if state["allowed"] else 1

    if args.rate_all:
        now = _now(args.now)
        state = rate_all_state(args.root, now, GLOBAL_MERGES_PER_HOUR)
        if state is None:
            print("cannot read git history", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(_document("rate-all", None, state,
                                        0 if state["allowed"] else 1),
                             indent=1))
        else:
            print(f"all classes: {state['merges_last_hour']}/"
                  f"{state['limit']} permit merges in the last hour - "
                  f"{'allowed' if state['allowed'] else 'REFUSED'}")
        return 0 if state["allowed"] else 1

    if args.revert_plan:
        class_name, merge_sha = args.revert_plan
        commands = revert_plan(class_name, merge_sha)
        if args.json:
            print(json.dumps(_document("revert-plan", class_name,
                                        {"commands": commands}, 0), indent=1))
        else:
            for command in commands:
                print(command)
        return 0

    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
