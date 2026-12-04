#!/usr/bin/env python3
"""heal.py — run one repair from the table, verify it, park it after two failures.

Decay is the half of self-healing that needs no inference: an id that is in the
client tables and missing from the read model, a sync stamp past its window, an
icon route answering 404 for an item the model has, a recipe whose evidence is
stale. Each has a script the repository already owns, one verify, and one rule
about when to stop.

`wow-learning/repairs.json` is that table: `signal -> script + argv + verify`.
This script is the only thing that runs it. It is called at the end of the
existing sync tick; it adds no scheduler, daemon or cron entry of its own,
because two control planes on the same work do not compose.

One attempt, in order:

  1. the record must be machine evidence (`filed_by: loop`), name this signal as
     its repair closure, and carry a shaped subject id. A player report is
     demand, never a trigger.
  2. verify `--phase before`: the receipt must show the signal present. A verify
     that already passes cannot see what it claims to check, and is refused as
     blind rather than counted as a success.
  3. run the action; the argv is the table's, with `{id}`, `{space}`, `{url}` and
     `{case}` substituted and nothing else accepted.
  4. verify `--phase after`: the receipt must show every check green.
  5. re-run the case that produced the repair. Green closes the gap (the legal
     event is `build`); a case whose fixture moved to meet the repair is a
     failure of the repair, and is reported as one.

Two failed attempts park the repair: the state carries `label: repair-failed`,
and a gap record goes to the promoter (C4) with producer `repair`, verdict
`unrepairable`. A third run is refused without touching anything.

Usage:
  python3 wow-learning/heal.py --check-table
  python3 wow-learning/heal.py --run --signal read_model_missing_id --record row.json
  python3 wow-learning/heal.py --run --signal ... --record row.json --root /tmp/sandbox
  python3 wow-learning/heal.py --self-test

Exit codes: 0 repaired (and the case green), 1 failed attempt, 2 usage or a
broken table, 3 verified but the case was skipped, 4 parked.
"""
from __future__ import annotations

import argparse
import copy
import datetime as _dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wow-learning"))

import ledger  # noqa: E402
import promote  # noqa: E402

REPAIRS = ROOT / "wow-learning" / "repairs.json"
STATE = ROOT / "wow-learning" / "snapshot" / "repair-state.json"
ESCALATIONS = ROOT / "wow-learning" / "snapshot" / "repair-escalations.json"
SNAPSHOT = ROOT / "wow-learning" / "snapshot" / "gaps.json"
SCHEMA = "notthott-repairs/1"
STATE_SCHEMA = "notthott-repair-state/1"
RECEIPT_SCHEMA = "notthott-repair-receipt/1"
MAX_ATTEMPTS = 2
PLACEHOLDERS = {"id", "space", "url", "case", "since"}
# Names a repair may not carry: anything that would make the table a scheduler.
SCHEDULER_KEYS = {"cron", "interval", "daemon", "schedule", "every", "at"}


def stamp():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest_of(path):
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- the table

def rows(document):
    body = document.get("repairs") if isinstance(document, dict) else document
    return body if isinstance(body, list) else []


def row_for(document, signal):
    return next((row for row in rows(document)
                 if isinstance(row, dict) and row.get("signal") == signal), None)


def _placeholders(argv):
    found = set()
    for value in argv:
        if isinstance(value, str):
            found.update(re.findall(r"\{([a-z_]+)\}", value))
    return found


def table_problems(document, root=ROOT, data_root=None):
    """Everything wrong with the repair table, in the gate's words."""
    problems = []
    if not isinstance(document, dict):
        return ["the table must be an object"]
    if document.get("schema") != SCHEMA:
        problems.append(f"schema is {document.get('schema')!r}, want {SCHEMA!r}")
    for key in SCHEDULER_KEYS & set(document):
        problems.append(f"{key!r} would make the table a scheduler; "
                        "it runs from the sync tick")
    if document.get("max_attempts") != MAX_ATTEMPTS:
        problems.append(f"max_attempts is {document.get('max_attempts')!r}; "
                        f"a repair stops at {MAX_ATTEMPTS}")
    case = document.get("case") or {}
    if not isinstance(case, dict) or not case.get("script") or not case.get("fixture"):
        problems.append("case needs a script and a fixture: the case is what closes the gap")
    else:
        if not (Path(root) / case["script"]).is_file():
            problems.append(f"case script {case['script']!r} does not exist")
        if not (Path(root) / case["fixture"]).is_file():
            problems.append(f"case fixture {case['fixture']!r} does not exist")

    body = rows(document)
    if not body:
        problems.append("the table names no repairs")
    seen = set()
    known_signals = set()
    for index, row in enumerate(body):
        where = f"repairs[{index}]"
        if not isinstance(row, dict):
            problems.append(f"{where} is not an object")
            continue
        signal = row.get("signal")
        if not isinstance(signal, str) or not ledger.SIGNAL.match(signal):
            problems.append(f"{where} signal {signal!r} is not a table signal")
        elif signal in seen:
            problems.append(f"{where} repeats signal {signal!r}")
        else:
            seen.add(signal)
            known_signals.add(signal)
        for key in SCHEDULER_KEYS & set(row):
            problems.append(f"{where} carries {key!r}; the tick owns the cadence")
        if not str(row.get("when") or "").strip():
            problems.append(f"{where} does not say when the signal is present")
        action = row.get("action") or {}
        verify = row.get("verify") or {}
        for name, block in (("action", action), ("verify", verify)):
            if not isinstance(block, dict):
                problems.append(f"{where} {name} is not an object")
                continue
            script = block.get("script")
            if not isinstance(script, str) or not script:
                problems.append(f"{where} {name} names no script")
            elif Path(script).is_absolute() or ".." in Path(script).parts:
                problems.append(f"{where} {name} script {script!r} must stay inside the root")
            elif not block.get("data_root") and not (Path(root) / script).exists():
                problems.append(f"{where} {name} script {script!r} does not exist "
                                "under the root")
            argv = block.get("argv") or []
            if not isinstance(argv, list) or not all(isinstance(v, str) for v in argv):
                problems.append(f"{where} {name} argv must be a list of strings")
                continue
            unknown = _placeholders(argv) - PLACEHOLDERS
            if unknown:
                problems.append(f"{where} {name} argv uses unknown placeholder(s) "
                                f"{sorted(unknown)}")
        if row.get("timeout_s") is not None and (
                not isinstance(row["timeout_s"], int) or row["timeout_s"] <= 0):
            problems.append(f"{where} timeout_s must be a positive integer")
    return problems


def data_skips(document, root=ROOT, data_root=None):
    """Scripts that live in the gitignored data tree, reported when absent.

    Absence is a skip with a reason, never a pass and never a table failure: a
    fresh checkout has no recipe database, and a validator that fails there
    would make CI red for a missing local install.
    """
    lines = []
    base = Path(data_root or root)
    for index, row in enumerate(rows(document)):
        if not isinstance(row, dict):
            continue
        for name in ("action", "verify"):
            block = row.get(name) or {}
            if not isinstance(block, dict) or not block.get("data_root"):
                continue
            script = block.get("script") or ""
            if not (base / script).exists():
                lines.append(f"repairs[{index}] {name}: {script} is not installed under "
                             f"{base}; a run refuses missing_dependency")
    return lines


# ---------------------------------------------------------------- receipts

def read_receipt(stdout):
    """A receipt or the reason this output cannot be one. Never a guess."""
    text = (stdout or "").strip()
    if not text:
        return None, "the verify printed nothing"
    try:
        receipt = json.loads(text.splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return None, "the verify did not print a JSON receipt"
    if not isinstance(receipt, dict) or receipt.get("schema") != RECEIPT_SCHEMA:
        return None, "the receipt does not carry the repair-receipt schema"
    if receipt.get("phase") not in ("before", "after"):
        return None, "the receipt names no phase"
    if not isinstance(receipt.get("signal_present"), bool):
        return None, "the receipt does not say whether the signal is present"
    checks = receipt.get("checks")
    if not isinstance(checks, list) or not checks:
        return None, "the receipt ran no checks; a verify that checks nothing is not a verify"
    for row in checks:
        if not isinstance(row, dict) or not row.get("name") \
                or not isinstance(row.get("ok"), bool) or "observed" not in row:
            return None, "a receipt check is not {name, ok, observed}"
    return receipt, None


def failing(receipt):
    return [row["name"] for row in receipt["checks"] if not row["ok"]]


# ---------------------------------------------------------------- scripts

def _inside(root, relative):
    path = (Path(root) / relative).resolve()
    try:
        path.relative_to(Path(root).resolve())
    except ValueError:
        raise ValueError(f"{relative!r} leaves the root") from None
    return path


def expand(argv, values):
    """Substitute only the declared placeholders; an unknown one is a refusal."""
    out = []
    for value in argv:
        for key, val in values.items():
            value = value.replace("{" + key + "}", str(val))
        if "{" in value or "}" in value:
            raise ValueError(f"unsubstituted placeholder in {value!r}")
        out.append(value)
    return out


def run_script(script, argv, root, env_extra=None, timeout=300):
    command = [sys.executable, str(script), *argv]
    env = dict(os.environ)
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    env["NOTTHOTT_HOME"] = str(root)
    for key, value in (env_extra or {}).items():
        env[key] = str(Path(root) / value) if not os.path.isabs(str(value)) else str(value)
    try:
        done = subprocess.run(command, capture_output=True, text=True,
                              timeout=timeout, env=env, cwd=str(root))
    except subprocess.TimeoutExpired:
        return None, "", f"timed out after {timeout}s"
    return done.returncode, done.stdout or "", done.stderr or ""


def script_argv(entry, values):
    return expand(entry.get("argv") or [], values)


# ---------------------------------------------------------------- state

def load_state(path=STATE):
    try:
        document = load(path)
    except (OSError, json.JSONDecodeError):
        return {"schema": STATE_SCHEMA, "repairs": {}}
    if document.get("schema") != STATE_SCHEMA:
        document = {"schema": STATE_SCHEMA, "repairs": document.get("repairs") or {}}
    return document


def save_state(document, path=STATE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def state_key(signal, space, subject):
    return f"{signal}:{space}:{subject}"


# ---------------------------------------------------------------- escalation

def escalation_candidate(record, signal, receipts, now=None):
    """The C4 record for a repair that cannot fix its signal.

    It reuses the originating evidence (the promoter has already captured it) and
    changes only what made this a new fact: the producer and the verdict. The key
    therefore cannot collide with the gap that asked for the repair.
    """
    now = now or stamp()
    space, subject, problems = ledger.subject_of(record.get("evidence") or [])
    if problems:
        return None, problems
    candidate = copy.deepcopy(record)
    candidate["producer"] = "repair"
    candidate["verdict"] = "unrepairable"
    candidate["key"] = ledger.key_for("repair", space, subject, "unrepairable")
    candidate["count"] = record.get("count") or 1
    candidate["distinct_contexts"] = record.get("distinct_contexts") or 1
    candidate["first_seen"] = now
    candidate["last_seen"] = now
    candidate["proposed_closure"] = {
        "action": "refuse",
        "reason_code": "REPAIR_EXHAUSTED",
        "citation": (record.get("evidence") or [{}])[0].get("url") or "",
    }
    candidate["state"] = "gap:new"
    candidate["filed_by"] = "loop"
    candidate["actor"] = "repair-loop"
    candidate["predicates"] = {name: None for name in ledger.PREDICATE_NAMES}
    return {"candidate": candidate,
            "receipts": [{"phase": row.get("phase"), "checks": row.get("checks")}
                         for row in receipts if isinstance(row, dict)]}, None


def decide_escalation(escalation, snapshot_path=SNAPSHOT):
    """Hand the candidate to C4's decision path. No issue is created here."""
    candidate = escalation["candidate"]
    cache, open_rows = {}, []
    if Path(snapshot_path).is_file():
        snapshot = load(snapshot_path)
        cache = snapshot.get("evidence") or {}
        open_rows = [row for row in snapshot.get("issues") or [] if isinstance(row, dict)]
    decisions = promote.decide_all([candidate], cache=cache,
                                   corpus=promote.corpus_ids(),
                                   repairs=promote.repair_signals(),
                                   open_rows=open_rows)
    return decisions[0] if decisions else None


# ---------------------------------------------------------------- one repair

def run(signal, record_path, root=ROOT, table_path=REPAIRS, state_path=None,
        snapshot_path=SNAPSHOT, file_issue=False, now=None):
    root = Path(root)
    table_path = Path(table_path) if table_path else Path(root) / "wow-learning" / "repairs.json"
    state_path = Path(state_path) if state_path else Path(root) / "wow-learning/snapshot/repair-state.json"
    try:
        document = load(table_path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"REFUSED — cannot read the repair table at {table_path}: {exc}")
        return 2
    problems = table_problems(document, root=root)
    if problems:
        print(f"REFUSED — the repair table is not valid ({len(problems)}):")
        for line in problems[:10]:
            print(f"  - {line}")
        return 2
    entry = row_for(document, signal)
    if entry is None:
        print(f"REFUSED — {signal!r} is not a signal in the repair table")
        return 2

    try:
        record = load(record_path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"REFUSED — cannot read the gap record at {record_path}: {exc}")
        return 2
    if not isinstance(record, dict):
        print("REFUSED — the gap record is not an object")
        return 2
    if record.get("filed_by") == "player":
        print("REFUSED — a player report is demand, not a machine signal: "
              "repairs trigger on machine signals only")
        return 2
    closure = record.get("proposed_closure") or {}
    if closure.get("action") != "repair" or closure.get("table_entry") != signal:
        print(f"REFUSED — the record's closure is {closure.get('action')!r}/"
              f"{closure.get('table_entry')!r}, not a repair of {signal!r}")
        return 2
    space, subject, subject_problems = ledger.subject_of(record.get("evidence") or [])
    if subject_problems:
        print(f"REFUSED — the record has no shaped subject id ({subject_problems[0]})")
        return 2

    state = load_state(state_path)
    key = state_key(signal, space, subject)
    entry_state = state["repairs"].get(key) or {"signal": signal, "space": space,
                                                "subject": subject, "attempts": 0,
                                                "history": []}
    if entry_state.get("parked"):
        print(f"PARKED — {key} is parked as {entry_state.get('label')} since "
              f"{entry_state.get('parked_at')}; a repair never retries a third time")
        return 4
    if entry_state.get("attempts", 0) >= MAX_ATTEMPTS:
        entry_state["parked"] = True
        entry_state["label"] = "repair-failed"
        entry_state["parked_at"] = now or stamp()
        state["repairs"][key] = entry_state
        save_state(state, state_path)
        print(f"PARKED — {key} already used its {MAX_ATTEMPTS} attempts")
        return 4

    values = {"id": subject, "space": space,
              "url": (record.get("evidence") or [{}])[0].get("url") or "",
              "case": closure.get("case") or "",
              "since": now or stamp()}
    action = entry["action"]
    verify = entry["verify"]
    case = document.get("case") or {}
    case_fixture = Path(root) / case["fixture"] if case.get("fixture") else None
    fixture_before = digest_of(case_fixture) if case_fixture and case_fixture.is_file() else None

    def attempt(stage, detail, receipts=None):
        entry_state["attempts"] = entry_state.get("attempts", 0) + 1
        entry_state.setdefault("history", []).append(
            {"at": now or stamp(), "stage": stage, "detail": detail})
        state["repairs"][key] = entry_state
        if entry_state["attempts"] >= MAX_ATTEMPTS:
            return park(state, entry_state, key, state_path, record, signal,
                        receipts or [], snapshot_path, file_issue, now)
        save_state(state, state_path)
        print(f"FAILED — {stage}: {detail} (attempt {entry_state['attempts']} "
              f"of {MAX_ATTEMPTS}; the next failure parks it)")
        return 1

    def verify_phase(phase):
        code, out, err = run_script(_inside(root, verify["script"]),
                                    script_argv(verify, values) + ["--phase", phase], root,
                                    env_extra=verify.get("env"),
                                    timeout=entry.get("timeout_s", 300))
        if code is None:
            return None, f"the verify {err}"
        if code != 0:
            tail = (out or err).strip().splitlines()
            return None, f"the verify exited {code}: {tail[-1] if tail else 'no output'}"
        receipt, problem = read_receipt(out)
        if receipt is None:
            return None, f"verify_never_ran: {problem}"
        if receipt["phase"] != phase:
            return None, f"the verify reported phase {receipt['phase']!r}, asked for {phase!r}"
        return receipt, None

    before, problem = verify_phase("before")
    if before is None:
        return attempt("verify", problem)
    if not before["signal_present"]:
        return attempt("verify_blind",
                       "the verify passed before the repair ran, so it cannot see "
                       "the signal it claims to check")

    code, out, err = run_script(_inside(root, action["script"]),
                                script_argv(action, values), root,
                                env_extra=action.get("env"),
                                timeout=entry.get("timeout_s", 300))
    if code is None:
        return attempt("action", err)
    if code != 0:
        tail = (err or out).strip().splitlines()
        return attempt("action", f"exited {code}: {tail[-1] if tail else 'no output'}")

    after, problem = verify_phase("after")
    if after is None:
        return attempt("verify", problem)
    if after["signal_present"] or failing(after):
        return attempt("verify", "signal still present: "
                       + ", ".join(failing(after) or ["(no failing check named)"]),
                       receipts=[before, after])

    # The repair worked. It is not done until the case that produced it is green,
    # and the fixture it is measured against must not have moved to meet it.
    case_result = {"status": "not_run"}
    if case.get("script") and values["case"] and (Path(root) / case["script"]).is_file():
        code, out, err = run_script(_inside(root, case["script"]),
                                    script_argv(case, values), root,
                                    env_extra=case.get("env"),
                                    timeout=case.get("timeout_s", 600))
        case_result = {"status": "green" if code == 0 else
                       "skipped" if code == 3 else "failed",
                       "exit": code,
                       "detail": ((err or out).strip().splitlines() or [""])[-1]}
    elif case.get("script") and not values["case"]:
        case_result = {"status": "not_named",
                       "detail": "the record names no case; the verify is the closure"}
    fixture_after = digest_of(case_fixture) if case_fixture and case_fixture.is_file() else None
    if fixture_before and fixture_after and fixture_before != fixture_after:
        return attempt("case_moved",
                       "the case fixture changed during the repair; a repair that "
                       "meets its case by moving the expectation has failed",
                       receipts=[before, after])
    entry_state["verified_at"] = now or stamp()
    entry_state["case"] = case_result
    state["repairs"][key] = entry_state
    save_state(state, state_path)
    if case_result["status"] in ("green", "not_named"):
        print(f"REPAIRED — {key}; "
              + (f"case {values['case']} is green." if case_result["status"] == "green"
                 else "the record named no case, so the verify is the closure.")
              + " The row may take the build event (gap:carded -> gap:built).")
        return 0
    print(f"VERIFIED — {key}, but the case is {case_result['status']} "
          f"({case_result.get('detail')}); the gap stays open until it is green")
    return 3


def park(state, entry_state, key, state_path, record, signal, receipts,
         snapshot_path, file_issue, now):
    entry_state["parked"] = True
    entry_state["label"] = "repair-failed"
    entry_state["parked_at"] = now or stamp()
    escalation, problems = escalation_candidate(record, signal, receipts, now)
    if escalation is None:
        entry_state["escalation"] = {"filed": False, "problems": problems}
        state["repairs"][key] = entry_state
        save_state(state, state_path)
        print(f"PARKED — {key} as repair-failed; the escalation record could not be "
              f"built ({(problems or ['unknown'])[0]})")
        return 4
    decision = decide_escalation(escalation, snapshot_path)
    entry_state["escalation"] = {
        "filed": bool(file_issue and decision and decision.get("promote")),
        "promote": bool(decision and decision.get("promote")),
        "record_only": (decision or {}).get("record_only"),
        "key": escalation["candidate"]["key"],
    }
    state["repairs"][key] = entry_state
    save_state(state, state_path)
    write_escalation(state_path, escalation, decision)
    if file_issue and decision and decision.get("promote"):
        code, out, err = file_with_promoter(state_path, escalation)
        entry_state["escalation"]["filed"] = code == 0
        if code != 0:
            entry_state["escalation"]["detail"] = ((err or out).strip().splitlines()
                                                   or [""])[-1]
        state["repairs"][key] = entry_state
        save_state(state, state_path)
    outcome = "promotes" if (decision or {}).get("promote") else \
        f"is record-only ({(decision or {}).get('record_only')})"
    print(f"PARKED — {key} as repair-failed after {MAX_ATTEMPTS} failed attempts; "
          f"escalation {escalation['candidate']['key'][:19]}… {outcome}")
    return 4


def escalations_path(state_path):
    return Path(state_path).with_name("repair-escalations.json")


def write_escalation(state_path, escalation, decision):
    path = escalations_path(state_path)
    try:
        document = load(path)
    except (OSError, json.JSONDecodeError):
        document = {"schema": "notthott-repair-escalations/1", "rows": []}
    key = escalation["candidate"]["key"]
    document["rows"] = [row for row in document.get("rows") or []
                        if row.get("candidate", {}).get("key") != key]
    document["rows"].append({"candidate": escalation["candidate"],
                             "receipts": escalation["receipts"],
                             "decision": decision})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def file_with_promoter(state_path, escalation):
    """Let the promoter file it: the repair path never writes an issue itself."""
    path = escalations_path(state_path)
    detections = Path(str(path) + ".detections.json")
    detections.write_text(json.dumps([escalation["candidate"]], indent=2) + "\n",
                          encoding="utf-8")
    command = [sys.executable, str(ROOT / "wow-learning/promote.py"),
               "--detections", str(detections), "--offline", "--file"]
    done = subprocess.run(command, capture_output=True, text=True, timeout=300)
    return done.returncode, done.stdout or "", done.stderr or ""


def tick(snapshot_path=SNAPSHOT, root=ROOT, table_path=REPAIRS, state_path=None,
         file_issue=False):
    """Run every repair the open mirror asks for. The sync tick's last step.

    This is a loop over the ledger, not a scheduler: it does nothing between
    calls, and the tick that calls it owns the cadence.
    """
    try:
        snapshot = load(snapshot_path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"REFUSED — cannot read the mirror at {snapshot_path}: {exc}")
        return 2
    wanted = []
    for row in snapshot.get("issues") or []:
        if not isinstance(row, dict):
            continue
        closure = row.get("proposed_closure") or {}
        if closure.get("action") == "repair" and closure.get("table_entry"):
            wanted.append((closure["table_entry"], row))
    if not wanted:
        print("nothing to repair: no open gap row names a repair")
        return 0
    exit_codes = []
    scratch = Path(state_path).parent if state_path else Path(root) / "wow-learning/snapshot"
    scratch.mkdir(parents=True, exist_ok=True)
    for index, (signal, row) in enumerate(wanted):
        record_path = scratch / f".repair-{index}.json"
        record_path.write_text(json.dumps(row, indent=2) + "\n", encoding="utf-8")
        try:
            code = run(signal, record_path, root=root, table_path=table_path,
                       state_path=state_path, snapshot_path=snapshot_path,
                       file_issue=file_issue)
        finally:
            record_path.unlink(missing_ok=True)
        exit_codes.append((signal, code))
    broken = [signal for signal, code in exit_codes if code == 1]
    print(f"tick: {len(exit_codes)} repair(s) triggered, {len(broken)} failed attempt(s)"
          + (f": {', '.join(broken)}" if broken else ""))
    return 1 if broken else 0


# ---------------------------------------------------------------- self-test

def self_test():
    """Canaries for the table validator, the receipt parser and the attempt cap.

    The end-to-end planted repairs live in `testing/learning_gate.py`, because a
    gate that only ever sees its own happy path guards nothing.
    """
    failures = 0

    def check(name, condition, detail=""):
        nonlocal failures
        print(("PASS " if condition else "FAIL ") + name
              + (f" ({detail})" if detail and not condition else ""))
        failures += 0 if condition else 1

    clean = {"schema": SCHEMA, "max_attempts": MAX_ATTEMPTS,
             "case": {"script": "wow-learning/verify.py", "fixture": "CHANGELOG.md"},
             "repairs": [{"signal": "read_model_missing_id", "when": "an id is missing",
                          "action": {"script": "wow-learning/verify.py", "argv": []},
                          "verify": {"script": "wow-learning/verify.py",
                                     "argv": ["--id", "{id}"]}}]}
    check("a clean table passes", not table_problems(clean, root=ROOT))
    three = copy.deepcopy(clean)
    three["max_attempts"] = 3
    check("a table that allows a third attempt is refused",
          any("max_attempts" in line for line in table_problems(three, root=ROOT)))
    cron = copy.deepcopy(clean)
    cron["cron"] = "*/5 * * * *"
    check("a table that schedules itself is refused",
          any("scheduler" in line for line in table_problems(cron, root=ROOT)))
    missing = copy.deepcopy(clean)
    missing["repairs"][0]["action"]["script"] = "wow-learning/nope.py"
    check("an action script that does not exist is refused",
          any("does not exist" in line for line in table_problems(missing, root=ROOT)))
    wild = copy.deepcopy(clean)
    wild["repairs"][0]["action"]["argv"] = ["--id", "{anything}"]
    check("an undeclared placeholder is refused",
          any("unknown placeholder" in line for line in table_problems(wild, root=ROOT)))

    good = json.dumps({"schema": RECEIPT_SCHEMA, "phase": "after",
                       "signal_present": False,
                       "checks": [{"name": "x", "ok": True, "observed": "y"}]})
    check("a well-formed receipt parses", read_receipt(good)[0] is not None)
    check("prose is not a receipt", read_receipt("all good!")[0] is None)
    silent = json.dumps({"schema": RECEIPT_SCHEMA, "phase": "after",
                         "signal_present": False, "checks": []})
    check("a receipt that ran no checks is refused",
          read_receipt(silent)[0] is None)
    bare = json.dumps({"schema": RECEIPT_SCHEMA, "phase": "after", "checks": []})
    check("a receipt with no signal_present is refused", read_receipt(bare)[0] is None)

    try:
        expand(["--id", "{id}", "--x", "{secret}"], {"id": "1"})
        ok = False
    except ValueError:
        ok = True
    check("only the declared placeholders substitute", ok)

    record = {"filed_by": "loop", "count": 2, "distinct_contexts": 2,
              "evidence": [{"kind": "item", "id": "868", "url": "https://example.test/i/868",
                            "digest": "sha256:" + "a" * 64,
                            "checked_at": "2026-12-04T12:00:00Z"}],
              "proposed_closure": {"action": "repair", "table_entry": "x"}}
    escalation, problems = escalation_candidate(record, "x", [])
    check("the escalation is shaped for C4",
          escalation is not None and not problems
          and escalation["candidate"]["producer"] == "repair"
          and escalation["candidate"]["key"]
          != ledger.key_for("404", "item", "868", "stale_read_model"))

    return 1 if failures else 0


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--tick", action="store_true",
                        help="run every repair the open mirror asks for (sync tick)")
    parser.add_argument("--signal")
    parser.add_argument("--record", help="the gap record that reported the signal")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--table", dest="table_path", default=str(REPAIRS))
    parser.add_argument("--state", dest="state_path")
    parser.add_argument("--snapshot", dest="snapshot_path", default=str(SNAPSHOT))
    parser.add_argument("--check-table", action="store_true")
    parser.add_argument("--file", dest="file_issue", action="store_true",
                        help="let the promoter file the escalation (default: decide only)")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.check_table:
        try:
            document = load(args.table_path)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"FAIL — cannot read {args.table_path}: {exc}")
            return 1
        problems = table_problems(document, root=args.root)
        for line in data_skips(document, root=args.root):
            print(f"SKIP {line}")
        if problems:
            print(f"FAIL — the repair table is not valid ({len(problems)}):")
            for line in problems:
                print(f"  - {line}")
            return 1
        print(f"PASS — {len(rows(document))} repair(s): "
              + ", ".join(row.get("signal", "?") for row in rows(document)))
        return 0
    if args.run:
        if not args.signal or not args.record:
            parser.error("--run needs --signal and --record")
        return run(args.signal, args.record, root=args.root,
                   table_path=args.table_path, state_path=args.state_path,
                   snapshot_path=args.snapshot_path, file_issue=args.file_issue)
    if args.tick:
        return tick(snapshot_path=args.snapshot_path, root=args.root,
                    table_path=args.table_path, state_path=args.state_path,
                    file_issue=args.file_issue)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
