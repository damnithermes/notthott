#!/usr/bin/env python3
"""autonomy_enrol.py — draft a permit candidate from a finding that recurs.

A permit is not a wish. This tool drafts `permits/candidates/<class>.json` only
when four triggers hold, and proves each one instead of asserting it:

  1. the class recurred — the findings ledger holds at least two observations of
     it (`--observe` appends one; the census appends one per sighting)
  2. the fix is deterministic — on a throwaway clone the detector exits 1 and
     prints the finding, the fixer exits 0, and the detector then exits 0 with
     nothing left. Both commands are recorded verbatim with their exit codes
  3. the blast radius fits — the files the fixer actually changed, read from the
     clone's `git status`, are inside the permit's `allowed_paths` and no more
     than its `max_findings`
  4. nothing owner-gated is in the diff — money, credentials and force-push
     are refused, not argued

Any class that misses a trigger is reported as a refusal with the trigger named.
A class that cannot show red-then-green is a wish, and it is reported as one.

**It never enrols.** Enrolment grants write access to main; that stays with agy's
ruling and the owner's eyes. The generator's last act is a card titled
`enrol: <class>` carrying the verbatim red/green commands.

Filing is gated by `docs/qa/autonomy/BUDGET.json` through
`testing/fill_budget.py`: a run asks for a slot per candidate it would file and
refuses the whole batch when the board has no room, rather than filing half a
set. `--no-file` drafts without touching the board.

    python3 testing/autonomy_enrol.py --observe --class stale-ruleset-clause
    python3 testing/autonomy_enrol.py --draft [--board notthott] [--no-file]
    python3 testing/autonomy_enrol.py --self-test
    python3 testing/autonomy_enrol.py --replay testing/fixtures/autonomy_enrol/expected.json
    python3 testing/autonomy_enrol.py --check-bindings
    python3 testing/autonomy_enrol.py --json --draft

Exit codes: 0 drafted (or observed), 1 nothing to draft, 2 usage or a failed
gate, 3 a budget refusal with its reason.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[1]
CAPABILITY = "autonomy-enrol"
SCHEMA = "autonomy-enrol/1"
PERMITS = Path("docs") / "qa" / "autonomy" / "permits"
CANDIDATES = PERMITS / "candidates"
LEDGER = Path("docs") / "qa" / "autonomy" / "findings.jsonl"
SOURCE = ("git clone of {root} @ {sha}, docs/qa/autonomy/permits/<class>.json, "
          "docs/qa/autonomy/findings.jsonl")
STEPS = ["open", "budget", "recurrence", "clone", "red-before", "fix",
         "green-after", "blast-radius", "owner-gate", "candidate", "card", "emit"]

# The four triggers. A refusal names one of these, so a reader knows which
# condition to fix rather than which sentence to soften.
TRIGGERS = ("already-enrolled", "recurrence", "red-then-green",
            "blast-radius", "owner-gated", "no-permit", "budget")

# One entry per class this tool can prove. A detector is never re-implemented
# here: `testing/autonomy_permit.py` owns all three and this tool runs its CLI,
# so two copies cannot drift. `plant` is only used by --observe and the
# self-test: it creates the defect a detector then has to find.
CLASSES = {
    "stale-ruleset-clause": {
        "plant": {"path": "testing/enrol-probe-clause.py",
                  "text": "# A plan cannot require checks, so a merge is "
                          "unproven.\nVALUE = 1\n"},
        "detect": ["python3", "testing/autonomy_permit.py", "--detect",
                   "stale-ruleset-clause", "--json"],
        "fix": ["python3", "testing/autonomy_permit.py", "--fix",
                "stale-ruleset-clause"],
    },
    "stale-ruleset-paragraph": {
        "plant": {"path": "testing/enrol-probe-paragraph.py",
                  "text": "{STALE_PARAGRAPH}\nVALUE = 2\n"},
        "detect": ["python3", "testing/autonomy_permit.py", "--detect",
                   "stale-ruleset-paragraph", "--json"],
        "fix": ["python3", "testing/autonomy_permit.py", "--fix",
                "stale-ruleset-paragraph"],
    },
    "crlf-in-generated-artifact": {
        "plant": {"path": "wow-leveling/out/enrol-probe/plan.md",
                  "bytes": "# plan\r\nstep one\r\n"},
        "detect": ["python3", "testing/autonomy_permit.py", "--detect",
                   "crlf-in-generated-artifact", "--json"],
        "fix": ["python3", "testing/autonomy_permit.py", "--fix",
                "crlf-in-generated-artifact"],
    },
}

# What may never appear in a diff this tool drafts a permit for. Deliberately
# narrow: a bare "token" is prose in half the tree, so the patterns are the
# shapes that carry value.
OWNER_GATED = (
    r"\b(?:secret|password|passwd|api[_-]?key|private[_-]?key|access[_-]?token)\b",
    r"\bsk-[A-Za-z0-9]{16,}\b",
    r"BEGIN [A-Z ]*PRIVATE KEY",
    r"\bpush\s+(?:--force|-f)\b|\bforce[- ]push\b",
    r"\b(?:price|billing|invoice|charge_amount|money)\b",
)
OWNER_GATED_RE = re.compile("|".join(OWNER_GATED), re.IGNORECASE)

# The values this tool takes from outside and the fields it writes.
BINDINGS = {
    "reads": {
        "root": {"kind": "source", "varies": False, "step": "open"},
        "class": {"kind": "request", "varies": True, "step": "clone"},
        "findings": {"kind": "request", "varies": True, "step": "recurrence"},
        "board": {"kind": "request", "varies": True, "step": "budget"},
        "now": {"kind": "request", "varies": True, "step": "emit"},
    },
    "writes": ["class", "status", "finding_key", "detector", "fixer", "gate",
               "proof", "auto_merge", "blast_radius", "revert", "owner_gate",
               "allowed_paths", "max_findings", "draft_of", "drafted_at",
               "findings", "card"],
}


class StepFailed(Exception):
    def __init__(self, step, bindings, diagnostic, done=None, kind="fail"):
        super().__init__(diagnostic)
        self.step, self.bindings, self.diagnostic = step, bindings, diagnostic
        self.done, self.kind = list(done or []), kind

    def doc(self):
        return {"deopt": {"capability": CAPABILITY, "kind": self.kind,
                          "step": self.step, "diagnostic": self.diagnostic,
                          "bindings": self.bindings, "proven": self.done}}


# --- step context -----------------------------------------------------------


def new_ctx():
    return {"bindings": {}, "done": []}


def use(ctx, name, value):
    if name not in BINDINGS["reads"]:
        raise RuntimeError(f"read {name!r} used but not declared in BINDINGS")
    ctx["bindings"][name] = value


class step:  # noqa: N801  (a context manager, lowercase like the template)
    def __init__(self, ctx, name):
        self.ctx, self.name = ctx, name

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.ctx["done"].append(self.name)
            return False
        if isinstance(exc, StepFailed):
            return False
        raise StepFailed(self.name, dict(self.ctx["bindings"]),
                         f"{exc_type.__name__}: {exc}", self.ctx["done"]) from exc


def _stamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _now(text=None):
    if text:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(
            timezone.utc)
    return datetime.now(timezone.utc)


def _run(command, cwd):
    """One command, verbatim, with what it printed and the code it exited."""
    done = subprocess.run(command, cwd=str(cwd), capture_output=True, text=True)
    return {
        "command": " ".join(command),
        "argv": list(command),
        "cwd": "<clone>",
        "exit_code": done.returncode,
        "stdout": done.stdout.strip(),
        "stderr": done.stderr.strip(),
    }


# --- planting and observing -------------------------------------------------


def stale_paragraph_text():
    """The retired paragraph, imported so the copy cannot drift."""
    import autonomy_permit
    return autonomy_permit.STALE_PARAGRAPH_TEXT


def plant(root, class_name):
    """Write this class's defect into a tree. Returns the path it wrote."""
    spec = CLASSES[class_name]["plant"]
    path = Path(root) / spec["path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    if "bytes" in spec:
        path.write_bytes(spec["bytes"].encode("utf-8")
                         if isinstance(spec["bytes"], str) else spec["bytes"])
    else:
        path.write_text(spec["text"].replace("{STALE_PARAGRAPH}",
                                             stale_paragraph_text()),
                        encoding="utf-8", newline="")
    return spec["path"]


def _findings(stdout):
    """The detector's findings from its --json form, or None if unparseable."""
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    payload = doc.get("payload")
    if isinstance(payload, dict) and isinstance(payload.get("findings"), list):
        return payload["findings"]
    if isinstance(doc.get("findings"), list):
        return doc["findings"]
    return None


def observe(root, class_name):
    """Run the class's detector on a tree and return its findings."""
    spec = CLASSES[class_name]
    done = _run(spec["detect"], root)
    if done["exit_code"] != 1:
        raise StepFailed("red-before", {}, f"detector exited "
                         f"{done['exit_code']} on a planted {class_name}: "
                         f"{(done['stdout'] or done['stderr'])[:300]}")
    findings = _findings(done["stdout"]) or []
    if not findings:
        raise StepFailed("red-before", {},
                         f"detector exited 1 but its JSON carried no finding: "
                         f"{done['stdout'][:300]}")
    return {"command": done["command"], "exit_code": 1,
            "stdout": done["stdout"], "findings": findings}


def append_ledger(path, class_name, findings, now, source="observe"):
    """One observation per finding, appended atomically-ish (write, fsync)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for finding in findings:
        key = finding.get("key") or f"{class_name}:?"
        lines.append(json.dumps({"class": class_name, "key": key,
                                 "observed_at": _stamp(now),
                                 "source": source,
                                 "evidence": finding.get("text", "")},
                                sort_keys=True))
    with path.open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return len(lines)


def read_ledger(path):
    path = Path(path)
    if not path.is_file():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        out.setdefault(row.get("class"), []).append(row)
    return out


# --- the four triggers ------------------------------------------------------


def recurrence(ledger, class_name):
    rows = ledger.get(class_name) or []
    keys = sorted({row.get("key") for row in rows})
    seen = [row.get("observed_at") for row in rows if row.get("observed_at")]
    return {"observations": len(rows), "distinct_keys": keys,
            "first_seen": min(seen) if seen else None,
            "last_seen": max(seen) if seen else None}


def clone(root, base):
    """A throwaway clone of the tree: archive + extract, no repo metadata.

    `git archive` reads the committed tree, so a dirty working copy cannot leak
    an unrelated edit into the proof (a planted file must be planted here).
    """
    root = Path(root)
    dest = Path(base) / "clone"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "-C", str(root), "archive", "--format=tar",
                              "HEAD"], capture_output=True)
    if archive.returncode != 0:
        raise StepFailed("clone", {}, f"git archive failed: "
                         f"{archive.stderr.decode('utf-8', 'replace')[:300]}")
    extract = subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout,
                             capture_output=True)
    if extract.returncode != 0:
        raise StepFailed("clone", {}, f"tar failed: "
                         f"{extract.stderr.decode('utf-8', 'replace')[:300]}")
    subprocess.run(["git", "-C", str(dest), "init", "-q", "-b", "main"],
                   capture_output=True)
    subprocess.run(["git", "-C", str(dest), "add", "-A"], capture_output=True)
    subprocess.run(["git", "-C", str(dest), "-c", "user.name=enrol",
                    "-c", "user.email=enrol@example.com", "commit", "-q", "-m",
                    "proof base"], capture_output=True)
    return dest


def prove(root, class_name, workdir):
    """Red, then fix, then green — on a clone, with the commands recorded."""
    box = clone(root, workdir)
    planted = plant(box, class_name)
    spec = CLASSES[class_name]
    red = _run(spec["detect"], box)
    if red["exit_code"] != 1:
        raise StepFailed("red-before", {},
                         f"{class_name}: detector exited {red['exit_code']} with "
                         f"the defect planted, expected 1 "
                         f"({(red['stdout'] or red['stderr'])[:200]})")
    if class_name not in red["stdout"] and class_name not in red["stderr"]:
        # A synthetic class in a test runs a real detector under another name;
        # what matters is that the finding names the planted path.
        if planted not in red["stdout"]:
            raise StepFailed("red-before", {},
                             f"{class_name}: detector exited 1 but its output "
                             f"never names the planted {planted}: "
                             f"{(red['stdout'] or red['stderr'])[:200]}")
    fix = _run(spec["fix"], box)
    if fix["exit_code"] != 0:
        raise StepFailed("fix", {},
                         f"{class_name}: fixer exited {fix['exit_code']}: "
                         f"{(fix['stdout'] or fix['stderr'])[:200]}")
    green = _run(spec["detect"], box)
    if green["exit_code"] != 0:
        raise StepFailed("green-after", {},
                         f"{class_name}: detector still exits {green['exit_code']} "
                         f"after the fix: {(green['stdout'] or green['stderr'])[:200]}")
    left = _findings(green["stdout"])
    if left != []:
        raise StepFailed("green-after", {},
                         f"{class_name}: detector exited 0 but did not report an "
                         f"empty finding list: {left if left is not None else green['stdout'][:200]}")

    # Stage tracked changes normally, then force just the planted artifact: its
    # path is gitignored in the real tree (`*/out/*` is generated), and a proof
    # that cannot show the file it changed has not shown its blast radius.
    # Force-adding everything would sweep the clone's __pycache__ and any other
    # ignored file into the diff, which is noise the radius check would refuse.
    subprocess.run(["git", "-C", str(box), "add", "-A"],
                   capture_output=True)
    subprocess.run(["git", "-C", str(box), "add", "-f", "--", planted],
                   capture_output=True)
    status = subprocess.run(["git", "-C", str(box), "status", "--porcelain",
                             "-uall"], capture_output=True, text=True).stdout
    touched = sorted({line[3:].strip() for line in status.splitlines()
                      if line.strip()})
    diff = subprocess.run(["git", "-C", str(box), "diff", "--cached"],
                          capture_output=True, text=True).stdout
    return {
        "planted": planted,
        "proof": {
            "red_before": {k: red[k] for k in ("command", "exit_code", "stdout")},
            "fix": {k: fix[k] for k in ("command", "exit_code", "stdout")},
            "green_after": {k: green[k] for k in ("command", "exit_code",
                                                  "stdout")},
            "clone": "git archive HEAD | tar -x (throwaway, no repo metadata)",
        },
        "touched": touched,
        "diff": diff,
    }


def within(rel, patterns):
    positives = [p for p in patterns if not p.startswith("!")]
    negatives = [p[1:] for p in patterns if p.startswith("!")]
    return (any(fnmatch.fnmatch(rel, pattern) for pattern in positives)
            and not any(fnmatch.fnmatch(rel, pattern) for pattern in negatives))


def check_blast_radius(permit, touched, class_name):
    """Touched files must fit the class's scope and its max_findings.

    Where the permit already declares `allowed_paths`, that is the scope. Where
    it does not (a class awaiting enrolment has none yet), the proposal is the
    executor's own `ALLOWED_PATHS` constant, imported rather than restated: a
    candidate that proposed a wider radius than its fixer is allowed to operate
    in would be a permit that cannot be executed.
    """
    import autonomy_permit
    scope = list(permit.get("allowed_paths") or [])
    proposed = not scope
    if proposed:
        scope = list(autonomy_permit.ALLOWED_PATHS[class_name])
    limit = permit.get("max_findings")
    if not limit:
        limit = autonomy_permit.MAX_FINDINGS[class_name]
    outside = [rel for rel in touched if not within(rel, scope)]
    if outside:
        raise StepFailed("blast-radius", {},
                         f"{class_name}: fix touched {outside}, outside the "
                         f"class scope {scope}")
    if len(touched) > int(limit):
        raise StepFailed("blast-radius", {},
                         f"{class_name}: fix touched {len(touched)} files, "
                         f"max_findings is {limit}")
    return {"files": touched, "max_findings": limit, "allowed_paths": scope,
            "proposed": proposed}


def check_owner_gate(diff, touched):
    """Scan what the fix adds, not what it removes.

    A line the fix deletes is leaving the tree; a removal of `gh pr merge` from a
    stale comment is the fix, not a breach. Only added lines land, so only they
    can carry an owner-gated value into main.
    """
    added = "\n".join(line for line in diff.splitlines()
                      if line.startswith("+") and not line.startswith("+++"))
    hits = sorted({match.group(0) for match in OWNER_GATED_RE.finditer(added)})
    if hits:
        raise StepFailed("owner-gated", {},
                         f"the diff adds owner-gated value(s) {hits}; refused, "
                         f"not argued")
    return {"tokens": [], "checked_paths": touched}


# --- drafting ---------------------------------------------------------------


def load_permit(root, class_name):
    path = Path(root) / PERMITS / f"{class_name}.json"
    if not path.is_file():
        raise StepFailed("no-permit", {},
                         f"no captured permit at {path}: a class with no "
                         f"detector, fixer and captured red/green pair has no "
                         f"proof to copy, so it is a wish, not a candidate",
                         [], kind="gap")
    try:
        return path, json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise StepFailed("open", {}, f"{path} is not JSON: {exc}", [], kind="gap")



def enrolled_classes(root):
    """The classes already enrolled for auto-merge, read from the `class` field.

    A permit file is evidence that a class was captured, not an enrolment:
    `CLOSED-LOOP.md` keeps Class B permits precisely to name the condition that
    blocks enrolment. Enrolment is the ruling — `auto_merge: true` (status A) —
    so a Class B permit is draftable backlog, and a second card for an
    auto-merge class is the no-op this gate exists to prevent.

    Read the `class` field, not the filename: a permit whose name and field
    disagree is itself a finding, and trusting the filename would silently skip
    the wrong class.
    """
    found = {}
    for path in sorted((Path(root) / PERMITS).glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        name = doc.get("class") or ""
        if not name:
            continue
        if name != path.stem:
            found.setdefault("_mismatch", []).append(f"{path.name} declares {name!r}")
        enrolled = bool(doc.get("auto_merge")) or \
            str(doc.get("status") or "").upper() == "A"
        if enrolled:
            found[name] = path.name
    return found


def filter_unenrolled(classes, enrolled):
    """(keep, skipped) — a generator that re-proposes an enrolled class fills the
    board with no-op cards every run, which is the fill-without-drain failure this
    tool exists to prevent."""
    keep, skipped = [], []
    for name in classes:
        (skipped if name in enrolled else keep).append(name)
    return keep, skipped


def draft(root, budget_doc, ledger, class_name, workdir, now):
    """One class, all four triggers, or a refusal that names the missing one."""
    path, permit = load_permit(root, class_name)
    rec = recurrence(ledger, class_name)
    if rec["observations"] < 2:
        raise StepFailed("recurrence", {},
                         f"{class_name}: {rec['observations']} observation(s), "
                         f"need 2 (a one-off is not a class)")
    proof = prove(root, class_name, workdir)
    radius = check_blast_radius(permit, proof["touched"], class_name)
    gate = check_owner_gate(proof["diff"], proof["touched"])

    candidate = {key: value for key, value in permit.items()
                 if key not in ("enrolled_by", "enrolled_at")}
    candidate.update({
        "class": class_name,
        "proof": dict(proof["proof"], findings=rec["distinct_keys"],
                      recurrence=rec),
        "blast_radius": {"files": radius["files"],
                         "max_findings_per_run": radius["max_findings"],
                         "allowed_paths": radius["allowed_paths"],
                         "forbidden": (permit.get("blast_radius") or {})
                         .get("forbidden")},
        "owner_gate_checked": gate,
        "allowed_paths": radius["allowed_paths"],
        "max_findings": radius["max_findings"],
        "draft_of": {"permit": str(PERMITS / f"{class_name}.json"),
                     "sha256": hashlib.sha256(path.read_bytes()).hexdigest()},
        "drafted_at": _stamp(now),
        "findings": rec,
        "enrolment": ("candidate only: enrolment grants write access to main and "
                      "stays with agy's ruling and the owner's eyes"),
    })
    candidate.setdefault("status", permit.get("status", "B"))
    candidate["card"] = f"enrol: {class_name}"
    missing = sorted(set(BINDINGS["writes"]) - set(candidate))
    if missing:
        raise StepFailed("candidate", {},
                         f"candidate is missing declared writes {missing}")
    return candidate


def card_body(candidate, budget_doc):
    proof = candidate["proof"]
    rec = candidate["findings"]
    lines = [
        f"Candidate permit for `{candidate['class']}`. Drafted by "
        f"`testing/autonomy_enrol.py`; enrolment is agy's ruling and the owner's.",
        "",
        f"Draft of `{candidate['draft_of']['permit']}` "
        f"(sha256 {candidate['draft_of']['sha256'][:12]}), minus "
        f"`enrolled_by`/`enrolled_at`.",
        "",
        "## Red, then green (verbatim, on a throwaway clone)",
        "",
        "```",
        f"$ {proof['red_before']['command']}",
        f"[exit {proof['red_before']['exit_code']}]",
        proof["red_before"]["stdout"],
        "",
        f"$ {proof['fix']['command']}",
        f"[exit {proof['fix']['exit_code']}]",
        proof["fix"]["stdout"],
        "",
        f"$ {proof['green_after']['command']}",
        f"[exit {proof['green_after']['exit_code']}]",
        proof["green_after"]["stdout"],
        "```",
        "",
        "## Recurrence",
        "",
        f"{rec['observations']} observation(s) of {len(rec['distinct_keys'])} "
        f"key(s), first {rec['first_seen']}, last {rec['last_seen']}.",
        "",
        "## Blast radius",
        "",
        f"Files the fixer changed: {', '.join(candidate['blast_radius']['files'])}.",
        f"Allowed: {candidate['blast_radius']['allowed_paths']}; "
        f"max_findings {candidate['blast_radius']['max_findings_per_run']}.",
        "",
        "## Budget",
        "",
        f"Filed under `docs/qa/autonomy/BUDGET.json`: "
        f"{budget_doc['budget_cards_per_hour']}/h, {budget_doc['max_in_flight']} "
        f"in flight, measured {budget_doc['measured_at']}.",
        "",
        "Accept: enrol it (`enrolled_by`/`enrolled_at`) or refuse it with the "
        "missing condition named.",
    ]
    return "\n".join(lines)


def file_card(board, assignee, candidate, budget_doc, priority=2):
    command = ["hermes", "kanban", "--board", board, "create",
               "--assignee", assignee, "--priority", str(priority),
               "--idempotency-key", f"enrol:{candidate['class']}",
               "--body-file", "-", "--json", f"enrol: {candidate['class']}"]
    done = subprocess.run(command, input=card_body(candidate, budget_doc),
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise StepFailed("card", {},
                         f"hermes kanban create failed: "
                         f"{(done.stderr or done.stdout).strip()[:300]}")
    try:
        return json.loads(done.stdout).get("id", "")
    except ValueError:
        return ""


def run(root, board, findings_path, now, only=None, file_cards=True,
        budget_path=None, workdir=None, db=None):
    """The whole draft pass. Returns the report; raises StepFailed on a refusal."""
    import fill_budget
    root = Path(root)
    ledger = read_ledger(Path(root) / findings_path)
    classes = [only] if only else sorted(CLASSES)
    enrolled = enrolled_classes(root)
    classes, already = filter_unenrolled(classes, enrolled)
    already_enrolled = [{"class": name, "trigger": "already-enrolled",
                         "detail": f"a permit exists at {PERMITS / enrolled[name]}; "
                                   f"enrolling it again is a no-op"}
                        for name in already]
    if only and already_enrolled:
        raise StepFailed("already-enrolled", {},
                         f"{only} is already enrolled at {PERMITS / enrolled[only]}",
                         kind="gap")
    observed = {name: recurrence(ledger, name) for name in classes}
    pending = [name for name in classes if observed[name]["observations"] >= 2]
    thin = [name for name in classes
            if 0 < observed[name]["observations"] < 2]
    refused = [{"class": name, "trigger": "recurrence",
                "detail": f"{observed[name]['observations']} observation(s), "
                          f"need 2 (a one-off is not a class)"} for name in thin]
    if not pending:
        return {"header": _header(root, board, now), "body": {
            "drafted": [], "refused": refused + already_enrolled, "cards": [],
            "already_enrolled": already_enrolled,
            "note": "no class in the ledger recurred"}}
    try:
        budget = fill_budget.gate(board, "enrol:", now=now, need=len(pending),
                                  path=Path(root) / budget_path
                                  if budget_path else None, db=db)
    except fill_budget.BudgetGap as exc:
        raise StepFailed("budget", {}, str(exc), kind="gap") from exc

    drafted, cards = [], []
    if budget["allowed"] < len(pending):
        for name in pending:
            refused.append({"class": name, "trigger": "budget",
                            "detail": budget["why"]})
        raise StepFailed("budget", {},
                         f"{len(pending)} candidate(s) need slots, "
                         f"{budget['allowed']} open — {budget['why']}",
                         kind="gap")

    refused.extend(already_enrolled)
    for name in pending:
        try:
            candidate = draft(root, budget, ledger, name, workdir, now)
        except StepFailed as exc:
            refused.append({"class": name, "trigger": exc.step,
                            "detail": exc.diagnostic})
            continue
        target = Path(root) / CANDIDATES / f"{name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(candidate, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
        drafted.append({"class": name, "path": str(target.relative_to(root))})
        if file_cards:
            cards.append({"class": name, "card": file_card(
                board, "default", candidate, budget)})
    return {"header": _header(root, board, now, budget=budget),
            "body": {"drafted": drafted, "refused": refused, "cards": cards,
                     "budget": budget}}


def _header(root, board, now, budget=None):
    sha = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    seen = [row.get("observed_at")
            for rows in read_ledger(Path(root) / LEDGER).values()
            for row in rows if row.get("observed_at")]
    return {
        "capability": CAPABILITY,
        "schema": SCHEMA,
        "source": SOURCE.format(root=Path(root).name, sha=sha or "?"),
        "build": sha or None,
        "generated_at": _stamp(now),
        "content_checked_at": max(seen) if seen else None,
        "budget": ({k: budget[k] for k in ("allowed", "in_flight",
                                           "filed_in_window",
                                           "budget_cards_per_hour",
                                           "max_in_flight", "why")}
                   if budget else None),
    }


# --- self-test --------------------------------------------------------------


def fixture_repo(base):
    """A small git repo carrying the real permits and the real modules.

    It is not the live tree: the clone is cheap, and a defect planted here can
    never be mistaken for one in the repository.
    """
    root = Path(base) / "repo"
    (root / "testing").mkdir(parents=True)
    for name in ("autonomy_permit.py", "portability.py"):
        shutil.copy2(Path(__file__).resolve().parent / name, root / "testing" / name)
    (root / "wow-leveling" / "out" / "demo").mkdir(parents=True)
    (root / "wow-leveling" / "out" / "demo" / "plan.md").write_text(
        "# plan\nstep one\n", encoding="utf-8")
    (root / "docs" / "qa" / "autonomy" / "permits").mkdir(parents=True)
    for permit in ("stale-ruleset-clause", "stale-ruleset-paragraph",
                   "crlf-in-generated-artifact"):
        shutil.copy2(ROOT / PERMITS / f"{permit}.json",
                     root / "docs" / "qa" / "autonomy" / "permits" /
                     f"{permit}.json")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text(
        "name: pipeline\n", encoding="utf-8")
    (root / "testing" / "merge_pr.py").write_text("REQUIRED = ('pipeline',)\n",
                                                  encoding="utf-8")
    # Running a detector imports its siblings and writes __pycache__ into the
    # tree; without this the bytecode stages as a "file the fixer changed" and
    # the blast-radius check refuses a class for Python's own cache.
    (root / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"],
                 ["commit", "-q", "-m", "fixture"]):
        subprocess.run(["git", "-C", str(root), *args], env=env,
                       capture_output=True)
    return root


def _ledger_for(root, classes, times=2):
    """Two observations of a planted finding per class, from real detections."""
    rows = []
    for name in classes:
        box = Path(tempfile.mkdtemp(prefix="enrol-observe-"))
        try:
            planted_root = fixture_repo(box)
            plant(planted_root, name)
            seen = observe(planted_root, name)
            for index in range(times):
                rows.append({"class": name, "key": seen["findings"][0]["key"]
                             if seen["findings"] else f"{name}:?",
                             "observed_at": f"2026-12-05T12:0{index}:00Z",
                             "evidence": seen["stdout"][:80]})
        finally:
            shutil.rmtree(box, ignore_errors=True)
    return rows


def self_test():
    failures, count = [], []

    def check(name, condition, detail=""):
        count.append(name)
        if not condition:
            failures.append(f"{name}: {detail}")
        return condition

    now = _now("2026-12-05T12:30:00Z")
    budget = {"schema": "autonomy-budget/1", "measured_at": "2026-12-05T12:00:00Z",
              "throughput_cards_per_hour": 40.0, "budget_cards_per_hour": 30,
              "max_in_flight": 4, "window_seconds": 60,
              "budget_cards_per_window": 1}
    budget_doc = fill_budget_fixture(budget)

    with tempfile.TemporaryDirectory(prefix="enrol-selftest-") as tmp:
        root = fixture_repo(tmp)
        ledger_path = root / LEDGER
        rows = _ledger_for(root, sorted(CLASSES))
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        ledger_path.write_text("\n".join(json.dumps(row, sort_keys=True)
                                         for row in rows) + "\n", encoding="utf-8")

        ledger = read_ledger(ledger_path)
        for name in sorted(CLASSES):
            check(f"{name} recurs twice",
                  recurrence(ledger, name)["observations"] == 2, name)

        work = Path(tmp) / "work"
        work.mkdir()
        candidate = draft(root, budget_doc, ledger, "stale-ruleset-clause",
                          work, now)
        check("red-before exits 1 and prints the finding",
              candidate["proof"]["red_before"]["exit_code"] == 1
              and "stale-ruleset-clause" in candidate["proof"]["red_before"]["stdout"],
              str(candidate["proof"]["red_before"]))
        check("green-after exits 0 with zero findings",
              candidate["proof"]["green_after"]["exit_code"] == 0
              and _findings(candidate["proof"]["green_after"]["stdout"]) == [],
              str(candidate["proof"]["green_after"]))
        check("commands are recorded verbatim",
              candidate["proof"]["fix"]["command"].startswith(
                  "python3 testing/autonomy_permit.py --fix"), str(candidate))
        check("no enrolled_by or enrolled_at on a candidate",
              "enrolled_by" not in candidate and "enrolled_at" not in candidate,
              str(sorted(candidate)))
        check("the candidate owns every declared write",
              set(BINDINGS["writes"]) <= set(candidate), str(sorted(candidate)))
        check("blast radius is the file the fixer changed",
              candidate["blast_radius"]["files"] == ["testing/enrol-probe-clause.py"],
              str(candidate["blast_radius"]))

        # Trigger 1: one observation is not a class.
        thin = {"stale-ruleset-clause": ledger["stale-ruleset-clause"][:1]}
        try:
            draft(root, budget_doc, thin, "stale-ruleset-clause", work, now)
            check("a single sighting is refused", False, "drafted")
        except StepFailed as exc:
            check("a single sighting is refused", exc.step == "recurrence",
                  exc.step)

        # Trigger 2: no fixer, no red-then-green.
        spec = dict(CLASSES["crlf-in-generated-artifact"])
        CLASSES["broken-class"] = {"plant": spec["plant"],
                                   "detect": spec["detect"],
                                   "fix": ["python3", "-c", "raise SystemExit(1)"]}
        shutil.copy2(root / PERMITS / "crlf-in-generated-artifact.json",
                     root / PERMITS / "broken-class.json")
        thintwo = {"broken-class": [{"class": "broken-class", "key": "k"}] * 2}
        try:
            draft(root, budget_doc, thintwo, "broken-class", work, now)
            check("a fixer that fails is a refusal", False, "drafted")
        except StepFailed as exc:
            check("a fixer that fails is a refusal", exc.step == "fix",
                  f"{exc.step}: {exc.diagnostic[:200]}")
        CLASSES.pop("broken-class")

        # Trigger 3: a diff outside the permit's radius.
        spec = dict(CLASSES["crlf-in-generated-artifact"])
        CLASSES["radius-class"] = {"plant": {"path": "wow-leveling/out/x/plan.md",
                                             "bytes": b"a\r\nb\r\n"},
                                   "detect": spec["detect"], "fix": spec["fix"]}
        permit = json.loads((root / PERMITS / "crlf-in-generated-artifact.json")
                            .read_text(encoding="utf-8"))
        permit["class"] = "radius-class"
        permit["allowed_paths"] = ["*/tests/golden/*"]
        permit["max_findings"] = 5
        (root / PERMITS / "radius-class.json").write_text(
            json.dumps(permit), encoding="utf-8")
        threethree = {"radius-class": [{"class": "radius-class", "key": "k"}] * 2}
        try:
            draft(root, budget_doc, threethree, "radius-class", work, now)
            check("a diff outside allowed_paths is refused", False, "drafted")
        except StepFailed as exc:
            check("a diff outside allowed_paths is refused",
                  exc.step == "blast-radius", f"{exc.step}: {exc.diagnostic[:200]}")
        CLASSES.pop("radius-class")

        # Trigger 4: an owner-gated word in the fix.
        check("an owner-gated diff is refused",
              bool(OWNER_GATED_RE.search("+ password = 'hunter2'")), "no match")
        check("a plain prose diff is not flagged",
              not OWNER_GATED_RE.search("+ the ruleset requires three checks"),
              "false positive")
        try:
            check_owner_gate("+ password = 'hunter2'", [])
            check("an owner-gated line never reaches a candidate", False, "passed")
        except StepFailed as exc:
            check("an owner-gated line never reaches a candidate",
                  exc.step == "owner-gated", exc.step)

        # Trigger 3, second half: the run may not change more files than its
        # permit allows, even when every file is inside the scope.
        try:
            check_blast_radius({"allowed_paths": ["*/out/*"], "max_findings": 1},
                               ["a/out/x.md", "a/out/y.md"], "many")
            check("a fix over max_findings is refused", False, "passed")
        except StepFailed as exc:
            check("a fix over max_findings is refused",
                  exc.step == "blast-radius", exc.step)

        # Gate: a class already enrolled for auto-merge is never re-proposed;
        # a Class B permit is the backlog this generator exists to draft.
        keep, skipped = filter_unenrolled(
            ["stale-ruleset-paragraph", "stale-ruleset-clause"],
            {"stale-ruleset-paragraph": "stale-ruleset-paragraph.json"})
        check("an auto-merge class is skipped",
              skipped == ["stale-ruleset-paragraph"], str(skipped))
        check("a Class B class survives the filter",
              keep == ["stale-ruleset-clause"], str(keep))
        enrolled = enrolled_classes(root)
        check("enrolment is the auto_merge ruling, not the permit file",
              enrolled.get("stale-ruleset-paragraph")
              == "stale-ruleset-paragraph.json"
              and "crlf-in-generated-artifact" not in enrolled, str(enrolled))
        mismatch = root / PERMITS / "renamed.json"
        shutil.copy2(root / PERMITS / "crlf-in-generated-artifact.json", mismatch)
        check("a filename that disagrees with its class field is a finding",
              any("renamed.json" in row
                  for row in enrolled_classes(root).get("_mismatch", [])),
              str(enrolled_classes(root)))
        mismatch.unlink()

        # One enrolled and one novel class: exactly one candidate, and the
        # enrolled one is reported rather than silently dropped.
        board = fixture_board(Path(tmp) / "board.db")
        bud = fixture_budget(Path(tmp) / "budget.json")
        mixed_path = root / "docs/qa/autonomy/mixed.jsonl"
        mixed_path.write_text(
            "\n".join(json.dumps(row, sort_keys=True) for row in
                      ledger["stale-ruleset-paragraph"][:2]
                      + ledger["stale-ruleset-clause"][:2]) + "\n",
            encoding="utf-8")
        report = run(root, "fixture", str(mixed_path), now, file_cards=False,
                     budget_path=bud, workdir=work, db=board)
        check("one enrolled and one novel class draft exactly one candidate",
              [row["class"] for row in report["body"]["drafted"]]
              == ["stale-ruleset-clause"], str(report["body"]["drafted"]))
        check("the enrolled class is reported as already-enrolled",
              ("stale-ruleset-paragraph", "already-enrolled") in
              [(row["class"], row["trigger"]) for row in report["body"]["refused"]],
              str(report["body"]["refused"]))

        # The batch is refused whole when the board has no room for it.
        tight = fixture_budget(Path(tmp) / "tight.json", budget_cards_per_window=0)
        try:
            run(root, "fixture", str(mixed_path), now, file_cards=False,
                budget_path=tight, workdir=work, db=board)
            check("a budget that cannot hold the batch refuses it", False, "filed")
        except StepFailed as exc:
            check("a budget that cannot hold the batch refuses it",
                  exc.step == "budget", f"{exc.step}: {exc.diagnostic[:200]}")

        # Gate: no measured budget refuses the run. Tested on the gate itself
        # rather than through run(), because a hermetic fixture has no board.
        import fill_budget as _fb
        try:
            _fb.gate("loadtest-x", "enrol:", now=now, need=1,
                     path=root / "docs/qa/autonomy/no-such-budget.json")
            check("no budget refuses the run", False, "ran")
        except _fb.BudgetGap:
            check("no budget refuses the run", True)

    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    if failures:
        return 2
    print(f"PASS self-test: {len(count)} checks on a planted fixture")
    return 0


def fill_budget_fixture(budget):
    """The budget document a draft pass carries into a card body."""
    return dict(budget)


def fixture_board(path):
    """An empty board database with the rows the budget gate reads."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE tasks (id TEXT, title TEXT, status TEXT, "
                 "created_at INTEGER, completed_at INTEGER)")
    conn.commit()
    conn.close()
    return Path(path)


def fixture_budget(path, **overrides):
    doc = {"schema": "autonomy-budget/1",
           "measured_at": "2026-12-05T12:00:00Z",
           "throughput_cards_per_hour": 40.0, "budget_cards_per_hour": 30,
           "max_in_flight": 4, "window_seconds": 60,
           "budget_cards_per_window": 5, "max_age_hours": 168}
    doc.update(overrides)
    Path(path).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
    return Path(path)


def path_clone(root, base, name):
    dest = Path(base) / name
    shutil.copytree(root, dest)
    return dest


# The stable keys the detectors print for the files the draft loop plants. The
# ledger is an input, not an output: these keys are what recurrence counts, and
# the replay expectation is written from the class partition, never from a run.
REPLAY_KEYS = {
    "crlf-in-generated-artifact":
        "crlf-in-generated-artifact:wow-leveling/out/enrol-probe/plan.md",
    "stale-ruleset-clause":
        "stale-ruleset-clause:testing/enrol-probe-clause.py:1",
    "stale-ruleset-paragraph":
        "stale-ruleset-paragraph:testing/enrol-probe-paragraph.py:1-7",
}


def replay_fixture(path, as_json=False):
    """Replay a draft pass on a hermetic fixture and compare its report.

    The fixture is assembled from the repository's own modules and permits; the
    expectation is the partition (two Class B classes draft, the Class A one is
    already enrolled), written from CLOSED-LOOP.md rather than dumped from a run.
    """
    p = Path(path)
    if not p.is_file():
        print(f"gap: no expectation at {p}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="enrol-replay-") as tmp:
        tmp = Path(tmp)
        root = fixture_repo(tmp)
        rows = []
        for name in sorted(CLASSES):
            for index in range(2):
                rows.append({"class": name, "key": REPLAY_KEYS[name],
                             "observed_at": f"2026-12-05T12:0{index}:00Z",
                             "evidence": "replay fixture", "source": "fixture"})
        ledger_path = root / LEDGER
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        ledger_path.write_text(
            "\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n",
            encoding="utf-8")
        board = fixture_board(tmp / "board.db")
        budget = fixture_budget(tmp / "budget.json")
        work = tmp / "work"
        work.mkdir()
        try:
            doc = run(root, "fixture", str(ledger_path),
                      _now("2026-12-05T12:30:00Z"), file_cards=False,
                      budget_path=budget, workdir=work, db=board)
            replay(doc, p, new_ctx())
        except StepFailed as exc:
            if as_json:
                print(json.dumps(exc.doc(), indent=2, sort_keys=True))
            else:
                print(f"FAIL replay at step {exc.step!r}: {exc.diagnostic}",
                      file=sys.stderr)
            return 2
    print(f"PASS replay: {p}")
    return 0


# --- CLI --------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(description="draft permit candidates")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--class", dest="class_name",
                        help="one class, default every class in the ledger")
    parser.add_argument("--board", default="notthott")
    parser.add_argument("--db", help="board database path (fixture or replay)")
    parser.add_argument("--findings", default=str(LEDGER))
    parser.add_argument("--source", default="observe",
                        help="label written into each ledger row")
    parser.add_argument("--now", help="ISO instant; keeps the clock out of a run")
    parser.add_argument("--observe", action="store_true",
                        help="run the detectors on --root and append findings")
    parser.add_argument("--plant", action="store_true",
                        help="plant the class's defect in --root (tests/phase 3)")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--no-file", action="store_true", dest="no_file")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true", dest="self_test")
    parser.add_argument("--replay", metavar="EXPECTED.json")
    parser.add_argument("--check-bindings", action="store_true",
                        dest="check_bindings")
    parser.add_argument("--deopt", action="store_true")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    args = parser.parse_args(argv)
    now = _now(args.now)

    if args.header:
        header = _header(Path(args.root), args.board, now)
        print(json.dumps({"header": header}, indent=2, sort_keys=True))
        return 0
    if args.self_test:
        return self_test()
    if args.replay and not (args.draft or args.observe or args.plant):
        return replay_fixture(Path(args.replay), as_json=args.json)
    if args.deopt and not (args.draft or args.observe):
        print(json.dumps({"plan": STEPS, "capability": CAPABILITY,
                          "bindings": BINDINGS}, indent=2, sort_keys=True))
        return 0
    if not (args.plant or args.observe or args.draft or args.check_bindings):
        parser.error("one of --plant, --observe, --draft or --check-bindings "
                     "is required")

    root = Path(args.root)
    if args.plant:
        name = args.class_name or ""
        if name not in CLASSES:
            parser.error(f"--plant needs --class in {sorted(CLASSES)}")
        print(f"planted {plant(root, name)}")
        return 0
    if args.observe:
        names = [args.class_name] if args.class_name else sorted(CLASSES)
        total = 0
        for name in names:
            seen = observe(root, name)
            total += append_ledger(root / args.findings, name, seen["findings"],
                                   now, source=args.source)
        print(f"observed {total} finding(s) into {args.findings}")
        return 0

    ctx = new_ctx()
    use(ctx, "root", str(root))
    use(ctx, "class", args.class_name or "*")
    use(ctx, "findings", args.findings)
    use(ctx, "board", args.board)
    use(ctx, "now", _stamp(now))
    try:
        workdir = Path(tempfile.mkdtemp(prefix="enrol-work-"))
        try:
            doc = run(root, args.board, args.findings, now, only=args.class_name,
                      file_cards=not (args.no_file or
                                      (args.check_bindings and not args.draft)),
                      workdir=workdir, db=args.db)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    except StepFailed as exc:
        if args.deopt:
            print(json.dumps(exc.doc(), indent=2, sort_keys=True))
        else:
            print(f"FAIL {exc.kind} at step {exc.step!r}: {exc.diagnostic}",
                  file=sys.stderr)
            print(f"  proven: {exc.done or ['(nothing)']}", file=sys.stderr)
        return 3 if exc.step == "budget" else 2

    if args.replay:
        replay(doc, args.replay, ctx)
    if args.check_bindings:
        audit_bindings(root, args, doc, now, ctx)
    doc["header"]["bindings"] = {"read": ctx["bindings"],
                                 "writes": BINDINGS["writes"]}
    if args.json:
        print(json.dumps(doc, indent=2, sort_keys=True))
    else:
        body = doc["body"]
        for row in body["drafted"]:
            print(f"drafted {row['class']} -> {row['path']}")
        for row in body["refused"]:
            print(f"refused {row['class']} ({row['trigger']}): {row['detail']}",
                  file=sys.stderr)
        for row in body["cards"]:
            print(f"card {row['card']} enrol: {row['class']}")
        if body.get("budget"):
            print(f"budget: {body['budget']['allowed']} slot(s) — "
                  f"{body['budget']['why']}")
    return 0 if doc["body"]["drafted"] else 1


def replay(doc, path, ctx):
    p = Path(path)
    if not p.is_file():
        raise StepFailed("replay", {}, f"no expectation at {p}", ctx["done"],
                         kind="gap")
    expected = json.loads(p.read_text(encoding="utf-8"))
    body = doc["body"]
    got = {"drafted": [row["class"] for row in body["drafted"]],
           "refused": [[row["class"], row["trigger"]]
                       for row in body["refused"]]}
    for field, want in sorted(expected.get("body", {}).items()):
        if got.get(field) != want:
            raise StepFailed("replay", {}, f"body {field!r}: expected {want!r}, "
                             f"got {got.get(field)!r}", ctx["done"])
    for field, want in sorted(expected.get("header", {}).items()):
        if want == "*":
            continue
        if doc["header"].get(field) != want:
            raise StepFailed("replay", {}, f"header {field!r}: expected "
                             f"{want!r}, got {doc['header'].get(field)!r}",
                             ctx["done"])


def audit_bindings(root, args, doc, now, ctx):
    """Each varying read must move the answer it claims to change.

    Compared on the body, never the header: `generated_at` moves on every run
    by design, and would make an unbound read look bound.
    """
    base = json.dumps(doc["body"], sort_keys=True)
    clock = _now(args.now) if args.now else _now(None)
    probes = {
        "class_name": {"class_name": "stale-ruleset-clause"},
        "findings": {"findings": "docs/qa/autonomy/absent.jsonl"},
        "board": {"board": "no-such-board", "db": None},
        "now": {"now": _stamp(clock.replace(day=1))},
    }
    for name, patch in sorted(probes.items()):
        alt = argparse.Namespace(**{**vars(args), **patch})
        workdir = Path(tempfile.mkdtemp(prefix="enrol-bind-"))
        try:
            try:
                twin = run(root, alt.board, alt.findings,
                           _now(alt.now), only=alt.class_name, file_cards=False,
                           workdir=workdir, db=alt.db)
            except StepFailed as exc:
                moved = json.dumps(exc.doc(), sort_keys=True) != base
            else:
                moved = json.dumps(twin["body"], sort_keys=True) != base
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        if not moved:
            raise StepFailed("bindings", {}, f"read {name!r} appears unbound: "
                             f"{patch!r} produced the same answer",
                             ctx["done"])
        print(f"PASS binding {name}: {patch!r} moves the answer")


if __name__ == "__main__":
    sys.exit(main())
