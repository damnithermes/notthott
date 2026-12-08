#!/usr/bin/env python3
"""loop_export.py — the loop's own record, exported as one committed artefact.

The site serves committed data, so the questions this page answers have to be
settled before a request: what the corpus asked, what the loop answered, and
what work stands behind each defect class. This script reads those three
sources once and writes `wow-site/data/loop.json`; `wow-site/` renders that
file and nothing else, so a page view never queries the board.

What it reads (all read-only, and every read is declared in `BINDINGS`):

  ledger   docs/qa/torture/ledger.json — the corpus, the last run's per-probe
           outcome, and the standing defects with their sightings.
  runs     one `run-<utc>.json` per scheduled run in the torture output dir,
           plus `last-receipt.json`. A run is admitted as a grid column only
           when every probe it carries matches the ledger's probe key *and*
           question hash: 9 of tonight's run files predate the corpus digest,
           and guessing that their corpus was the same is the failure this
           check exists to prevent.
  board    the kanban database, opened `mode=ro`, for two counts and nothing
           else: cards marked done, and attempts spent on them.

What it writes: `wow-site/data/loop.json`, carrying `generated_at`, the sha256
of its own body, and a `sources` block naming what each count came from.

Modes:

    (default)        rebuild the artefact from the host's sources
    --verify         rebuild from the sources and refuse an artefact whose
                     counts or digest disagree (exit 0 pass, 1 mismatch)
    --check-bindings re-run the build with each declared read perturbed and
                     require the output to move — a value frozen into the
                     program passes every other gate and answers wrongly
    --replay FILE    build from the committed fixture and compare the result
                     to a hand-checked expectation
    --header         print the JSON header, no build
    --self-test      plant a hand-edited count (digest kept, then recomputed),
                     a missing source, and require each refusal

Exit codes: 0 pass, 1 a named refusal, 2 usage or a failed self-test.

Standard library only. The clock is read in `main()` and passed into `build`,
so a replay and the self-test are deterministic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LEDGER = ROOT / "docs" / "qa" / "torture" / "ledger.json"
OUT = ROOT / "wow-site" / "data" / "loop.json"
FIXTURE = HERE / "fixtures" / "pulse-loop"
DEFAULT_RUNS = Path.home() / ".hermes" / "cron" / "output" / "torture"
DEFAULT_BOARD = (Path.home() / ".hermes" / "kanban" / "boards" / "notthott"
                 / "kanban.db")

SCHEMA = "notthott-pulse/1"
# The five cell states a grid position can hold. `missing` is a probe the run
# did not report, not a refusal: an absence is never drawn as an answer.
OUTCOMES = ("answered", "refused", "searched", "crashed", "missing")
# The order the ledger's own outcome buckets are drawn in: most useful first.
BUCKETS = ("answered", "refused", "searched", "crashed")

# What the tool reads and what every row carries. The reads are echoed in the
# `--header` so the basis of a count is inspectable; a read declared `varies`
# is proven to reach the output by `--check-bindings`.
BINDINGS = {
    "reads": (
        {"name": "ledger", "kind": "source", "varies": False,
         "detail": "docs/qa/torture/ledger.json (the corpus and its defects)"},
        {"name": "runs", "kind": "source", "varies": True,
         "detail": "run-<utc>.json and last-receipt.json in the torture "
                   "output directory"},
        {"name": "board", "kind": "source", "varies": True,
         "detail": "the kanban database, opened mode=ro"},
    ),
    "writes": {
        "row": ("id", "probe_key", "family", "title", "outcome",
                "answered_runs", "cells", "defect_keys"),
        "run": ("run_at", "run_id", "source", "answered", "refused", "searched",
                "crashed", "digest_recorded"),
        "defect": ("defect_key", "state", "sightings", "probe_keys", "card",
                   "fix", "carded_at", "fixed_at", "verified_at", "track",
                   "off_grid"),
    },
}


class Gap(Exception):
    """A source this tool cannot read, named with the path it looked for."""

    def __init__(self, name, path, detail="missing"):
        super().__init__(f"{name}: {detail} at {path}")
        self.name = name
        self.path = str(path)
        self.detail = detail


# ---------------------------------------------------------------- canonical

def _digest(document):
    """The artefact's own address: sha256 over the body with `sha256` removed.

    Sorted keys and no whitespace, so the digest depends on the values and not
    on how the file happens to be laid out. `--verify` recomputes this from the
    written file, which is what makes a hand-edited count a red run even when
    the count is the only thing edited.
    """
    body = {key: value for key, value in document.items() if key != "sha256"}
    data = json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _repo_path(path):
    """Name a source the way a reader of the checkout names it.

    An absolute path is a fact about one machine: committed, it would describe
    a worktree that is gone by the time anyone reads the artefact.
    """
    path = Path(path).resolve()
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _percent(part, whole):
    if not whole:
        return "0.0%"
    return f"{part / whole * 100:.1f}%"


def _ratio(numerator, denominator):
    if not denominator:
        return "0.00"
    return f"{numerator / denominator:.2f}"


# ---------------------------------------------------------------- reads

def read_ledger(path=None):
    """The committed ledger, or a named gap. No network, no clock."""
    path = Path(path or LEDGER)
    if not path.is_file():
        raise Gap("ledger", path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise Gap("ledger", path, f"not JSON ({error})")
    for key in ("results", "defects", "outcomes", "probes", "corpus"):
        if key not in document:
            raise Gap("ledger", path, f"no {key!r}")
    return document


def _probe_pairs(ledger):
    pairs = set()
    for row in ledger["results"]:
        key = row.get("probe_key")
        if key:
            pairs.add((key, row.get("question_hash")))
    return pairs


def read_runs(runs_dir=None, ledger=None):
    """Every run file that answers this corpus, plus what was refused and why.

    A run is a column when the set of (probe key, question hash) it carries is
    exactly the ledger's. The early files record `corpus` as a bare path, so
    their digest cannot be compared; their question hashes can, and a hash is
    the question's own identity. `digest_recorded` says which proof admitted
    the column, so the page can say so instead of implying all twelve.
    """
    ledger = ledger if ledger is not None else read_ledger()
    directory = Path(runs_dir or DEFAULT_RUNS)
    if not directory.is_dir():
        raise Gap("runs", directory, "no output directory")
    base = _probe_pairs(ledger)
    keys = {key for key, _hash in base}
    ledger_digest = (ledger.get("corpus") or {}).get("sha256")
    runs, refused = [], []
    for path in sorted(directory.glob("run-*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            refused.append({"file": path.name, "why": f"unreadable ({error})"})
            continue
        if not isinstance(document, dict) or "results" not in document:
            # A `-permit` sidecar, or anything that is not a run.
            continue
        pairs = {(row.get("probe_key"), row.get("question_hash"))
                 for row in document["results"] if row.get("probe_key")}
        if pairs != base:
            refused.append({"file": path.name,
                            "why": "a different corpus "
                                   f"({len(pairs)} probe(s) vs {len(base)})"})
            continue
        corpus = document.get("corpus")
        recorded = (isinstance(corpus, dict)
                    and bool(ledger_digest)
                    and corpus.get("sha256") == ledger_digest)
        cells = {}
        for row in document["results"]:
            key = row.get("probe_key")
            if key not in keys:
                continue
            outcome = row.get("outcome")
            cells[key] = outcome if outcome in OUTCOMES else "missing"
        runs.append({"run_at": document.get("run_at") or "",
                     "run_id": document.get("run_id") or "",
                     "source": "run-file",
                     "digest_recorded": recorded,
                     "cells": cells})
    runs.sort(key=lambda run: (run["run_at"], run["run_id"]))
    return runs, refused


def ledger_run(ledger):
    """The ledger's own run, as a column.

    The committed ledger carries the newest run's per-probe outcomes and the
    defect sightings name it by id, so it is a run like any other — leaving it
    off the grid would draw every sighting as off-grid. Its corpus is the one
    the ledger records, so `digest_recorded` is its own reference.
    """
    cells = {}
    for row in ledger["results"]:
        key = row.get("probe_key")
        if not key:
            continue
        outcome = row.get("outcome")
        cells[key] = outcome if outcome in OUTCOMES else "missing"
    return {"run_at": str(ledger.get("run_at") or ""),
            "run_id": str(ledger.get("run_id") or ""),
            "source": "ledger",
            "digest_recorded": True,
            "cells": cells}


def merge_runs(ledger, file_runs):
    """The ledger's run plus every run file it does not already contain."""
    newest = ledger_run(ledger)
    runs = [newest]
    runs += [run for run in file_runs if run["run_id"] != newest["run_id"]]
    runs.sort(key=lambda run: (run["run_at"], run["run_id"]))
    return runs


def read_receipt(runs_dir=None):
    """The newest receipt, trimmed to the fields the page prints.

    Absent is `None`, not a refusal: a fresh checkout has no host output, and
    the page says `no receipt` rather than inventing a run.
    """
    path = Path(runs_dir or DEFAULT_RUNS) / "last-receipt.json"
    if not path.is_file():
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    canary = document.get("canary") or {}
    outcomes = document.get("outcomes") or {}
    return {
        "run_at": document.get("run_at") or "",
        "finished_at": document.get("finished_at") or "",
        "probes_attempted": int(document.get("probes_attempted") or 0),
        "probes_expected": int(document.get("probes_expected") or 0),
        "outcomes": {key: int(outcomes.get(key) or 0) for key in BUCKETS},
        "canary": {"state": str(canary.get("state") or "unknown")},
    }


def read_board(path=None):
    """Two counts and the newest completion, from a read-only connection.

    `attempts` is every task run the board holds, because that is what the
    figure means: a card that finished on its third try cost three. The
    ratio is formatted to two places in the tool, so the page and `--verify`
    cannot disagree about rounding.
    """
    path = Path(path or DEFAULT_BOARD)
    if not path.is_file():
        raise Gap("board", path)
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        done = connection.execute(
            "select count(*) from tasks where status = 'done'").fetchone()[0]
        attempts = connection.execute(
            "select count(*) from task_runs").fetchone()[0]
        newest = connection.execute(
            "select max(completed_at) from tasks where status = 'done'"
        ).fetchone()[0]
    except sqlite3.Error as error:
        raise Gap("board", path, f"unreadable ({error})")
    finally:
        connection.close()
    as_of = ""
    if newest:
        as_of = datetime.fromtimestamp(int(newest), timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z")
    return {"done_cards": int(done), "attempts": int(attempts),
            "attempts_per_card": _ratio(attempts, done), "as_of": as_of}


# ---------------------------------------------------------------- build

def _cells_for(row, runs):
    cells = []
    for run in runs:
        outcome = run["cells"].get(row["probe_key"], "missing")
        cells.append(outcome)
    return cells


def _run_counts(cells):
    counts = {name: 0 for name in OUTCOMES}
    for outcome in cells:
        counts[outcome if outcome in OUTCOMES else "missing"] += 1
    return counts


def _families(rows):
    families = {}
    for row in rows:
        entry = families.setdefault(row["family"], {
            "family": row["family"], "probes": 0, "answered": 0})
        entry["probes"] += 1
        if row["answered_runs"]:
            entry["answered"] += 1
    return sorted(families.values(),
                  key=lambda entry: (-entry["answered"], entry["family"]))


def _transition_at(defect, state):
    for transition in defect.get("transitions") or []:
        if transition.get("to") == state and transition.get("at"):
            return str(transition["at"])
    return None


def _defects(ledger, runs):
    index = {run["run_id"]: position for position, run in enumerate(runs)}
    defects = []
    for defect in ledger.get("defects") or []:
        track, off_grid = [], 0
        for sighting in defect.get("sightings") or []:
            position = index.get(sighting.get("run_id"))
            if position is None:
                off_grid += 1
            elif position not in track:
                track.append(position)
        fix = defect.get("fix") or None
        defects.append({
            "defect_key": str(defect.get("defect_key") or ""),
            "state": str(defect.get("state") or "new"),
            "sightings": len(defect.get("sightings") or []),
            "probe_keys": sorted({str(s.get("probe_key"))
                                  for s in defect.get("sightings") or []
                                  if s.get("probe_key")}),
            "card": defect.get("card") or None,
            "fix": ({"commit": str(fix.get("commit") or ""),
                     "at": str(fix.get("at") or "")} if isinstance(fix, dict)
                    else None),
            "carded_at": _transition_at(defect, "carded"),
            "fixed_at": _transition_at(defect, "fixed"),
            "verified_at": _transition_at(defect, "verified"),
            "track": sorted(track),
            "off_grid": off_grid,
        })
    return sorted(defects, key=lambda row: (-row["sightings"],
                                            row["defect_key"]))


def build(ledger, runs, receipt, board, generated_at, *, refused=(),
          ledger_path=None, runs_count=None):
    """Assemble the artefact. Pure: every input is passed in, clock included."""
    expected = int(ledger.get("probes") or len(ledger["results"]))
    outcomes = ledger.get("outcomes") or {}
    probes = {"expected": expected,
              "attempted": int((receipt or {}).get("probes_attempted")
                               or expected)}
    for key in BUCKETS:
        probes[key] = int(outcomes.get(key) or 0)
    probes["answer_rate"] = _percent(probes["answered"], expected)

    rows = []
    for row in sorted(ledger["results"], key=lambda row: row["probe_key"]):
        cells = _cells_for(row, runs)
        rows.append({
            "id": str(row.get("id") or row["probe_key"]),
            "probe_key": str(row["probe_key"]),
            "family": str(row.get("family") or "unknown"),
            "title": str(row.get("title") or ""),
            "outcome": str(row.get("outcome") or "missing"),
            "answered_runs": sum(1 for cell in cells if cell == "answered"),
            "cells": cells,
            "defect_keys": sorted(str(key) for key in
                                  (row.get("defect_keys") or [])),
        })

    run_columns = []
    for position, run in enumerate(runs):
        counts = _run_counts([run["cells"].get(row["probe_key"], "missing")
                              for row in rows])
        run_columns.append({
            "run_at": run["run_at"],
            "run_id": run["run_id"],
            "source": run.get("source") or "run-file",
            "digest_recorded": bool(run.get("digest_recorded")),
            **{key: counts[key] for key in BUCKETS},
        })

    defects = _defects(ledger, runs)
    document = {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "sources": {
            "ledger": {"path": _repo_path(ledger_path or LEDGER),
                       "sha256": _file_sha256(ledger_path or LEDGER),
                       "run_at": str(ledger.get("run_at") or ""),
                       "run_id": str(ledger.get("run_id") or "")},
            "runs": {
                "count": len(runs),
                "files_seen": int(runs_count if runs_count is not None
                                  else len(runs) + len(refused)),
                "refused": list(refused),
                "digest_recorded": sum(1 for run in runs
                                       if run.get("digest_recorded")),
            },
            "board": dict(board),
            "last_receipt": receipt,
        },
        "probes": probes,
        "runs": run_columns,
        "families": _families(rows),
        "rows": rows,
        "defects": defects,
        "labour": {
            "classes": len(defects),
            "sightings": sum(defect["sightings"] for defect in defects),
            "carded": sum(1 for defect in defects if defect["carded_at"]),
            "fixed": sum(1 for defect in defects if defect["fixed_at"]),
            "verified": sum(1 for defect in defects
                            if defect["verified_at"]),
        },
    }
    document["sha256"] = _digest(document)
    check_writes(document)
    return document


def check_writes(document):
    """Every row, run and defect carries exactly its declared fields.

    A write declaration that drifts from the code is worse than none: the
    header would describe a shape the artefact no longer has.
    """
    groups = (("row", document["rows"]), ("run", document["runs"]),
              ("defect", document["defects"]))
    for name, rows in groups:
        want = set(BINDINGS["writes"][name])
        for row in rows:
            got = set(row)
            if got != want:
                raise ValueError(
                    f"{name} fields drifted: missing {sorted(want - got)}, "
                    f"unexpected {sorted(got - want)}")
    return True


def collect(ledger_path=None, runs_dir=None, board_db=None, generated_at=None,
            board=None):
    """Read all three sources and build the document.

    `board` overrides the table read: `--verify` without a board path replays
    the artefact's own recorded reading, so a checkout with no board still
    checks every count that has a committed source.
    """
    ledger_path = Path(ledger_path or LEDGER)
    ledger = read_ledger(ledger_path)
    file_runs, refused = read_runs(runs_dir, ledger)
    runs = merge_runs(ledger, file_runs)
    receipt = read_receipt(runs_dir)
    if board is None:
        board = read_board(board_db)
    document = build(ledger, runs, receipt, board,
                     generated_at or _now(), refused=refused,
                     ledger_path=ledger_path,
                     runs_count=len(runs) + len(refused))
    return document


def _now():
    return datetime.now(timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")


def _git_build(root=ROOT):
    """Short HEAD of this checkout; `no-git` outside one."""
    try:
        build = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    return build or "no-git"


def _content_checked_at(paths, fallback):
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
        timespec="seconds").replace("+00:00", "Z")


def write(document, path=None):
    path = Path(path or OUT)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path


# ---------------------------------------------------------------- verify

def _summary(document):
    """The counts a reader would quote, as one comparable block.

    `--verify` compares this block against a rebuild and `--replay` compares it
    against a hand-checked expectation, so the two modes cannot disagree about
    what "the counts" means.
    """
    probes = document.get("probes") or {}
    board = (document.get("sources") or {}).get("board") or {}
    labour = document.get("labour") or {}
    rows = document.get("rows") or []
    runs = document.get("runs") or []
    families = document.get("families") or []
    defects = document.get("defects") or []
    return {
        "probes": {"expected": probes.get("expected"),
                   "answered": probes.get("answered"),
                   "refused": probes.get("refused"),
                   "searched": probes.get("searched"),
                   "crashed": probes.get("crashed"),
                   "answer_rate": probes.get("answer_rate")},
        "grid": {"rows": len(rows),
                 "answered_rows": sum(1 for row in rows
                                      if row.get("answered_runs")),
                 "runs": len(runs),
                 "cells": {name: sum(1 for row in rows
                                     for cell in row.get("cells") or []
                                     if cell == name)
                           for name in OUTCOMES},
                 "families": [{"family": entry.get("family"),
                               "probes": entry.get("probes"),
                               "answered": entry.get("answered")}
                              for entry in families]},
        "labour": {"classes": labour.get("classes"),
                   "sightings": labour.get("sightings"),
                   "carded": labour.get("carded"),
                   "fixed": labour.get("fixed"),
                   "verified": labour.get("verified"),
                   "defects": [{"defect_key": defect.get("defect_key"),
                                "sightings": defect.get("sightings"),
                                "state": defect.get("state"),
                                "track": defect.get("track"),
                                "off_grid": defect.get("off_grid"),
                                "probe_keys": defect.get("probe_keys")}
                               for defect in defects]},
        "board": {"done_cards": board.get("done_cards"),
                  "attempts": board.get("attempts"),
                  "attempts_per_card": board.get("attempts_per_card")},
        "last_receipt": document.get("sources", {}).get("last_receipt"),
    }


def _board_findings(board):
    """The board block is a reading, and its own arithmetic must hold.

    `done_cards` and `attempts` are a measurement taken at `as_of`; the ratio
    and the two counts have to agree with each other whatever the board says
    now. A hand edit that moves a count and leaves the ratio is red here, and
    the live half (`--verify --board-db …`) catches a consistent hand edit.
    """
    findings = []
    done = board.get("done_cards")
    attempts = board.get("attempts")
    if not isinstance(done, int) or not isinstance(attempts, int):
        return ["board: done_cards and attempts must both be counts"]
    if board.get("attempts_per_card") != _ratio(attempts, done):
        findings.append(
            f"board: {attempts} attempts over {done} cards is "
            f"{_ratio(attempts, done)}, the artefact says "
            f"{board.get('attempts_per_card')!r}")
    if done and not board.get("as_of"):
        findings.append("board: a reading with no as_of cannot be aged")
    return findings


def verify(path=None, *, ledger_path=None, runs_dir=None, board_db=None):
    """Rebuild from the sources; refuse a stale digest or a moved count.

    Two checks, because one hand edit can be repaired by another: the body's
    digest must match its own values, and the counts must match the sources.
    The board is a reading with its own `as_of`, so it is compared to the live
    table only when `--board-db` is passed; without it the block is held to its
    own arithmetic, which is what keeps this command usable in a checkout that
    has no board.
    """
    path = Path(path or OUT)
    if not path.is_file():
        raise Gap("artefact", path)
    try:
        committed = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        return [f"artefact {path.name} is not JSON ({error})"]
    findings = []
    if committed.get("schema") != SCHEMA:
        findings.append(f"artefact schema is {committed.get('schema')!r}, "
                        f"want {SCHEMA!r}")
    if committed.get("sha256") != _digest(committed):
        findings.append("the artefact's sha256 does not match its own body; "
                        "a value was edited after generation")
    recorded = (committed.get("sources") or {}).get("board") or {}
    findings += _board_findings(recorded)
    fresh = collect(ledger_path, runs_dir,
                    board_db if board_db else None,
                    generated_at=committed.get("generated_at"),
                    board=None if board_db else recorded)
    old, new = _summary(committed), _summary(fresh)
    for group in sorted(new):
        if old.get(group) != new.get(group):
            findings.append(f"{group}: artefact says "
                            f"{json.dumps(old.get(group), sort_keys=True)}, "
                            f"the sources say "
                            f"{json.dumps(new.get(group), sort_keys=True)}")
    return findings


# ---------------------------------------------------------------- bindings

def _perturb_ledger(source, target):
    document = json.loads(Path(source).read_text(encoding="utf-8"))
    first = document["results"][0]
    first["outcome"] = ("refused" if first.get("outcome") != "refused"
                        else "answered")
    target.write_text(json.dumps(document), encoding="utf-8")


def _perturb_runs(source, target):
    shutil.copytree(source, target)
    run_files = sorted(Path(target).glob("run-*.json"))
    if not run_files:
        raise Gap("runs", target, "no run file to perturb")
    run_files[0].unlink()


def _perturb_board(source, target):
    shutil.copyfile(source, target)
    connection = sqlite3.connect(target)
    try:
        connection.execute(
            "insert into task_runs (task_id, status, started_at) "
            "values ('perturb', 'done', 0)")
        connection.commit()
    finally:
        connection.close()


def check_bindings(*, ledger_path=None, runs_dir=None, board_db=None):
    """Prove each declared varying read reaches the output.

    For each read, build once, perturb that source in a temp copy, build again
    and require the summary to move. A read frozen into the program answers
    every instance wrongly while passing `--self-test` and `--replay`, which is
    the failure this check exists for.
    """
    ledger_path = Path(ledger_path or LEDGER)
    runs_dir = Path(runs_dir or DEFAULT_RUNS)
    board_db = Path(board_db or DEFAULT_BOARD)
    base = _summary(collect(ledger_path, runs_dir, board_db, generated_at="t"))
    findings = []
    with tempfile.TemporaryDirectory(prefix="loop-bindings-") as tmp:
        tmp = Path(tmp)
        cases = []
        ledger_copy = tmp / "ledger.json"
        _perturb_ledger(ledger_path, ledger_copy)
        cases.append(("ledger", dict(ledger_path=ledger_copy,
                                     runs_dir=runs_dir, board_db=board_db)))
        runs_copy = tmp / "runs"
        _perturb_runs(runs_dir, runs_copy)
        cases.append(("runs", dict(ledger_path=ledger_path,
                                   runs_dir=runs_copy, board_db=board_db)))
        board_copy = tmp / "board.db"
        _perturb_board(board_db, board_copy)
        cases.append(("board", dict(ledger_path=ledger_path,
                                    runs_dir=runs_dir, board_db=board_copy)))
        for name, kwargs in cases:
            moved = _summary(collect(**kwargs, generated_at="t"))
            if moved == base:
                findings.append(
                    f"{name}: perturbing the source changed nothing in the "
                    f"output, so the read is not bound to it")
    return findings


# ---------------------------------------------------------------- replay

def replay(expectation, *, ledger_path=None, runs_dir=None, board_db=None):
    """Build from the committed fixture and compare to a hand-checked expectation.

    The fixture is the default, not a courtesy: a replay that silently read the
    host's live sources would compare tonight's loop to a frozen expectation and
    fail for the wrong reason — the one thing a replay must never do.
    """
    ledger_path = Path(ledger_path or FIXTURE / "ledger.json")
    runs_dir = Path(runs_dir or FIXTURE / "runs")
    board_db = Path(board_db or FIXTURE / "board.db")
    expected = json.loads(Path(expectation).read_text(encoding="utf-8"))
    document = collect(ledger_path, runs_dir, board_db,
                       generated_at=expected.get("generated_at"))
    got = _summary(document)
    want = expected.get("summary")
    if got != want:
        return [f"replay: rows differ — got {json.dumps(got, sort_keys=True)}, "
                f"want {json.dumps(want, sort_keys=True)}"]
    if expected.get("sha256") and expected["sha256"] != document["sha256"]:
        return [f"replay: digest {document['sha256'][:12]}… != frozen "
                f"{expected['sha256'][:12]}…"]
    return []


# ---------------------------------------------------------------- self-test

def self_test():
    """Plant the three refusals a page over a committed artefact must make."""
    for path in (FIXTURE / "ledger.json", FIXTURE / "board.db",
                 FIXTURE / "runs"):
        if not Path(path).exists():
            print(f"self-test: fixture missing at {path}", file=sys.stderr)
            return 2
    checks, failures = 0, 0

    def expect(label, findings, *needles):
        nonlocal checks, failures
        checks += 1
        text = " | ".join(findings)
        missing = [needle for needle in needles if needle not in text]
        if findings and not missing:
            print(f"ok {checks}: {label}")
            return
        failures += 1
        print(f"FAIL {checks}: {label} — got {text or 'no finding'}",
              file=sys.stderr)

    def expect_clean(label, findings):
        nonlocal checks, failures
        checks += 1
        if not findings:
            print(f"ok {checks}: {label}")
            return
        failures += 1
        print(f"FAIL {checks}: {label} — got {' | '.join(findings)}",
              file=sys.stderr)

    runs = FIXTURE / "runs"
    with tempfile.TemporaryDirectory(prefix="loop-export-selftest-") as tmp:
        tmp = Path(tmp)
        clean = tmp / "loop.json"
        document = collect(FIXTURE / "ledger.json", runs, FIXTURE / "board.db",
                           generated_at="2026-12-06T00:00:00Z")
        write(document, clean)
        expect_clean("a clean artefact verifies",
                     verify(clean, ledger_path=FIXTURE / "ledger.json",
                            runs_dir=runs, board_db=FIXTURE / "board.db"))

        edited = json.loads(clean.read_text(encoding="utf-8"))
        edited["probes"]["answered"] += 1
        write(edited, clean)
        expect("a count edited after generation is caught by the digest",
               verify(clean, ledger_path=FIXTURE / "ledger.json", runs_dir=runs,
                      board_db=FIXTURE / "board.db"), "sha256")

        edited["sha256"] = _digest(edited)
        write(edited, clean)
        expect("a count edited and re-digested still disagrees with its sources",
               verify(clean, ledger_path=FIXTURE / "ledger.json", runs_dir=runs,
                      board_db=FIXTURE / "board.db"), "probes")

        # A board count moved with the digest repaired and no table to compare
        # against: the ratio no longer adds up from the artefact's own numbers.
        board_edit = collect(FIXTURE / "ledger.json", runs, FIXTURE / "board.db",
                             generated_at="2026-12-06T00:00:00Z")
        board_edit["sources"]["board"]["done_cards"] += 1
        board_edit["sha256"] = _digest(board_edit)
        write(board_edit, clean)
        expect("a board reading whose ratio no longer adds up is caught",
               verify(clean, ledger_path=FIXTURE / "ledger.json",
                      runs_dir=runs), "board")

        bindings = check_bindings(ledger_path=FIXTURE / "ledger.json",
                                  runs_dir=runs, board_db=FIXTURE / "board.db")
        expect_clean("every declared varying read moves the output", bindings)

        try:
            verify(clean, ledger_path=FIXTURE / "ledger.json",
                   runs_dir=tmp / "no-runs", board_db=FIXTURE / "board.db")
        except Gap as gap:
            expect("a missing source is a named gap", [str(gap)], "runs")
        else:
            expect("a missing source is a named gap", [], "runs")

    if failures:
        print(f"FAIL self-test: {failures} of {checks} check(s) failed",
              file=sys.stderr)
        return 1
    print(f"PASS self-test: {checks} checks, every planted defect named")
    return 0


# ---------------------------------------------------------------- header

def header():
    generated_at = _now()
    return {
        "tool": "testing/loop_export.py",
        "schema": SCHEMA,
        "source": "docs/qa/torture/ledger.json, the torture run files, and the "
                  "kanban board (read-only)",
        "build": _git_build(),
        "generated_at": generated_at,
        "content_checked_at": _content_checked_at(
            [ROOT / "testing" / "loop_export.py"], generated_at),
        "reads": [dict(read) for read in BINDINGS["reads"]],
        "writes": {name: list(fields)
                   for name, fields in BINDINGS["writes"].items()},
        "outcomes": list(OUTCOMES),
        "artefact": str(OUT.relative_to(ROOT)),
    }


# ---------------------------------------------------------------- main

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", help="the committed torture ledger")
    parser.add_argument("--runs-dir", help="the torture output directory")
    parser.add_argument("--board-db", help="the kanban database (opened ro)")
    parser.add_argument("--out", default=str(OUT), help="artefact path")
    parser.add_argument("--verify", nargs="?", const=str(OUT), metavar="FILE",
                        help="rebuild and compare (exit 1 on a finding)")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--replay", metavar="FILE")
    parser.add_argument("--header", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.header:
        print(json.dumps(header(), indent=1, sort_keys=True))
        return 0
    if args.self_test:
        return self_test()
    sources = dict(ledger_path=args.ledger, runs_dir=args.runs_dir,
                   board_db=args.board_db)
    try:
        if args.check_bindings:
            findings = check_bindings(**sources)
            for finding in findings:
                print(f"FAIL {finding}", file=sys.stderr)
            if findings:
                return 1
            print("PASS bindings — every varying read reaches the artefact")
            return 0
        if args.replay:
            findings = replay(args.replay, **sources)
            for finding in findings:
                print(f"FAIL {finding}", file=sys.stderr)
            if findings:
                return 1
            print("PASS replay — the artefact's counts are the frozen ones")
            return 0
        if args.verify:
            findings = verify(args.verify, **sources)
            for finding in findings:
                print(f"FAIL {finding}", file=sys.stderr)
            if findings:
                return 1
            document = json.loads(Path(args.verify).read_text(encoding="utf-8"))
            probes = document["probes"]
            print(f"PASS verify — {probes['expected']} probes, "
                  f"{probes['answered']} answered ({probes['answer_rate']}), "
                  f"{document['labour']['classes']} defect class(es) over "
                  f"{document['labour']['sightings']} sightings, "
                  f"{document['sources']['board']['done_cards']} done cards "
                  f"over {document['sources']['board']['attempts']} attempts; "
                  f"sha256 {document['sha256'][:12]}…")
            return 0
        document = collect(**sources, generated_at=_now())
        path = write(document, args.out)
    except Gap as gap:
        print(f"FAIL {gap} — nothing was written", file=sys.stderr)
        return 2
    probes = document["probes"]
    print(f"wrote {path} — {probes['expected']} probes, "
          f"{probes['answered']} answered ({probes['answer_rate']}), "
          f"{len(document['runs'])} run column(s), "
          f"{document['labour']['classes']} defect class(es); "
          f"sha256 {document['sha256'][:12]}…")
    return 0


if __name__ == "__main__":
    sys.exit(main())
