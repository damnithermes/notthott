#!/usr/bin/env python3
"""loop_watchdog.py — make the loop's silence mean something.

The hourly torture tick is quiet by design: identical runs print nothing. That
made four different failures indistinguishable, because all four also print
nothing. The same silence hides three more jobs on this host — the AH snapshot
sync, the deploy tick and the census — which the torture receipt cannot see.

    dead-scheduler      the gateway stops ticking, so nothing fires at all
    dead-worker         the job fires and writes nothing
    blind-detector      the job completes, reads nothing, and reports a clean run
    dead-alert-channel  the alert is produced and never delivered
    job-silent          one of the jobs beside the loop has a stopped stamp

and a fifth, subtler one: a run that is *too* healthy. Tonight's baseline is 4
answered of 63 probes, so a run reporting 63/63 is not good news — it is a
corpus or classifier change nobody declared.

Two modes and one gate:

    record          the tick's own half: run the probe battery, probe the canary,
                    write a receipt whatever happened, print one line only when a
                    number moved for the worse.
    assess          the out-of-band half (systemd --user timer): read the newest
                    receipt, the scheduler's heartbeat, the job bookkeeping, the
                    canary result and the channel-test record, name every
                    failure, and deliver once per signature per cooldown.
    --self-test     plant one silence per failure mode and require each name.

What makes this a watchdog and not a second control plane: it reads. It starts
nothing, dispatches nothing, fixes nothing, and never writes inside the loop's
own output beyond the receipt it owns. It alerts on the host's delivery path
(`hermes send`), which talks to the platform directly and therefore survives a
dead gateway — the failure it exists to report.

One reading is off-host: a clean assess run that is not a look pings
`WATCHDOG_DEADMAN_URL` once. The ping is the only part of this design a dead
host cannot fake — no ping is the alarm — and an unset variable means no ping,
which is not a failure: the watchdog is complete without it. It is one GET with
a two-second bound and it never raises, so a wrong URL cannot take down the
alarm it is meant to feed.

Exit codes: 0 the assessment completed (healthy or not), 1 the watchdog itself
could not complete, 2 usage or a failed self-test. `--strict` turns findings into
exit 1 for use as a gate. `--json` prints the same document the human form draws.

Standard library only. The clock is read in `main()`, never inside the decision
function, so `--self-test` and `--replay` are deterministic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import torture_probe as probe_mod  # noqa: E402  (sibling, loaded by path)

SCHEMA = "loop-receipt/1"
BASELINE_SCHEMA = "loop-baseline/1"

DEFAULT_RECEIPTS = Path.home() / ".hermes" / "cron" / "output" / "torture"
DEFAULT_STATE = Path.home() / ".hermes" / "state" / "notthott-loop-watchdog"
TICKER = Path.home() / ".hermes" / "cron" / "ticker_heartbeat"
GATEWAY_HEARTBEAT = Path.home() / ".hermes" / "state" / "gateway.heartbeat"
JOBS_FILE = Path.home() / ".hermes" / "cron" / "jobs.json"
BASELINE = ROOT / "docs" / "qa" / "autonomy" / "receipts" / "watchdog" / "baseline.json"

# The jobs besides the torture tick that this host relies on, and the
# cadence each one promises. `jobs.json` is the scheduler's own bookkeeping:
# `last_run_at` advances after a fired run and `last_status` records how it
# ended. Identity is the script the scheduler invokes, with the job's name
# prefix as the fallback for a wrapper that renames its script; the id is
# deliberately not an identity, because a fleet recreate hands every job a new
# id and a spec keyed on one would report the whole host absent exactly when a
# person changed something. Cadences are data here, not in the decision.
JOB_SPECS = (
    {"key": "ah-snapshot", "name": "AH snapshot sync",
     "script": "wow_ah_sync.py", "cadence_s": 3600},
    {"key": "deploy", "name": "notthott deploy",
     "script": "notthott-deploy.sh", "cadence_s": 900},
    {"key": "census", "name": "notthott census",
     "script": "notthott_census.py", "cadence_s": 3600},
    # The merge path. A tick that lands, skips or holds the lock exits 0, so a
    # clean tick and a quiet tick are the same evidence; 1 is a landing it
    # could not route and 2 is a gh failure. The scheduler invokes the wrapper
    # `notthott-land.sh`, which execs `testing/land.py`, so the name prefix is
    # what matches here — the wrapper is the script jobs.json records.
    {"key": "land", "name": "notthott land",
     "script": "notthott-land.sh", "cadence_s": 900},
    # The queue watchdog assigns and reclaims board work; a fleet with no one
    # reclaiming a dead worker's card is as stopped as one with no deploy.
    {"key": "queue-watchdog", "name": "notthott queue watchdog",
     "script": "notthott-queue-watchdog.sh", "cadence_s": 900},
    # The loop producer (torture tick). Its enabled flag decides whether a
    # stale receipt is job-silent (enabled=false) or dead-worker (enabled=true).
    {"key": "torture-tick", "name": "notthott torture tick",
     "script": "notthott-torture-tick.sh", "cadence_s": 3600},
)

# The job that writes the receipts this file judges. Its `enabled` flag is what
# separates the worker's silence from a deliberate pause, so the spec names it
# once instead of the id being copied into the decision.
LOOP_PRODUCER = next(spec for spec in JOB_SPECS if spec["key"] == "torture-tick")


# Two lines the door cannot answer as questions, one per classifier branch that
# `refusal_key()` can take. They are not corpus rows: the corpus is real player
# questions and its identity (72 rows, 4/72 answered) is what the ledger and the
# /pulse page quote. A canary lives here so the corpus stays what it claims to be.
#
# The first draft used a line expecting `ask:unrouted#unreadable`, and agy refused
# it: that key is the catch-all fallback in `refusal_key()`, so a broken slot or
# ambiguity parser would fall through to it and the canary would pass while the
# classifier was broken. Each key below is reachable from exactly one branch.
CANARIES = (
    {
        "id": "canary-slot-missing",
        "canary": True,
        "question": "what next",
        "expected_defect": "ask:leveling#slot-missing:level",
    },
    {
        "id": "canary-ambiguous",
        "canary": True,
        "question": "zzqx canary 0000",
        "expected_defect": "ask:multi#ambiguous",
    },
)

FINDING_ORDER = (
    "dead-scheduler",
    "dead-worker",
    "blind-detector",
    "dead-alert-channel",
    "canary-retired",
    "suspicious-health",
    "job-failed",
    "job-silent",
)

TICKER_MAX_SECONDS = 300        # the ticker wakes every ~60 s; 5 minutes is dead
CHANNEL_MAX_SECONDS = 8 * 86400  # weekly test, one missed week of slack
JOB_GRACE_SECONDS = 600         # the deploy's 15 min + 10 min of slack

ALERT_COOLDOWN_SECONDS = 6 * 3600
HEALTH_FACTOR = 3.0            # "sharply" = 3x the baseline, with a floor
HEALTH_FLOOR = 0.10            # ... at least 10 percentage points above it

# The off-host dead-man switch. A clean assess run pings it once; an unset
# variable means no ping and is never a failure. The timeout is a bound, not a
# target: the run must not wait on the far end for longer than this.
DEADMAN_ENV = "WATCHDOG_DEADMAN_URL"
# --self-test plants a clean board here; production leaves it None and reads the
# real board. Without this the self-test inherits whatever the board says today.
BOARD_FINDINGS_HOOK = None
DEADMAN_TIMEOUT_SECONDS = 2.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A dead-man ping is one GET.

    A redirect would be a second request to a different host and a response
    this module did not choose. The endpoint is named by the owner, so it
    answers directly; a redirect is refused, not followed.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


DEADMAN_OPENER = urllib.request.build_opener(_NoRedirect)


# What this module's answer is bound to. The PR proof gate requires a
# `Bindings:` line whose command passes `--check-bindings`, so the bindings are
# data the tool checks, not a sentence in a body.
BINDINGS = {
    "reads": (
        {"path": "testing/loop_watchdog.py", "kind": "source", "varies": True,
         "note": "the module itself: a change to the checks must move the answer"},
        {"path": "docs/qa/autonomy/receipts/watchdog/replay.json",
         "kind": "source", "varies": True,
         "note": "the checked-in scenarios; the decision is judged on them"},
        {"path": "docs/qa/autonomy/receipts/watchdog/baseline.json",
         "kind": "source", "varies": True,
         "note": "the baseline the suspicious-health rule compares against"},
    ),
    "writes": ("findings", "verdict"),
}


def check_bindings() -> list[str]:
    """Every declared read is a file this checkout can open."""
    problems = []
    for key in ("reads", "writes"):
        if key not in BINDINGS:
            problems.append(f"binding-{key}: BINDINGS no longer declares {key}")
    for read in BINDINGS.get("reads") or ():
        if not (ROOT / str(read.get("path") or "")).is_file():
            problems.append(f"binding-reads: {read.get('path')!r} is not in the tree")
    return problems


def bindings_document() -> dict:
    generated_at = iso(utc_now())
    return {
        "header": {
            "source": "testing/loop_watchdog.py",
            "build": git_build(),
            "generated_at": generated_at,
            "content_checked_at": content_checked_at(
                [ROOT / "testing" / "loop_watchdog.py"], generated_at),
            "bindings": sorted(BINDINGS),
        },
        "bindings": BINDINGS,
        "problems": check_bindings(),
    }


# --- small helpers ----------------------------------------------------------

def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


def git_build(root: Path = ROOT) -> str:
    """Short HEAD of this checkout; `no-git` outside one."""
    try:
        build = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    return build or "no-git"


def content_checked_at(paths, fallback: str) -> str:
    """Newest mtime among paths that exist, UTC; else the run's own stamp."""
    newest = 0.0
    for path in paths:
        try:
            newest = max(newest, Path(path).stat().st_mtime)
        except OSError:
            continue
    if not newest:
        return fallback
    return datetime.fromtimestamp(newest, timezone.utc).isoformat(
        timespec="seconds")


def epoch_of(stamp: str) -> float | None:
    """Seconds since the epoch for an ISO-8601 UTC stamp, or None."""
    try:
        parsed = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path: Path, document: dict) -> None:
    """Atomic: the watchdog may read a receipt a worker is still writing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def slurp(path: Path) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def hermes_bin() -> str:
    return (os.environ.get("HERMES_BIN") or shutil.which("hermes")
            or str(Path.home() / ".local" / "bin" / "hermes"))


# --- the canary -------------------------------------------------------------

def canary_probe(base: str, timeout: int) -> dict:
    """Send every canary line to the deployed door and name what came back.

    Per canary:

        present     the expected defect was observed — the branch still fires
        missing     a page arrived and the expected defect is absent — blindness
        retired     the line was answered, so the classifier moved on and the
                    canary has to be re-baselined
        unreachable the door did not answer at all — the worker, not the detector

    Aggregated so the receipt answers one question: `present` only when every
    canary is present, `unreachable` only when none of them got a response.
    """
    records = []
    for canary in CANARIES:
        records.append(_one_canary(base, canary, timeout))
    states = [r["state"] for r in records]
    if all(state == "unreachable" for state in states):
        state = "unreachable"
    elif "missing" in states:
        state = "missing"
    elif "unreachable" in states:
        # Partly answered, partly not: a transport flake, not blindness. It is
        # reported as dead-worker so a person does not chase a classifier bug
        # the evidence does not support.
        state = "partial"
    elif "retired" in states:
        state = "retired"
    else:
        state = "present"
    return {
        "state": state,
        "present": state == "present",
        "canaries": records,
        "missing": [r["id"] for r in records if r["state"] == "missing"],
        "retired": [r["id"] for r in records if r["state"] == "retired"],
        "unreachable": [r["id"] for r in records if r["state"] == "unreachable"],
    }


def _one_canary(base: str, canary: dict, timeout: int) -> dict:
    status, body = probe_mod.ask(base, canary["question"], timeout)
    record = {
        "id": canary["id"],
        "canary": True,
        "question": canary["question"],
        "expected_defect": canary["expected_defect"],
        "observed_defect": None,
        "present": False,
        "state": "unreachable",
        "outcome": "skipped",
        "status": status,
        "detail": "",
    }
    if status == 0:
        record["detail"] = (body or "")[:160]
        return record
    outcome, detail = probe_mod.outcome_of(status, body)
    row = {
        "id": canary["id"], "probe_key": canary["id"],
        "question": canary["question"], "status": status, "outcome": outcome,
        "detail": detail, "route": probe_mod.route_of(body), "entity": None,
        "expected_kind": None, "verdict": "unscored",
    }
    keys = probe_mod.defects_of(row, body)
    present = canary["expected_defect"] in keys
    record.update({
        "outcome": outcome,
        "detail": detail[:160],
        "observed_defect": keys[0] if keys else None,
        "defect_keys": keys,
        "present": present,
        "state": ("present" if present
                  else "retired" if outcome == "answered" else "missing"),
    })
    return record


# --- the receipt ------------------------------------------------------------

def build_receipt(*, started: datetime, finished: datetime, base: str,
                  corpus: Path, run_document: dict | None, exit_code: int,
                  canary: dict, note: str = "", declined: bool = False,
                  next_due: str | None = None) -> dict:
    """One scheduled run, as fields a script can read.

    `probes_attempted` counts the probes the door actually answered. A run that
    answers 0 of 63 is not a quiet run, and this field is the only thing that
    tells it apart from one that answered 63 and found nothing wrong.

    A *declined* tick is the fourth case: the ledger's cadence said not yet, so
    the probe wrote nothing and `run_document` would be the previous run's
    document. Recording that document would date stale results to this tick, so
    a decline carries `declined: true`, no outcomes and no run id — only the
    `next_due` the probe read. It is a heartbeat that proves the worker fired,
    not a measurement.
    """
    results = [] if declined else (run_document or {}).get("results") or []
    attempted = 0 if declined else sum(
        1 for item in results if int(item.get("status") or 0) != 0)
    outcomes = {} if declined else dict((run_document or {}).get("outcomes") or {})
    receipt = {
        "schema": SCHEMA,
        "run_at": iso(started),
        "finished_at": iso(finished),
        "declined": bool(declined),
        "probes_attempted": attempted,
        "probes_expected": len(probe_mod.load_corpus(corpus)) if corpus.exists() else 0,
        "outcomes": outcomes,
        "exit_code": int(exit_code),
        "corpus_sha256": sha256_file(corpus) if corpus.exists() else "",
        "base": base,
        "canary": canary,
        "run_id": None if declined else (run_document or {}).get("run_id"),
    }
    if declined:
        receipt["next_due"] = next_due
    if note:
        receipt["note"] = note
    return receipt


def receipt_is_complete(receipt: dict) -> bool:
    """Started and finished, in that order. A crash leaves the second out."""
    began = epoch_of(receipt.get("run_at") or "")
    ended = epoch_of(receipt.get("finished_at") or "")
    return began is not None and ended is not None and ended >= began


def record(args) -> int:
    """The tick's half: run the battery, probe the canary, write the receipt."""
    started = utc_now()
    out = Path(args.out)
    corpus = Path(args.corpus)
    receipts = Path(args.receipts)
    rc = 2
    document = None
    note = ""
    declined = False
    next_due = None
    # What the ledger held before the tick, so a decline can be told from a run:
    # the probe writes nothing when it is not due, so an unchanged file after an
    # exit 0 is the decline, and a changed one is a measurement.
    previous_ledger = read_json(out)
    before_bytes = ledger_fingerprint(out)
    captured = StringIO()
    try:
        with redirect_stdout(captured), redirect_stderr(captured):
            rc = probe_mod.run(args.base, corpus, out, args.timeout, args.limit)
        declined = (run_declined(rc=rc, previous_ledger=previous_ledger,
                                 before=before_bytes,
                                 after=ledger_fingerprint(out)))
        if declined:
            next_due = (previous_ledger or {}).get("next_due")
            note = f"skipped not due: next_due {next_due}"
        else:
            document = read_json(out)
    except SystemExit as exc:                     # torture_probe's own refusals
        rc = int(exc.code or 2)
        note = str(exc)
    except Exception as exc:                      # a crash is still a receipt
        rc = 1
        note = f"{type(exc).__name__}: {exc}"
    finished = utc_now()
    canary = canary_probe(args.base, args.timeout)
    receipt = build_receipt(started=started, finished=finished, base=args.base,
                            corpus=corpus, run_document=document, exit_code=rc,
                            canary=canary, note=note, declined=declined,
                            next_due=next_due)
    before = last_measured_receipt(receipts)
    write_json(receipts / f"receipt-{started.strftime('%Y%m%dT%H%M%SZ')}.json",
               receipt)
    write_json(receipts / "last-receipt.json", receipt)

    # Quiet by design: the cron job delivers stdout, so a line here is a message
    # to the owner. The receipt is the record; this is only the change.
    for line in delta_lines(before, receipt):
        print(line)
    return rc


def ledger_fingerprint(path: Path) -> str:
    """sha256 of the ledger file, or "" when it does not exist."""
    try:
        return sha256_file(path)
    except OSError:
        return ""


def run_declined(*, rc: int, previous_ledger: dict | None,
                 before: str, after: str) -> bool:
    """Did this tick decline to run? Exit 0 having written nothing.

    The probe declines before it asks anything: it prints `skipped not due`, exits
    0 and writes nothing (`docs/qa/torture/LEDGER.md`). A crash also writes
    nothing but exits non-zero, and a run always rewrites `run_at`/`run_id`, so
    an unchanged ledger plus exit 0 has exactly one meaning. A missing previous
    ledger cannot decline — there is no cadence to read.
    """
    return rc == 0 and previous_ledger is not None and before == after


def delta_lines(before: dict | None, now: dict) -> list[str]:
    """What moved for the worse, in one line each. Nothing moved, nothing said."""
    if not before or now.get("declined") or before.get("declined"):
        return []
    lines = []
    old = before.get("outcomes") or {}
    new = now.get("outcomes") or {}
    answered_now = new.get("answered", 0)
    answered_before = old.get("answered", 0)
    total = now.get("probes_expected") or 0
    if answered_now < answered_before:
        lines.append(f"torture: answered fell {answered_before} -> {answered_now} "
                     f"of {total}")
    elif answered_now > answered_before:
        lines.append(f"torture: answered rose {answered_before} -> {answered_now} "
                     f"of {total}")
    crashed = new.get("crashed", 0) - old.get("crashed", 0)
    if crashed > 0:
        lines.append(f"torture: {crashed} new crash(es) on the beta")
    if before.get("canary", {}).get("state") != "present" \
            and now.get("canary", {}).get("state") == "present":
        lines.append("torture: the canary defect is observable again")
    return lines


# --- reading the world ------------------------------------------------------

def read_scheduler(now: float, cli_text: str | None,
                   ticker_text: str | None,
                   gateway_text: str | None) -> dict:
    """The scheduler's own heartbeat, from files, with the CLI as a gap-filler.

    The two heartbeat files are the oracle: `ticker_heartbeat` (bytes
    `<epoch.microseconds> <pid>`) first, `gateway.heartbeat` (JSON) for whatever
    the first one did not carry. `hermes cron status` may only *add* a PID or an
    age the files lack — its prose never vetoes a live heartbeat, because a fresh
    heartbeat with a live PID is stronger evidence than a line of formatted text.

    Pure: the caller reads the three sources, so the self-test can plant them.
    """
    facts = {"pid": None, "heartbeat_age": None, "pid_alive": None,
             "gateway_running": None, "cli_detail": "", "source": None,
             "problems": []}

    if ticker_text:
        parts = ticker_text.strip().split()
        try:
            facts["heartbeat_age"] = round(now - float(parts[0]), 1)
            facts["source"] = "cron/ticker_heartbeat"
        except (IndexError, ValueError):
            facts["problems"].append("ticker_heartbeat has no readable timestamp")
        if len(parts) > 1 and parts[1].isdigit() and int(parts[1]) > 1:
            facts["pid"] = int(parts[1])
        elif len(parts) > 1:
            facts["problems"].append("ticker_heartbeat's pid is not a usable pid")
    else:
        facts["problems"].append("ticker_heartbeat is missing")

    if (facts["pid"] is None or facts["heartbeat_age"] is None) and gateway_text:
        try:
            document = json.loads(gateway_text)
        except ValueError:
            document = None
        if isinstance(document, dict):
            if facts["pid"] is None and str(document.get("pid") or "").isdigit():
                facts["pid"] = int(document["pid"])
                facts["source"] = facts["source"] or "state/gateway.heartbeat"
            if facts["heartbeat_age"] is None:
                stamp = epoch_of(str(document.get("updated_at") or ""))
                if stamp is not None:
                    facts["heartbeat_age"] = round(now - stamp, 1)
                    facts["source"] = facts["source"] or "state/gateway.heartbeat"
        else:
            facts["problems"].append("gateway.heartbeat is not JSON")
    elif not gateway_text:
        facts["problems"].append("gateway.heartbeat is missing")

    if cli_text is not None:
        facts["gateway_running"] = "Gateway is running" in cli_text
        facts["cli_detail"] = next(
            (line.strip() for line in cli_text.splitlines()
             if line.strip() and not line.startswith(" ")), "")[:120]
        if facts["heartbeat_age"] is None:
            for line in cli_text.splitlines():
                hit = re.match(r"\s*Ticker heartbeat:\s*(\d+)s ago", line)
                if hit:
                    facts["heartbeat_age"] = float(hit.group(1))
                    facts["source"] = "hermes cron status (gap-fill)"
                    break
        if facts["pid"] is None:
            for line in cli_text.splitlines():
                hit = re.match(r"\s*PID:\s*(\d+)", line)
                if hit:
                    facts["pid"] = int(hit.group(1))
                    facts["source"] = "hermes cron status (gap-fill)"
                    break
    else:
        facts["problems"].append("hermes cron status could not be run")

    if facts["pid"] is not None:
        try:
            os.kill(int(facts["pid"]), 0)
            facts["pid_alive"] = True
        except ProcessLookupError:
            facts["pid_alive"] = False
        except (PermissionError, OverflowError):
            # A process owned by someone else is still a process; an
            # out-of-range pid is not a pid and cannot be alive.
            facts["pid_alive"] = isinstance(sys.exc_info()[1], PermissionError)
    return facts


def gather_scheduler(now: float) -> dict:
    try:
        done = subprocess.run([hermes_bin(), "cron", "status"],
                              capture_output=True, text=True, timeout=30)
        cli = done.stdout if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        cli = None
    return read_scheduler(now, cli, slurp(TICKER), slurp(GATEWAY_HEARTBEAT))


def newest_receipt(directory: Path) -> dict | None:
    """The receipt whose run started last. Unreadable files are not receipts."""
    directory = Path(directory)
    candidates = []
    for path in directory.glob("receipt-*.json"):
        document = read_json(path)
        if isinstance(document, dict) and document.get("run_at"):
            candidates.append(document)
    if not candidates:
        return read_json(directory / "last-receipt.json")
    return max(candidates, key=lambda d: str(d.get("run_at") or ""))


def last_measured_receipt(directory: Path) -> dict | None:
    """The newest receipt whose tick actually measured something.

    A declined tick is a heartbeat, not a measurement. Its receipt has no
    outcomes, so comparing it to the previous run would report the loop as
    having fallen to 0 answered on every tick the ledger is not due. Read the
    newest non-declined receipt instead; a directory that holds only declines
    has nothing to compare against yet.
    """
    directory = Path(directory)
    candidates = []
    for path in directory.glob("receipt-*.json"):
        document = read_json(path)
        if isinstance(document, dict) and document.get("run_at") \
                and not document.get("declined"):
            candidates.append(document)
    if candidates:
        return max(candidates, key=lambda d: str(d.get("run_at") or ""))
    fallback = read_json(directory / "last-receipt.json")
    if isinstance(fallback, dict) and fallback.get("declined"):
        return None
    return fallback


def read_channel_tests(state_dir: Path) -> list[dict]:
    path = Path(state_dir) / "channel-tests.jsonl"
    rows = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    except (OSError, ValueError):
        return rows
    return rows


def read_jobs(now: float, text: str | None,
              source: str | Path | None = None) -> dict:
    """The scheduler's job bookkeeping, reduced to the jobs this host must run.

    `jobs.json` holds every job's `enabled`, `last_run_at` and `last_status`, as
    the ticker writes them. A job that stopped has a stale stamp; one that was
    paused says so; one that was deleted is absent. None of that is visible in
    the torture receipt, and a census that stopped is the worst of the three,
    because the census is what notices a stale site.

    Identity is the script the scheduler invokes, with the job's name prefix as
    the fallback for a wrapper that renames its script. The id is read into the
    record for the finding text and nothing else: a fleet recreate hands every
    job a new id, and a watchdog keyed on one would report a healthy host as
    absent at exactly the moment a person changed something.

    Pure: the caller reads the file, so the self-test can plant it.
    """
    state = {"source": str(source or JOBS_FILE), "jobs": [], "problems": []}
    if text is None:
        state["problems"].append("jobs.json is missing")
        return state
    try:
        document = json.loads(text)
    except ValueError:
        state["problems"].append("jobs.json is not JSON")
        return state
    rows = document.get("jobs") if isinstance(document, dict) else document
    if not isinstance(rows, list):
        state["problems"].append("the job list is not a list")
        return state
    by_script = {str(row.get("script") or ""): row for row in rows
                 if isinstance(row, dict)}
    for spec in JOB_SPECS:
        row = by_script.get(spec.get("script") or "")
        matched_by = "script" if row is not None else ""
        if row is None and spec.get("name"):
            # Identity has to survive a wrapper. A job scheduled through a shell
            # script (`notthott-land.sh`) is still the land job, and reporting it
            # absent because its script name differs would make the watchdog cry
            # wolf on a healthy scheduler — which is how a real silence gets
            # ignored.
            for candidate in rows:
                if not isinstance(candidate, dict):
                    continue
                if str(candidate.get("name") or "").startswith(spec["name"]):
                    row = candidate
                    matched_by = "name"
                    break
        record = {
            "key": spec["key"],
            "name": spec["name"],
            "script": spec.get("script") or "",
            "cadence_s": spec["cadence_s"],
            "present": row is not None,
            "matched_by": matched_by,
            "job_id": "",
            "enabled": None,
            "last_run_at": None,
            "last_run_age": None,
            "last_status": None,
        }
        if row is not None:
            record["job_id"] = str(row.get("id") or "")
            record["enabled"] = row.get("enabled") is not False
            record["last_run_at"] = row.get("last_run_at")
            record["last_status"] = row.get("last_status")
            stamp = epoch_of(str(row.get("last_run_at") or ""))
            if stamp is not None:
                record["last_run_age"] = round(now - stamp, 1)
        state["jobs"].append(record)
    return state


def stale_after(cadence_s: int, duration_s: float = 0.0,
                grace_s: int = JOB_GRACE_SECONDS) -> float:
    """The age at which a scheduled run is silence, not lateness.

    The same formula the torture receipt uses: one and a half cadences, or one
    cadence plus the run's own duration and a grace, whichever is larger.
    """
    return max(cadence_s * 1.5, cadence_s + duration_s + grace_s)


def job_label(job: dict) -> str:
    """What a finding calls this job: its name, plus the live id or the script.

    The id is quoted when the scheduler has one because a person greps
    `hermes cron list` with it. An absent job has no live id, so the script it
    was looked for under is the honest identity to print.
    """
    name = job.get("name") or job.get("key") or "a job"
    job_id = job.get("job_id")
    if job_id:
        return f"{name} ({job_id})"
    script = job.get("script")
    return f"{name} (script {script})" if script else name


def job_findings(jobs_state: dict, grace_s: int) -> list[dict]:
    """One named finding per job that is not running cleanly.

    Two faults, two names, because the fixes are different:

    job-failed  the job ran and did not end ok. Its stamp is fresh, so a
                silence check would never see it: an hourly job that fails on
                every tick looks exactly like a healthy one. This is the
                finding that makes failure visible without waiting for age at
                all. A job with no recorded status is not failed by this
                finding; the silence rule names it `job-silent` when its stamp
                is missing or old.
    job-silent  the job did not run: absent from the scheduler's list,
                disabled, no readable last-run stamp, or older than its limit.
    """
    found: list[dict] = []
    for job in jobs_state.get("jobs") or []:
        label = job_label(job)
        # The de-dupe key names the spec, not the id: a recreate must not read
        # as a new condition and page the owner for a host they just rebuilt.
        key = job.get("key") or job.get("job_id") or job.get("script") or "job"
        cadence = int(job.get("cadence_s") or 0)
        limit = stale_after(cadence, 0.0, grace_s) if cadence else None
        if not job.get("present"):
            found.append({"name": "job-silent",
                          "key": f"job-silent|{key}",
                          "detail": f"{label} is not in the scheduler's job list"})
            continue
        last = job.get("last_run_at") or "never"
        if job.get("enabled") is False:
            found.append({"name": "job-silent",
                          "key": f"job-silent|{key}",
                          "detail": f"{label} is disabled "
                                    f"(enabled=false), last run {last}"})
            continue
        status = job.get("last_status")
        if status is not None and status != "ok":
            age = job.get("last_run_age")
            when = "age unknown" if age is None else f"{age / 60:.0f} min ago"
            found.append({"name": "job-failed",
                          "key": f"job-failed|{key}",
                          "detail": f"{label} ended {status!r}, "
                                    f"last run {when} "
                                    f"(cadence {cadence // 60} min)"})
        age = job.get("last_run_age")
        if age is None:
            found.append({"name": "job-silent",
                          "key": f"job-silent|{key}",
                          "detail": f"{label} has no readable "
                                    f"last-run stamp ({last!r})"})
            continue
        if limit is not None and age > limit:
            found.append({"name": "job-silent",
                          "key": f"job-silent|{key}",
                          "detail": f"{label} last ran "
                                    f"{age / 60:.0f} min ago, status "
                                    f"{job.get('last_status') or 'unknown'} "
                                    f"(cadence {cadence // 60} min, "
                                    f"limit {limit / 60:.0f} min)"})
    problems = jobs_state.get("problems") or []
    if problems and not jobs_state.get("jobs"):
        found.append({"name": "job-silent",
                      "key": "job-silent|no-jobs",
                      "detail": "the scheduler's job state could not be read: "
                                + "; ".join(str(item) for item in problems)})
    return found


# --- the decision -----------------------------------------------------------

def assess(*, now: float, receipt: dict | None, scheduler: dict,
           channel_tests: list[dict], baseline: dict, cadence_s: int,
           ticker_max_s: int = TICKER_MAX_SECONDS,
           channel_max_s: int = CHANNEL_MAX_SECONDS,
           grace_s: int = JOB_GRACE_SECONDS,
           jobs_state: dict | None = None) -> list[dict]:
    """Every named failure this evidence supports, in a fixed order.

    No clock: `now` is an argument. No I/O. The findings are mutually exclusive
    by construction — one unreachable beta is `dead-worker` and nothing else —
    because a findings list that cannot say one thing is a list a person skims.
    `job-failed` and `job-silent` may each repeat: one entry per job, because each
    failed or stopped job is a separate cause with its own fix.

    A finding killed by a planted scenario in `--self-test` is the proof that it
    fires on a field, not prose.
    """
    # Use a list of findings with keys for clock-free de-duplication
    found_list: list[dict] = []

    # 1. the scheduler
    if not scheduler:
        found_list.append({"name": "dead-scheduler",
                          "key": "dead-scheduler",
                          "detail": "no scheduler evidence could be read"})
    else:
        age = scheduler.get("heartbeat_age")
        pid = scheduler.get("pid")
        if pid is None:
            found_list.append({"name": "dead-scheduler",
                              "key": "dead-scheduler",
                              "detail": "scheduler state names no gateway PID"})
        elif scheduler.get("pid_alive") is False:
            found_list.append({"name": "dead-scheduler",
                              "key": "dead-scheduler",
                              "detail": f"gateway PID {pid} is not running"})
        elif age is None:
            found_list.append({"name": "dead-scheduler",
                              "key": "dead-scheduler",
                              "detail": "scheduler heartbeat age is unreadable"})
        elif age > ticker_max_s:
            found_list.append({"name": "dead-scheduler",
                              "key": "dead-scheduler",
                              "detail": f"ticker heartbeat {age:.0f}s old (limit {ticker_max_s}s)"})

    attempted = int((receipt or {}).get("probes_attempted") or 0)
    expected_n = int((receipt or {}).get("probes_expected") or 0)
    canary = (receipt or {}).get("canary") or {}
    complete = bool(receipt) and receipt_is_complete(receipt)
    declined = bool((receipt or {}).get("declined"))

    # 2. the worker / the loop's own silence. Nothing here fires while a dead
    # scheduler already names the cause: one cause gets one name.
    if receipt is None:
        if not any(f["name"] == "dead-scheduler" for f in found_list):
            found_list.append({"name": "dead-worker",
                              "key": "dead-worker|no-receipt",
                              "detail": "no receipt has ever been written"})
    elif not complete:
        found_list.append({"name": "dead-worker",
                          "key": "dead-worker|unfinished",
                          "detail": f"receipt for run {receipt.get('run_at')} never finished"})
    else:
        began = epoch_of(receipt["run_at"])
        assert began is not None, "receipt_is_complete() parsed run_at"
        duration = max(0.0, (epoch_of(receipt["finished_at"]) or 0.0) - began)
        limit = stale_after(cadence_s, duration, grace_s)
        # Check if the loop producer is disabled - if so, don't emit dead-worker for stale receipt
        loop_producer_disabled = False
        if jobs_state:
            for job in jobs_state.get("jobs", []):
                if job.get("key") == LOOP_PRODUCER["key"] and job.get("enabled") is False:
                    loop_producer_disabled = True
                    break
        if now - began > limit:
            # A stale receipt is the worker's fault only when the scheduler is
            # alive to have fired it.
            if not any(f["name"] == "dead-scheduler" for f in found_list):
                if loop_producer_disabled:
                    # job_findings will emit job-silent for the disabled loop producer
                    pass
                else:
                    found_list.append({"name": "dead-worker",
                                      "key": "dead-worker|stale-receipt",
                                      "detail": f"last receipt started {(now - began) / 60:.0f} min ago "
                                      f"(cadence {cadence_s // 60} min, "
                                      f"limit {limit / 60:.0f} min)"})
        elif declined:
            # A tick the ledger's own cadence declined: the probe read next_due,
            # wrote nothing and exited 0. There is no measurement here, only a
            # stamp proving the worker fired, and that is healthy while the
            # ledger still says the next run is owed. Once the boundary has
            # passed by the same grace the staleness rule allows, no later
            # receipt picked the run up and the worker is the one at fault.
            due = epoch_of(receipt.get("next_due") or "")
            if due is None:
                found_list.append({"name": "dead-worker",
                                  "key": "dead-worker|declined-no-next-due",
                                  "detail": "the receipt says the tick declined but names no next_due"})
            elif due + grace_s <= now:
                found_list.append({"name": "dead-worker",
                                  "key": "dead-worker|declined-past-due",
                                  "detail": f"the tick declined a run that was due ({receipt.get('next_due')}) and no later receipt took it"})
        elif expected_n == 0:
            # A detector with no probes has nothing to see with. This is the
            # missing-corpus case, and it must never read as a quiet run.
            found_list.append({"name": "blind-detector",
                              "key": "blind-detector",
                              "detail": f"the corpus holds 0 probes ({receipt.get('corpus_sha256') or 'no hash'})"})
        elif attempted == 0:
            # The job fired, wrote its receipt, and read nothing. That is the
            # loop's silence, not the detector's blindness: there was nothing to
            # classify.
            found_list.append({"name": "dead-worker",
                              "key": "dead-worker|zero-probes",
                              "detail": f"the run attempted 0 of {expected_n} probes (exit {receipt.get('exit_code')})"})
        elif attempted < expected_n:
            # Fewer probes than the corpus holds means the run was cut short —
            # a mid-run outage, a killed process, a broken loop. That is the
            # worker, not the detector; a deliberate `--limit` is not a scheduled
            # run and the tick never passes one.
            found_list.append({"name": "dead-worker",
                              "key": "dead-worker|cut-short",
                              "detail": f"the run attempted {attempted} of {expected_n} probes and stopped"})

    # 3. the detector, read off the canary. Only a finished, fully-attempted run
    # with nothing bigger already named can say what the detector saw: a receipt
    # without `finished_at` is evidence that a run started and nothing more, and
    # a run that read nothing has no responses to judge a canary against.
    if (complete and receipt is not None and attempted == expected_n
            and not any(f["name"] in ("dead-worker", "dead-scheduler") for f in found_list)):
        state = canary.get("state")
        if state == "unreachable":
            # Only add if no dead-worker already (dead-worker|stale-receipt, etc.)
            if not any(f["name"] == "dead-worker" for f in found_list):
                found_list.append({"name": "dead-worker",
                                  "key": "dead-worker|canary-unreachable",
                                  "detail": f"the canaries did not reach {receipt.get('base')}"})
        elif state == "partial":
            # Only add if no dead-worker already
            if not any(f["name"] == "dead-worker" for f in found_list):
                found_list.append({"name": "dead-worker",
                                  "key": "dead-worker|canary-partial",
                                  "detail": f"some canaries did not reach {receipt.get('base')}: " + ", ".join(canary.get("unreachable") or [])})
        elif state == "missing":
            absent = ", ".join(canary.get("missing") or []) or "unknown canary"
            found_list.append({"name": "blind-detector",
                              "key": "blind-detector",
                              "detail": f"a canary response arrived without its expected defect: {absent}"})
        elif state == "retired":
            found_list.append({"name": "canary-retired",
                              "key": "canary-retired",
                              "detail": "the door answered the canary line(s); re-baseline the canary"})

    # 4. the channel
    if not channel_tests:
        found_list.append({"name": "dead-alert-channel",
                          "key": "dead-alert-channel",
                          "detail": "no channel test has ever been recorded"})
    else:
        latest = max(channel_tests, key=lambda r: epoch_of(r.get("at") or "") or 0)
        at = epoch_of(latest.get("at") or "")
        if latest.get("delivered") is False:
            found_list.append({"name": "dead-alert-channel",
                              "key": "dead-alert-channel",
                              "detail": f"the last channel test could not be delivered: "
                              f"{str(latest.get('detail') or '')[:80]}"})
        elif at is None:
            found_list.append({"name": "dead-alert-channel",
                              "key": "dead-alert-channel",
                              "detail": "channel test record has no usable time"})
        elif now - at > channel_max_s:
            found_list.append({"name": "dead-alert-channel",
                              "key": "dead-alert-channel",
                              "detail": f"last channel test {int((now - at) / 86400)} days ago"})

    # 5. suspiciously good health. Only a complete, fully-attempted run whose
    # canary is sighted can be compared to a full-corpus baseline: a partial
    # run's pass rate describes which probes survived, and a run whose canary is
    # missing or retired has a named finding already, which the health rule would
    # only duplicate under a second name.
    if baseline and baseline.get("schema") == BASELINE_SCHEMA:
        if (complete and receipt is not None and expected_n
                and attempted == expected_n
                and canary.get("state") == "present"):
            found_list.extend(suspicious_health(receipt, baseline))
    elif not any(f["name"] in ("dead-worker", "dead-scheduler") for f in found_list):
        # A health check with no baseline is a check that cannot run, and a
        # check that cannot run is blind. Name it instead of passing quietly —
        # but only when nothing bigger is already wrong.
        found_list.append({"name": "blind-detector",
                          "key": "blind-detector",
                          "detail": f"no readable baseline at {baseline.get('_path') or 'the baseline path'}"})

    # 6. the jobs that are not the torture tick. One cause, one name: a dead
    # scheduler has already explained every stale job stamp, so this stays quiet
    # while `dead-scheduler` is named.
    # JOB_SPECS includes torture-tick, so job_findings will handle it.
    # Add findings from job_findings if scheduler is healthy
    if jobs_state is not None and not any(f["name"] == "dead-scheduler" for f in found_list):
        found_list.extend(job_findings(jobs_state, grace_s))
    # Return findings in FINDING_ORDER, preserving order for multiple instances.
    # Several findings can share a name (two jobs silent, two jobs failed); they
    # are all reported, and a stable sort keeps their discovery order inside a name.
    order = {name: index for index, name in enumerate(FINDING_ORDER)}
    result = sorted(found_list, key=lambda f: order.get(f["name"], len(FINDING_ORDER)))
    return result


def suspicious_health(receipt: dict, baseline: dict) -> list[dict]:
    """A run that departs sharply from the baseline, in either direction.

    The baseline is a committed receipt (`receipts/watchdog/baseline.json`), not
    a number in this file: the shape of the corpus is data, and data moves.
    Returns a list of findings with keys for clock-free de-duplication.
    """
    result: list[dict] = []
    expected_n = int(receipt.get("probes_expected") or 0)
    base_n = int(baseline.get("probes_expected") or 0)
    if base_n and expected_n and expected_n != base_n:
        result.append({"name": "suspicious-health",
                       "key": "suspicious-health|corpus-size",
                       "detail": f"the corpus changed size {base_n} -> {expected_n} probes"})
        return result
    outcomes = receipt.get("outcomes") or {}
    base_outcomes = baseline.get("outcomes") or {}
    probes = int(receipt.get("probes_attempted") or 0)
    if probes == 0:
        return result
    answered = outcomes.get("answered", 0)
    base_answered = base_outcomes.get("answered", 0)
    rate = answered / probes
    base_rate = base_answered / base_n if base_n else 0.0
    if rate > base_rate * HEALTH_FACTOR + HEALTH_FLOOR:
        result.append({"name": "suspicious-health",
                       "key": "suspicious-health|rate",
                       "detail": f"answered rate {rate:.0%} against a {base_rate:.0%} baseline "
                       f"({answered}/{probes} vs {base_answered}/{base_n})"})
        return result
    for name, count in outcomes.items():
        if name == "answered":
            # Covered by the rate rule above, with its own threshold. Counting
            # it again here would flag 13/63 as suspicious after the contract
            # says 19/63 is the floor.
            continue
        floor = base_outcomes.get(name, 0)
        if count > max(floor * HEALTH_FACTOR, floor + 5):
            result.append({"name": "suspicious-health",
                           "key": "suspicious-health|outcome",
                           "detail": f"outcome {name!r} moved {floor} -> {count} on "
                           f"{probes} probes, against a {base_n}-probe baseline"})
            break
    if receipt.get("corpus_sha256") and baseline.get("corpus_sha256") \
            and receipt["corpus_sha256"] != baseline["corpus_sha256"]:
        result.append({"name": "suspicious-health",
                       "key": "suspicious-health|corpus-bytes",
                       "detail": "the corpus bytes differ from the baseline"})
    return result


# --- delivery ---------------------------------------------------------------

def send(message: str, target: str = "telegram") -> tuple[int, str]:
    try:
        done = subprocess.run([hermes_bin(), "send", "--to", target, message],
                              capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, f"{type(exc).__name__}: {exc}"
    return done.returncode, (done.stdout or done.stderr or "").strip()[:200]


def alert_message(findings: list[dict], receipt: dict | None) -> str:
    stamp = (receipt or {}).get("run_at") or "never"
    lines = [f"watchdog: {len(findings)} problem(s), last receipt {stamp}"]
    lines += [f"  {item['name']}: {item['detail']}" for item in findings]
    return "\n".join(lines)


def deadman_ping_if_healthy(findings: list[dict], *,
                           timeout: float = DEADMAN_TIMEOUT_SECONDS,
                           opener=None) -> dict:
    """Ping the off-host dead-man endpoint once, and only on a clean run.

    The switch is for silence: a host that dies, or a scheduler whose timer
    stops firing, produces no pings, and the machine off-host notices. A run
    with findings is already reporting, so it does not spend the one ping. An
    unset `WATCHDOG_DEADMAN_URL` is not a failure and is not a ping — the
    watchdog is complete without it. The caller skips the ping on `--dry-run`:
    a look is not an assessment.

    One GET, bounded by `timeout`, and never raised: a dead-man URL that is
    wrong must not take down the watchdog that is supposed to report it. The
    result is for the journal, not a finding — a failed ping is the off-host
    side's alarm, and it will see the silence either way.

    Returns `{"attempted": bool, "ok": bool, "detail": str}`. `attempted` is
    False when the run was not clean, the variable was unset, or the run was a
    dry run; `ok` is False when a ping was attempted and did not land.
    """
    if findings:
        return {"attempted": False, "ok": False,
                "detail": f"{len(findings)} finding(s) named"}
    url = (os.environ.get(DEADMAN_ENV) or "").strip()
    if not url:
        return {"attempted": False, "ok": False,
                "detail": f"{DEADMAN_ENV} is unset; no ping by design"}
    try:
        with (opener or DEADMAN_OPENER).open(url, timeout=timeout) as response:
            response.read(1024)
        return {"attempted": True, "ok": True,
                "detail": f"HTTP {getattr(response, 'status', 'ok')}"}
    except Exception as exc:  # noqa: BLE001 - a ping must never crash the watchdog
        return {"attempted": True, "ok": False,
                "detail": f"ping failed: {type(exc).__name__}: {exc}"}


def job_summary(jobs_state: dict) -> str:
    """One line, per job, of the stamp the observation quoted."""
    parts = []
    for job in jobs_state.get("jobs") or []:
        name = job.get("name") or job.get("key") or "a job"
        if not job.get("present"):
            parts.append(f"{name} absent")
        elif job.get("enabled") is False:
            parts.append(f"{name} paused")
        elif job.get("last_run_age") is None:
            parts.append(f"{name} no stamp")
        else:
            parts.append(f"{name} {job['last_run_age'] / 60:.0f}m")
    return "jobs: " + ", ".join(parts) if parts else ""


def _undelivered(state_dir: Path, message: str, code: int, detail: str,
                 now: float) -> None:
    """A durable record of the alert the channel refused, outside the repo."""
    path = Path(state_dir) / "undelivered.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": iso(datetime.fromtimestamp(now, timezone.utc)),
           "exit_code": code, "detail": detail, "message": message}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")


def alert_key(item: dict) -> str:
    """The de-dupe identity of a finding, independent of the message prose.

    The detail carries live numbers (elapsed minutes, days since a channel test),
    so keying on it would make every tick a fresh signature and the cooldown
    would never match. Findings carry a stable `key` where they are created; the
    name|detail signature is the fallback for a finding that arrives without one.
    """
    return str(item.get("key") or f"{item['name']}|{item['detail']}")


def filter_fresh(state_dir: Path, findings: list[dict], now: float) -> list[dict]:
    """The findings not already delivered inside the cooldown."""
    state = read_json(Path(state_dir) / "state.json") or {}
    sent = state.get("sent") or {}
    fresh = []
    for item in findings:
        signature = alert_key(item)
        when = epoch_of(str(sent.get(signature) or ""))
        if when is not None and now - when < ALERT_COOLDOWN_SECONDS:
            continue
        fresh.append(item)
    return fresh


def mark_sent(state_dir: Path, findings: list[dict], now: float) -> None:
    """Stamp a signature only after the channel accepted the message.

    Stamping before the send would put a failed alert inside the cooldown, and a
    dead channel would then look like six hours of silence.
    """
    path = Path(state_dir) / "state.json"
    state = read_json(path) or {}
    sent = state.get("sent") or {}
    stamp = iso(datetime.fromtimestamp(now, timezone.utc))
    for item in findings:
        sent[alert_key(item)] = stamp
    state["sent"] = dict(sorted(sent.items())[-200:])
    state["last_assess_at"] = stamp
    write_json(path, state)


def channel_test(state_dir: Path, receipt: dict | None, now: float,
                 dry_run: bool = False) -> dict:
    """The weekly proof that the alert path still carries a message."""
    last = (receipt or {}).get("run_at") or "never"
    message = f"watchdog: channel test, last receipt {last}"
    code, detail = (0, "dry-run") if dry_run else send(message)
    record = {
        "at": iso(datetime.fromtimestamp(now, timezone.utc)),
        "delivered": code == 0,
        "exit_code": code,
        "detail": detail,
        "last_receipt_at": last,
        "message": message,
    }
    path = Path(state_dir) / "channel-tests.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    return record


def due_for_channel_test(channel_tests: list[dict], now: float) -> bool:
    """A test is owed weekly, and a *failed* test does not pay the debt."""
    delivered = [r for r in channel_tests if r.get("delivered") is not False]
    if not delivered:
        return True
    at = max((epoch_of(r.get("at") or "") or 0) for r in delivered)
    return now - at > 7 * 86400


# --- the self-test ----------------------------------------------------------

T0 = 1796510580.0  # 2026-12-05T22:43:00Z, the instant every scenario is judged at
CORPUS_SHA = "76177e514d509e961b4d53dee85bd0e4512c2ad2ec869d85b57ff155a45de269"


def _canary(state: str = "present") -> dict:
    def one(name: str, expected: str) -> dict:
        return {"id": name, "canary": True, "state": state,
                "present": state == "present", "expected_defect": expected,
                "observed_defect": expected if state == "present" else None,
                "outcome": "answered" if state == "retired" else "refused",
                "status": 0 if state == "unreachable" else 200}
    return {"state": state, "present": state == "present",
            "canaries": [one("canary-slot-missing",
                             "ask:leveling#slot-missing:level"),
                         one("canary-ambiguous", "ask:multi#ambiguous")],
            "missing": ["canary-slot-missing", "canary-ambiguous"]
            if state == "missing" else [],
            "retired": ["canary-slot-missing", "canary-ambiguous"]
            if state == "retired" else [],
            "unreachable": ["canary-slot-missing", "canary-ambiguous"]
            if state == "unreachable" else []}


def _canary_mixed(states: dict[str, str]) -> dict:
    """A receipt canary block with one state per canary id, for the mixed cases."""
    def one(name: str, state: str) -> dict:
        expected = {"canary-slot-missing": "ask:leveling#slot-missing:level",
                    "canary-ambiguous": "ask:multi#ambiguous"}[name]
        return {"id": name, "canary": True, "state": state,
                "present": state == "present", "expected_defect": expected,
                "observed_defect": expected if state == "present" else None,
                "outcome": "answered" if state == "retired" else "refused",
                "status": 0 if state == "unreachable" else 200}
    records = [one(name, state) for name, state in states.items()]
    values = list(states.values())
    if all(state == "unreachable" for state in values):
        overall = "unreachable"
    elif "missing" in values:
        overall = "missing"
    elif "unreachable" in values:
        overall = "partial"
    elif "retired" in values:
        overall = "retired"
    else:
        overall = "present"
    return {"state": overall, "present": overall == "present",
            "canaries": records,
            "missing": [r["id"] for r in records if r["state"] == "missing"],
            "retired": [r["id"] for r in records if r["state"] == "retired"],
            "unreachable": [r["id"] for r in records
                            if r["state"] == "unreachable"]}


def _receipt(**over) -> dict:
    base = {
        "schema": SCHEMA,
        "run_at": "2026-12-05T22:33:52+00:00",
        "finished_at": "2026-12-05T22:34:09+00:00",
        "probes_attempted": 63,
        "probes_expected": 63,
        "outcomes": {"refused": 58, "answered": 4, "searched": 1},
        "exit_code": 0,
        "corpus_sha256": CORPUS_SHA,
        "base": "http://10.0.1.104:8080",
        "canary": _canary(),
    }
    base.update(over)
    return base


def _scheduler(**over) -> dict:
    base = {"pid": 3924941, "heartbeat_age": 50.0, "pid_alive": True,
            "gateway_running": True, "source": "cron/ticker_heartbeat",
            "cli_detail": ""}
    base.update(over)
    return base


def _channel(now: float = T0, delivered: bool = True) -> list[dict]:
    return [{"at": iso(datetime.fromtimestamp(now - 3600, timezone.utc)),
             "delivered": delivered, "exit_code": 0 if delivered else 1,
             "detail": "" if delivered else "no bot token", "last_receipt_at": ""}]


def _jobs(*, ages: dict | None = None, absent=(), disabled=(),
          statuses: dict | None = None, problems=None) -> dict:
    """The `jobs.json` reduction with every job fresh and ok unless planted."""
    ages = {"ah-snapshot": 300.0, "deploy": 120.0, "census": 300.0,
            "land": 300.0, "queue-watchdog": 300.0, "torture-tick": 300.0} \
        | (ages or {})
    statuses = dict(statuses or {})
    records = []
    for spec in JOB_SPECS:
        key = spec["key"]
        present = key not in absent
        records.append({
            "key": key, "name": spec["name"], "script": spec["script"],
            "cadence_s": spec["cadence_s"], "present": present,
            "matched_by": "script" if present else "",
            "job_id": "",
            "enabled": (key not in disabled) if present else None,
            "last_run_at": (iso(datetime.fromtimestamp(T0 - ages[key],
                                                       timezone.utc))
                            if present else None),
            "last_run_age": ages[key] if present else None,
            "last_status": statuses.get(key, "ok") if present else None,
        })
    return {"source": str(JOBS_FILE), "jobs": records,
            "problems": list(problems or [])}


BASELINE_DOC = {
    "schema": BASELINE_SCHEMA,
    "probes_expected": 63,
    "outcomes": {"refused": 58, "answered": 4, "searched": 1},
    "corpus_sha256": CORPUS_SHA,
}


def self_test(quiet: bool = False) -> int:
    """Plant one silence per failure mode; each must be named, and only it."""
    cadence = 3600
    scenarios = [
        ("healthy", dict(receipt=_receipt(), scheduler=_scheduler(),
                         channel_tests=_channel()), []),
        ("dead-scheduler", dict(receipt=_receipt(),
                                scheduler=_scheduler(heartbeat_age=9000.0),
                                channel_tests=_channel()), ["dead-scheduler"]),
        ("dead-scheduler, no pid", dict(receipt=_receipt(),
                                        scheduler=_scheduler(pid=None),
                                        channel_tests=_channel()),
         ["dead-scheduler"]),
        ("dead-worker, no receipt", dict(receipt=None, scheduler=_scheduler(),
                                         channel_tests=_channel()),
         ["dead-worker"]),
        ("dead-worker, stale receipt", dict(
            receipt=_receipt(run_at="2026-12-05T20:00:00+00:00",
                             finished_at="2026-12-05T20:00:20+00:00"),
            scheduler=_scheduler(), channel_tests=_channel()), ["dead-worker"]),
        ("dead-worker, unfinished receipt", dict(
            receipt=_receipt(finished_at=None), scheduler=_scheduler(),
            channel_tests=_channel()), ["dead-worker"]),
        ("blind-detector, canary missing", dict(
            receipt=_receipt(canary=_canary("missing")),
            scheduler=_scheduler(), channel_tests=_channel()),
         ["blind-detector"]),
        ("dead-worker, run cut short", dict(
            receipt=_receipt(probes_attempted=7,
                             outcomes={"answered": 5, "refused": 2}),
            scheduler=_scheduler(), channel_tests=_channel()),
         ["dead-worker"]),
        ("dead-scheduler with a stale receipt names one cause", dict(
            receipt=_receipt(run_at="2026-12-05T20:00:00+00:00",
                             finished_at="2026-12-05T20:00:20+00:00"),
            scheduler=_scheduler(heartbeat_age=9000.0),
            channel_tests=_channel()), ["dead-scheduler"]),
        ("dead-worker, zero probes", dict(
            receipt=_receipt(probes_attempted=0, outcomes={},
                             canary=_canary("unreachable"), exit_code=1),
            scheduler=_scheduler(), channel_tests=_channel()), ["dead-worker"]),
        # The fourth case: the ledger's cadence declined the tick. It is a
        # heartbeat, not a measurement, and it is healthy only while the next
        # run is still owed.
        ("declined, next run still owed", dict(
            receipt=_receipt(declined=True, probes_attempted=0, outcomes={},
                             run_id=None,
                             next_due="2026-12-06T03:00:00+00:00"),
            scheduler=_scheduler(), channel_tests=_channel()), []),
        ("declined, next_due already passed", dict(
            receipt=_receipt(declined=True, probes_attempted=0, outcomes={},
                             run_id=None,
                             next_due="2026-12-05T22:00:00+00:00"),
            scheduler=_scheduler(), channel_tests=_channel()), ["dead-worker"]),
        ("declined, no next_due named", dict(
            receipt=_receipt(declined=True, probes_attempted=0, outcomes={},
                             run_id=None, next_due=None),
            scheduler=_scheduler(), channel_tests=_channel()), ["dead-worker"]),
        ("dead-worker, one canary unreachable", dict(
            receipt=_receipt(canary=_canary_mixed(
                {"canary-slot-missing": "unreachable",
                 "canary-ambiguous": "present"})),
            scheduler=_scheduler(), channel_tests=_channel()), ["dead-worker"]),
        ("blind-detector, empty corpus", dict(
            receipt=_receipt(probes_attempted=0, probes_expected=0,
                             outcomes={}),
            scheduler=_scheduler(), channel_tests=_channel()),
         ["blind-detector"]),
        ("dead-alert-channel, never tested", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=[]),
         ["dead-alert-channel"]),
        ("dead-alert-channel, delivery failed", dict(
            receipt=_receipt(), scheduler=_scheduler(),
            channel_tests=_channel(delivered=False)), ["dead-alert-channel"]),
        ("canary-retired", dict(
            receipt=_receipt(canary=_canary("retired"),
                             outcomes={"answered": 5, "refused": 57,
                                       "searched": 1}),
            scheduler=_scheduler(), channel_tests=_channel()),
         ["canary-retired"]),
        ("suspicious-health, 63/63", dict(
            receipt=_receipt(outcomes={"answered": 63}), scheduler=_scheduler(),
            channel_tests=_channel()), ["suspicious-health"]),
        ("suspicious-health, corpus moved", dict(
            receipt=_receipt(corpus_sha256="0" * 64), scheduler=_scheduler(),
            channel_tests=_channel()), ["suspicious-health"]),
        ("healthy, every job stamp fresh", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs()), []),
        ("job-silent, the AH snapshot tick stopped", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(ages={"ah-snapshot": 7200.0})), ["job-silent"]),
        ("job-silent, the deploy tick stopped", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(ages={"deploy": 3600.0})), ["job-silent"]),
        ("job-silent, the census stopped", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(ages={"census": 7200.0})), ["job-silent"]),
        # A non-ok status is a finding whether or not the stamp is old: the
        # fresh case is the one the old rule could not see, and the old case
        # shows the status is named alongside the silence, not replaced by it.
        ("job-failed, the AH snapshot ended failed", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(statuses={"ah-snapshot": "failed"})),
         ["job-failed"]),
        ("job-failed, the merge path ended failed", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(statuses={"land": "failed"})), ["job-failed"]),
        ("job-failed and job-silent, one old failed merge tick", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(ages={"land": 7200.0},
                            statuses={"land": "failed"})),
         ["job-failed", "job-silent"]),
        ("job-silent, a job was deleted", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(absent=("census",))), ["job-silent"]),
        ("job-silent, a job was paused", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs(disabled=("deploy",))), ["job-silent"]),
        ("job-silent, the job state is unreadable", dict(
            receipt=_receipt(), scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state={"source": str(JOBS_FILE), "jobs": [],
                        "problems": ["jobs.json is missing"]}),
         ["job-silent"]),
        ("dead-scheduler explains every stale job", dict(
            receipt=_receipt(), scheduler=_scheduler(heartbeat_age=9000.0),
            channel_tests=_channel(),
            jobs_state=_jobs(ages={"ah-snapshot": 7200.0,
                                   "deploy": 3600.0, "census": 7200.0})),
         ["dead-scheduler"]),
        # A stale receipt with the producer enabled names the worker, not the job.
        ("stale receipt with enabled producer names dead-worker", dict(
            receipt=_receipt(run_at="2026-12-05T20:00:00+00:00",
                             finished_at="2026-12-05T20:00:20+00:00"),
            scheduler=_scheduler(), channel_tests=_channel(),
            jobs_state=_jobs()),
         ["dead-worker"]),
        # (b) A producer with enabled:false yields no dead-worker (job-silent instead)
        ("disabled producer yields job-silent, not dead-worker", dict(
            receipt=_receipt(run_at="2026-12-05T20:00:00+00:00",
                             finished_at="2026-12-05T20:00:20+00:00"),
            scheduler=_scheduler(), channel_tests=_channel(),
            # Include the torture tick with enabled=false so dead-worker is suppressed
            jobs_state={"source": str(JOBS_FILE), "jobs": [
                {"key": "torture-tick", "name": "notthott torture tick",
                 "script": "notthott-torture-tick.sh", "cadence_s": 3600,
                 "present": True, "matched_by": "script", "enabled": False,
                 "last_run_at": "2026-12-05T20:00:00+00:00",
                 "last_run_age": 7200.0, "last_status": "ok"},
                {"key": "ah-snapshot", "name": "AH snapshot sync",
                 "script": "wow_ah_sync.py", "cadence_s": 3600,
                 "present": True, "matched_by": "script", "enabled": True,
                 "last_run_at": "2026-12-05T22:00:00+00:00",
                 "last_run_age": 300.0, "last_status": "ok"},
                {"key": "deploy", "name": "notthott deploy",
                 "script": "notthott-deploy.sh", "cadence_s": 900,
                 "present": True, "matched_by": "script", "enabled": True,
                 "last_run_at": "2026-12-05T22:00:00+00:00",
                 "last_run_age": 300.0, "last_status": "ok"},
                {"key": "census", "name": "notthott census",
                 "script": "notthott_census.py", "cadence_s": 3600,
                 "present": True, "matched_by": "script", "enabled": True,
                 "last_run_at": "2026-12-05T22:00:00+00:00",
                 "last_run_age": 300.0, "last_status": "ok"},
                {"key": "land", "name": "notthott land",
                 "script": "notthott-land.sh", "cadence_s": 900,
                 "present": True, "matched_by": "name", "enabled": True,
                 "last_run_at": "2026-12-05T22:00:00+00:00",
                 "last_run_age": 300.0, "last_status": "ok"},
                {"key": "queue-watchdog", "name": "notthott queue watchdog",
                 "script": "notthott-queue-watchdog.sh", "cadence_s": 900,
                 "present": True, "matched_by": "script", "enabled": True,
                 "last_run_at": "2026-12-05T22:00:00+00:00",
                 "last_run_age": 300.0, "last_status": "ok"},
            ], "problems": []}),
         ["job-silent"]),
    ]
    failures = 0
    for name, planted, expected in scenarios:
        found = [f["name"] for f in assess(now=T0, baseline=BASELINE_DOC,
                                           cadence_s=cadence, **planted)]
        ok = found == expected
        failures += 0 if ok else 1
        if not quiet or not ok:
            mark = "PASS" if ok else "FAIL"
            named = ", ".join(found) or "nothing"
            print(f"{mark} {name}: planted -> {named}")
            if not ok:
                print(f"     expected {', '.join(expected) or 'nothing'}")
    # The de-dupe identity is what stops one condition paging every tick. The
    # message text carries the elapsed minutes, so two ticks one cadence apart
    # differ in prose and must still count as one condition. Driven through a
    # real state file: a signature that is never written dedupes nothing.
    import tempfile

    def _tick_counts(ticks, key=None):
        with tempfile.TemporaryDirectory() as tmp:
            counts = []
            for index, tick in enumerate(ticks):
                findings = [dict(finding) for finding in tick]
                if key:
                    for finding in findings:
                        finding["key"] = key
                now = T0 + index * 600.0
                fresh = filter_fresh(Path(tmp), findings, now)
                counts.append(len(fresh))
                if fresh:
                    mark_sent(Path(tmp), fresh, now)
            return counts

    stale_1 = {"name": "dead-worker", "key": "dead-worker|stale-receipt",
               "detail": "last receipt started 659 min ago"}
    stale_2 = {"name": "dead-worker", "key": "dead-worker|stale-receipt",
               "detail": "last receipt started 669 min ago"}
    land = {"name": "job-failed", "key": "job-failed|land",
            "detail": "notthott land ended 'error', last run 13 min ago"}
    cases = [
        ("clock-free de-dupe: one send across two ticks",
         [[stale_1], [stale_2]], None, [1, 0]),
        ("the fallback still de-dupes identical prose",
         [[dict(stale_1, detail="same text")], [dict(stale_1, detail="same text")]],
         None, [1, 0]),
        ("a second condition in the window is not swallowed",
         [[stale_1, land], [stale_2, land]], None, [2, 0]),
        ("a fresh condition still pages inside the window",
         [[stale_1], [stale_2, land]], None, [1, 1]),
    ]
    for name, ticks, key, expected in cases:
        counts = _tick_counts(ticks, key)
        ok = counts == expected
        failures += 0 if ok else 1
        if not quiet or not ok:
            mark = "PASS" if ok else "FAIL"
            print(f"{mark} {name}: fresh per tick {counts}")
            if not ok:
                print(f"     expected {expected}")

    # Every finding that reaches delivery must carry its key, or the clock-free
    # identity silently falls back to prose. Planted here, because a finding
    # added later without a key is exactly how the original bug came back.
    planted = assess(now=T0, baseline=BASELINE_DOC, cadence_s=cadence,
                     receipt=_receipt(run_at="2026-12-05T20:00:00+00:00",
                                      finished_at="2026-12-05T20:00:20+00:00"),
                     scheduler=_scheduler(), channel_tests=_channel(),
                     jobs_state=_jobs(ages={"ah-snapshot": 7200.0}))
    missing = [f["name"] for f in planted if not f.get("key")]
    ok = not missing
    failures += 0 if ok else 1
    if not quiet or not ok:
        mark = "PASS" if ok else "FAIL"
        print(f"{mark} every finding carries a key: {len(planted)} planted"
              + (f", missing {', '.join(missing)}" if missing else ""))

    # The scheduler oracle's precedence, planted: the files decide, and the CLI
    # may only fill a gap. This is the check that pins `hermes cron status`
    # prose out of the decision.
    clock = 1796511000.0
    scheduler_cases = [
        ("ticker wins over a stale CLI line",
         dict(ticker_text="1796510970.000 3924941", gateway_text=None,
              cli_text="  Ticker heartbeat: 900s ago\n  PID: 1"),
         {"heartbeat_age": 30.0, "pid": 3924941,
          "source": "cron/ticker_heartbeat"}),
        ("ticker without a pid takes the gateway's",
         dict(ticker_text="1796510970.000",
              gateway_text='{"pid": 4242}',
              cli_text=None),
         {"heartbeat_age": 30.0, "pid": 4242}),
        ("ticker with a bad timestamp takes the gateway's age",
         dict(ticker_text="not-a-time 3924941",
              gateway_text='{"pid": 3924941, "updated_at": "2026-12-05T22:49:00+00:00"}',
              cli_text=None),
         {"heartbeat_age": 60.0, "pid": 3924941}),
        ("a non-integer pid is not a pid",
         dict(ticker_text="1796510970.000 x99",
              gateway_text='{"pid": 5151, "updated_at": "2026-12-05T22:49:00+00:00"}',
              cli_text=None),
         {"pid": 5151}),
        ("no files: the CLI fills both gaps",
         dict(ticker_text=None, gateway_text=None,
              cli_text="  Gateway is running\n  PID: 6262\n  Ticker heartbeat: 12s ago"),
         {"heartbeat_age": 12.0, "pid": 6262,
          "source": "hermes cron status (gap-fill)"}),
    ]
    for name, planted, expected in scheduler_cases:
        facts = read_scheduler(clock, planted.get("cli_text"),
                               planted.get("ticker_text"),
                               planted.get("gateway_text"))
        ok = all(facts.get(key) == value for key, value in expected.items())
        failures += 0 if ok else 1
        if not quiet or not ok:
            print(f"{'PASS' if ok else 'FAIL'} scheduler: {name}")
            if not ok:
                got = {key: facts.get(key) for key in expected}
                print(f"     expected {expected}, got {got}")
    # The job reader's own precedence, planted: the script decides, the name
    # prefix is the fallback for a wrapper, and the id is never consulted — a
    # re-created job with a new id is still present, and a dead id names
    # nothing. A missing job is an absence rather than a quiet skip.
    job_text = json.dumps({"jobs": [
        {"id": "9f9149c80e41", "script": "wow_ah_sync.py", "enabled": True,
         "name": "AH snapshot sync",
         "last_run_at": "2026-12-05T22:47:00+00:00", "last_status": "ok"},
        {"id": "e4991edbbccf", "script": "notthott_census.py", "enabled": True,
         "name": "notthott census (hourly, live)",
         "last_run_at": "2026-12-05T22:49:00+00:00", "last_status": "ok"},
        {"id": "7c457029f09c", "script": "notthott-land-wrapper.sh", "enabled": True,
         "name": "notthott land (one merge per tick)",
         "last_run_at": "2026-12-05T22:49:00+00:00", "last_status": "ok"},
    ]})
    dead_id_text = json.dumps({"jobs": [
        {"id": "deadbeef0000", "script": "some_other_sync.py", "enabled": True,
         "name": "an unrelated job",
         "last_run_at": "2026-12-05T22:49:00+00:00", "last_status": "ok"},
    ]})
    job_cases = [
        ("the script decides, whatever the id", job_text, {
            "ah-snapshot": {"present": True, "matched_by": "script",
                            "last_run_age": 180.0}}),
        ("a wrapper's script still matches its name prefix", job_text, {
            "land": {"present": True, "matched_by": "name",
                     "job_id": "7c457029f09c"}}),
        ("a re-created job with a new id is present", job_text, {
            "census": {"present": True, "matched_by": "script",
                       "job_id": "e4991edbbccf"}}),
        ("an absent job is named, not skipped", job_text, {
            "deploy": {"present": False, "last_run_age": None}}),
        ("a dead id identifies nothing", dead_id_text, {
            "ah-snapshot": {"present": False}}),
        ("no file is a problem", None, {}),
        ("no JSON is a problem", "{not json", {}),
    ]
    for name, text, expected in job_cases:
        state = read_jobs(clock, text)
        by_key = {row["key"]: row for row in state["jobs"]}
        ok = all(by_key.get(key, {}).get(field) == value
                 for key, fields in expected.items()
                 for field, value in fields.items())
        if text is None or text == "{not json":
            ok = (ok and bool(state["problems"])
                  and not state["jobs"])
        failures += 0 if ok else 1
        if not quiet or not ok:
            print(f"{'PASS' if ok else 'FAIL'} jobs: {name}")
            if not ok:
                print(f"     expected {expected}, got {by_key}")
    # The receipt writer's two invariants, on a real file.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "receipt-20261205T223352Z.json"
        write_json(path, _receipt())
        written = read_json(path)
        ok = written is not None and receipt_is_complete(written) \
            and newest_receipt(Path(tmp)) == written
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} receipt: written, complete, readable back")

    # Crash or decline? Only exit 0 having written nothing is a decline.
    declined_cases = [
        ("exit 0, ledger untouched", dict(
            rc=0, previous_ledger={"next_due": "x"}, before="a", after="a"), True),
        ("exit 0, no ledger to read", dict(
            rc=0, previous_ledger=None, before="", after=""), False),
        ("a crash that wrote nothing", dict(
            rc=1, previous_ledger={"next_due": "x"}, before="a", after="a"), False),
        ("a run that rewrote the ledger", dict(
            rc=0, previous_ledger={"next_due": "x"}, before="a", after="b"), False),
    ]
    for name, planted, expected in declined_cases:
        ok = run_declined(**planted) is expected
        failures += 0 if ok else 1
        if not quiet or not ok:
            print(f"{'PASS' if ok else 'FAIL'} declined: {name}")

    # A declined tick, end to end: a real not-due ledger, the probe's own
    # decline, and the receipt that must say so rather than date the old
    # document to this run. `canary_probe` is the one network call on this path,
    # so it is stood in for; the decline itself is torture_probe.run()'s own.
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        corpus = tmp / "questions.json"
        corpus.write_text(json.dumps([
            {"id": "A01", "question": "what next"},
            {"id": "A02", "question": "where is the auction house"},
        ]), encoding="utf-8")
        ledger = tmp / "ledger.json"
        stale = {
            "schema": probe_mod.SCHEMA,
            "run_at": "2026-12-05T20:00:00+00:00",
            "run_id": "stale-run-id",
            "probes": 63,
            "outcomes": {"answered": 4, "refused": 59},
            "next_due": "2999-01-01T00:00:00+00:00",
        }
        ledger.write_text(json.dumps(stale, indent=1) + "\n", encoding="utf-8")
        before = ledger_fingerprint(ledger)
        receipts = tmp / "receipts"
        tick = argparse.Namespace(base="http://127.0.0.1:9", corpus=str(corpus),
                                  out=str(ledger), receipts=str(receipts),
                                  timeout=1, limit=0)
        standing = globals()["canary_probe"]
        globals()["canary_probe"] = lambda base, timeout: _canary()
        try:
            with redirect_stdout(StringIO()):
                rc = record(tick)
        finally:
            globals()["canary_probe"] = standing
        receipt = read_json(receipts / "last-receipt.json") or {}
        found = [f["name"] for f in assess(
            now=T0, receipt=receipt, scheduler=_scheduler(),
            channel_tests=_channel(), baseline=BASELINE_DOC, cadence_s=3600)]
        ok = (rc == 0 and ledger_fingerprint(ledger) == before
              and receipt.get("declined") is True
              and receipt.get("probes_attempted") == 0
              and receipt.get("outcomes") == {}
              and receipt.get("run_id") is None
              and receipt.get("next_due") == stale["next_due"]
              and receipt.get("note") ==
              "skipped not due: next_due 2999-01-01T00:00:00+00:00"
              and found == [])
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} declined tick: receipt says declined, "
              "old document untouched, no finding")
        if not ok:
            print(f"     rc={rc} declined={receipt.get('declined')} "
                  f"attempted={receipt.get('probes_attempted')} "
                  f"run_id={receipt.get('run_id')!r} "
                  f"next_due={receipt.get('next_due')!r} "
                  f"note={receipt.get('note')!r} findings={found}")

    # The spec canaries: dropping the merge path or the queue watchdog from
    # JOB_SPECS must turn this red, not silently leave a lane unwatched. Each
    # entry is also pinned to a script and a cadence, and to carrying no job id:
    # an id in a spec is the stale identity this module stopped trusting.
    extra_checks = 6    # the two spec canaries and the four ping checks
    expected_specs = (
        ("land", "notthott-land.sh", 900),
        ("queue-watchdog", "notthott-queue-watchdog.sh", 900),
    )
    for spec_key, spec_script, spec_cadence in expected_specs:
        spec = next((item for item in JOB_SPECS if item["key"] == spec_key), None)
        ok = (spec is not None
              and spec.get("script") == spec_script
              and int(spec.get("cadence_s") or 0) == spec_cadence
              and not spec.get("job_id"))
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} spec: {spec_key} is watched by "
              f"script with a cadence and no id")

    # The off-host dead-man ping: a clean run pings once, an unset variable
    # pings never, a finding suppresses it, and a broken opener cannot raise.
    # The opener is a recorder, so no test makes a network call.
    class _PingResponse:
        status = 204

        def read(self, *args):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class _PingOpener:
        def __init__(self):
            self.calls = []

        def open(self, url, timeout=None):
            self.calls.append((url, timeout))
            return _PingResponse()

    class _BrokenOpener:
        def open(self, url, timeout=None):
            raise OSError("no such host")

    original_deadman = os.environ.get(DEADMAN_ENV)

    def _run_with_ping(url, jobs_state):
        """The real `main` assess path with the world planted and the ping
        opener recorded. Returns (exit code, calls, output)."""
        opener = _PingOpener()
        saved = {name: globals()[name] for name in (
            "DEADMAN_OPENER", "utc_now", "gather_scheduler", "read_jobs",
            "newest_receipt", "read_channel_tests", "BOARD_FINDINGS_HOOK")}
        globals()["BOARD_FINDINGS_HOOK"] = lambda now: []
        globals()["DEADMAN_OPENER"] = opener
        globals()["utc_now"] = lambda: datetime.fromtimestamp(T0, timezone.utc)
        globals()["gather_scheduler"] = lambda now: _scheduler()
        globals()["read_jobs"] = lambda now, text, source=None: jobs_state
        globals()["newest_receipt"] = lambda directory: _receipt()
        globals()["read_channel_tests"] = lambda directory: _channel(T0)
        try:
            if url is None:
                os.environ.pop(DEADMAN_ENV, None)
            else:
                os.environ[DEADMAN_ENV] = url
            with tempfile.TemporaryDirectory(prefix="deadman-selftest-") as tmp:
                baseline = Path(tmp) / "baseline.json"
                write_json(baseline, BASELINE_DOC)
                out = StringIO()
                argv = ["--assess", "--receipts", str(Path(tmp) / "receipts"),
                        "--state", str(Path(tmp) / "state"),
                        "--jobs-file", str(Path(tmp) / "jobs.json"),
                        "--baseline", str(baseline)]
                with redirect_stdout(out), redirect_stderr(out):
                    code = main(argv)
            return code, opener.calls, out.getvalue()
        finally:
            for name, value in saved.items():
                globals()[name] = value
            if original_deadman is None:
                os.environ.pop(DEADMAN_ENV, None)
            else:
                os.environ[DEADMAN_ENV] = original_deadman

    clean_jobs = _jobs()
    code, calls, out = _run_with_ping("http://127.0.0.1:9/deadman", clean_jobs)
    ok = (code == 0 and len(calls) == 1
          and calls[0][0] == "http://127.0.0.1:9/deadman"
          and (calls[0][1] or 0) <= DEADMAN_TIMEOUT_SECONDS
          and "watchdog: healthy" in out)
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'} dead-man: a clean run pings once "
          f"({len(calls)} call(s))")

    code, calls, out = _run_with_ping(None, clean_jobs)
    ok = code == 0 and calls == [] and "watchdog: healthy" in out
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'} dead-man: an unset variable pings never")

    ok = deadman_ping_if_healthy(
        [{"name": "job-failed", "detail": "x"}])["attempted"] is False
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'} dead-man: a finding suppresses the ping")

    os.environ[DEADMAN_ENV] = "http://127.0.0.1:9/deadman"
    try:
        result = deadman_ping_if_healthy([], opener=_BrokenOpener())
        ok = (result["attempted"] and not result["ok"]
              and "ping failed" in result["detail"])
    except Exception as exc:  # the ping must never raise
        ok = False
        print(f"     raised {type(exc).__name__}: {exc}")
    finally:
        if original_deadman is None:
            os.environ.pop(DEADMAN_ENV, None)
        else:
            os.environ[DEADMAN_ENV] = original_deadman
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'} dead-man: a broken opener does not raise")

    total = (len(scenarios) + len(scheduler_cases) + len(declined_cases)
             + len(job_cases) + 2 + extra_checks)
    print(f"\n{total - failures}/{total} checks passed")
    return 0 if failures == 0 else 2


# --- replay -----------------------------------------------------------------

def replay(path: Path) -> int:
    """Judge checked-in scenarios, so the decision has an outside witness.

    The expectation is written from the fixture, never dumped from the tool: a
    dump blesses whatever the tool does today and keeps passing through the bug.
    """
    document = read_json(path)
    if not document:
        print(f"cannot read {path}", file=sys.stderr)
        return 2
    cases = document.get("cases") or [document]
    failures = 0
    for case in cases:
        name = case.get("name") or "case"
        found = [f["name"] for f in assess(
            now=float(case["now"]),
            receipt=case.get("receipt"),
            scheduler=case.get("scheduler") or {},
            channel_tests=case.get("channel_tests") or [],
            baseline=case.get("baseline") or {},
            cadence_s=int(case.get("cadence_s") or 3600))]
        expected = list(case.get("expect") or [])
        if found != expected:
            failures += 1
            print(f"FAIL replay {name}: expected {expected or 'nothing'}, "
                  f"got {found or 'nothing'}", file=sys.stderr)
        else:
            print(f"PASS replay {name}: {', '.join(found) or 'healthy'}")
    if failures:
        return 1
    print(f"PASS replay: {len(cases)} case(s) from {path.name}")
    return 0


# --- CLI --------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Watch the loop's silence: name the failure, or say quiet.")
    parser.add_argument("--record", action="store_true",
                        help="run the battery, probe the canary, write the receipt")
    parser.add_argument("--assess", action="store_true",
                        help="judge the newest receipt, the scheduler and the channel (default)")
    parser.add_argument("--channel-test", action="store_true",
                        help="send the weekly channel test through the real path")
    parser.add_argument("--self-test", action="store_true",
                        help="plant one silence per failure mode and require its name")
    parser.add_argument("--check-bindings", action="store_true",
                        help="check BINDINGS and print the header JSON (exit 1 if a read is missing)")
    parser.add_argument("--header", action="store_true",
                        help="print the module's header JSON (source and age)")
    parser.add_argument("--replay", metavar="FILE",
                        help="judge one checked-in scenario and compare the names")
    parser.add_argument("--base", default="http://10.0.1.104:8080")
    parser.add_argument("--out", help="the run document's path (record mode)")
    parser.add_argument("--corpus", default=str(
        ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"))
    parser.add_argument("--receipts", default=str(DEFAULT_RECEIPTS))
    parser.add_argument("--state", default=str(DEFAULT_STATE))
    parser.add_argument("--jobs-file", default=str(JOBS_FILE),
                        help="the scheduler's job bookkeeping (jobs.json)")
    parser.add_argument("--baseline", default=str(BASELINE))
    parser.add_argument("--cadence-seconds", type=int, default=3600)
    parser.add_argument("--ticker-max-seconds", type=int, default=TICKER_MAX_SECONDS)
    parser.add_argument("--channel-max-seconds", type=int, default=CHANNEL_MAX_SECONDS)
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 when any failure is named")
    parser.add_argument("--dry-run", action="store_true",
                        help="evaluate and print, send nothing, record nothing")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now_dt = utc_now()
    now = now_dt.timestamp()

    if args.self_test:
        return self_test()
    if args.header or args.check_bindings:
        document = bindings_document()
        print(json.dumps(document, indent=1, sort_keys=True))
        return 1 if args.check_bindings and document["problems"] else 0
    if args.replay:
        return replay(Path(args.replay))
    if args.record:
        if not args.out:
            print("--record needs --out", file=sys.stderr)
            return 2
        return record(args)

    receipts_dir = Path(args.receipts)
    state_dir = Path(args.state)
    receipt = newest_receipt(receipts_dir)
    scheduler = gather_scheduler(now)
    jobs_state = read_jobs(now, slurp(Path(args.jobs_file)), args.jobs_file)
    tests = read_channel_tests(state_dir)
    baseline = read_json(Path(args.baseline)) or {}
    if isinstance(baseline, dict):
        baseline.setdefault("_path", str(args.baseline))

    if args.channel_test:
        record_row = channel_test(state_dir, receipt, now, dry_run=args.dry_run)
        if args.json:
            print(json.dumps(record_row, indent=1, sort_keys=True))
        else:
            print(("delivered" if record_row["delivered"] else "FAILED")
                  + f": {record_row['message']}")
        return 0 if record_row["delivered"] else 1

    # The weekly test arms itself: no separate timer to forget.
    if not args.dry_run and due_for_channel_test(tests, now):
        channel_test(state_dir, receipt, now)
        tests = read_channel_tests(state_dir)

    findings = assess(now=now, receipt=receipt, scheduler=scheduler,
                      channel_tests=tests, baseline=baseline,
                      cadence_s=args.cadence_seconds,
                      ticker_max_s=args.ticker_max_seconds,
                      channel_max_s=args.channel_max_seconds,
                      jobs_state=jobs_state)
    loop_findings = list(findings)

    # The board's own three lies: an assignee that is not a profile, a card
    # stranded in a queue, a closed card citing work that never reached main.
    # Read-only; a failure to read the board must never take the watchdog down,
    # because the watchdog is what reports a dead board. `BOARD_FINDINGS_HOOK`
    # exists so `--self-test` can plant a clean board instead of inheriting the
    # real one, the same way it plants receipts and jobs.
    if BOARD_FINDINGS_HOOK is not None:
        board_findings = BOARD_FINDINGS_HOOK(now)
    else:
        try:
            try:
                import board_health
            except ImportError:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import board_health
            board_findings = board_health.find(board_health.gather(board_health.BOARD_DB, now))
        except Exception as exc:  # noqa: BLE001 - any failure is a finding, not a crash
            board_findings = [{"name": "board-unreadable", "key": "board-unreadable|exception",
                               "detail": f"the board could not be read ({type(exc).__name__}: {exc})"}]
    findings = findings + board_findings

    # The off-host dead-man switch: a clean run pings once; a run with a
    # finding, an unset variable or --dry-run does not. It can never fail the
    # run or the watchdog, and it never blocks for more than two seconds.
    # The ping is about the loop's own health, so board findings do not suppress
    # it: a stranded card must not look like a dead worker.
    if not args.dry_run:
        ping = deadman_ping_if_healthy(loop_findings)
        if ping["attempted"] and not ping["ok"]:
            print(f"watchdog: dead-man ping did not land ({ping['detail']})",
                  file=sys.stderr)

    delivered = None
    if findings and not args.dry_run:
        fresh = filter_fresh(state_dir, findings, now)
        if fresh:
            message = alert_message(fresh, receipt)
            code, detail = send(message)
            delivered = {"exit_code": code, "detail": detail}
            if code == 0:
                mark_sent(state_dir, fresh, now)
            else:
                # The channel this finding's own name is about. There is one
                # transport on one host, so the last line of defence is the
                # journal (stderr) plus a durable file, and a failing unit that
                # `systemctl --user status` shows. The signature is left
                # unstamped so the next tick retries instead of treating the
                # failure as six hours of quiet.
                _undelivered(state_dir, message, code, detail, now)
                print(f"watchdog: the alert could not be delivered ({detail})",
                      file=sys.stderr)

    document = {
        "header": {
            "source": str(receipts_dir),
            "build": git_build(),
            "generated_at": iso(now_dt),
            "content_checked_at": content_checked_at(
                [ROOT / "testing" / "loop_watchdog.py"], iso(now_dt)),
            "baseline": str(args.baseline),
            "baseline_corpus_sha256": baseline.get("corpus_sha256"),
            "cadence_seconds": args.cadence_seconds,
        },
        "receipt": receipt,
        "scheduler": scheduler,
        "jobs": jobs_state,
        "channel_tests": tests[-3:],
        "findings": findings,
        "delivered": delivered,
        "verdict": "healthy" if not findings else "degraded",
    }
    if args.json:
        print(json.dumps(document, indent=1, sort_keys=True))
    else:
        stamp = (receipt or {}).get("run_at") or "never"
        print(f"watchdog: {document['verdict']} — last receipt {stamp} — "
              f"scheduler pid {scheduler.get('pid')} "
              f"(heartbeat {scheduler.get('heartbeat_age')}s)")
        for item in findings:
            print(f"  {item['name']}: {item['detail']}")
        summary = job_summary(jobs_state)
        if summary:
            print(f"  {summary}")
        if delivered and delivered["exit_code"] != 0:
            print(f"  delivery failed: {delivered['detail']}")
    if args.strict and findings:
        return 1
    if delivered is not None and delivered["exit_code"] != 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
