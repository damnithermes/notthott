#!/usr/bin/env python3
"""The highway: one verdict for every gate lane.

One command, every lane, one verdict, fail closed. A lane that cannot run is a
red; a skipped lane is only ever a named skip of a lane marked optional-data;
a seal lane is never cached, skipped or excluded. Lanes run in parallel, keyed
by their declared inputs, the executor's own bytes and their own source, so a
rerun is free only when nothing it reads — including how lanes run — changed.

A lane's command is one fail-fast script: it stops at its first non-zero and
names the line it stopped on, so a `--self-test` that goes blind cannot hide
behind a later command that passes (#336). A lane env may carry the GitHub
Actions token `${{ github.workspace }}`; the executor expands it to this
checkout's root, because it applies lane env itself rather than letting Actions
do it.

Used three ways:
  python3 testing/highway.py --full      the merge gate: all lanes, one verdict
  python3 testing/highway.py --fast      the edit loop: slow lanes named out
  python3 testing/highway.py --lane ID   one lane (the pre-grouped CI shape)
  python3 testing/highway.py --self-test the executor, planted defects
  python3 testing/highway.py --prove     self-test + cache proof + coverage

`--json` prints the run as one JSON document; `--receipt PATH` writes the same
document to PATH on every exit path, which is how CI's grouped step hands the
run's lane set to testing/gates_parity.py instead of naming lanes in the
workflow.

Exit: 0 pass, 1 fail (fail closed), 2 usage.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import gates

CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "notthott-highway")
RUN_TIMEOUT = 900
ENV_PIN = "notthott-highway/2"
# The checkout root, for the Actions token a lane env can carry. The registry
# (testing/gates.py) is frozen and parity-checked; the executor applies lane env
# in both CI shapes, so expanding `${{ github.workspace }}` here is what keeps
# the grouped and legacy shapes equivalent instead of handing a lane a literal.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACTIONS_WORKSPACE = "${{ github.workspace }}"
# The executor's own bytes are part of every lane key: this file decides how a
# lane runs, so editing it changes what a green verdict means even when no
# lane's declared input moved. Without it a cache filled by an older runner
# replays verdicts against semantics that no longer exist.
EXECUTOR = os.path.abspath(__file__)

# Parallelism is capped at the core count as well as the measured 8: 8 workers
# ran the 57-lane set in ~95 s on the 16-thread runner, and a smaller host
# should queue lanes rather than oversubscribe them.
WORKERS = max(1, min(8, os.cpu_count() or 8))
# Config a lane reads that its command does not name: the cache key must move
# when it does, or the toll replays a verdict against a rule that changed.
EXTRA_INPUTS = {
    "determinism-ratchet-ast-capability-audit-frozen-identities": [".determinism.toml"],
}
SEAL_SENTINEL = "SEAL-NEVER-SKIP"
# CI executes every lane; the cache is the local/merge toll's convenience.
# A cached lane must never be the thing CI trusts to have run.
CACHE = os.environ.get("CI") != "true"


def _file_digest(path):
    """A file's first 16 hex digits of sha256, or `missing` when it cannot be read."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except OSError:
        return "missing"


def _executor_digest(path=None):
    """The executor's own digest, so a change in how lanes run moves every key."""
    return _file_digest(path or EXECUTOR)


def lane_key(lane, executor_digest=None):
    """Cache key: the lane's own source, its declared inputs, env and interpreter,
    plus the executor's bytes. A seal or input-less lane is never cached, so a
    seal can never be replayed and a lane with no declared input can never be
    silently reused. `executor_digest` is overridable so `--prove` can assert an
    edited copy of this file moves the key without running it."""
    if not CACHE or lane.get("seal") or not lane.get("inputs"):
        return None
    parts = [lane["id"], lane["cmd"], json.dumps(lane.get("env", {}), sort_keys=True),
             sys.version.split()[0], ENV_PIN,
             "executor:" + (executor_digest or _executor_digest())]
    for p in list(lane["inputs"]) + EXTRA_INPUTS.get(lane["id"], []):
        parts.append(f"{p}:{_file_digest(p)}")
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def _tail(proc):
    text = ((proc.stdout or "") + (proc.stderr or "")).strip()
    lines = [l for l in text.splitlines() if l.strip()]
    return lines[-1][:300] if lines else ""


def _expand_env(value):
    """A lane env value with the Actions workspace token resolved to the root."""
    return value.replace(ACTIONS_WORKSPACE, REPO_ROOT) if isinstance(value, str) else value


def _shell_program(cmd):
    """A lane command as one fail-fast script.

    A shell reports a newline-separated list's LAST status, so `X --self-test`
    failing on line 1 and `X` passing on line 2 used to report rc=0 (#336). Run
    under `set -e`, and name the line that failed so the lane's tail says where
    it stopped rather than only what the final command printed. The line number
    is the lane's own: the prologue is subtracted, so it matches the registry
    entry instead of pointing two lines past it.

    The trap only speaks while errexit is on. A lane that wraps an expected
    failure in `set +e`/`set -e` (the client-build lane reads exit 10) still
    trips ERR under bash, and a green lane whose tail reads
    `HIGHWAY-LANE-FAILED ...` is the same lie in the other direction.
    """
    prologue = ("set -e\n"
                "trap 'case $- in *e*) printf \"HIGHWAY-LANE-FAILED line %s rc=%s: %s\\n\" "
                "\"$((LINENO - PROLOGUE_LINES))\" \"$?\" \"$BASH_COMMAND\" >&2 ;; esac' ERR\n")
    return prologue.replace("PROLOGUE_LINES", str(prologue.count("\n"))) + cmd


def run_lane(lane, timeout=RUN_TIMEOUT):
    # A skip exists only for a lane that is marked optional-data, is not a seal,
    # and whose data is actually absent: the skip is named, never silent.
    if (lane.get("optional") and not lane.get("seal") and lane.get("skip_marker")
            and not os.path.exists(lane["skip_marker"])):
        return {"id": lane["id"], "status": "skip", "rc": None, "seconds": 0.0,
                "tail": "optional data absent: " + lane["skip_marker"], "cached": False}
    key = lane_key(lane)
    if key:
        cp = os.path.join(CACHE_DIR, key + ".json")
        if os.path.exists(cp):
            try:
                with open(cp) as fh:
                    data = json.load(fh)
                return {"id": lane["id"], "status": "cached", "rc": data["rc"],
                        "seconds": 0.0, "tail": data.get("tail", ""), "cached": True}
            except (OSError, ValueError):
                pass
    t0 = time.time()
    env = {**os.environ, **{k: _expand_env(v) for k, v in lane.get("env", {}).items()}}
    if "RUNNER_TEMP" not in env:
        # CI sets RUNNER_TEMP; a checkout does not. Give the lane the same
        # writable root so a lane that stages builds runs as it does in CI.
        import tempfile
        env["RUNNER_TEMP"] = os.path.join(tempfile.gettempdir(), "notthott-runner")
        os.makedirs(env["RUNNER_TEMP"], exist_ok=True)
    try:
        proc = subprocess.run(["bash", "-lc", _shell_program(lane["cmd"])], cwd=lane.get("cwd", "."),
                              env=env,
                              capture_output=True, text=True, timeout=timeout)

    except subprocess.TimeoutExpired:
        return {"id": lane["id"], "status": "timeout", "rc": None,
                "seconds": round(time.time() - t0, 1), "tail": f"timeout after {timeout}s", "cached": False}
    except Exception as exc:  # a lane that cannot start is a red, never a skip
        return {"id": lane["id"], "status": "crash", "rc": None,
                "seconds": round(time.time() - t0, 1), "tail": str(exc)[:300], "cached": False}
    dt = round(time.time() - t0, 1)
    if key:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(os.path.join(CACHE_DIR, key + ".json"), "w") as fh:
            json.dump({"rc": proc.returncode, "tail": _tail(proc)}, fh)
    return {"id": lane["id"], "status": "pass" if proc.returncode == 0 else "fail",
            "rc": proc.returncode, "seconds": dt, "tail": _tail(proc), "cached": False}


def verdict(results, lanes):
    by_id = {l["id"]: l for l in lanes}
    failures = []
    for r in results:
        if r["status"] in ("pass", "cached"):
            continue
        if r["status"] == "skip" and by_id.get(r["id"], {}).get("optional"):
            continue
        failures.append(r)
    return not failures, failures


def run_set(lanes, timeout=RUN_TIMEOUT, workers=WORKERS):
    lanes = sorted(lanes, key=lambda l: l["id"])
    with ThreadPoolExecutor(max_workers=min(workers, len(lanes) or 1)) as pool:
        return list(pool.map(lambda l: run_lane(l, timeout), lanes))


def _print(results, lanes, mode, excluded):
    by_id = {l["id"]: l for l in lanes}
    print(f"THE HIGHWAY — {mode} — {len(results)} lane(s)")
    for r in results:
        mark = {"pass": "PASS", "cached": "CACHED", "fail": "FAIL", "timeout": "TIMEOUT",
                "crash": "CRASH", "skip": "SKIP"}.get(r["status"], r["status"].upper())
        print(f"  {mark:8} {r['seconds']:6.1f}s  {r['id']}" + ("  (cached)" if r["cached"] else ""))
        if r["status"] not in ("pass", "cached") and r["tail"]:
            print(f"           {r['tail']}")
    ok, failures = verdict(results, lanes)
    if excluded:
        print(f"  excluded (named slow lanes, never skipped silently): {', '.join(excluded)}")
    if ok:
        print(f"VERDICT: GREEN — {len(results)} lane(s) pass")
    else:
        print(f"VERDICT: RED — {len(failures)} lane(s) not green")
        for r in failures:
            print(f"  - {r['id']}: {r['status']} rc={r['rc']} {r['tail']}")
    return ok


def cmd_full(args):
    lanes = list(gates.ALL)
    if args.fast:
        keep = [l for l in lanes if not (l.get("slow") and not l.get("seal"))]
        excluded = [l["id"] for l in lanes if l not in keep]
        lanes = keep
    else:
        excluded = []
    results = run_set(lanes)
    ok = _print(results, lanes, "fast" if args.fast else "full", excluded)
    doc = {"header": {"source": "testing/gates.py", "build": ENV_PIN,
                      "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                      "content_checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
           "mode": "fast" if args.fast else "full",
           "lanes": results, "verdict": "green" if ok else "red"}
    if args.json:
        print(json.dumps(doc, indent=1))
    if args.receipt:
        # The receipt is written on the red path too: a grouped CI step that
        # dies still hands its lane tails to whoever reads the log.
        try:
            with open(args.receipt, "w") as fh:
                json.dump(doc, fh, indent=1)
        except OSError as exc:
            print(f"RECEIPT: cannot write {args.receipt}: {exc}")
            return 1
    return 0 if ok else 1


def cmd_lane(args):
    lane = gates.lane_by_id(args.lane)
    if lane.get("seal") and lane.get("optional") and not os.path.exists(lane["skip_marker"]):
        print(f"SKIP {lane['id']} — sealed lane, must not skip")
        return 1
    result = run_lane(lane)
    ok = result["status"] in ("pass", "cached") and result["rc"] == 0
    print(f"{result['status'].upper()} {lane['id']} rc={result['rc']} {result['tail']}")
    return 0 if ok else 1


def _planted():
    """The executor's own planted defects: each must produce the verdict it should."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="highway-selftest-")
    ok = os.path.join(tmp, "ok.sh"); open(ok, "w").write("exit 0\n")
    bad = os.path.join(tmp, "bad.sh"); open(bad, "w").write("exit 1\necho boom\n")
    rc2 = os.path.join(tmp, "rc2.sh"); open(rc2, "w").write("exit 2\n")
    rc3 = os.path.join(tmp, "rc3.sh"); open(rc3, "w").write("exit 3\n")
    hang = os.path.join(tmp, "hang.sh"); open(hang, "w").write("sleep 30\n")
    missing = os.path.join(tmp, "missing.sh"); open(missing, "w").write("exit 127\n")
    # The #336 canary: a command list whose first line fails and whose last line
    # passes. An executor that reports only the last line's status calls this a
    # pass, which is the bug; under `set -e` it is a fail, and the marker proves
    # the lines after the failure never ran.
    reached = os.path.join(tmp, "reached.txt")
    # A lane env may carry the Actions workspace token; the executor applies it,
    # so it must resolve to this checkout or the lane reads a literal path.
    token_env = {"NOTTHOTT_HOME": ACTIONS_WORKSPACE + "/testing/fixtures/gps-canary"}
    data = os.path.join(tmp, "data.json")
    opt = {"id": "optional-absent", "name": "optional", "cmd": f"test -f {data}",
           "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False,
           "optional": True, "skip_marker": os.path.join(tmp, "absent.json")}
    lanes = [
        {"id": "ok", "name": "ok", "cmd": f"bash {ok}", "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "bad", "name": "bad", "cmd": f"bash {bad}", "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "rc2", "name": "rc2", "cmd": f"bash {rc2}", "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "rc3", "name": "rc3", "cmd": f"bash {rc3}", "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "hang", "name": "hang", "cmd": f"bash {hang}", "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "missing", "name": "missing", "cmd": f"bash {missing}", "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "multiline-first-fails", "name": "multi", "cmd": f"false\ntrue\ntouch {reached}", "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "workspace-token-env", "name": "token", "cmd": f'test "$NOTTHOTT_HOME" = "{REPO_ROOT}/testing/fixtures/gps-canary"', "env": token_env, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        {"id": "expected-failure-quiet", "name": "expected", "cmd": f'set +e\nbash {bad}\nrc=$?\nset -e\ntest "$rc" -eq 1\necho expected-rc=$rc', "env": {}, "cwd": ".", "inputs": [], "seal": False, "slow": False},
        opt,
        {"id": "seal-skip-attempt", "name": "seal", "cmd": f"bash {ok}", "env": {}, "cwd": ".", "inputs": [],
         "seal": True, "slow": False, "optional": True, "skip_marker": os.path.join(tmp, "absent.json")},
    ]
    return lanes, tmp


def cmd_self_test(args):
    lanes, tmp = _planted()
    checks = []
    results = run_set(lanes, timeout=5)
    by = {r["id"]: r for r in results}
    checks.append(("ok passes", by["ok"]["status"] == "pass"))
    checks.append(("nonzero fails", by["bad"]["status"] == "fail"))
    checks.append(("rc2 fails", by["rc2"]["status"] == "fail"))
    checks.append(("rc3 fails", by["rc3"]["status"] == "fail"))
    checks.append(("hang fails", by["hang"]["status"] == "timeout"))
    checks.append(("missing fails", by["missing"]["status"] == "fail"))
    checks.append(("optional absent is a named skip", by["optional-absent"]["status"] == "skip"))
    checks.append(("seal cannot skip", by["seal-skip-attempt"]["status"] == "pass"))
    checks.append(("a multi-line lane stops at its first failing line",
                   by["multiline-first-fails"]["status"] == "fail"
                   and by["multiline-first-fails"]["rc"] != 0
                   and not os.path.exists(os.path.join(tmp, "reached.txt"))))
    checks.append(("a fail-fast lane names its own line and command",
                   "HIGHWAY-LANE-FAILED line 1 rc=1: false"
                   in by["multiline-first-fails"]["tail"]))
    checks.append(("a lane env resolves the Actions workspace token",
                   by["workspace-token-env"]["status"] == "pass"))
    checks.append(("an expected failure is read, not announced",
                   by["expected-failure-quiet"]["status"] == "pass"
                   and "HIGHWAY-LANE-FAILED" not in by["expected-failure-quiet"]["tail"]))
    ok, failures = verdict(results, lanes)
    checks.append(("verdict red with a failure", not ok and any(f["id"] == "bad" for f in failures)))
    print("SELF-TEST (executor, planted defects)")
    for name, passed in checks:
        print(f"  {'PASS' if passed else 'FAIL'}  {name}")
    print("VERDICT:", "GREEN" if all(p for _, p in checks) else "RED")
    return 0 if all(p for _, p in checks) else 1


def cmd_prove(args):
    failures = []

    # 1. the executor, planted defects
    if cmd_self_test(args) != 0:
        failures.append("executor self-test")
    elif "--no-self-test" not in sys.argv:
        pass

    # 2. the cache cannot hold a repaired gate: source change moves the verdict
    import tempfile
    tmp = tempfile.mkdtemp(prefix="highway-prove-")
    data = os.path.join(tmp, "v.txt"); open(data, "w").write("1\n")
    lane = {"id": "cache-probe", "name": "cache", "cmd": f"cat {data}", "env": {}, "cwd": ".",
            "inputs": [data], "seal": False, "slow": False}
    first = run_lane(lane)
    second = run_lane(lane)
    open(data, "w").write("2\n")
    third = run_lane(lane)
    if not (first["status"] == "pass" and second["status"] == "cached"
            and third["status"] == "pass" and third["rc"] == 0 and first["tail"] != third["tail"]):
        failures.append(f"cache/source-change: {first['status']},{second['status']},{third['status']}")
    # a seal lane is never cached, even twice
    seal = {"id": "seal-probe", "name": "seal", "cmd": f"bash -c 'exit 0'", "env": {}, "cwd": ".",
            "inputs": [data], "seal": True, "slow": False}
    a, b = run_lane(seal), run_lane(seal)
    if a["status"] != "pass" or b["status"] != "pass" or b["cached"]:
        failures.append("seal was cached")

    # 2b. an executor edit moves every lane key, with no lane input touched: a
    #     cache filled by an older runner must not replay its verdicts. Edit a
    #     copy's prologue and compare the keys the two digests produce.
    with open(EXECUTOR) as fh:
        source = fh.read()
    edited = source.replace(r'("set -e\n"', r'("set +e\n"', 1)
    scratch = os.path.join(tmp, "highway-edited.py")
    with open(scratch, "w") as fh:
        fh.write(edited)
    base_key, moved_key = lane_key(lane), lane_key(lane, _executor_digest(scratch))
    if edited == source:
        failures.append("executor-change: the prologue edit did not apply")
    elif base_key is None or base_key == moved_key:
        failures.append(f"executor-change: key stayed {base_key}")

    # 3. per-lane invariant coverage: every gate lane either carries its own
    #    planted-defect self-test or records why it cannot, and the toll names
    #    the gap rather than pretending the lane proved itself.
    BOOTSTRAP = {"python-is-on-the-runner"}
    GAP_REASONS = {
        "golden-draft-passes-the-checker": "positive check; smoke_check.py has no planted-defect mode",
        "auction-report-stress-pinned-replay-refusals-no-hardcode": "replay harness with forged scenarios and mutation kill rate inside the run; no separate self-test mode",
        "read-model-quest-only-drop-overlay-hash-verified-before-it-write": "the file supports --self-test (6 checks); the lane runs the real test, self-test not wired in",
    }
    self_testing = sum(1 for l in gates.ALL if "--self-test" in l["cmd"])
    uncovered = []
    for l in gates.ALL:
        if l["id"] in BOOTSTRAP or "--self-test" in l["cmd"]:
            continue
        if l["id"] in GAP_REASONS:
            uncovered.append((l["id"], GAP_REASONS[l["id"]]))
        else:
            failures.append(f"lane without a self-test and no recorded reason: {l['id']}")

    # 4. the wiring: the pipeline is exactly this registry
    import gates_parity
    if gates_parity.main() != 0:
        failures.append("pipeline/registry parity")

    print("PROOF")
    print(f"  executor self-test: {'PASS' if not any(f == 'executor self-test' for f in failures) else 'FAIL'}")
    print(f"  cache cannot hold a repaired gate: {'PASS' if not any(f.startswith('cache/') for f in failures) else 'FAIL'}")
    print(f"  seal never cached: {'PASS' if not any(f.startswith('seal') for f in failures) else 'FAIL'}")
    print(f"  an executor edit moves every lane key: "
          f"{'PASS' if not any(f.startswith('executor-change') for f in failures) else 'FAIL'}")
    print(f"  invariant coverage: {self_testing}/{len(gates.ALL)} lanes self-test; {len(uncovered)} recorded gap(s)")
    for lid, why in uncovered:
        print(f"    gap: {lid} — {why}")
    if failures:
        for f in failures:
            print(f"  FAIL {f}")
        print("VERDICT: RED")
        return 1
    print("VERDICT: GREEN")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="the highway: one verdict, every lane, fail closed")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--full", action="store_true")
    g.add_argument("--fast", action="store_true")
    g.add_argument("--lane", metavar="ID")
    g.add_argument("--self-test", action="store_true")
    g.add_argument("--prove", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--receipt", metavar="PATH",
                   help="write the run's JSON document to PATH (written on the red path too)")
    args = p.parse_args(argv)
    if args.self_test:
        return cmd_self_test(args)
    if args.prove:
        return cmd_prove(args)
    if args.lane:
        return cmd_lane(args)
    return cmd_full(args)


if __name__ == "__main__":
    sys.exit(main())
