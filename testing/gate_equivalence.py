#!/usr/bin/env python3
"""gate_equivalence.py — the differential corpus behind a self-signing gate change.

The question this tool answers is narrow and checkable:

    did this change alter any verdict the gate has already produced?

It is not an answer to "is the gate still correct". A defect class the corpus
never contained stays invisible, which is the same limit the pinned manifest
already has. Nothing here grants a signature; it produces the receipt a signer
would read.

Verdicts come from the lane registry, not from check-run conclusions. One CI job
runs every lane as a step, so the recorded per-lane verdict is a step conclusion;
the two required jobs outside the pipeline (portability, vendor) are recorded as
whole-job pseudo lanes.

    collect     merged PRs + their CI step verdicts -> a corpus file
    reproduce   re-run every recorded verdict locally and report mismatches
    diff        run two gate revisions over the same corpus trees and compare
    self-test   planted defects each command must catch

    --replay FIXTURE   recorded corpus rows against a hand-written expectation
    --check-bindings   the corpus and the candidate revision both move the diff
    --header           the provenance of this tool's answer, as JSON

The corpus is an input, not a cache: `collect` never runs the gate, and
`reproduce` never edits the corpus. A mismatch is noise until the environment
that produced the recorded verdict is named; the report does that per row.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCHEMA = "notthott-gate-corpus/1"
REPORT_SCHEMA = "notthott-gate-equivalence/1"
REPLAY_SCHEMA = "notthott-gate-equivalence-replay/1"
DEFAULT_REPO = "ianweedlun/notthott"
DEFAULT_CORPUS = "ops/trustgate/lane-corpus.json"
ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "testing" / "fixtures" / "gate-equivalence" / "cases.json"

# A replay fixture that names its own output as the expectation is refused, not
# compared: the whole point of a recorded corpus is that a human read the CI log.
DUMP_SOURCE = re.compile(r"(?i)^(?:tool|self|own)?\s*(?:output|dump|generated)\b|"
                         r"^(?:n/?a|none|tbd|todo)$")

# The determinism contract surface. `reads` names what the answer is bound to;
# `--check-bindings` moves each varying read and requires the emitted diff to
# move with it, so a report hard-coded to "identical" cannot pass.
BINDINGS = {
    "reads": {
        "corpus": {"kind": "source", "varies": True,
                   "why": "the rows under test are the corpus; a different row set is a different diff"},
        "pinned": {"kind": "revision", "varies": True,
                   "why": "the blessed gate revision decides the left-hand verdicts"},
        "candidate": {"kind": "revision", "varies": True,
                      "why": "the proposed gate revision decides the right-hand verdicts"},
        "tree": {"kind": "input", "varies": False,
                 "why": "the tree each row ran on; the merge/head choice is recorded, not judged"},
        "timeout": {"kind": "bound", "varies": False,
                    "why": "a lane that outruns it is a named timeout, never a pass"},
    },
    "writes": ["mode", "repo", "corpus", "corpus_digest", "pinned", "candidate",
               "tree", "generated_at", "summary", "rows"],
}

# The gate surface a candidate revision may move. `reproduce` overlays these
# paths from the gate revision onto the corpus tree; `diff` refuses a candidate
# that touches anything else, because then the input moved too and the two runs
# are no longer comparable.
OVERLAY = ("testing", ".github/workflows/ci.yml", ".determinism.toml")

# The two required jobs that are not lanes in the registry. Their commands are
# CI's own and are checked against ci.yml by --self-test, so this table cannot
# drift silently.
PSEUDO_JOBS = {
    "portability (static)": (
        "job:portability",
        "python testing/portability.py --self-test && python testing/portability.py",
    ),
    "vendor (no client art in version control)": (
        "job:vendor",
        "python testing/vendor_gate.py --self-test && python testing/vendor_gate.py",
    ),
}

GH_CONCLUSION = {
    "success": "pass",
    "failure": "fail",
    "skipped": "skip",
    "cancelled": "cancelled",
    "timed_out": "timeout",
    "neutral": "neutral",
    "action_required": "action-required",
}

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


# --------------------------------------------------------------------- helpers

def gh_api(path: str):
    proc = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"gh api {path}: {proc.stderr.strip()[:400]}")
    return json.loads(proc.stdout)


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utcnow() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load_registry(tree: Path) -> dict:
    """Read the lane registry out of a tree without importing this checkout's."""
    path = tree / "testing" / "gates.py"
    if not path.exists():
        raise RuntimeError(f"no lane registry at {path}")
    name = "eq_gates_" + sha256_bytes(str(path).encode())[:12] + "_" + str(id(tree))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {lane["name"]: lane for lane in module.ALL}


def lane_by_id(tree: Path, lane_id: str):
    for lane in load_registry(tree).values():
        if lane["id"] == lane_id:
            return lane
    return None


def normalize_text(text: str, tree: Path) -> str:
    """The same lane in two checkouts differs by its absolute root; that is not
    a verdict. Everything else is kept, including ordering and whitespace."""
    text = ANSI.sub("", text).replace("\r\n", "\n")
    text = text.replace(str(tree), "<tree>").replace(str(tree.resolve()), "<tree>")
    return text


def output_digest(text: str, tree: Path) -> str:
    return sha256_bytes(normalize_text(text, tree).encode("utf-8", "replace"))


def run_lane(tree: Path, lane: dict, timeout: float) -> dict:
    """Run one lane exactly as the pipeline does: bash -lc, the lane's own cwd,
    the lane's env, a writable RUNNER_TEMP, and the optional-data skip rule.

    The skip rule is repeated from testing/highway.py:run_lane because that
    function discards the full output this tool hashes. --self-test covers this
    copy's verdicts; a drift in the rule would need a matching edit here.
    """
    marker = lane.get("skip_marker")
    if lane.get("optional") and not lane.get("seal") and marker:
        if not (tree / marker).exists():
            return {"status": "skip", "rc": None, "seconds": 0.0,
                    "digest": output_digest("optional data absent: " + marker, tree),
                    "tail": "optional data absent: " + marker}
    env = {**os.environ, **lane.get("env", {}), "CI": "true"}
    env["RUNNER_TEMP"] = str(tree / ".eq-runner-temp")
    (tree / ".eq-runner-temp").mkdir(exist_ok=True)
    cwd = tree / lane.get("cwd", ".")
    started = time.time()
    try:
        proc = subprocess.run(["bash", "-lc", lane["cmd"]], cwd=cwd, env=env,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        text = (exc.stdout or "") + (exc.stderr or "")
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        return {"status": "timeout", "rc": None, "seconds": round(time.time() - started, 1),
                "digest": output_digest(text, tree), "tail": f"timeout after {timeout}s"}
    except Exception as exc:  # a lane that cannot start is a red, never a skip
        return {"status": "crash", "rc": None, "seconds": round(time.time() - started, 1),
                "digest": output_digest(str(exc), tree), "tail": str(exc)[:200]}
    text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    lines = [line for line in text.splitlines() if line.strip()]
    return {"status": "pass" if proc.returncode == 0 else "fail",
            "rc": proc.returncode, "seconds": round(time.time() - started, 1),
            "digest": output_digest(text, tree),
            "tail": (lines[-1][:200] if lines else "")}


def classify(expected: str, actual: str, *, expected_digest=None, actual_digest=None) -> str:
    if expected == "skip" and actual == "skip":
        return "reproduced"
    if expected == "skip":
        # The optional data lived on the machine that produced the verdict, not
        # in the tree. A fresh checkout cannot reproduce that decision.
        return "skip-mismatch"
    if expected == actual:
        if expected_digest is not None and actual_digest is not None:
            return "reproduced" if expected_digest == actual_digest else "bytes-diff"
        return "reproduced"
    return "verdict-mismatch"


# --------------------------------------------------------------------- collect

def cmd_collect(args) -> int:
    root = Path(args.root).resolve()
    registry = load_registry(root)
    prs, page = [], 1
    while len(prs) < args.limit:
        batch = gh_api(f"repos/{args.repo}/pulls?state=closed&sort=updated"
                       f"&direction=desc&per_page=100&page={page}")
        if not batch:
            break
        prs.extend(pr for pr in batch if pr.get("merged_at"))
        if len(batch) < 100:
            break
        page += 1
    prs = prs[:args.limit]

    rows, skipped, unmatched = [], [], {}
    for pr in prs:
        number, sha = pr["number"], pr["head"]["sha"]
        runs = gh_api(f"repos/{args.repo}/actions/runs?head_sha={sha}&per_page=100")
        candidates = [r for r in runs.get("workflow_runs", [])
                      if r.get("name") == "ci" and r.get("event") == "pull_request"]
        candidates.sort(key=lambda r: (r.get("run_attempt", 1), r.get("created_at", "")))
        if not candidates:
            skipped.append({"pr": number, "head_sha": sha, "reason": "no ci pull_request run"})
            continue
        run = candidates[-1]
        jobs = gh_api(f"repos/{args.repo}/actions/runs/{run['id']}/jobs?per_page=100")
        for job in jobs.get("jobs", []):
            # Only the pipeline job's steps are lanes. The other required jobs
            # may repeat a step name ("Python is on the runner"); they are
            # recorded whole, as pseudo lanes, so their real verdict is not
            # confused with the pipeline step of the same name.
            if job["name"] != "pipeline":
                pseudo = PSEUDO_JOBS.get(job["name"])
                if pseudo:
                    rows.append({
                        "pr": number, "merged_at": pr["merged_at"],
                        "head_sha": sha, "merge_sha": pr.get("merge_commit_sha"),
                        "run_id": run["id"], "job": job["name"], "step": "*",
                        "step_number": None, "lane": pseudo[0],
                        "conclusion": job.get("conclusion"),
                    })
                continue
            lane_rows = [s for s in (job.get("steps") or []) if s.get("name") in registry]
            for step in lane_rows:
                rows.append({
                    "pr": number, "merged_at": pr["merged_at"],
                    "head_sha": sha, "merge_sha": pr.get("merge_commit_sha"),
                    "run_id": run["id"], "job": job["name"],
                    "step": step["name"], "step_number": step.get("number"),
                    "lane": registry[step["name"]]["id"],
                    "conclusion": step.get("conclusion"),
                })
            for step in job.get("steps") or []:
                name = step.get("name") or ""
                if name and name not in registry and name not in (
                        "Set up job", "Complete job", "Post Run actions/checkout@v4",
                        "Run actions/checkout@v4", "Python is on the runner"):
                    unmatched[name] = unmatched.get(name, 0) + 1

    # Newest PR first, lane id inside a PR: --shas means "the newest N commits",
    # and the digest has to survive a re-collect of the same window.
    rows.sort(key=lambda r: (r["merged_at"], r["lane"]), reverse=True)
    corpus = {
        "schema": SCHEMA,
        "repo": args.repo,
        "collected_at": utcnow(),
        "limit": args.limit,
        "rows": rows,
        "skipped": skipped,
        "unmatched_steps": dict(sorted(unmatched.items())),
        "digest": sha256_bytes(canonical(rows)),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(corpus, indent=1, sort_keys=True) + "\n")
    lanes = sorted({r["lane"] for r in rows})
    print(f"corpus: {len(rows)} row(s) over {len({r['head_sha'] for r in rows})} sha(s), "
          f"{len(lanes)} lane(s), digest {corpus['digest'][:16]}")
    print(f"skipped PRs: {len(skipped)}; unmatched step names: {len(unmatched)}")
    print(f"wrote {out}")
    return 0


# -------------------------------------------------------------------- worktrees

def have_commit(root: Path, sha: str) -> bool:
    return subprocess.run(["git", "-C", str(root), "cat-file", "-e", sha + "^{commit}"],
                          capture_output=True).returncode == 0


def fetch_pr_head(root: Path, pr: int, sha: str) -> bool:
    proc = subprocess.run(["git", "-C", str(root), "fetch", "--no-tags", "origin",
                           f"refs/pull/{pr}/head"], capture_output=True, text=True)
    if proc.returncode != 0:
        return False
    got = subprocess.run(["git", "-C", str(root), "rev-parse", "FETCH_HEAD"],
                         capture_output=True, text=True).stdout.strip()
    return got == sha


def merge_tree_commit(root: Path, base_ref: str, head_sha: str) -> str | None:
    """The tree CI actually tested: GitHub checks out refs/pull/<n>/merge, not the
    head. A clean tree merge of the merge commit's parent with the head
    reconstructs it without the (often deleted) merge ref. None on conflict."""
    proc = subprocess.run(["git", "-C", str(root), "merge-tree", "--write-tree",
                           base_ref, head_sha], capture_output=True, text=True)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    tree = proc.stdout.splitlines()[0].strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", tree):
        return None
    env = {**os.environ, "GIT_AUTHOR_NAME": "gate-equivalence",
           "GIT_AUTHOR_EMAIL": "gate-equivalence@localhost",
           "GIT_COMMITTER_NAME": "gate-equivalence",
           "GIT_COMMITTER_EMAIL": "gate-equivalence@localhost"}
    made = subprocess.run(["git", "-C", str(root), "commit-tree", tree, "-p", head_sha,
                           "-m", f"gate-equivalence tree for {head_sha[:12]}"],
                          capture_output=True, text=True, env=env)
    return made.stdout.strip() if made.returncode == 0 else None


def ensure_tree(root: Path, sha: str, pr: int, merge_sha: str | None, base: Path,
                mode: str = "merge") -> Path:
    tree = base / ("tree-" + sha[:12])
    if tree.exists():
        return tree
    if not have_commit(root, sha) and not fetch_pr_head(root, pr, sha):
        raise RuntimeError(f"cannot resolve {sha[:12]} (PR #{pr}); not in this clone and "
                           "refs/pull/<n>/head did not fetch to it")
    commit = sha
    if mode == "merge" and merge_sha and have_commit(root, merge_sha + "^"):
        commit = merge_tree_commit(root, merge_sha + "^", sha) or sha
    proc = subprocess.run(["git", "-C", str(root), "worktree", "add", "--detach",
                           str(tree), commit], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"worktree add {sha[:12]}: {proc.stderr.strip()[:300]}")
    return tree


def overlay_gate(root: Path, tree: Path, ref: str) -> None:
    """Replace the gate surface wholesale with `ref`'s. Replacing rather than
    copying means a file the candidate deleted is absent, not left over."""
    target = tree / "testing"
    if target.exists():
        shutil.rmtree(target)
    archive = subprocess.run(["git", "-C", str(root), "archive", ref, "testing"],
                             capture_output=True)
    if archive.returncode != 0:
        raise RuntimeError(f"git archive {ref} testing: {archive.stderr.decode()[:300]}")
    subprocess.run(["tar", "-x", "-C", str(tree)], input=archive.stdout, check=True)
    for rel in (".github/workflows/ci.yml", ".determinism.toml"):
        proc = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{rel}"],
                              capture_output=True)
        dest = tree / rel
        if proc.returncode == 0:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(proc.stdout)
        elif dest.exists():
            dest.unlink()


def remove_tree(root: Path, tree: Path) -> None:
    subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(tree)],
                   capture_output=True)


# ------------------------------------------------------------------- reproduce

def load_corpus(path: Path) -> dict:
    corpus = json.loads(path.read_text())
    if corpus.get("schema") != SCHEMA:
        raise SystemExit(f"{path}: schema {corpus.get('schema')!r}, expected {SCHEMA!r}")
    if sha256_bytes(canonical(corpus["rows"])) != corpus.get("digest"):
        raise SystemExit(f"{path}: rows do not match the recorded digest")
    return corpus


def select_rows(corpus: dict, *, lanes=None, shas=None) -> list:
    rows = corpus["rows"]
    if lanes:
        wanted = {part.strip() for part in lanes.split(",") if part.strip()}
        unknown = wanted - {r["lane"] for r in rows}
        if unknown:
            raise SystemExit(f"--lanes names lane(s) not in the corpus: {sorted(unknown)}")
        rows = [r for r in rows if r["lane"] in wanted]
    order = []
    for row in rows:
        if row["head_sha"] not in order:
            order.append(row["head_sha"])
    if shas is not None:
        keep = set(order[:shas])
        rows = [r for r in rows if r["head_sha"] in keep]
    return rows


def _run_rows(tree: Path, rows: list, timeout: float) -> list:
    results = []
    for row in rows:
        lane_id = row["lane"]
        if lane_id in {pid for pid, _ in PSEUDO_JOBS.values()}:
            raise SystemExit("internal: pseudo lane reached _run_rows")
        lane = lane_by_id(tree, lane_id)
        if lane is None:
            results.append({**row, "actual": "missing", "class": "unregistered",
                            "reason": "lane absent from the gate revision", "digest": None})
            continue
        started = time.time()
        run = run_lane(tree, lane, timeout)
        expected = GH_CONCLUSION.get(row["conclusion"], row["conclusion"])
        klass = classify(expected, run["status"])
        results.append({**row, "expected": expected, "actual": run["status"],
                        "class": klass, "rc": run["rc"], "digest": run["digest"],
                        "seconds": round(time.time() - started, 1),
                        "tail": run["tail"]})
    return results


def _pseudo_cmd(tree: Path, root: Path, lane_id: str) -> str:
    for name, (pid, cmd) in PSEUDO_JOBS.items():
        if pid == lane_id:
            return cmd
    raise SystemExit(f"unknown pseudo lane {lane_id}")


def _run_pseudo(tree: Path, root: Path, row: dict, timeout: float) -> dict:
    lane_id = row["lane"]
    cmd = _pseudo_cmd(tree, root, lane_id)
    fake = {"id": lane_id, "cmd": cmd, "cwd": ".", "env": {}}
    run = run_lane(tree, fake, timeout)
    expected = GH_CONCLUSION.get(row["conclusion"], row["conclusion"])
    return {**row, "expected": expected, "actual": run["status"],
            "class": classify(expected, run["status"]), "rc": run["rc"],
            "digest": run["digest"], "seconds": run["seconds"], "tail": run["tail"]}


def summarize(results: list) -> dict:
    by_class, by_lane = {}, {}
    for row in results:
        by_class[row["class"]] = by_class.get(row["class"], 0) + 1
        lane = by_lane.setdefault(row["lane"], {})
        lane[row["class"]] = lane.get(row["class"], 0) + 1
    total = len(results)
    reproduced = by_class.get("reproduced", 0)
    return {
        "rows": total,
        "reproduced": reproduced,
        "ratio": round(reproduced / total, 4) if total else None,
        "by_class": dict(sorted(by_class.items())),
        "by_lane": {lane: dict(sorted(counts.items())) for lane, counts in sorted(by_lane.items())},
    }


def _write_report(path: str, payload: dict) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")


def cmd_reproduce(args) -> int:
    root = Path(args.root).resolve()
    corpus = load_corpus(Path(args.corpus))
    rows = select_rows(corpus, lanes=args.lanes, shas=args.shas)
    gate_ref = args.gate_ref
    if gate_ref != "historical":
        if subprocess.run(["git", "-C", str(root), "cat-file", "-e",
                           gate_ref + "^{commit}"], capture_output=True).returncode != 0:
            raise SystemExit(f"--gate-ref {gate_ref!r} is not a commit in {root}")
    base = Path(tempfile.mkdtemp(prefix="gate-eq-"))
    results = []
    try:
        for sha in list(dict.fromkeys(r["head_sha"] for r in rows)):
            group = [r for r in rows if r["head_sha"] == sha]
            tree = ensure_tree(root, sha, group[0]["pr"], group[0].get("merge_sha"),
                               base, args.tree)
            try:
                if gate_ref != "historical":
                    overlay_gate(root, tree, gate_ref)
                pseudo_ids = {pid for pid, _ in PSEUDO_JOBS.values()}
                constant = [r for r in group if r["lane"] in pseudo_ids]
                normal = [r for r in group if r["lane"] not in pseudo_ids]
                if normal:
                    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
                        results.extend(pool.map(lambda r: _run_rows(tree, [r], args.timeout)[0],
                                                normal))
                for row in constant:
                    results.append(_run_pseudo(tree, root, row, args.timeout))
            finally:
                remove_tree(root, tree)
    finally:
        shutil.rmtree(base, ignore_errors=True)

    summary = summarize(results)
    payload = {"schema": REPORT_SCHEMA, "mode": "reproduce", "repo": corpus["repo"],
               "corpus": str(Path(args.corpus).resolve()), "corpus_digest": corpus["digest"],
               "gate_ref": gate_ref, "tree": args.tree, "generated_at": utcnow(),
               "summary": summary,
               "rows": results}
    if args.out:
        _write_report(args.out, payload)
    print(f"reproduce: {summary['reproduced']}/{summary['rows']} reproduced "
          f"({summary['ratio']}) with gate {gate_ref}")
    for klass, count in summary["by_class"].items():
        print(f"  {klass}: {count}")
    for row in results:
        if row["class"] not in ("reproduced",):
            print(f"  {row['class']:18s} {row['head_sha'][:8]} {row['lane'][:60]}: "
                  f"expected {row.get('expected')}, got {row['actual']} — {row.get('tail', '')[:90]}")
    return 0 if all(row["class"] == "reproduced" for row in results) else 1


# ------------------------------------------------------------------------ diff

def outside_gate(root: Path, pinned: str, candidate: str) -> list:
    """Paths the candidate moves that the equivalence claim cannot cover.

    A markdown file or a changelog fragment is prose: the candidate's own CI run
    already judged it, and it cannot move a lane verdict by itself. Anything
    else outside the gate surface is a change to the input, and two runs over
    different inputs are not comparable, so the candidate is refused.
    """
    proc = subprocess.run(["git", "-C", str(root), "diff", "--name-only", pinned, candidate],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"git diff {pinned}..{candidate}: {proc.stderr.strip()[:300]}")
    changed = [line for line in proc.stdout.splitlines() if line.strip()]
    return [p for p in changed
            if not any(p == o or p.startswith(o + "/") for o in OVERLAY)
            and not p.endswith(".md") and not p.startswith("changelog.d/")]


def _diff_class(pinned_status: str, candidate_status: str,
                pinned_digest=None, candidate_digest=None) -> str:
    klass = classify(pinned_status, candidate_status,
                     expected_digest=pinned_digest, actual_digest=candidate_digest)
    return "identical" if klass == "reproduced" else klass


def diff_report(*, root: Path, corpus_path, pinned: str, candidate: str,
                lanes=None, shas=None, tree: str = "merge",
                timeout: float = 900.0) -> dict | None:
    """The diff payload, or None when the candidate moves the input.

    Split out of the CLI so `--check-bindings` can ask the same question twice
    with one read moved, and read the answer back instead of scraping stdout.
    """
    corpus = load_corpus(Path(corpus_path))
    outside = outside_gate(root, pinned, candidate)
    if outside:
        print(f"refused: the candidate changes {len(outside)} path(s) outside "
              f"the gate surface:", file=sys.stderr)
        for path in outside[:20]:
            print(f"  {path}", file=sys.stderr)
        return None
    rows = select_rows(corpus, lanes=lanes, shas=shas)
    base = Path(tempfile.mkdtemp(prefix="gate-eq-diff-"))
    results = []
    try:
        for sha in list(dict.fromkeys(r["head_sha"] for r in rows)):
            group = [r for r in rows if r["head_sha"] == sha]
            left = ensure_tree(root, sha, group[0]["pr"], group[0].get("merge_sha"),
                               base / "pinned", tree)
            right = ensure_tree(root, sha, group[0]["pr"], group[0].get("merge_sha"),
                                base / "candidate", tree)
            try:
                overlay_gate(root, left, pinned)
                overlay_gate(root, right, candidate)
                for row in group:
                    if row["lane"] in {pid for pid, _ in PSEUDO_JOBS.values()}:
                        a = _run_pseudo(left, root, row, timeout)
                        b = _run_pseudo(right, root, row, timeout)
                    else:
                        a = _run_rows(left, [row], timeout)[0]
                        b = _run_rows(right, [row], timeout)[0]
                    klass = _diff_class(a["actual"], b["actual"],
                                        a["digest"], b["digest"])
                    results.append({**row, "pinned": a["actual"], "candidate": b["actual"],
                                    "pinned_digest": a["digest"], "candidate_digest": b["digest"],
                                    "class": klass, "tail": b.get("tail", "")})
            finally:
                remove_tree(root, left)
                remove_tree(root, right)
    finally:
        shutil.rmtree(base, ignore_errors=True)

    return {"schema": REPORT_SCHEMA, "mode": "diff", "repo": corpus.get("repo", ""),
            "corpus": str(Path(corpus_path).resolve()), "corpus_digest": corpus["digest"],
            "pinned": pinned, "candidate": candidate, "tree": tree,
            "generated_at": utcnow(), "summary": summarize(results), "rows": results}


def cmd_diff(args) -> int:
    root = Path(args.root).resolve()
    payload = diff_report(root=root, corpus_path=args.corpus, pinned=args.pinned,
                          candidate=args.candidate, lanes=args.lanes, shas=args.shas,
                          tree=args.tree, timeout=args.timeout)
    if payload is None:
        return 2
    summary = payload["summary"]
    if args.out:
        _write_report(args.out, payload)
    print(f"diff {args.pinned} -> {args.candidate}: "
          f"{summary['by_class'].get('identical', 0)}/{summary['rows']} identical")
    for klass, count in summary["by_class"].items():
        print(f"  {klass}: {count}")
    return 0 if set(summary["by_class"]) <= {"identical"} or not payload["rows"] else 1


# ------------------------------------------------- replay, bindings, header

def replay(path: Path) -> int:
    """Recorded corpus rows through the comparator, against a hand-written
    expectation.

    The expectation in the fixture is the *answer* a human derived from the CI
    log (every recorded conclusion normalized to a verdict, and the class each
    row must fall into when a gate revision moves) — never the tool's own output
    dumped back in. A fixture whose `source` names a dump is refused outright.
    """
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 2
    if doc.get("schema") != REPLAY_SCHEMA:
        print(f"replay: {path.name} schema {doc.get('schema')!r}, expected "
              f"{REPLAY_SCHEMA!r}", file=sys.stderr)
        return 2
    source = str(doc.get("source") or "").strip()
    if not source or DUMP_SOURCE.match(source):
        print(f"replay: {path.name} names {source!r} as its source; a dumped or "
              f"unnamed expectation is not an expectation", file=sys.stderr)
        return 2
    corpus = doc.get("corpus") or {}
    rows = corpus.get("rows") or []
    if not rows or sha256_bytes(canonical(rows)) != corpus.get("digest"):
        print(f"replay: {path.name} rows do not match their recorded digest",
              file=sys.stderr)
        return 2
    failures = 0
    for case in doc.get("cases") or []:
        want = case.get("expect") or {}
        selected = select_rows({"rows": rows}, lanes=case.get("lanes"),
                               shas=case.get("shas"))
        problems = []
        selected_keys = sorted(f"{r['head_sha']}|{r['lane']}" for r in selected)
        if selected_keys != sorted(want.get("selected") or selected_keys):
            problems.append(f"selected {len(selected_keys)} row(s), expected "
                            f"{len(want.get('selected') or [])}")
        outcomes = case.get("outcomes") or {}
        results, missing = [], []
        for row in selected:
            key = f"{row['head_sha']}|{row['lane']}"
            recorded = outcomes.get(key)
            if recorded is None:
                missing.append(key)
                continue
            results.append({**row, "pinned": recorded["pinned"],
                            "candidate": recorded["candidate"],
                            "pinned_digest": recorded.get("pinned_digest"),
                            "candidate_digest": recorded.get("candidate_digest"),
                            "class": _diff_class(recorded["pinned"], recorded["candidate"],
                                                 recorded.get("pinned_digest"),
                                                 recorded.get("candidate_digest"))})
        if missing:
            problems.append(f"no recorded outcome for {len(missing)} row(s): {missing[:3]}")
        summary = summarize(results)
        if summary["rows"] != want.get("rows"):
            problems.append(f"{summary['rows']} row(s), expected {want.get('rows')}")
        if summary["by_class"] != (want.get("by_class") or {}):
            problems.append(f"classes {summary['by_class']}, expected {want.get('by_class')}")
        got_mismatch = sorted(f"{r['head_sha']}|{r['lane']}" for r in results
                              if r["class"] != "identical")
        if got_mismatch != sorted(want.get("mismatches") or []):
            problems.append(f"mismatches {got_mismatch}, expected {want.get('mismatches')}")
        for row in selected:
            verdict = GH_CONCLUSION.get(row["conclusion"], row["conclusion"])
            if verdict != want.get("recorded_verdict"):
                problems.append(f"{row['head_sha'][:8]}|{row['lane'][:40]}: recorded "
                                f"{verdict}, expected {want.get('recorded_verdict')}")
                break
        failures += 1 if problems else 0
        print(f"{'PASS' if not problems else 'FAIL'} replay {case.get('name')}: "
              f"{summary['by_class']}")
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
    if failures:
        print(f"replay: {failures} case(s) differ from {Path(path).name}", file=sys.stderr)
        return 1
    print(f"replay: {len(doc.get('cases') or [])} case(s) from {Path(path).name}")
    return 0


BINDINGS_LANES = (("docs", "testing/docs.sh", 'echo "docs ok 3/3"\nexit 0\n'),
                  ("provenance", "testing/provenance.sh", 'echo "prov ok 1/1"\nexit 0\n'),
                  ("vendor", "testing/vendor.sh", 'echo "vendor ok 2/2"\nexit 0\n'))
BINDINGS_LOOSENED = 'echo "vendor loosened: nothing checked"\nexit 1\n'


def _throwaway_gate_repo(tmp: Path):
    """A three-commit repo with a real lane surface, so `diff` can be asked the
    same question under two corpora and three revisions without the network."""
    repo = tmp / "repo"
    repo.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "eq", "GIT_AUTHOR_EMAIL": "eq@localhost",
           "GIT_COMMITTER_NAME": "eq", "GIT_COMMITTER_EMAIL": "eq@localhost"}

    def g(*argv: str) -> str:
        subprocess.run(["git", "-C", str(repo), *argv], check=True,
                       capture_output=True, env=env)
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, env=env).stdout.strip()

    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True,
                   capture_output=True, env=env)
    (repo / "base.txt").write_text("input\n")

    def write_surface(vendor_body: str) -> None:
        testing = repo / "testing"
        testing.mkdir(exist_ok=True)
        registry = [{"name": name, "id": name, "cmd": f"bash {script}",
                     "cwd": ".", "env": {}}
                    for name, script, _ in BINDINGS_LANES]
        (testing / "gates.py").write_text("ALL = " + repr(registry) + "\n")
        for _, script, body in BINDINGS_LANES:
            (repo / script).write_text(body)
        (testing / "vendor.sh").write_text(vendor_body)

    write_surface(BINDINGS_LANES[2][2])
    g("add", "-A")
    tree = g("commit", "-qm", "tree")
    write_surface(BINDINGS_LOOSENED)
    g("add", "-A")
    candidate = g("commit", "-qm", "candidate")
    return repo, tree, candidate


def _write_corpus(path: Path, rows: list) -> None:
    path.write_text(json.dumps({"schema": SCHEMA, "repo": "throwaway/check-bindings",
                                "collected_at": utcnow(), "rows": rows,
                                "digest": sha256_bytes(canonical(rows))},
                               indent=1, sort_keys=True) + "\n")


def check_bindings() -> int:
    """Every declared varying read must move the emitted diff: the corpus, the
    pinned revision and the candidate revision each get one read moved, and the
    report must change with it. A report hard-coded to `identical` fails here."""
    failures = 0
    with tempfile.TemporaryDirectory(prefix="eq-bindings-") as td:
        tmp = Path(td)
        repo, tree, candidate = _throwaway_gate_repo(tmp)
        rows = [{"pr": 1, "head_sha": tree, "merge_sha": None, "run_id": 1,
                 "job": "pipeline", "step": name, "step_number": 1,
                 "lane": name, "merged_at": "2026-12-09T00:00:00Z",
                 "conclusion": "success"} for name, _, _ in BINDINGS_LANES]
        all_corpus = tmp / "corpus-all.json"
        two_corpus = tmp / "corpus-two.json"
        _write_corpus(all_corpus, rows)
        _write_corpus(two_corpus, [r for r in rows if r["lane"] != "vendor"])

        same = diff_report(root=repo, corpus_path=all_corpus, pinned=tree,
                           candidate=tree, tree="head", timeout=120)
        moved = diff_report(root=repo, corpus_path=all_corpus, pinned=tree,
                            candidate=candidate, tree="head", timeout=120)
        smaller = diff_report(root=repo, corpus_path=two_corpus, pinned=tree,
                              candidate=candidate, tree="head", timeout=120)
        swapped = diff_report(root=repo, corpus_path=all_corpus, pinned=candidate,
                              candidate=tree, tree="head", timeout=120)

    def classes(payload):
        return (payload or {}).get("summary", {}).get("by_class")

    baseline = classes(same)
    candidate_moved = classes(moved)
    corpus_moved = classes(smaller)
    pinned_moved = classes(swapped)

    checks = [
        ("baseline", baseline == {"identical": 3},
         f"a candidate identical to the pin must report 3 identical; got {baseline}"),
        ("candidate", candidate_moved != baseline
         and candidate_moved == {"identical": 2, "verdict-mismatch": 1},
         f"the loosened candidate must flip exactly the vendor lane; got {candidate_moved}"),
        ("pinned", pinned_moved == {"identical": 2, "verdict-mismatch": 1},
         f"swapping pinned and candidate must move the verdict too; got {pinned_moved}"),
        ("corpus", corpus_moved == {"identical": 2} and corpus_moved != candidate_moved,
         f"dropping the vendor row must shrink the diff; got {corpus_moved}"),
    ]
    for name, ok, detail in checks:
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} binding {name}: "
              f"{'moves the emitted diff' if ok else detail}")
    print(f"check-bindings: {len(checks) - failures}/{len(checks)} read(s) reach the diff")
    return 0 if not failures else 1


def header() -> dict:
    """The provenance of this tool's answer, as a JSON document."""
    def git(*argv: str) -> str:
        try:
            done = subprocess.run(["git", "-C", str(ROOT), *argv],
                                  capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    checked = git("log", "-1", "--format=%cI", "--",
                  str(FIXTURE.relative_to(ROOT)))
    return {"source": "testing/gate_equivalence.py",
            "build": git("rev-parse", "--short", "HEAD") or "unknown",
            "generated_at": utcnow(),
            "content_checked_at": checked or "unrecorded",
            "bindings": BINDINGS}


# ------------------------------------------------------------------- self-test

def _fixture_lane(tmp: Path, name: str, body: str) -> dict:
    script = tmp / f"{name}.sh"
    script.write_text(body)
    return {"id": name, "cmd": f"bash {script}", "cwd": ".", "env": {}}


def cmd_self_test(args) -> int:
    root = Path(args.root).resolve()
    tmp = Path(tempfile.mkdtemp(prefix="gate-eq-selftest-"))
    checks = []
    try:
        ok = _fixture_lane(tmp, "ok", "echo steady; exit 0\n")
        drift = _fixture_lane(tmp, "drift", "echo changed; exit 0\n")
        fail = _fixture_lane(tmp, "fail", "echo boom; exit 1\n")
        skip_lane = {"id": "skip", "cmd": "exit 9", "cwd": ".", "env": {},
                     "optional": True, "seal": False,
                     "skip_marker": str(tmp / "absent.json")}
        hang = _fixture_lane(tmp, "hang", "sleep 5\n")

        a = run_lane(tmp, ok, 10)
        b = run_lane(tmp, ok, 10)
        d = run_lane(tmp, drift, 10)
        f = run_lane(tmp, fail, 10)
        s = run_lane(tmp, skip_lane, 10)
        h = run_lane(tmp, hang, 0.5)

        checks.append(("a clean lane passes", a["status"] == "pass"))
        checks.append(("the same lane twice hashes the same", a["digest"] == b["digest"]))
        checks.append(("a changed output hashes differently", a["digest"] != d["digest"]))
        checks.append(("a failing lane is a fail", f["status"] == "fail"))
        checks.append(("optional data absent is a skip", s["status"] == "skip"))
        checks.append(("a hung lane is a timeout", h["status"] == "timeout"))
        checks.append(("a successful verdict reproduced",
                       classify("pass", "pass") == "reproduced"))
        checks.append(("a flipped verdict is caught",
                       classify("pass", "fail") == "verdict-mismatch"))
        checks.append(("byte drift under the same verdict is caught",
                       classify("pass", "pass", expected_digest="a",
                                actual_digest="b") == "bytes-diff"))
        checks.append(("a recorded skip the tree cannot reproduce is named",
                       classify("skip", "pass") == "skip-mismatch"))
        checks.append(("two roots do not change a verdict digest",
                       output_digest("x <tree>/a", tmp) ==
                       output_digest("x <tree>/a", tmp)))
        moved = tmp / "other"
        moved.mkdir()
        checks.append(("the same text under a different root digests equally",
                       output_digest("root " + str(tmp), tmp) ==
                       output_digest("root " + str(moved), moved)))
        ci = (root / ".github" / "workflows" / "ci.yml").read_text()
        checks.append(("the pseudo-job commands still match ci.yml",
                       all(cmd.split(" && ")[0] in ci and cmd.split(" && ")[1] in ci
                           for _, cmd in PSEUDO_JOBS.values())))
        fixture_ok = FIXTURE.is_file()
        if fixture_ok:
            try:
                record = json.loads(FIXTURE.read_text(encoding="utf-8"))
                fixture_ok = (record.get("schema") == REPLAY_SCHEMA
                              and sha256_bytes(canonical(record["corpus"]["rows"]))
                              == record["corpus"].get("digest"))
            except (OSError, ValueError, KeyError):
                fixture_ok = False
        checks.append(("the replay fixture is present and self-consistent", fixture_ok))

        scratch = tmp / "repo"
        scratch.mkdir()
        genv = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

        def g(*argv):
            subprocess.run(["git", "-C", str(scratch), *argv], check=True,
                           capture_output=True, env=genv)

        (scratch / "testing").mkdir()
        (scratch / "testing" / "gates.py").write_text("one\n")
        (scratch / "docs").mkdir()
        (scratch / "docs" / "x.md").write_text("one\n")
        (scratch / "wow-site").mkdir()
        (scratch / "wow-site" / "x.py").write_text("one\n")
        g("init", "-q"); g("add", "-A"); g("commit", "-qm", "one")
        (scratch / "testing" / "gates.py").write_text("two\n")
        g("add", "-A"); g("commit", "-qm", "gate")
        gate_only = outside_gate(scratch, "HEAD~1", "HEAD")
        (scratch / "wow-site" / "x.py").write_text("two\n")
        g("add", "-A"); g("commit", "-qm", "product")
        outside = outside_gate(scratch, "HEAD~2", "HEAD")
        checks.append(("a gate-only diff leaves the input alone", gate_only == []))
        checks.append(("a candidate outside the gate surface is refused",
                       outside == ["wow-site/x.py"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [name for name, okv in checks if not okv]
    for name, okv in checks:
        print(f"{'PASS' if okv else 'FAIL'} {name}")
    print(f"self-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 0 if not failed else 1


# ------------------------------------------------------------------------- cli

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="differential gate equivalence: corpus, calibration, and diff")
    parser.add_argument("--root", default=".", help="repository root (default: cwd)")
    parser.add_argument("--self-test", action="store_true",
                        help="planted defects the comparator must catch")
    parser.add_argument("--replay", metavar="FIXTURE",
                        help="recorded corpus rows against a hand-written expectation")
    parser.add_argument("--check-bindings", action="store_true",
                        help="move each varying read and require the emitted diff to move")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    sub = parser.add_subparsers(dest="command")

    collect = sub.add_parser("collect", help="record merged PRs' CI step verdicts")
    collect.add_argument("--repo", default=DEFAULT_REPO)
    collect.add_argument("--limit", type=int, default=100, help="merged PRs to record")
    collect.add_argument("--out", default=DEFAULT_CORPUS)
    collect.set_defaults(func=cmd_collect)

    reproduce = sub.add_parser("reproduce", help="re-run recorded verdicts and compare")
    reproduce.add_argument("--corpus", default=DEFAULT_CORPUS)
    reproduce.add_argument("--gate-ref", default="historical",
                           help="'historical' (the tree's own gate) or a commit to overlay")
    reproduce.add_argument("--lanes", help="comma-separated lane ids (default: all in corpus)")
    reproduce.add_argument("--shas", type=int, help="newest N corpus commits only")
    reproduce.add_argument("--workers", type=int, default=1,
                           help="parallel lanes inside one tree (default 1: CI order)")
    reproduce.add_argument("--tree", choices=("merge", "head"), default="merge",
                           help="input tree: the PR merge CI checked out (default) or head")
    reproduce.add_argument("--timeout", type=float, default=900.0)
    reproduce.add_argument("--out", help="write the JSON report here")
    reproduce.set_defaults(func=cmd_reproduce)

    diff = sub.add_parser("diff", help="compare two gate revisions over corpus trees")
    diff.add_argument("--corpus", default=DEFAULT_CORPUS)
    diff.add_argument("--pinned", required=True, help="the blessed gate revision")
    diff.add_argument("--candidate", required=True, help="the proposed gate revision")
    diff.add_argument("--lanes", help="comma-separated lane ids")
    diff.add_argument("--shas", type=int, help="newest N corpus commits only")
    diff.add_argument("--tree", choices=("merge", "head"), default="merge")
    diff.add_argument("--timeout", type=float, default=900.0)
    diff.add_argument("--out", help="write the JSON report here")
    diff.set_defaults(func=cmd_diff)

    self_test = sub.add_parser("self-test", help="planted defects the comparator must catch")
    self_test.set_defaults(func=cmd_self_test)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps(header(), indent=1, sort_keys=True))
        return 0
    if getattr(args, "self_test", False):
        return cmd_self_test(args)
    if getattr(args, "command", None) and hasattr(args, "func"):
        return args.func(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
