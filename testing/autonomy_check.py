#!/usr/bin/env python3
"""autonomy_check.py — the loop's own gate: iterations, four conditions, staging.

The autonomy loop is a chain of cards. Each iteration tries to make one
*cron-initiated* cycle close itself — detect, fix, merge under a permit, verify
on a later scheduled run — with nobody touching it. The loop stops for good on
the first cycle that passes all four stopping conditions, and is declared
blocked for the owner when an iteration would repeat a `(blocker, change)` pair
or when the cap of four is reached.

`docs/qa/autonomy/ITERATIONS.md` holds the chain. This script is what makes the
chain a gate instead of a diary:

    --iterations            parse the chain, require proved/blocker/change per
                            iteration, refuse a duplicate pair, refuse > 4
    --conditions [--class]  answer each of the four stopping conditions with a
                            command, against the ledger, the permits, the merge
                            receipts, the cron run files and the board database
    --stage PROPOSAL        validate one iteration proposal; print the successor
                            card body, or the refusal and halt document that the
                            actor must post and block with
    --agy-prompt            the payload `agy -p --mode plan` gets once all four
                            conditions pass: ledger rows, permit, merge receipt,
                            cron run ids
    --confirm --ruling F    write CONFIRMED.md only when the four conditions pass
                            and agy's ruling says `verdict: confirm`
    --self-test             plant one defect per rule and require its refusal

Two rules this file exists to hold:

* **`proved:` is a command output, not a claim.** A proved block must carry at
  least one `$ <command>` line, its output, and one `[exit N]` line per command.
  A sentence with no command is refused.
* **A repeated `(blocker, change)` pair is a design failure, not a cadence
  problem.** Repeating it blocks the card for the owner with the chain attached;
  the loop never spends a fourth iteration re-running the same experiment.

The four conditions are frozen in `ITERATIONS.md` between
`<!-- autonomy:conditions -->` markers and compared byte for byte against
`FOUR_CONDITIONS` below, so a successor card that edits the stopping conditions
turns this gate red. Only the owner may change them (by changing both the doc
and this constant in one commit, which is a review event, not a worker edit).

Standard library only. Read-only against the ledger, permits, receipts, cron
runs and the board database; the only write is `--confirm`'s CONFIRMED.md,
which refuses unless every condition is proven. Exit 0 pass, 1 refusal or
findings, 2 usage or a failed self-test.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTONOMY = ROOT / "docs" / "qa" / "autonomy"
ITERATIONS = AUTONOMY / "ITERATIONS.md"
CONFIRMED = AUTONOMY / "CONFIRMED.md"
PERMITS = AUTONOMY / "permits"
RECEIPTS = AUTONOMY / "receipts"
LEDGER = ROOT / "docs" / "qa" / "torture" / "ledger.json"
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
MERGE_PR = ROOT / "testing" / "merge_pr.py"
MAX_ITERATIONS = 4
SCHEMA = "autonomy-iteration/1"

CONDITIONS_OPEN = "<!-- autonomy:conditions -->"
CONDITIONS_CLOSE = "<!-- /autonomy:conditions -->"
# The frozen stopping conditions, verbatim from the card that created this loop,
# one line each. `--iterations` compares the block in ITERATIONS.md against this
# string after stripping surrounding blank lines; any edit is a finding named
# `conditions-edited`.
FOUR_CONDITIONS = """\
1. (1) a defect appears in the ledger with a `defect_key` and a sighting, machine-written
2. (2) a permit `docs/qa/autonomy/permits/<class>.json` with `auto_merge: true`, the fixer ran, `merge_pr.py` merged on green checks, and the commit is on `main`
3. (3) a later scheduled run passes every live probe for that defect and the ledger shows `verified`, not `fixed` by absence
4. (4) zero human touches — no comment, card handoff, or "look at this" message — between (1) and (3)"""

# Who writes to the board without being a human. A comment from any other author
# inside the cycle window is a human touch, and so is any `unblocked` event:
# lifting a gate means somebody read the card.
MACHINE_AUTHORS = ("default", "system", "hermes", "worker", "kanban")
HUMAN_TOUCH_EVENTS = ("unblocked", "owner_edited")

EVIDENCE_LINE = re.compile(
    r"merge_pr:\s*pr=#\d+\s+head=[0-9a-f]{7,40}\s+merge=[0-9a-f]{7,40}\s+checks=\S.*")
EXIT_LINE = re.compile(r"^\[exit\s+(-?\d+)\]$")
TEMPLATE_FIELDS = ("Lane", "Base", "Owns", "Existing capability", "Gates",
                   "Evidence")
FENCE = "```iteration"


# --- small shared helpers ---------------------------------------------------

def read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def norm(value: str) -> str:
    """Case- and whitespace-insensitive form, for pair equality only."""
    return " ".join((value or "").split()).strip().lower()


def stamp(value: str) -> float | None:
    """ISO-8601 to epoch seconds, or None when it is not a readable stamp."""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def epoch(value: str) -> int:
    """A fixture stamp this file itself wrote, so a bad one is a bug, not data."""
    got = stamp(value)
    if got is None:
        raise ValueError(f"not a stamp: {value!r}")
    return int(got)


# --- the iteration chain ----------------------------------------------------

@dataclass
class Iteration:
    index: int
    card: str = ""
    at: str = ""
    proved: list[str] = field(default_factory=list)
    blocker: str = ""
    change: str = ""
    owns: str = ""


def _parse_block(block: list[str], index: int, findings: list[str]) -> Iteration:
    item = Iteration(index=index)
    key = None
    for raw in block:
        line = raw.rstrip()
        match = re.match(r"^(card|at|proved|blocker|change|owns):(.*)$", line)
        if match:
            key, rest = match.group(1), match.group(2).strip()
            if key == "proved":
                item.proved = [rest] if rest else []
            elif key in ("card", "at", "blocker", "change", "owns"):
                setattr(item, key, rest)
            continue
        if key == "proved":
            item.proved.append(line)
        elif key in ("blocker", "change") and line.strip():
            findings.append(
                f"iteration {index}: {key} continues on a second line; it must "
                f"be the one thing, on one line")
    if not item.card:
        findings.append(f"iteration {index}: no card: line")
    if not item.at:
        findings.append(f"iteration {index}: no at: stamp")
    return item


def parse_chain(text: str) -> tuple[list[Iteration], list[str]]:
    findings: list[str] = []
    items: list[Iteration] = []
    lines = (text or "").splitlines()
    blocks: list[list[str]] = []
    i = 0
    while i < len(lines):
        if lines[i].strip() == FENCE:
            block: list[str] = []
            i += 1
            while i < len(lines) and lines[i].strip() != "```":
                block.append(lines[i])
                i += 1
            if i >= len(lines):
                findings.append("an ```iteration block is never closed")
                break
            blocks.append(block)
        i += 1
    for number, block in enumerate(blocks, 1):
        items.append(_parse_block(block, number, findings))
    if not blocks and not findings:
        findings.append("no ```iteration block: the chain has no iterations")
    return items, findings


def proved_findings(item: Iteration) -> list[str]:
    out: list[str] = []
    commands = [line[2:].strip() for line in item.proved
                if line.strip().startswith("$ ")]
    exits = [line.strip() for line in item.proved
             if line.strip().startswith("[exit")]
    outputs = [line.strip() for line in item.proved
               if line.strip() and not line.strip().startswith(("$ ", "[exit"))]
    if not commands:
        out.append(f"iteration {item.index}: proved carries no `$ command` line")
    if not outputs:
        out.append(f"iteration {item.index}: proved carries no output, so it is "
                   f"a claim")
    if len(exits) != len(commands):
        out.append(f"iteration {item.index}: proved has {len(commands)} "
                   f"command(s) but {len(exits)} `[exit N]` line(s)")
    for line in exits:
        if not EXIT_LINE.match(line):
            out.append(f"iteration {item.index}: {line!r} is not `[exit N]`")
    if not item.blocker.strip():
        out.append(f"iteration {item.index}: no blocker:")
    if not item.change.strip():
        out.append(f"iteration {item.index}: no change:")
    for name in ("blocker", "change"):
        value = getattr(item, name)
        if len(value) > 400:
            out.append(f"iteration {item.index}: {name} is longer than 400 "
                       f"characters; name the single thing")
    return out


def pair_findings(items: list[Iteration]) -> list[str]:
    out: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    for item in items:
        key = (norm(item.blocker), norm(item.change))
        if key in seen:
            out.append(
                f"iteration {item.index} repeats iteration {seen[key]}'s "
                f"(blocker, change) pair: {item.blocker!r} / {item.change!r}")
        else:
            seen[key] = item.index
    return out


def cap_findings(items: list[Iteration]) -> list[str]:
    if len(items) > MAX_ITERATIONS:
        return [f"{len(items)} iterations recorded; the cap is "
                f"{MAX_ITERATIONS}. The loop halted at iteration "
                f"{MAX_ITERATIONS}."]
    return []


def conditions_block(text: str) -> str | None:
    if CONDITIONS_OPEN not in (text or "") or CONDITIONS_CLOSE not in (text or ""):
        return None
    body = text.split(CONDITIONS_OPEN, 1)[1].split(CONDITIONS_CLOSE, 1)[0]
    return "\n".join(body.strip("\n").splitlines())


def chain_report(root: Path) -> dict:
    """Everything `--iterations` and `--stage` need, in one read."""
    text = read(root / ITERATIONS.relative_to(ROOT))
    if text is None:
        return {"findings": [f"no {ITERATIONS.name}; the chain does not exist"],
                "items": [], "conditions": False}
    items, findings = parse_chain(text)
    for item in items:
        findings.extend(proved_findings(item))
    findings.extend(pair_findings(items))
    findings.extend(cap_findings(items))
    block = conditions_block(text)
    if block is None:
        findings.append("the frozen conditions block is missing its markers")
    elif block != FOUR_CONDITIONS:
        findings.append(
            "conditions-edited: the frozen four conditions no longer match "
            "testing/autonomy_check.py's FOUR_CONDITIONS; only the owner may "
            "change them")
    return {"findings": findings, "items": items, "conditions": block == FOUR_CONDITIONS,
            "text": text}


def render_chain(items: list[Iteration]) -> str:
    if not items:
        return "(no iterations)"
    rows = []
    for item in items:
        rows.append(f"  {item.index}. {item.card}  "
                    f"blocker: {item.blocker[:90]}")
        rows.append(f"     change: {item.change[:90]}")
    return "\n".join(rows)


def furthest_point(items: list[Iteration]) -> str:
    if not items:
        return "nothing — no iteration ran"
    last = items[-1]
    first = next((line.strip() for line in last.proved if line.strip()), "")
    return f"iteration {last.index} ({last.card}), last proved line: {first[:120]}"


def repeated_blocker(items: list[Iteration]) -> tuple[str, int] | None:
    counts: dict[str, tuple[str, int]] = {}
    for item in items:
        key = norm(item.blocker)
        original, count = counts.get(key, (item.blocker, 0))
        counts[key] = (original, count + 1)
    top = max(counts.values(), key=lambda pair: pair[1], default=None)
    if top is None or top[1] < 2:
        return None
    return top


# --- staging ----------------------------------------------------------------

DEFAULT_OWNS = ("testing/autonomy_check.py, docs/qa/autonomy/ITERATIONS.md, "
                "docs/qa/autonomy/receipts")


def card_body(items: list[Iteration], proposal: Iteration, base: str) -> str:
    proved = "\n".join(proposal.proved).rstrip()
    successor = len(items) + 1
    owns = proposal.owns or DEFAULT_OWNS
    return f"""proved:
{proved}
blocker: {proposal.blocker}
change: {proposal.change}

**The autonomy loop, iteration {successor} of {MAX_ITERATIONS} — successor to {items[-1].card if items else "the loop's first card"}**

Lane: implementation
Base: origin/main @ {base}
Owns: {owns}
Existing capability: `testing/torture_probe.py` (the defect ledger and its sightings), `testing/autonomy_permit.py` (detector, fixer, rate and revert plan for an enrolled class), `testing/merge_pr.py` (the only merge path), the hourly no-agent `notthott torture tick` cron, and `docs/qa/autonomy/CLOSED-LOOP.md` (the permit partition).
Gates: `python3 testing/autonomy_check.py --self-test`; `python3 testing/autonomy_check.py --iterations`; `python3 testing/autonomy_permit.py --self-test`; `python3 testing/torture_probe.py --self-test`; `python3 testing/merge_pr.py --self-test`; `python3 testing/docs_gate.py`; `python3 testing/portability.py`; `python3 testing/changelog.py --check`.
Evidence: the four conditions answered by `python3 testing/autonomy_check.py --conditions`; one recorded iteration block appended to `docs/qa/autonomy/ITERATIONS.md` (proved / blocker / change); `CONFIRMED.md` only if all four pass and `agy -p --mode plan` rules `verdict: confirm`.

**The blocking thing, and the one thing this iteration changes.** This card exists
because iteration {successor - 1 if successor > 1 else 1} could not close the cycle. Read
`docs/qa/autonomy/ITERATIONS.md` first: it holds the chain and the frozen four
conditions. Do the `change:` above — not a re-run of the same experiment. When it
is done, append this iteration's record (a command output for `proved:`, the one
thing that stopped the cycle for `blocker:`, and what this card did differently
for `change:`), run the gates, then either stage the next iteration with
`python3 testing/autonomy_check.py --stage <proposal file>` or, if all four
conditions pass, hand the bundle to agy and `--confirm`. If the gate refuses a
repeated pair or the cap, post the refusal and block this card for the owner. Do
not edit the frozen conditions block; do not change the cron cadence or the
`notthott torture tick` schedule.
"""


def refusal_document(reason: str, items: list[Iteration],
                     halt: bool = False) -> str:
    lines = [f"REFUSED to stage a successor: {reason}", "",
             "The chain, as it stands:", "", "```",
             render_chain(items), "```", ""]
    if halt:
        repeated = repeated_blocker(items)
        lines += [f"Furthest point reached: {furthest_point(items)}", ""]
        if repeated:
            lines += [f"The blocker that repeated ({repeated[1]} times): "
                      f"{repeated[0]}", ""]
        else:
            lines += ["The blocker that repeated: none — the four iterations "
                      "failed four different ways, which is its own finding.", ""]
        lines += ["Post this document as a comment and block the card for the "
                  "owner. The loop is over; do not stage another.", ""]
    else:
        lines += ["Post this document as a comment and block the card for the "
                  "owner with it attached. A repeated (blocker, change) pair "
                  "means the design is wrong, not the cadence.", ""]
    return "\n".join(lines)


def stage(proposal_path: Path, root: Path, base: str) -> tuple[str | None, str]:
    report = chain_report(root)
    items = report["items"]
    if report["findings"]:
        return None, refusal_document("the existing chain does not parse: "
                                      + "; ".join(report["findings"]), items)
    if (root / CONFIRMED.relative_to(ROOT)).exists():
        return None, ("The loop is confirmed closed in CONFIRMED.md. No successor "
                      "is staged; the loop is over.")
    text = read(proposal_path)
    if text is None:
        return None, f"cannot read proposal {proposal_path}"
    findings: list[str] = []
    block = [line for line in text.splitlines() if line.strip() != FENCE
             and line.strip() != "```"]
    proposal = _parse_block(block, len(items) + 1, findings)
    findings.extend(proved_findings(proposal))
    if len(items) >= MAX_ITERATIONS:
        return None, refusal_document(
            f"{len(items)} iterations are already recorded and the cap is "
            f"{MAX_ITERATIONS}", items, halt=True)
    duplicate = [f for f in pair_findings(items + [proposal])]
    if duplicate:
        return None, refusal_document(duplicate[0], items)
    if findings:
        return None, refusal_document("; ".join(findings), items)
    return card_body(items, proposal, base), ""


# --- the four stopping conditions -------------------------------------------

@dataclass
class Condition:
    number: int
    name: str
    command: str
    answer: str
    ok: bool


def cron_runs(directory: Path) -> dict[str, dict]:
    """Every run the scheduled tick actually wrote, by run id."""
    out: dict[str, dict] = {}
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("run-*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        run_id = str(doc.get("run_id") or "")
        run_at = str(doc.get("run_at") or "")
        if run_id and run_at:
            out[run_id] = {"run_at": run_at, "path": str(path)}
    return out


def load_ledger(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def corpus_ids(path: Path) -> set[str]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    rows = doc.get("questions") if isinstance(doc, dict) else doc
    ids: set[str] = set()
    for row in rows or []:
        key = str((row or {}).get("id") or (row or {}).get("probe_key") or "")
        if key:
            ids.add(key)
    return ids


def class_of(defect_key: str) -> str:
    return (defect_key or "").split(":", 1)[0]


def condition_one(ledger: dict | None, class_name: str,
                  runs: dict[str, dict]) -> Condition:
    command = ("python3 testing/torture_probe.py --verify  +  the ledger's "
               "defects[].sightings[].run_id against the tick's run files")
    if ledger is None:
        return Condition(1, "a machine-written defect row with a key and a "
                         "sighting", command, "no ledger to read", False)
    rows = [d for d in ledger.get("defects") or []
            if class_of(str(d.get("defect_key") or "")) == class_name]
    if not rows:
        return Condition(
            1, "a machine-written defect row with a key and a sighting", command,
            f"0 ledger rows for class {class_name!r}; the ledger holds "
            f"{len(ledger.get('defects') or [])} defect(s) "
            f"({', '.join(sorted({class_of(str(d.get('defect_key'))) for d in ledger.get('defects') or []}))})",
            False)
    for defect in rows:
        for sighting in defect.get("sightings") or []:
            run_id = str(sighting.get("run_id") or "")
            if run_id in runs:
                return Condition(
                    1, "a machine-written defect row with a key and a sighting",
                    command,
                    f"{defect.get('defect_key')} sighted by run {run_id} at "
                    f"{sighting.get('run_at')} (a tick run file)", True)
    return Condition(
        1, "a machine-written defect row with a key and a sighting", command,
        f"{len(rows)} row(s) for {class_name!r}, but no sighting comes from a "
        f"tick run; the row predates the scheduled cycle", False)


def git_commit(root: Path, sha: str) -> tuple[bool, str]:
    """(is on origin/main, full commit message) read-only from git."""
    try:
        anc = subprocess.run(
            ["git", "-C", str(root), "merge-base", "--is-ancestor", sha,
             "origin/main"], capture_output=True)
        msg = subprocess.run(
            ["git", "-C", str(root), "show", "-s", "--format=%B", sha],
            capture_output=True, text=True)
    except OSError:
        return False, ""
    if anc.returncode != 0 or msg.returncode != 0:
        return False, msg.stdout or ""
    return True, msg.stdout or ""


def condition_two(root: Path, permit: dict | None, class_name: str,
                  runs: dict[str, dict], receipts: Path) -> Condition:
    command = (f"python3 testing/autonomy_permit.py --check-permits  +  the "
               f"receipt under {RECEIPTS.relative_to(ROOT)}/ whose run_id is a "
               f"tick run, then git merge-base --is-ancestor <merge> origin/main")
    if permit is None:
        return Condition(2, "an auto-merge permit whose fixer ran and merged on "
                         "green checks", command, f"no permit for {class_name}",
                         False)
    if permit.get("auto_merge") is not True:
        return Condition(2, "an auto-merge permit whose fixer ran and merged on "
                         "green checks", command,
                         f"permit {class_name} has auto_merge != true", False)
    if not receipts.is_dir():
        return Condition(2, "an auto-merge permit whose fixer ran and merged on "
                         "green checks", command,
                         f"no receipts directory; no fixer has run under the "
                         f"permit", False)
    reasons = []
    for path in sorted(receipts.glob(f"{class_name}-*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            reasons.append(f"{path.name}: unreadable")
            continue
        merge = doc.get("merge") or {}
        line = str(merge.get("evidence_line") or "")
        sha = str(merge.get("merge") or "")
        run_id = str((doc.get("cron_run") or {}).get("run_id") or "")
        if doc.get("class") != class_name:
            reasons.append(f"{path.name}: class {doc.get('class')!r}")
            continue
        if run_id not in runs:
            reasons.append(f"{path.name}: run {run_id or '(none)'} is not a tick "
                           f"run")
            continue
        if not EVIDENCE_LINE.fullmatch(line.strip()):
            reasons.append(f"{path.name}: no merge_pr evidence line")
            continue
        if not re.search(rf"^Permit-Class: {re.escape(class_name)}$",
                         str(merge.get("message") or ""), re.M):
            reasons.append(f"{path.name}: the merge commit carries no "
                           f"`Permit-Class: {class_name}` line")
            continue
        on_main, message = git_commit(root, sha)
        if not on_main:
            reasons.append(f"{path.name}: {sha or '(no sha)'} is not on "
                           f"origin/main")
            continue
        if not re.search(rf"^Permit-Class: {re.escape(class_name)}$", message, re.M):
            reasons.append(f"{path.name}: the commit on main carries no "
                           f"`Permit-Class:` line")
            continue
        return Condition(2, "an auto-merge permit whose fixer ran and merged on "
                         "green checks", command,
                         f"{path.name}: {line.strip()}", True)
    return Condition(2, "an auto-merge permit whose fixer ran and merged on green "
                     "checks", command,
                     f"no valid receipt ({'; '.join(reasons) or 'none found'})",
                     False)


def condition_three(ledger: dict | None, class_name: str, runs: dict[str, dict],
                    corpus: set[str]) -> Condition:
    command = ("the ledger's defect state and its last `verified` transition, "
               "matched against the tick's run_at stamps and the corpus ids")
    if ledger is None:
        return Condition(3, "a later scheduled run verified the fix", command,
                         "no ledger to read", False)
    run_at = {info["run_at"] for info in runs.values()}
    rows = [d for d in ledger.get("defects") or []
            if class_of(str(d.get("defect_key") or "")) == class_name]
    if not rows:
        return Condition(3, "a later scheduled run verified the fix", command,
                         f"0 ledger rows for class {class_name!r}", False)
    reasons = []
    for defect in rows:
        key = defect.get("defect_key")
        live = sorted({str(s.get("probe_key")) for s in defect.get("sightings") or []
                       if str(s.get("probe_key")) in corpus})
        verified = [t for t in defect.get("transitions") or []
                    if t.get("to") == "verified"]
        if defect.get("state") != "verified":
            reasons.append(f"{key}: state is {defect.get('state')!r}")
            continue
        if not verified:
            reasons.append(f"{key}: verified with no transition")
            continue
        last = verified[-1]
        if str(last.get("at")) not in run_at:
            reasons.append(f"{key}: the verifying run {last.get('at')} is not a "
                           f"tick run")
            continue
        if not live:
            reasons.append(f"{key}: verified with no live probe left — that is "
                           f"absence, not verification")
            continue
        return Condition(3, "a later scheduled run verified the fix", command,
                         f"{key}: verified by the tick run at {last.get('at')} "
                         f"over {len(live)} live probe(s)", True)
    return Condition(3, "a later scheduled run verified the fix", command,
                     "; ".join(reasons) or "no verified row", False)


def board_touches(db: Path, start: float, end: float) -> tuple[list[str], str]:
    if not db.is_file():
        return [], f"board database not found at {db}"
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return [], f"cannot open the board database: {exc}"
    touches: list[str] = []
    try:
        for author, created, body in conn.execute(
                "select author, created_at, body from task_comments "
                "where created_at >= ? and created_at <= ?",
                (int(start), int(end))):
            if str(author) not in MACHINE_AUTHORS:
                touches.append(f"comment by {author}: {str(body)[:80]!r}")
        for kind, payload, created in conn.execute(
                "select kind, payload, created_at from task_events "
                "where created_at >= ? and created_at <= ?",
                (int(start), int(end))):
            if str(kind) in HUMAN_TOUCH_EVENTS:
                touches.append(f"{kind} event: {str(payload or '')[:80]}")
    except sqlite3.Error as exc:
        return touches, f"the board database has no readable history: {exc}"
    finally:
        conn.close()
    return touches, ""


def condition_four(db: Path, window: tuple[float, float] | None
                   ) -> Condition:
    command = ("the board database's task_comments and task_events inside the "
               "cycle window, filtered to non-machine authors and `unblocked`")
    if window is None:
        return Condition(4, "zero human touches between detection and "
                         "verification", command,
                         "no window: condition (1) or (3) has no run stamp",
                         False)
    touches, why = board_touches(db, window[0], window[1])
    if why:
        return Condition(4, "zero human touches between detection and "
                         "verification", command, why, False)
    if touches:
        return Condition(4, "zero human touches between detection and "
                         "verification", command,
                         f"{len(touches)} human touch(es): "
                         f"{'; '.join(touches[:3])}", False)
    return Condition(4, "zero human touches between detection and verification",
                     command, "no human comment and no unblocked event in the "
                     "window", True)


def window_for(ledger: dict | None, class_name: str,
               runs: dict[str, dict]) -> tuple[float, float] | None:
    if ledger is None:
        return None
    rows = [d for d in ledger.get("defects") or []
            if class_of(str(d.get("defect_key") or "")) == class_name]
    first: float | None = None
    last: float | None = None
    for defect in rows:
        for sighting in defect.get("sightings") or []:
            value = stamp(str(sighting.get("run_at") or ""))
            if value is not None and str(sighting.get("run_id")) in runs:
                first = value if first is None else min(first, value)
        for transition in defect.get("transitions") or []:
            if transition.get("to") != "verified":
                continue
            value = stamp(str(transition.get("at") or ""))
            if value is not None and str(transition.get("at")) in {
                    info["run_at"] for info in runs.values()}:
                last = value if last is None else max(last, value)
    if first is None or last is None or last < first:
        return None
    return (first, last)


def evaluate_conditions(root: Path, class_name: str | None, board_db: Path,
                        cron_dir: Path) -> tuple[list[Condition], dict]:
    ledger = load_ledger(root / LEDGER.relative_to(ROOT))
    corpus = corpus_ids(root / CORPUS.relative_to(ROOT))
    runs = cron_runs(cron_dir)
    permits = root / PERMITS.relative_to(ROOT)
    permit_docs = []
    for path in sorted(permits.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        permit_docs.append((path, doc))
    enrolled = [(p, d) for p, d in permit_docs if d.get("auto_merge") is True]
    if not class_name:
        if len(enrolled) != 1:
            class_name = ""
        else:
            class_name = str(enrolled[0][1].get("class"))
    permit = next((d for p, d in permit_docs if d.get("class") == class_name),
                  None)
    conditions = [
        condition_one(ledger, class_name, runs),
        condition_two(root, permit, class_name, runs,
                      root / RECEIPTS.relative_to(ROOT)),
        condition_three(ledger, class_name, runs, corpus),
        condition_four(board_db, window_for(ledger, class_name, runs)),
    ]
    meta = {"class": class_name, "permit": permit,
            "enrolled": [str(d.get("class")) for p, d in enrolled],
            "runs": runs, "ledger_run_at": (ledger or {}).get("run_at"),
            "ledger_defects": len((ledger or {}).get("defects") or [])}
    return conditions, meta


def bundle(root: Path, class_name: str, board_db: Path, cron_dir: Path) -> str:
    """The payload agy gets: every fact the claim rests on, nothing else."""
    conditions, meta = evaluate_conditions(root, class_name, board_db, cron_dir)
    ledger = load_ledger(root / LEDGER.relative_to(ROOT)) or {}
    rows = [d for d in ledger.get("defects") or []
            if class_of(str(d.get("defect_key") or "")) == class_name]
    permit = meta["permit"] or {}
    receipts = []
    directory = root / RECEIPTS.relative_to(ROOT)
    if directory.is_dir():
        for path in sorted(directory.glob(f"{class_name}-*.json")):
            receipts.append(json.loads(path.read_text(encoding="utf-8")))
    lines = [
        "# Does one cron-initiated cycle close the autonomy loop?",
        "",
        f"Class: {class_name or '(none enrolled)'}",
        f"Cron runs read from: {cron_dir}",
        f"Cron run ids: {', '.join(sorted(meta['runs'])) or '(none)'}",
        "",
        "## The four conditions, as evaluated",
        "",
    ]
    for c in conditions:
        mark = "PASS" if c.ok else "FAIL"
        lines += [f"{c.number}. [{mark}] {c.name}", f"   command: {c.command}",
                  f"   answer: {c.answer}"]
    lines += ["", "## Ledger rows for this class", "",
              json.dumps(rows, indent=2, sort_keys=True), "",
              "## The permit", "", json.dumps(permit, indent=2, sort_keys=True),
              "", "## Merge receipts", "",
              json.dumps(receipts, indent=2, sort_keys=True), "",
              "## What you must answer", "",
              "Either the claim is supported — the ledger row, the permit, the "
              "merge receipt and the tick run ids are one cycle and no condition "
              "rests on absence — or name the missing fact. Answer with "
              "`verdict: confirm` on its own line plus `reason: <one line>`, or "
              "`verdict: refuse` plus the missing fact. Do not restate this "
              "prompt.", ""]
    return "\n".join(lines)


def confirm(root: Path, class_name: str, board_db: Path, cron_dir: Path,
            ruling_path: Path, at: str) -> tuple[str | None, str]:
    conditions, meta = evaluate_conditions(root, class_name, board_db, cron_dir)
    failed = [c for c in conditions if not c.ok]
    if failed:
        return None, ("REFUSED: CONFIRMED.md is written only for a cycle that "
                      "passes all four conditions. Failing: "
                      + "; ".join(f"({c.number}) {c.answer}" for c in failed))
    ruling = read(ruling_path)
    if ruling is None:
        return None, f"cannot read the ruling at {ruling_path}"
    verdict = next((line.strip() for line in ruling.splitlines()
                    if line.strip().lower().startswith("verdict:")), "")
    if not verdict.lower().startswith("verdict: confirm"):
        return None, (f"REFUSED: agy's ruling is {verdict or '(no verdict line)'!r}, "
                      f"not `verdict: confirm`")
    target = root / CONFIRMED.relative_to(ROOT)
    if target.exists():
        return None, "already confirmed; the loop is closed and CONFIRMED.md stands"
    rows = [f"| ({c.number}) | {c.name} | {c.answer} |" for c in conditions]
    permit = meta["permit"] or {}
    doc = "\n".join([
        "# CONFIRMED: one cron-initiated cycle closed the loop",
        "",
        f"Class: `{class_name}`",
        f"Confirmed at: {at}",
        f"Cron runs read: {cron_dir}",
        f"Cron run ids: {', '.join(sorted(meta['runs']))}",
        f"Permit: {PERMITS.relative_to(ROOT) / (class_name + '.json')}",
        f"Merge receipts: {RECEIPTS.relative_to(ROOT)}",
        "",
        "## The four conditions",
        "",
        "| # | Condition | Answer |",
        "|---|---|---|",
        *rows,
        "",
        "## agy's ruling (`agy -p --mode plan`, fresh context)",
        "",
        "```",
        ruling.rstrip(),
        "```",
        "",
        "No successor card is staged. The loop is over.",
        "",
    ])
    return doc, ""


# --- self-test --------------------------------------------------------------

CLEAN_CHAIN = f"""# Iterations

{CONDITIONS_OPEN}
{FOUR_CONDITIONS}
{CONDITIONS_CLOSE}

```iteration
card: t_demo01
at: 2026-12-05T21:00:00+00:00
proved:
  $ python3 testing/torture_probe.py --self-test
  PASS self-test: 35 check(s)
  [exit 0]
blocker: nothing schedules the permit executor, so no cycle starts
change: run the permit executor from the hourly tick and write a receipt
```

```iteration
card: t_demo02
at: 2026-12-05T22:00:00+00:00
proved:
  $ python3 testing/autonomy_check.py --conditions
  condition 1: 0 ledger rows for the class
  [exit 1]
blocker: the ledger holds no row for a permit class
change: record permit findings as ledger rows keyed by the cron run
```
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture_run(directory: Path, run_id: str, run_at: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    _write(directory / f"run-{run_id}.json",
           json.dumps({"run_id": run_id, "run_at": run_at}))


def _fixture_ledger(root: Path, *, state: str = "verified",
                    verify_at: str = "2026-12-06T01:00:00+00:00",
                    sighting_run: str = "aaaa1111",
                    verify_run_at: str = "2026-12-06T01:00:00+00:00",
                    live_probe: str = "A04",
                    transitions: list | None = None) -> None:
    doc = {
        "run_at": "2026-12-06T01:00:00+00:00",
        "schema": "torture-ledger/2",
        "defects": [{
            "defect_key": "stale-ruleset-paragraph:testing/x.py:1-2",
            "surface": "stale-ruleset-paragraph", "state": state,
            "first_seen": "2026-12-06T00:00:00+00:00",
            "last_seen": "2026-12-06T01:00:00+00:00",
            "sightings": [{"run_id": sighting_run,
                           "run_at": "2026-12-06T00:00:00+00:00",
                           "probe_key": live_probe}] if live_probe else [],
            "card": None,
            "transitions": transitions if transitions is not None else [{
                "at": verify_run_at, "from": "fixed", "to": "verified",
                "reason": "a complete run passed all 1 live probe(s)",
                "card": None, "reopen": False}],
        }],
    }
    _write(root / LEDGER.relative_to(ROOT), json.dumps(doc, indent=1))


def _fixture_corpus(root: Path, probe: str = "A04") -> None:
    _write(root / CORPUS.relative_to(ROOT),
           json.dumps({"questions": [{"id": probe, "text": "?"}]}))


def _fixture_permit(root: Path, auto_merge: bool = True) -> None:
    _write(root / PERMITS.relative_to(ROOT) / "stale-ruleset-paragraph.json",
           json.dumps({"class": "stale-ruleset-paragraph",
                       "auto_merge": auto_merge, "status": "A"}))


def _fixture_receipt(root: Path, sha: str) -> None:
    _write(root / RECEIPTS.relative_to(ROOT)
           / f"stale-ruleset-paragraph-{sha[:7]}.json",
           json.dumps({
               "class": "stale-ruleset-paragraph",
               "cron_run": {"run_id": "cccc3333",
                            "run_at": "2026-12-06T00:30:00+00:00"},
               "merge": {"pr": 130, "head": "b" * 40, "merge": sha,
                         "evidence_line": f"merge_pr: pr=#130 head={'b' * 40} "
                                          f"merge={sha} checks=pipeline:SUCCESS",
                         "message": "fix(x): thing\n\nPermit-Class: "
                                    "stale-ruleset-paragraph\n"}}))


def _fixture_board(path: Path, comments: list[tuple[str, int]],
                   events: list[tuple[str, int]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    conn.executescript(
        "create table task_comments (author text, body text, created_at integer);"
        "create table task_events (kind text, payload text, created_at integer);")
    conn.executemany("insert into task_comments values (?,?,?)",
                     [(a, "note", t) for a, t in comments])
    conn.executemany("insert into task_events values (?,?,?)",
                     [(k, "{}", t) for k, t in events])
    conn.commit()
    conn.close()


def _fixture_git(root: Path) -> str:
    """A throwaway repo whose main holds one commit with a Permit-Class line."""
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    run = lambda *a: subprocess.run(["git", "-C", str(root), *a], env=env,
                                    capture_output=True, check=True)
    run("init", "-q", "-b", "main")
    run("commit", "-q", "--allow-empty", "-m",
        "fix(x): thing\n\nPermit-Class: stale-ruleset-paragraph")
    run("update-ref", "refs/remotes/origin/main", "HEAD")
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                          capture_output=True, text=True,
                          check=True).stdout.strip()


def _conditions_probe(root: Path) -> tuple[list[Condition], dict]:
    return evaluate_conditions(root, None, root / "board.db", root / "runs")


def self_test() -> int:
    checks = 0
    failures: list[str] = []

    def want(condition: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)

        # 1-2. The chain parses; a missing proved output and a missing blocker fail.
        root = base / "chain"
        _write(root / ITERATIONS.relative_to(ROOT), CLEAN_CHAIN)
        report = chain_report(root)
        want(not report["findings"], f"clean chain red: {report['findings']}")
        want(report["conditions"], "the frozen conditions did not parse as frozen")
        mutated = CLEAN_CHAIN.replace("  PASS self-test: 35 check(s)\n", "")
        _write(root / ITERATIONS.relative_to(ROOT), mutated)
        report = chain_report(root)
        want(any("carries no output" in f for f in report["findings"]),
             f"a proved block with no output passed: {report['findings']}")
        _write(root / ITERATIONS.relative_to(ROOT),
               CLEAN_CHAIN.replace("blocker: nothing schedules", "x: nothing"))
        report = chain_report(root)
        want(any("no blocker" in f for f in report["findings"]),
             f"a missing blocker passed: {report['findings']}")

        # 3. An edited conditions block is refused, naming the edit.
        _write(root / ITERATIONS.relative_to(ROOT),
               CLEAN_CHAIN.replace("(4) zero human touches",
                                   "(4) one human touch is fine"))
        report = chain_report(root)
        want(any("conditions-edited" in f for f in report["findings"]),
             f"an edited condition passed: {report['findings']}")

        # 4. A duplicate (blocker, change) pair is refused, and the refusal
        #    carries the chain.
        duplicate = CLEAN_CHAIN.replace(
            "blocker: the ledger holds no row for a permit class\n"
            "change: record permit findings as ledger rows keyed by the cron run",
            "blocker: nothing schedules the permit executor, so no cycle starts\n"
            "change: run the permit executor from the hourly tick and write a "
            "receipt")
        _write(root / ITERATIONS.relative_to(ROOT), duplicate)
        report = chain_report(root)
        want(any("repeats iteration 1" in f for f in report["findings"]),
             f"a duplicate pair passed: {report['findings']}")
        _write(root / ITERATIONS.relative_to(ROOT), CLEAN_CHAIN)
        text, refusal = stage(root / "proposal-dup", root, "deadbee")
        _write(root / "proposal-dup", CLEAN_CHAIN.split("```iteration")[1])
        text, refusal = stage(root / "proposal-dup", root, "deadbee")
        want(text is None and "REFUSED" in refusal and "The chain" in refusal,
             f"a duplicate proposal was staged: {refusal[:200]}")

        # 5. A clean proposal stages a body that carries the three lines and the
        #    six contract fields.
        _write(root / "proposal", """card: pending
at: 2026-12-06T02:00:00+00:00
proved:
  $ python3 testing/autonomy_check.py --conditions
  condition 1: one ledger row, sighted by the tick
  [exit 0]
blocker: the loop has no runner that merges under the permit
change: prove the permit executor end to end in a throwaway clone
""")
        text, refusal = stage(root / "proposal", root, "deadbee")
        want(text is not None and not refusal, f"a clean proposal refused: {refusal}")
        if text:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import card_contract  # noqa: E402  (same tree, by design)
            fields = card_contract.parse_body(text)
            want(not card_contract.missing_fields(fields),
                 f"the staged body misses {card_contract.missing_fields(fields)}")
            want(text.startswith("proved:") and "\nblocker: " in text
                 and "\nchange: " in text,
                 "the staged body does not open with proved/blocker/change")

        # 6. The cap halts: a fifth proposal is refused with the repeated blocker
        #    and the furthest point, not staged.
        four = CLEAN_CHAIN
        for n in (3, 4):
            four += f"""
```iteration
card: t_demo0{n}
at: 2026-12-05T2{n}:00:00+00:00
proved:
  $ python3 testing/autonomy_check.py --conditions
  condition 2: no receipt
  [exit 1]
blocker: the permit executor has not merged anything yet
change: change number {n}
```
"""
        _write(root / ITERATIONS.relative_to(ROOT), four)
        want(len(chain_report(root)["items"]) == 4, "the four-iteration fixture "
                                                    "did not parse")
        text, refusal = stage(root / "proposal", root, "deadbee")
        want(text is None and "cap is 4" in refusal
             and "Furthest point reached" in refusal,
             f"the cap did not halt: {(refusal or text or '')[:200]}")
        want("blocker that repeated (2 times): the permit executor has not "
             "merged anything yet" in refusal,
             f"the halt did not name the repeated blocker: {refusal[:400]}")
        want(text is None and "iteration 4 (t_demo04)" in refusal,
             "the halt did not name the furthest point")

        # 7. Conditions one to four, on a fixture that passes all four.
        good = base / "good"
        _fixture_run(good / "runs", "aaaa1111", "2026-12-06T00:00:00+00:00")
        _fixture_run(good / "runs", "cccc3333", "2026-12-06T00:30:00+00:00")
        _fixture_run(good / "runs", "dddd4444", "2026-12-06T01:00:00+00:00")
        _fixture_ledger(good)
        _fixture_corpus(good)
        _fixture_permit(good)
        sha = _fixture_git(good)
        _fixture_receipt(good, sha)
        inside = epoch("2026-12-06T00:30:00+00:00")
        outside = epoch("2026-12-04T00:30:00+00:00")
        _fixture_board(good / "board.db", [("default", inside)], [])
        conditions, meta = _conditions_probe(good)
        want([c.ok for c in conditions] == [True, True, True, True],
             "the all-four fixture did not pass: "
             + "; ".join(f"({c.number}) {c.answer}" for c in conditions))

        # 8. A receipt that is not a tick run refuses condition 2.
        _fixture_receipt(good, sha)
        doc = json.loads((good / RECEIPTS.relative_to(ROOT)
                          / f"stale-ruleset-paragraph-{sha[:7]}.json").read_text())
        doc["cron_run"]["run_id"] = "not-a-tick"
        _write(good / RECEIPTS.relative_to(ROOT)
               / f"stale-ruleset-paragraph-{sha[:7]}.json", json.dumps(doc))
        conditions, _ = _conditions_probe(good)
        want(not conditions[1].ok, "a receipt from an unknown run passed")
        _fixture_receipt(good, sha)

        # 9. `fixed` is not `verified`, and a verified row with no live probe is
        #    absence, not verification. Both refuse condition 3.
        _fixture_ledger(good, state="fixed",
                        transitions=[])
        conditions, _ = _conditions_probe(good)
        want(not conditions[2].ok, "a `fixed` defect passed as verified")
        _fixture_ledger(good, live_probe="")
        conditions, _ = _conditions_probe(good)
        want(not conditions[2].ok, "a defect with no live probe passed as verified")
        _fixture_ledger(good, verify_run_at="2026-12-06T09:00:00+00:00")
        conditions, _ = _conditions_probe(good)
        want(not conditions[2].ok, "a verifying run that is not a tick passed")
        _fixture_ledger(good)

        # 10. A human comment, or an unblocked event, in the window refuses
        #     condition 4; a machine comment does not.
        _fixture_board(good / "board.db", [("ian", inside)], [])
        conditions, _ = _conditions_probe(good)
        want(not conditions[3].ok, "a human comment in the window passed")
        _fixture_board(good / "board.db", [("default", inside)],
                       [("unblocked", inside)])
        conditions, _ = _conditions_probe(good)
        want(not conditions[3].ok, "an unblocked event in the window passed")
        _fixture_board(good / "board.db", [("ian", outside)], [])
        conditions, _ = _conditions_probe(good)
        want(conditions[3].ok, "a human comment outside the window refused")

        # 11. CONFIRMED.md refuses without all four, and without a confirm
        #     ruling; with both it is written once and no successor is staged.
        _write(good / "ruling-confirm", "verdict: confirm\nreason: one cycle\n")
        _write(good / "ruling-refuse", "verdict: refuse\nreason: no receipt\n")
        _write(good / ITERATIONS.relative_to(ROOT), CLEAN_CHAIN)
        doc_text, why = confirm(good, "", good / "board.db", good / "runs",
                                good / "ruling-refuse", "2026-12-06T02:00:00Z")
        want(doc_text is None and "not `verdict: confirm`" in why,
             f"a refusing ruling wrote CONFIRMED.md: {why}")
        _fixture_permit(good, auto_merge=False)
        doc_text, why = confirm(good, "", good / "board.db", good / "runs",
                                good / "ruling-confirm", "2026-12-06T02:00:00Z")
        want(doc_text is None and "passes all four" in why,
             f"a failing condition wrote CONFIRMED.md: {why}")
        _fixture_permit(good, auto_merge=True)
        doc_text, why = confirm(good, "", good / "board.db", good / "runs",
                                good / "ruling-confirm", "2026-12-06T02:00:00Z")
        want(doc_text is not None and "verdict: confirm" in doc_text
             and "No successor card is staged" in doc_text,
             f"a passing cycle did not confirm: {why}")
        if doc_text:
            _write(good / CONFIRMED.relative_to(ROOT), doc_text)
        text, why = stage(good / "proposal", good, "deadbee")
        want(text is None and "confirmed closed" in why,
             f"a successor was staged after confirmation: {(text or why)[:200]}")
        doc_text, why = confirm(good, "", good / "board.db", good / "runs",
                                good / "ruling-confirm", "2026-12-06T02:00:00Z")
        want(doc_text is None and "already confirmed" in why,
             "a second confirm overwrote CONFIRMED.md")

        # 12. The agy bundle carries the four answers, the ledger, the permit,
        #     the receipt and the tick run ids.
        prompt = bundle(good, "", good / "board.db", good / "runs")
        for token in ("1. [PASS]", "## Ledger rows", "## The permit",
                      "## Merge receipts", "aaaa1111", "verdict: confirm"):
            want(token in prompt, f"the agy bundle is missing {token!r}")
        want("stale-ruleset-paragraph" in prompt, "the bundle names no class")

    if failures:
        print("FAIL self-test: " + f"{len(failures)} of {checks} check(s) failed")
        for line in failures:
            print(f"  - {line}")
        return 2
    print(f"PASS self-test: {checks} check(s)")
    return 0


# --- CLI --------------------------------------------------------------------

def emit(doc: dict, as_json: bool, text: str) -> None:
    if as_json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        print(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--iterations", action="store_true")
    parser.add_argument("--conditions", action="store_true")
    parser.add_argument("--stage", metavar="PROPOSAL")
    parser.add_argument("--agy-prompt", action="store_true")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--ruling", metavar="FILE")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--class", dest="class_name", default=None)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--board-db", default=None)
    parser.add_argument("--cron-runs", default=None)
    parser.add_argument("--base", default=None)
    parser.add_argument("--at", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    board_db = Path(args.board_db).expanduser() if args.board_db else Path(
        os.environ.get("HERMES_KANBAN_DB") or Path.home() / ".hermes" /
        "kanban" / "boards" / "notthott" / "kanban.db")
    cron_dir = Path(args.cron_runs).expanduser() if args.cron_runs else Path(
        os.environ.get("TORTURE_OUT") or Path.home() / ".hermes" / "cron" /
        "output" / "torture")

    if args.self_test:
        return self_test()

    if args.iterations:
        report = chain_report(root)
        text = "\n".join([
            f"iterations: {len(report['items'])} of {MAX_ITERATIONS}",
            f"conditions: {'frozen' if report['conditions'] else 'EDITED'}",
            render_chain(report["items"]),
            "PASS: the chain parses, every iteration proves itself, and no pair "
            "repeats" if not report["findings"] else
            "FAIL:\n" + "\n".join(f"  - {f}" for f in report["findings"]),
        ])
        emit({"header": {"schema": SCHEMA, "source": str(ITERATIONS),
                         "conditions_frozen": report["conditions"]},
              "iterations": len(report["items"]),
              "findings": report["findings"]}, args.json, text)
        return 0 if not report["findings"] else 1

    if args.stage:
        base = args.base
        if not base:
            try:
                base = subprocess.run(
                    ["git", "-C", str(root), "rev-parse", "--short", "origin/main"],
                    capture_output=True, text=True, check=True).stdout.strip()
            except (OSError, subprocess.CalledProcessError):
                base = "origin/main"
        body, refusal = stage(Path(args.stage).expanduser(), root, base)
        if body is None:
            print(refusal)
            return 1
        print(body)
        return 0

    if args.conditions or args.agy_prompt or args.confirm:
        conditions, meta = evaluate_conditions(root, args.class_name, board_db,
                                               cron_dir)
        class_name = meta["class"]
        if args.agy_prompt:
            if not all(c.ok for c in conditions):
                print("REFUSED: the bundle is handed to agy only for a cycle "
                      "that passes all four conditions. Failing: "
                      + "; ".join(f"({c.number}) {c.answer}"
                                  for c in conditions if not c.ok))
                return 1
            print(bundle(root, class_name, board_db, cron_dir))
            return 0
        if args.confirm:
            if not args.ruling:
                print("usage: --confirm needs --ruling <file> from agy",
                      file=sys.stderr)
                return 2
            at = args.at or next((info["run_at"] for info in
                                  sorted(meta["runs"].values(),
                                         key=lambda i: i["run_at"])), "")
            doc_text, why = confirm(root, class_name, board_db, cron_dir,
                                    Path(args.ruling).expanduser(), at or
                                    "(no tick run)")
            if doc_text is None:
                print(why)
                return 1
            _write(root / CONFIRMED.relative_to(ROOT), doc_text)
            print(f"WROTE {CONFIRMED.relative_to(ROOT)}; no successor card is "
                  f"staged")
            return 0
        lines = [f"class: {class_name or '(none enrolled)'}",
                 f"cron runs: {', '.join(sorted(meta['runs'])) or '(none)'}", ""]
        for c in conditions:
            lines += [f"({c.number}) {'PASS' if c.ok else 'FAIL'} {c.name}",
                      f"    command: {c.command}", f"    answer:  {c.answer}"]
        lines += ["", "PASS: all four conditions hold inside one cron-initiated "
                  "cycle" if all(c.ok for c in conditions) else
                  "FAIL: the cycle has not closed"]
        emit({"header": {"schema": SCHEMA, "source": str(ITERATIONS),
                         "class": class_name,
                         "generated_at": (meta.get("ledger_run_at") or "unknown"),
                         "content_checked_at": (meta.get("ledger_run_at")
                                                or "unknown")},
              "conditions": [c.__dict__ for c in conditions],
              "cron_runs": sorted(meta["runs"]),
              "closed": all(c.ok for c in conditions)}, args.json,
             "\n".join(lines))
        return 0 if all(c.ok for c in conditions) else 1

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
