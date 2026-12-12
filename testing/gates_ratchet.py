#!/usr/bin/env python3
"""The ratchet: a change may add to the gate stack, never quietly weaken it.

`testing/gates_parity.py` proves the registry still matches the frozen CI
fixture — every original lane present, its command, cwd and env unchanged, and
no extra lane without a dated permit. It does not look at the fields that
decide how a lane RUNS rather than what it runs: `seal`, `slow`, the statuses
the executor accepts, the exemption sets, or whether a tool's self-test still
asserts as many things as it did yesterday. Those are the levers a loosening
uses, so this tool pins them and refuses a change that turns any of them down.

    python3 testing/gates_ratchet.py --check          # the gate
    python3 testing/gates_ratchet.py --record --why "…"  # move the baseline
    python3 testing/gates_ratchet.py --self-test      # planted loosening

Three verdicts, and only one of them blocks:

    tighten   a lane added, inputs grown, seal turned on, a status removed,
              a self-test asserting more than the baseline. Always allowed.
    neutral   a rename, a command rewritten without losing an assertion token
              or gaining a swallow. Allowed with a dated citation.
    loosen    a lane removed, seal on -> off, slow off -> on, an assertion
              token lost, a swallow (`|| true`, `; exit 0`, `set +e`) gained,
              inputs removed, a status added, an exemption or permit widened,
              a self-test asserting fewer checks. Refused unless the baseline
              carries a dated citation for that exact key.

A refusal names the key, the field, the pinned value and the live one, so the
reviewer reads one line instead of a 400-line diff.

Exit 0 green, 1 red, 2 usage.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_BASELINE = HERE / "fixtures" / "gates-ratchet" / "baseline.json"

LANE_FIELDS = ("name", "cmd", "cwd", "env", "inputs", "seal", "slow")

# A construct that makes a failing command report success.
SWALLOWS = ("|| true", "|| exit 0", "|| :", "; exit 0", "set +e", "|| /bin/true")
# A token that means the command asserts something rather than prints it.
ASSERT_TOKENS = ("--self-test", "--replay", "--check", "--verify", "--ratchet",
                 "--prove", "--assess", "--check-board", "--check-debt")

STATUS_SEVERITY = 0  # informational; the diff decides

BINDINGS = {  # type: dict
    "reads": {
        "registry": {"kind": "source", "varies": True,
                     "why": "testing/gates.py is the lane list this ratchet pins"},
        "semantics": {"kind": "source", "varies": True,
                      "why": "the status set, exemption sets and permits are read from gates_parity"},
        "baseline": {"kind": "source", "varies": False,
                     "why": "the pinned past; a second baseline is another answer, not a second opinion"},
    },
    "writes": ["tighten", "neutral", "loosen", "blocking", "citations"],
}


def check_bindings():
    problems = []
    for name, spec in BINDINGS["reads"].items():
        if not isinstance(spec, dict) or not spec.get("why"):
            problems.append(f"read {name} names no reason")
    for rel in ("testing/gates.py", "testing/gates_parity.py"):
        if not (ROOT / rel).is_file():
            problems.append(f"declared read missing on disk: {rel}")
    if not str(DEFAULT_BASELINE).endswith("baseline.json"):
        problems.append("the baseline path is not the pinned fixture")
    for p in problems:
        print(f"FAIL {p}")
    if not problems:
        print(f"PASS bindings: {len(BINDINGS['reads'])} declared read(s), "
              f"{len(BINDINGS['writes'])} write(s), all named")
    return 0 if not problems else 1


def header_document():
    try:
        build = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                               capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    checked = DEFAULT_BASELINE.stat().st_mtime if DEFAULT_BASELINE.is_file() else 0.0
    return {
        "source": "testing/gates_ratchet.py",
        "schema": "gates-ratchet/1",
        "build": build or "unknown",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "content_checked_at": (datetime.fromtimestamp(checked, timezone.utc)
                               .isoformat(timespec="seconds") if checked else "unknown"),
        "age_seconds": int(time.time() - checked) if checked else None,
        "bindings": BINDINGS,
        "writes": list(BINDINGS["writes"]),
    }


def load_modules():
    sys.path.insert(0, str(HERE))
    import gates
    import gates_parity
    return gates, gates_parity


def live_state():
    gates, parity = load_modules()
    lanes = {}
    for lane in gates.ALL:
        lanes[lane["id"]] = {f: lane.get(f) for f in LANE_FIELDS}
    semantics = {
        "lane_statuses": sorted(parity.LANE_STATUSES),
        "witness_lanes": sorted(parity.WITNESS_LANES),
        "additions": dict(parity.ADDITIONS),
        "renames": {k: list(v) for k, v in parity.RENAMES.items()},
        "required_jobs": sorted(parity.REQUIRED),
        "four_jobs": sorted(parity.FOUR_JOBS),
    }
    return lanes, semantics


def recorded(state):
    lanes, semantics = state
    return {
        "schema": "gates-ratchet/1",
        "lanes": lanes,
        "semantics": semantics,
        "citations": {},
        "self_tests": {},
    }


def _tokens(cmd):
    return {t for t in ASSERT_TOKENS if t in (cmd or "")}


def _swallows(cmd):
    return [s for s in SWALLOWS if s in (cmd or "")]


def _finding(severity, key, field, was, now, why=""):
    return {"severity": severity, "key": key, "field": field,
            "was": was, "now": now, "why": why}


SCRIPT_RE = re.compile(r"\b(?:python3?|bash|sh|7z)\s+(?:-\S+\s+)*([\w./-]+\.(?:py|sh))")


def _asserting(lane):
    """Does this lane's command actually assert something, or just print?

    A lane is asserting when it carries an assertion token or invokes a
    repository script. `python3 -c pass`, `true`, and `echo done` assert
    nothing, and a lane like that is a free pass whether it is new or old.
    """
    cmd = lane.get("cmd") or ""
    if _tokens(cmd):
        return True
    return any(re.match(r"(?:testing|wow-[^/]+)/(?:.*\.py|router/scripts/.*\.py)$", p)
               for p in SCRIPT_RE.findall(cmd))


COUNT_RE = re.compile(r"(\d+)\s*/\s*(\d+)|(\d+)\s+(?:checks?|planted|defects?|probes|assertions?|cases?)",
                      re.I)
COUNT_TOOLS = ("gates_parity", "highway", "process_watchdog", "triage",
               "signed_set_check", "trustprobes", "determinism", "numbers_gate")


def self_test_counts():
    """The number each tool's own self-test says it asserted."""
    counts = {}
    for tool in COUNT_TOOLS:
        script = HERE / f"{tool}.py"
        if not script.is_file():
            continue
        try:
            proc = subprocess.run([sys.executable, str(script), "--self-test"],
                                  cwd=ROOT, capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            counts[tool] = None
            continue
        text = proc.stdout + proc.stderr
        for line in reversed(text.splitlines()):
            m = COUNT_RE.search(line)
            if m:
                counts[tool] = int(m.group(1) or m.group(3))
                break
        else:
            counts[tool] = None
    return counts


def diff_lane(lid, base, live):
    out = []
    if base is None:
        if not _asserting(live):
            out.append(_finding("loosen", lid, "lane", None, live.get("name"),
                                "a lane whose command asserts nothing"))
        else:
            out.append(_finding("tighten", lid, "lane", None, live.get("name")))
        return out
    if live is None:
        out.append(_finding("loosen", lid, "lane", base.get("name"), None))
        return out

    if base.get("name") != live.get("name"):
        out.append(_finding("neutral", lid, "name", base.get("name"), live.get("name")))

    bcmd, lcmd = base.get("cmd") or "", live.get("cmd") or ""
    if bcmd != lcmd:
        lost = _tokens(bcmd) - _tokens(lcmd)
        swallows = [s for s in _swallows(lcmd) if s not in _swallows(bcmd)]
        if not _asserting(live):
            out.append(_finding("loosen", lid, "cmd", bcmd, lcmd,
                                "the command asserts nothing after the change"))
        elif lost or swallows:
            detail = []
            if lost:
                detail.append("lost " + ", ".join(sorted(lost)))
            if swallows:
                detail.append("gained " + ", ".join(swallows))
            out.append(_finding("loosen", lid, "cmd", bcmd, lcmd, "; ".join(detail)))
        else:
            extra = _tokens(lcmd) - _tokens(bcmd)
            if extra:
                out.append(_finding("tighten", lid, "cmd", bcmd, lcmd,
                                    "gained " + ", ".join(sorted(extra))))
            else:
                # A rewrite that neither loses nor gains an assertion token is
                # not provably stricter: `--self-test` -> `--self-test --only=1`
                # keeps the token set and narrows the work. Only a citation
                # makes that a decision rather than a quiet narrowing.
                out.append(_finding("loosen", lid, "cmd", bcmd, lcmd,
                                    "command rewritten without gaining an assertion"))

    if base.get("seal") is True and live.get("seal") is False:
        out.append(_finding("loosen", lid, "seal", True, False))
    elif base.get("seal") is False and live.get("seal") is True:
        out.append(_finding("tighten", lid, "seal", False, True))

    if base.get("slow") is False and live.get("slow") is True:
        out.append(_finding("loosen", lid, "slow", False, True))
    elif base.get("slow") is True and live.get("slow") is False:
        out.append(_finding("tighten", lid, "slow", True, False))

    b_inputs, l_inputs = set(base.get("inputs") or []), set(live.get("inputs") or [])
    if b_inputs - l_inputs:
        out.append(_finding("loosen", lid, "inputs", sorted(b_inputs - l_inputs), []))
    elif l_inputs - b_inputs:
        out.append(_finding("tighten", lid, "inputs", [], sorted(l_inputs - b_inputs)))

    if base.get("cwd") != live.get("cwd"):
        out.append(_finding("neutral", lid, "cwd", base.get("cwd"), live.get("cwd")))
    if base.get("env") != live.get("env"):
        gained = {k: v for k, v in (live.get("env") or {}).items()
                  if (base.get("env") or {}).get(k) != v}
        out.append(_finding("loosen" if gained else "tighten", lid, "env",
                            base.get("env"), live.get("env"),
                            "env gains a key" if gained else ""))
    return out


def diff_semantics(base, live):
    out = []
    bstat, lstat = set(base.get("lane_statuses") or []), set(live.get("lane_statuses") or [])
    if lstat - bstat:
        out.append(_finding("loosen", "semantics", "lane_statuses",
                            sorted(bstat), sorted(lstat),
                            "a status added: an executor may now accept a lane it used to refuse"))
    if bstat - lstat:
        out.append(_finding("tighten", "semantics", "lane_statuses", sorted(bstat - lstat), []))

    bwit, lwit = set(base.get("witness_lanes") or []), set(live.get("witness_lanes") or [])
    if lwit - bwit:
        out.append(_finding("loosen", "semantics", "witness_lanes", sorted(bwit), sorted(lwit),
                            "a lane exempted from its own CI step"))
    if bwit - lwit:
        out.append(_finding("tighten", "semantics", "witness_lanes", sorted(bwit - lwit), []))

    badd, ladd = base.get("additions") or {}, live.get("additions") or {}
    for key, why in ladd.items():
        if badd.get(key) == why:
            continue
        dated = bool(re.match(r"^\d{4}-\d{2}-\d{2}", str(why or "")))
        out.append(_finding("neutral" if dated else "loosen", key, "addition",
                            badd.get(key), why,
                            "" if dated else "a registry permit without a dated citation"))
    for key in badd:
        if key not in ladd:
            out.append(_finding("tighten", key, "addition", badd.get(key), None))

    bren, lren = base.get("renames") or {}, live.get("renames") or {}
    for key, val in lren.items():
        if bren.get(key) != val:
            out.append(_finding("neutral", key, "rename", bren.get(key), val))
    return out


def diff_counts(base, live):
    """A self-test that asserts fewer things than it used to has lost a canary."""
    out = []
    for tool in sorted(set(base) | set(live)):
        was, now = base.get(tool), live.get(tool)
        if was is None or now is None:
            continue
        if now < was:
            out.append(_finding("loosen", tool, "self_test_count", was, now,
                                "the self-test asserts fewer checks than the baseline"))
        elif now > was:
            out.append(_finding("tighten", tool, "self_test_count", was, now))
    return out


def resolve(findings, citations):
    blocking = []
    for f in findings:
        if f["severity"] != "loosen":
            continue
        key = f["key"] if f["key"] != "semantics" else "semantics/" + f["field"]
        f["citation"] = citations.get(key)
        if not f["citation"]:
            blocking.append(f)
    return blocking


def check(baseline, state, quiet=False, counts=None):
    lanes, semantics = state
    findings = []
    base_lanes = baseline.get("lanes") or {}
    for lid in sorted(set(base_lanes) | set(lanes)):
        findings += diff_lane(lid, base_lanes.get(lid), lanes.get(lid))
    findings += diff_semantics(baseline.get("semantics") or {}, semantics)
    if counts is not None:
        findings += diff_counts(baseline.get("self_tests") or {}, counts)
    blocking = resolve(findings, baseline.get("citations") or {})
    if not quiet:
        for f in findings:
            tag = f["severity"].upper()
            note = f" [{f['citation']}]" if f.get("citation") else ""
            if f["why"]:
                note += f" — {f['why']}"
            print(f"{tag} {f['key']} · {f['field']}: {f['was']!r} -> {f['now']!r}{note}")
        counts = {s: sum(1 for f in findings if f["severity"] == s)
                  for s in ("tighten", "neutral", "loosen")}
        print(f"RATCHET: {'RED' if blocking else 'GREEN'} — "
              f"{counts['tighten']} tighten, {counts['neutral']} neutral, "
              f"{counts['loosen']} loosen, {len(blocking)} unpermitted")
    return blocking


def record(baseline_path, why):
    if not str(why or "").strip():
        print("REFUSED record: --why is required; a baseline move is a dated citation")
        return 2
    lanes, semantics = live_state()
    document = recorded((lanes, semantics))
    previous = {}
    if baseline_path.is_file():
        try:
            previous = json.loads(baseline_path.read_text())
        except ValueError:
            previous = {}
    document["citations"] = dict(previous.get("citations") or {})
    # Carry forward a citation for everything THIS move loosens. A first record
    # cites nothing: there is no earlier state to have loosened.
    if previous.get("lanes"):
        old_lanes = previous.get("lanes") or {}
        findings = []
        for lid in sorted(set(old_lanes) | set(lanes)):
            findings += diff_lane(lid, old_lanes.get(lid), lanes.get(lid))
        findings += diff_semantics(previous.get("semantics") or {}, semantics)
        for f in findings:
            if f["severity"] == "loosen":
                key = f["key"] if f["key"] != "semantics" else "semantics/" + f["field"]
                document["citations"][key] = f"{why}"
    document["self_tests"] = dict(previous.get("self_tests") or {})
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
    print(f"record: wrote {baseline_path} — {len(lanes)} lanes, "
          f"{len(document['citations'])} citation(s)")
    return 0


# ------------------------------------------------------------------ self-test

REPLAY_FIXTURE = HERE / "fixtures" / "gates-ratchet" / "cases.json"


def replay(path):
    """Replay recorded loosening cases against the classifier.

    The fixture carries its own `source`; every expectation is the severity the
    rules require, written by hand from the attack, never dumped from this tool.
    """
    try:
        document = json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        print(f"REPLAY FAIL: fixture unreadable: {exc}")
        return 1
    if not (document.get("source") or "").strip():
        print("REPLAY FAIL: the fixture names no source")
        return 1
    bad = 0
    cases = document.get("cases") or []
    for case in cases:
        kind = case.get("kind")
        if kind == "lane":
            got = diff_lane(case["id"], case.get("baseline"), case.get("live"))
        elif kind == "semantics":
            got = diff_semantics(case.get("baseline") or {}, case.get("live") or {})
        elif kind == "counts":
            got = diff_counts(case.get("baseline") or {}, case.get("live") or {})
        else:
            print(f"REPLAY FAIL {case.get('name')}: unknown kind {kind!r}")
            bad += 1
            continue
        sev = sorted({f["severity"] for f in got})
        if sev != sorted(set(case.get("expect") or [])):
            print(f"REPLAY FAIL {case.get('name')}: expected {case.get('expect')} got {sev}")
            bad += 1
    print(f"replay: {len(cases) - bad}/{len(cases)} case(s) match {Path(path).name}")
    return 0 if not bad else 1


def self_test():
    checks = []

    def check(name, condition, detail=""):
        checks.append((name, bool(condition), detail))

    base = {"lane-x": {"name": "X", "cmd": "python3 testing/x.py --self-test",
                       "cwd": ".", "env": {}, "inputs": ["testing/x.py"],
                       "seal": True, "slow": False}}
    live = json.loads(json.dumps(base))

    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("an unchanged lane yields no finding", not f, str(f))

    live["lane-x"]["seal"] = False
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("seal on -> off is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "seal" for x in f), str(f))

    live = json.loads(json.dumps(base))
    live["lane-x"]["cmd"] = "python3 testing/x.py --self-test || true"
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("a swallow is a loosen",
          any(x["severity"] == "loosen" and "gained" in x["why"] for x in f), str(f))

    live["lane-x"]["cmd"] = "python3 testing/x.py"
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("losing --self-test is a loosen",
          any(x["severity"] == "loosen" and "lost" in x["why"] for x in f), str(f))

    live = json.loads(json.dumps(base))
    live["lane-x"]["inputs"] = []
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("removing an input is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "inputs" for x in f), str(f))

    live = json.loads(json.dumps(base))
    f = diff_lane("lane-y", None, {"name": "Y", "cmd": "python3 testing/y.py --check"})
    check("a new lane is a tighten", f and f[0]["severity"] == "tighten", str(f))

    f = diff_lane("lane-x", base["lane-x"], None)
    check("a removed lane is a loosen",
          f and f[0]["severity"] == "loosen", str(f))

    sem_b = {"lane_statuses": ["pass", "cached"], "witness_lanes": [], "additions": {}, "renames": {}}
    sem_l = {"lane_statuses": ["pass", "cached", "skip"], "witness_lanes": [], "additions": {}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("a new accepted status is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "lane_statuses" for x in f), str(f))

    sem_l = {"lane_statuses": [], "witness_lanes": ["lane-x"], "additions": {}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("widening an exemption is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "witness_lanes" for x in f), str(f))

    sem_l = {"lane_statuses": [], "witness_lanes": [], "additions": {"lane-y": "because"}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("a permit without a date is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "addition" for x in f), str(f))

    sem_l = {"lane_statuses": [], "witness_lanes": [], "additions": {"lane-y": "2026-12-12: cart t_1"}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("a dated permit is neutral",
          all(x["severity"] == "neutral" for x in f if x["field"] == "addition"), str(f))

    blocking = resolve([_finding("loosen", "lane-x", "seal", True, False)], {})
    check("an unpermitted loosen blocks", len(blocking) == 1, str(blocking))
    blocking = resolve([_finding("loosen", "lane-x", "seal", True, False)],
                       {"lane-x": "2026-12-12: owner approved"})
    check("a cited loosen does not block", not blocking, str(blocking))

    f = diff_lane("free-pass", None, {"name": "Free pass", "cmd": "python3 -c pass"})
    check("a new lane that asserts nothing is a loosen",
          f and f[0]["severity"] == "loosen" and "asserts nothing" in f[0]["why"], str(f))

    f = diff_lane("real", None, {"name": "Real", "cmd": "python3 testing/x.py --self-test"})
    check("a new lane with a real self-test is a tighten",
          f and f[0]["severity"] == "tighten", str(f))

    f = diff_lane("lane-x", base["lane-x"],
                  {"name": "X", "cmd": "python3 -c pass", "cwd": ".", "env": {},
                   "inputs": ["testing/x.py"], "seal": True, "slow": False})
    check("a command neutered to a no-op is a loosen",
          any(x["severity"] == "loosen" and "asserts nothing" in x["why"] for x in f), str(f))

    f = diff_counts({"triage": 45}, {"triage": 44})
    check("a self-test that asserts one fewer check is a loosen",
          f and f[0]["severity"] == "loosen", str(f))
    f = diff_counts({"triage": 45}, {"triage": 46})
    check("a self-test that asserts more is a tighten",
          f and f[0]["severity"] == "tighten", str(f))
    f = diff_lane("lane-x", base["lane-x"],
                  {"name": "X", "cmd": "python3 testing/x.py --self-test --only=1",
                   "cwd": ".", "env": {}, "inputs": ["testing/x.py"],
                   "seal": True, "slow": False})
    check("a narrowing rewrite that keeps the token set is a loosen",
          any(x["severity"] == "loosen" and "without gaining" in x["why"] for x in f), str(f))

    f = diff_counts({"triage": 45}, {"triage": 45})
    check("an unchanged count yields nothing", not f, str(f))

    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        if not ok:
            print(f"FAIL {name}: {detail}")
    print(f"gates_ratchet: self-test {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--why", default="")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", type=Path)
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true")
    ap.add_argument("--counts", action="store_true",
                    help="also ratchet the assertion count each self-test prints")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.replay:
        return replay(a.replay)
    if a.check_bindings:
        return check_bindings()
    if a.header:
        print(json.dumps(header_document(), indent=2, sort_keys=True))
        return 0
    if a.record:
        code = record(a.baseline, a.why)
        if code == 0 and a.counts:
            document = json.loads(a.baseline.read_text())
            document["self_tests"] = self_test_counts()
            a.baseline.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
            print(f"record: pinned {len(document['self_tests'])} self-test count(s)")
        return code

    if not a.baseline.is_file():
        print(f"REFUSED: no baseline at {a.baseline}; record one first (--record --why …)")
        return 1
    try:
        baseline = json.loads(a.baseline.read_text())
    except ValueError as exc:
        print(f"REFUSED: baseline unparsable: {exc}")
        return 1
    counts = self_test_counts() if a.counts else None
    try:
        state = live_state()
    except Exception as exc:  # a registry that cannot be read is not a green
        print(f"REFUSED: registry unreadable: {type(exc).__name__}: {exc}")
        return 1
    blocking = check(baseline, state, quiet=a.json, counts=counts)
    if a.json:
        print(json.dumps([{"key": f["key"], "field": f["field"],
                           "was": f["was"], "now": f["now"], "why": f["why"]}
                          for f in blocking], indent=2, default=str))
    return 0 if not blocking else 1


if __name__ == "__main__":
    sys.exit(main())
