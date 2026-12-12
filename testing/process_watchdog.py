#!/usr/bin/env python3
"""process_watchdog.py — did a capability script carry its proof?

A capability script can be written, cited in a plan, and never exercised: no
self-test run, no replay against a fixture with a stated source, no declared
BINDINGS. Nothing in the repository could tell that apart from work that was
actually proven, because "it was tested" and "here is the run" produce the same
prose.

The gate checks the proof, not the prose. It requires no skill to be loaded or
named: the skill-use contract was retired on 2026-12-11.

This gate reads the artifact and asks for the proof. It has three scopes, and
each one is responsible for a different question — none is a second copy of
another:

    card     review time. The card's body **and its comment thread** must carry a
             machine-readable proof for every capability script the card touched,
             or a one-line `not-applicable` reason. Uncommitted work is evidence:
             review happens before the commit exists.
    pr       CI. The pull request body only (comments are not the reviewed
             bytes), the diff from the event's base to its head, HEAD equal to
             the head sha, and a clean tree. A PR is bytes, not a workspace.
    session  the compaction window. Read-only, and now inert: with no skill
             contract a transcript proves nothing this gate can check, so the
             scope records not-applicable instead of a finding.

What the proof has to contain is fixed, not interpreted:

    Script: testing/foo.py
    Self-test: python3 testing/foo.py --self-test
    Replay: python3 testing/foo.py --replay testing/fixtures/foo.json
    Fixture source: testing/fixtures/foo.json, rows hand-checked from farm.csv
    Bindings: python3 testing/foo.py --check-bindings
    Header: python3 testing/foo.py --header

    Attack: replay a verdict under a second item id
    Attack command: python3 testing/foo.py --attack replay-second-id
    Attack output: exit 1, "self-test: 7/8 checks passed" (the seventh is the id)
    Forced change: the cache key now hashes the item id, so a replayed id misses

    Not-applicable: docs-only: two paragraphs in docs/qa, no script

A field's value is its line and any continuation lines directly after it
(indented text or a fenced block), so an attack's observed output can be
quoted verbatim. A blank line ends a block, and the two shape faults that cost
the most are refused **by name** rather than by symptom:

    block-truncated             a blank line inside a block, so the fields after
                                it are present in the body and read as absent.
                                The finding names the stranded fields.
    evidence-mismatched-script  the `Script:` a block names is not the script its
                                command runs, or is not a path the diff touches.
                                The finding names both scripts. An
                                `Attack command:` whose tokenizer-visible script
                                is outside the changed set — including an
                                absolute or `..`-escaping path — is refused by
                                the same code before an adjudication item is
                                built (2026-12-11).

The watchdog **runs** the declared commands, so a proof is a measurement, not a
claim: `--self-test` must exit 0 and print an assertion count or a planted-defect
line; `--replay` must pass against a fixture whose own `source` names where the
rows came from; the script must declare `BINDINGS` and `--check-bindings` must
pass; the header must carry an origin and an age. What no script can settle about
an adversarial block — whether the output is what the command observed, and did
the attack force the named change — is sent to `agy`, batched with every other
ambiguous item on the same card into **one** content-addressed call; only the
consistency a tokenizer can decide is refused by name first.

Fail closed. An unreachable, throttled or slow adjudicator is
`adjudicator-unavailable` and never a pass. That makes `agy` a named single point
of failure for promotion: a stopped board is honest, a green board that skipped
its checks is not. `docs/qa/PREFLIGHT.md` shows the block shapes and the codes.

    python3 testing/process_watchdog.py --scope card --card t_787d422d
    python3 testing/process_watchdog.py --scope pr --event "$GITHUB_EVENT_PATH"
    python3 testing/process_watchdog.py --scope session --session <id>
    python3 testing/process_watchdog.py --self-test
    python3 testing/process_watchdog.py --replay testing/fixtures/process-watchdog/replay.json
    python3 testing/process_watchdog.py --check-bindings
    python3 testing/process_watchdog.py --header

Exit codes: 0 pass or not-applicable, 1 blocked by a finding, 2 usage or a failed
self-test/replay, 3 blocked because the adjudicator could not answer. A dry run
that would need adjudication exits 3: it cannot be used as a pass.

Standard library only. The clock is read once in `main()`; `assess()` takes it as
an argument, so the self-test and the replay are deterministic.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agy_verdict  # noqa: E402  (sibling module)

SCHEMA = "process-watchdog/1"
# No skill names: the skill-use contract was retired on 2026-12-11.
DEFAULT_TIMEOUT = 120                 # one proof command
ADJUDICATION_TIMEOUT = 300            # the decision record's call shape
DEFAULT_CONFIG = Path.home() / ".hermes" / "config.yaml"
DEFAULT_STATE_DB = Path.home() / ".hermes" / "state.db"

# The fields this gate is built on. `--check-bindings` re-runs with a sentinel in
# each varying read and requires the document to move: a read hard-coded into the
# module would keep answering the first card while every other gate stayed green.
BINDINGS = {
    "reads": {
        "body": "card body plus comment thread, or the PR body; varies with the subject",
        "changed": "the changed-path list diffed from the base; varies with the branch",
        "verdicts": "the cached adjudication keyed by the evidence bundle; varies with the proof",
    },
    "writes": ["scope", "subject", "changed_paths", "capability_paths", "proofs",
               "not_applicable", "items", "adjudication", "findings", "verdict"],
}

# A capability script answers a question over data. Gates, fixtures, stress
# harnesses and process tools do not, and are excluded by name; the exclusion is
# a list rather than a mood so a new gate cannot quietly become a capability.
# The highway toll scripts are named for the same reason: they run and compare
# gate lanes, declare no BINDINGS, and answer no player question (t_0625a339).
CAPABILITY_EXCLUDE = re.compile(
    r"(?i)(^|/)(tests?|fixtures|__pycache__|vendor)/"
    r"|(^|/)test_[^/]*\.py$|_test\.py$|_gate\.py$|_eval\.py$|_stress\.py$|"
    r"_contract\.py$|_census\.py$|"
    r"^testing/(?:merge_pr|land|promote|worktree_sweep|changelog|serve|"
    r"page_gallery|roadmap_snapshot|loop_watchdog|torture_loop|torture_probe|"
    r"ask_eval|site_gates|docs_gate|precedence_gate|money_contract|numbers_gate|"
    r"provenance_gate|link_gate|mapping_gate|absence_gate|design_gate|vendor_gate|"
    r"capability_gate|question_gate|learning_gate|portability|refusal_census|"
    r"search_eval|import_stress|auction_stress|auction_plan_fixture|data_census|"
    r"census|issue_links|addon_release|autonomy_check|autonomy_permit|"
    r"autonomy_runner|live_read|ci_steps|gates|gates_parity|highway)\.py$")
CAPABILITY_PATH = re.compile(r"(?i)^(?:testing/[^/]+\.py|wow-[a-z]+/router/scripts/.+\.py)$")
# Frozen-identity registry for wow-site capability scripts (Cubert verdict C,
# t_60f733ed): a `wow-site/*.py` earns capability classification only by being
# named here, never by merely declaring `BINDINGS`. The census in
# `wow_site_census_drifts()` — wired into `testing/site_gates.py`, which runs
# on wow-site PRs — keeps this set equal to the wow-site files declaring a
# top-level `BINDINGS`, so drift in either direction is a named gate failure
# rather than a silent proof gap. `CAPABILITY_EXCLUDE` still wins over both.
WOW_SITE_CAPABILITIES = frozenset({'wow-site/drop_heatmap.py'})
# The true classification rule, stated for the adjudicator in `_na_item`: a
# path qualifies when it matches an existing zone above OR is registered
# here, and is always minus `CAPABILITY_EXCLUDE`.
CAPABILITY_DEFINITION = (
    f"{CAPABILITY_PATH.pattern} or a path in WOW_SITE_CAPABILITIES "
    f"{sorted(WOW_SITE_CAPABILITIES)}, always minus CAPABILITY_EXCLUDE")

# A proof block opens on the field that names its subject — `Script:`, or
# `Capability:` so the wrong-field fault is still named as such — and an attack
# record opens on `Attack:`. The `Skill-use:` header lines this gate used to
# require were retired with the skills on 2026-12-11.
BLOCK_DET = re.compile(r"^\s*(?:script|capability)\s*:\s*\S", re.I)
BLOCK_ADV = re.compile(r"^\s*attack\s*:\s*\S", re.I)
NA_LINE = re.compile(r"^\s*(?:skill-use:\s*)?(?:\*\*)?not-applicable(?:\*\*)?"
                     r"\s*[—:-]+\s*(.+?)\s*$", re.I)
PLAN_LINE = re.compile(r"^\s*(?:\*\*)?plan(?:\*\*)?\s*:\s*(\S.*)$", re.I)
FIELD = re.compile(r"^\s*([A-Za-z][A-Za-z -]{1,30}):\s*(.*)$")
HEADING = re.compile(r"^\s*#{1,6}\s")
# The fields each block carries, in the order the contract prints them. One
# table names both what is required and what a blank line strands, so the two
# readings cannot drift apart.
DET_FIELDS = ("script", "self-test", "replay", "fixture source", "bindings", "header")
ADV_FIELDS = ("attack", "attack command", "attack output", "forced change")
# "38/38 checks passed", "9 planted defects, all named", "12 assertions". A
# self-test that prints "ok" only has asserted nothing this gate can see.
ASSERTION = re.compile(
    r"(?i)\b[1-9]\d*\s*(?:/\s*\d+\s*)?(?:checks?|planted|defects?|canar(?:y|ies)"
    r"|assertions?|cases?)\b|"
    r"\b(?:planted|checks?|assertions?|defects?)\D{0,12}[1-9]\d*\b")
PLACEHOLDER = re.compile(r"(?i)^(?:n/?a|none|tbd|todo|\.\.\.|<[^>]*>)$")
# An interpreter token: `python`, `python3`, `python3.12`, or a path to one.
PYTHON = re.compile(r"(?i)^(?:.*/)?python(?:3(?:\.\d+)?)?$")

PROOF_RULE = """The repository requires proof that a capability script was exercised.
For every capability script a change touches:
  proof block — the script's --self-test exits 0 and prints an assertion count
  or planted-defect line; --replay exits 0 against a fixture whose own `source`
  names where its rows came from (never a dump of the script's own output); the
  script declares BINDINGS and --check-bindings exits 0; the provenance header
  names a source and an age. A not-applicable claim is true only when the
  changed paths contain no capability script.
  attack block — at least one attack recorded with the exact command and the
  observed output, and one named change that attack forced in the plan.
A claim not established by the evidence is FALSE; evidence that does not settle
it is UNDECIDED. Both block promotion."""

NOT_APPLICABLE_MIN = 12
ATTACK_MIN = {"attack": 8, "attack command": 10, "attack output": 20,
              "forced change": 12}


# --- small helpers ----------------------------------------------------------

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def finding(code: str, detail: str = "", path: str = "") -> dict:
    row = {"code": code, "detail": detail}
    if path:
        row["path"] = path
    return row


def codes(findings: list[dict]) -> list[str]:
    return sorted(row["code"] for row in findings)


def last_json(text: str) -> dict | None:
    """The last JSON object printed. Gates often print a line first."""
    text = (text or "").strip()
    try:
        document = json.loads(text)
        return document if isinstance(document, dict) else None
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                document = json.loads(line)
                return document if isinstance(document, dict) else None
            except ValueError:
                continue
    return None


def content_age(root: Path, changed: list[str]) -> str:
    """The newest mtime among the changed paths that exist, in UTC.

    The header's age is the artifact's, not the clock's: a run at midnight over
    a file written at noon must not claim the file was checked at midnight.
    """
    newest = 0.0
    for path in changed:
        try:
            newest = max(newest, (Path(root) / path).stat().st_mtime)
        except OSError:
            continue
    if not newest:
        return ""
    return datetime.fromtimestamp(newest, timezone.utc).isoformat(timespec="seconds")


def header_document(now: str, content_checked_at: str = "") -> dict:
    try:
        build = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short",
                                "HEAD"], capture_output=True, text=True,
                               timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    return {"header": {"source": "testing/process_watchdog.py",
                       "build": build or "no-git",
                       "generated_at": now,
                       "content_checked_at": content_checked_at or now,
                       "bindings": BINDINGS}}


# --- the body ---------------------------------------------------------------

def parse_body(body: str) -> dict:
    """Every proof block, plus the plan and not-applicable claims.

    A block opens on `Script:` (capability proof) or `Attack:` (attack record);
    the `Skill-use:` header it used to open on was retired on 2026-12-11.

    A field's value is its line and any continuation lines directly after it
    (indented text or a fenced block), so an attack's observed output can be
    quoted verbatim. A blank line ends a block. A block whose blank line is
    followed by more of its own field names is recorded in `truncated`: the
    reader stops at the header, and the fields after the gap would otherwise be
    reported as absent when they are present.
    """
    parsed = {"deterministic": [], "adversarial": [], "not_applicable": None,
              "plan": "", "truncated": []}
    lines = (body or "").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        na = NA_LINE.match(line)
        if na:
            parsed["not_applicable"] = na.group(1).strip()
        plan = PLAN_LINE.match(line)
        if plan and not parsed["plan"]:
            parsed["plan"] = plan.group(1).strip()
        kind = ("deterministic" if BLOCK_DET.match(line)
                else "adversarial" if BLOCK_ADV.match(line) else None)
        if kind:
            # The opening field is read here, not by `_read_block`: a reader
            # that started on it would stop there and never advance the index.
            block, index = _read_block(lines, index + 1)
            opening = FIELD.match(line)
            if opening:
                block = {opening.group(1).strip().lower():
                         opening.group(2).strip(), **block}
            stranded = _stranded_fields(lines, index, kind)
            if stranded:
                parsed["truncated"].append({"kind": kind, "fields": stranded})
            parsed[kind].append(block)
            continue
        index += 1
    return parsed


def _stranded_fields(lines: list[str], index: int, kind: str) -> list[str]:
    """Field names that follow the blank line which ended a block.

    Read-only lookahead. A blank line starts the scan; the first line that is
    neither blank nor one of this block's own field names ends it, so prose, a
    fence, a heading or the next proof block is never claimed as a
    continuation.
    """
    expected = DET_FIELDS if kind == "deterministic" else ADV_FIELDS
    found: list[str] = []
    cursor = index
    while cursor < len(lines):
        line = lines[cursor]
        if not line.strip():
            cursor += 1
            continue
        if (BLOCK_DET.match(line) or BLOCK_ADV.match(line) or NA_LINE.match(line)
                or HEADING.match(line) or PLAN_LINE.match(line)):
            break
        field = FIELD.match(line)
        if field and not line[:1].isspace():
            name = field.group(1).strip().lower()
            if name not in expected:
                break
            found.append(name)
            cursor += 1
            continue
        break
    return found


def _read_block(lines: list[str], index: int) -> tuple[dict, int]:
    block: dict[str, str] = {}
    current = None
    in_fence = False
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            index += 1
            continue
        if not stripped and not in_fence:
            break
        if not in_fence and (BLOCK_DET.match(line) or BLOCK_ADV.match(line)
                             or HEADING.match(line)):
            break
        field = None if in_fence else FIELD.match(line)
        if field and not line[:1].isspace():
            current = field.group(1).strip().lower()
            block[current] = field.group(2).strip()
        elif in_fence or line[:1].isspace():
            if current:
                block[current] = (block.get(current, "") + "\n" + stripped).strip()
        index += 1
    return block, index


def capability_paths(changed: list[str]) -> list[str]:
    """Executable answer surfaces, not gates, tests, fixtures or process tools.

    A path qualifies when it matches an existing zone (`testing/*.py` or
    `wow-*/router/scripts/**.py`) OR is registered in
    `WOW_SITE_CAPABILITIES`, and always minus `CAPABILITY_EXCLUDE`. The
    wow-site side is registry-gated on purpose: an unregistered
    `wow-site/*.py` is never a capability merely for existing (or for
    declaring `BINDINGS` — that drift is the census's to name, in
    `wow_site_census_drifts()`), and a registered script stripped of its
    `BINDINGS` is still a capability (and then fails
    `deterministic-no-bindings` if a proof block is offered for it).
    """
    found = []
    for path in changed:
        path = path.replace("\\", "/").lstrip("./")
        if ((CAPABILITY_PATH.match(path) or path in WOW_SITE_CAPABILITIES)
                and not CAPABILITY_EXCLUDE.search(path)):
            found.append(path)
    return sorted(dict.fromkeys(found))


def wow_site_bindings_paths(site_dir: Path) -> set[str]:
    """`wow-site/*.py` files declaring a top-level `BINDINGS`, by AST.

    A text search would count a `BINDINGS` mention in a comment, a docstring
    or a nested scope; only a module-level assignment to the name `BINDINGS`
    is the declaration the frozen registry mirrors. An unparseable file
    declares nothing here — if it was registered, the census names it under
    the registered-but-gone/BINDINGS-less drift.
    """
    found: set[str] = set()
    site_dir = Path(site_dir)
    if not site_dir.is_dir():
        return found
    for path in sorted(site_dir.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"),
                             filename=str(path))
        except (OSError, SyntaxError, ValueError):
            continue
        for node in tree.body:
            if isinstance(node, ast.Assign):
                targets: list[ast.expr] = list(node.targets)
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            else:
                continue
            if any(isinstance(target, ast.Name) and target.id == "BINDINGS"
                   for target in targets):
                found.add(f"wow-site/{path.name}")
                break
    return found


def wow_site_census_drifts(root: Path | None = None,
                           site_dir: Path | None = None,
                           registry=WOW_SITE_CAPABILITIES) -> list[str]:
    """Named drifts between the wow-site `BINDINGS` set and the registry.

    `testing/site_gates.py` runs this on every wow-site PR
    (`wow-site-capability-census`), so a new capability script cannot gain
    `BINDINGS` — or shed them — without either joining
    `WOW_SITE_CAPABILITIES` or going red by name. Both drifts are named:
    an `unregistered-BINDINGS` file, and a `registered-but-gone/BINDINGS-less`
    registered path (missing from the tree, or present with no top-level
    `BINDINGS`).
    """
    site = (Path(site_dir) if site_dir is not None
            else (Path(root) if root is not None else ROOT) / "wow-site")
    declared = wow_site_bindings_paths(site)
    registered = set(registry)
    drifts = []
    for path in sorted(declared - registered):
        drifts.append(
            f"unregistered-BINDINGS {path}: declares a top-level BINDINGS "
            f"but is not in WOW_SITE_CAPABILITIES; register it there or "
            f"remove its BINDINGS")
    for path in sorted(registered - declared):
        drifts.append(
            f"registered-but-gone/BINDINGS-less {path}: is in "
            f"WOW_SITE_CAPABILITIES but is missing or declares no top-level "
            f"BINDINGS; restore its BINDINGS or unregister it")
    return drifts


# --- running a proof --------------------------------------------------------

def run_command(command: str, root: Path, timeout: int = DEFAULT_TIMEOUT) -> dict:
    try:
        proc = subprocess.run(command, shell=True, cwd=str(root),
                              capture_output=True, text=True, timeout=timeout)
        return {"command": command, "exit": proc.returncode, "timed_out": False,
                "output": (proc.stdout + proc.stderr)[-4000:]}
    except subprocess.TimeoutExpired:
        return {"command": command, "exit": 124, "timed_out": True,
                "output": f"timed out after {timeout}s"}
    except OSError as exc:
        return {"command": command, "exit": 127, "timed_out": False,
                "output": str(exc)}


def _flag_value(command: str, flag: str) -> str:
    try:
        parts = shlex.split(command)
    except ValueError:
        return ""
    for position, token in enumerate(parts):
        if token == flag and position + 1 < len(parts):
            return parts[position + 1]
        if token.startswith(flag + "="):
            return token.split("=", 1)[1]
    return ""


def executed_scripts(command: str) -> list[str]:
    """The script paths a command actually runs, one hop after an interpreter.

    `shlex.split(..., comments=True)` drops a trailing `# ...`, and that is the
    whole difference between a proof and a comment: an authored attack on
    2026-12-05 ran `testing/other.py` while naming `testing/demo.py` in a shell
    comment, and a substring check called the command a match. The check is
    therefore the script after `python3`, not the text of the line.
    """
    try:
        tokens = shlex.split(command, comments=True)
    except ValueError:
        return []
    found: list[str] = []
    for index, token in enumerate(tokens):
        if not PYTHON.match(token):
            continue
        for follow in tokens[index + 1:]:
            if follow.startswith("-"):
                continue
            found.append(follow)
            break
    return found


def check_deterministic(block: dict, root: Path, run=run_command,
                        timeout: int = DEFAULT_TIMEOUT) -> tuple[list, dict]:
    findings: list[dict] = []
    outputs = {}
    script = (block.get("script") or "").strip()
    if not script:
        findings.append(finding("deterministic-missing-script",
                                "the block names no Script:"))
    elif not (Path(root) / script).is_file():
        findings.append(finding("deterministic-script-missing",
                                f"{script} is not in the tree", script))
    for key in ("self-test", "replay", "bindings", "header"):
        command = (block.get(key) or "").strip()
        if not command:
            findings.append(finding(f"deterministic-missing-{key}",
                                    f"no {key.title()}: line", script))
            continue
        if script:
            ran = executed_scripts(command)
            wrong = [path for path in dict.fromkeys(ran) if path != script]
            if wrong:
                findings.append(finding(
                    "evidence-mismatched-script",
                    f"`{key}` runs {', '.join(wrong)}, but the block "
                    f"names Script: {script}", script))
            elif not ran and script not in command:
                findings.append(finding(
                    "evidence-mismatched-script",
                    f"`{key}` runs no script this gate can see and does "
                    f"not name {script}: {command.strip()[:120]}", script))
        result = run(command, root, timeout)
        outputs[key] = result
        if result["timed_out"]:
            findings.append(finding(f"deterministic-{key}-timeout",
                                    f"{timeout}s passed without an answer", script))
        elif result["exit"] != 0:
            findings.append(finding(f"deterministic-{key}-failed",
                                    f"exit {result['exit']}: "
                                    f"{result['output'].strip()[-240:]}", script))
    self_out = (outputs.get("self-test") or {}).get("output", "")
    if outputs.get("self-test") and not ASSERTION.search(self_out):
        findings.append(finding("deterministic-self-test-asserts-nothing",
                                "the self-test printed no assertion count or "
                                "planted-defect line; a self-test that cannot "
                                "fail proves nothing", script))
    replay_command = (block.get("replay") or "")
    fixture_arg = _flag_value(replay_command, "--replay")
    if replay_command and not fixture_arg:
        findings.append(finding("deterministic-replay-no-fixture",
                                "--replay names no fixture", script))
    elif fixture_arg:
        fixture = Path(fixture_arg)
        if not fixture.is_absolute():
            fixture = Path(root) / fixture
        if not fixture.is_file():
            findings.append(finding("deterministic-replay-fixture-missing",
                                    f"{fixture} does not exist", script))
        else:
            try:
                data = json.loads(fixture.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = None
            source = str((data or {}).get("source") or "").strip() if isinstance(data, dict) else ""
            if not source:
                findings.append(finding("deterministic-replay-fixture-names-no-source",
                                        f"{fixture_arg} carries no `source`; a "
                                        f"fixture dumped from the tool's own "
                                        f"output is not an expectation", script))
            elif PLACEHOLDER.match(source) or re.fullmatch(
                    r"(?i)(tool output|generated|self|dump|output)", source):
                findings.append(finding("deterministic-replay-fixture-names-no-source",
                                        f"{fixture_arg} names {source!r} as its "
                                        f"source", script))
    declared_source = (block.get("fixture source") or "").strip()
    if not declared_source:
        findings.append(finding("deterministic-missing-fixture-source",
                                "no `Fixture source:` line says where the "
                                "expectation came from", script))
    if (block.get("bindings") or "").strip() and "--check-bindings" not in block["bindings"]:
        findings.append(finding("deterministic-bindings-command",
                                "the Bindings: command does not call --check-bindings",
                                script))
    source_text = ""
    source_readable = False
    if script and (Path(root) / script).is_file():
        try:
            source_text = (Path(root) / script).read_text(encoding="utf-8",
                                                          errors="replace")
            source_readable = True
        except OSError:
            source_text = ""
    # Only a readable script can be asked whether it declares BINDINGS. Without
    # a `Script:` line the source is empty, and claiming "no BINDINGS" for a
    # file nobody named is the symptom-instead-of-shape message this gate is
    # removing (it fired beside deterministic-missing-script on 2026-12-05).
    if ((block.get("bindings") or "").strip() and source_readable
            and not re.search(r"(?<![\w])BINDINGS\s*=", source_text)):
        findings.append(finding("deterministic-no-bindings",
                                f"{script} declares no BINDINGS; the proof cannot "
                                f"show what its answer is bound to", script))
    header_result = outputs.get("header")
    if header_result and header_result["exit"] == 0:
        document = last_json(header_result["output"])
        head = (document or {}).get("header") if isinstance(document, dict) else None
        if not isinstance(head, dict):
            head = document if isinstance(document, dict) else None
        if not head:
            findings.append(finding("deterministic-header-unreadable",
                                    "the Header: command printed no JSON object",
                                    script))
        else:
            if not str(head.get("source") or "").strip():
                findings.append(finding("deterministic-header-no-source",
                                        "the header names no source", script))
            age = str(head.get("generated_at")
                      or head.get("content_checked_at") or "").strip()
            if not age:
                findings.append(finding("deterministic-header-no-age",
                                        "the header carries neither generated_at "
                                        "nor content_checked_at", script))
    evidence = {
        "script": script,
        "block": block,
        "commands": {key: {"exit": row["exit"],
                           "output_sha256": sha256_text(row["output"])}
                     for key, row in outputs.items()},
        "outputs": {key: row["output"][-1200:] for key, row in outputs.items()},
    }
    return findings, evidence


def _token_is_outside(token: str) -> bool:
    """A path token that resolves outside the repository the diff names."""
    return (token.startswith("/") or token.startswith("~")
            or any(part == ".." for part in token.split("/")))


def attack_script_problems(command: str, changed: list[str]) -> list[str]:
    """The scripts a command runs that the changed set does not name.

    The adversarial side of `evidence-mismatched-script`, over the same
    tokenizer as the deterministic side (`executed_scripts`), so a script
    named in a shell comment is not a match. A token that resolves outside
    the repository (absolute, `~`, or `..`-escaping) never matches: the diff
    speaks repo-relative paths, and an ephemeral `/tmp` script is evidence
    nobody provided. A bare module name (`python3 -m pytest`) proves nothing
    either way and is left undecided. An empty answer means the command ran
    no script this checker can see — which is not a match either: the block
    goes to the adjudicator as before.
    """
    norms = {path.replace("\\", "/").lstrip("./") for path in changed}
    problems: list[str] = []
    for script in dict.fromkeys(executed_scripts(command)):
        token = script.replace("\\", "/")
        if _token_is_outside(token):
            problems.append(script)
            continue
        if "/" not in token and not token.endswith(".py"):
            continue                     # a module name, not a path
        hit = any(token == path or token.endswith("/" + path)
                  or path.endswith("/" + token) for path in norms)
        if not hit:
            problems.append(script)
    return problems


def check_adversarial(block: dict,
                      changed: list[str] | None = None) -> tuple[list, dict]:
    findings = []
    for key, minimum in ATTACK_MIN.items():
        value = (block.get(key) or "").strip()
        if len(value) < minimum or PLACEHOLDER.match(value):
            code = ("adversarial-attack-output-empty" if key == "attack output"
                    else f"adversarial-missing-{key.replace(' ', '-')}")
            findings.append(finding(code,
                                    f"`{key.title()}:` is missing, a placeholder, "
                                    f"or shorter than {minimum} characters"))
    command = (block.get("attack command") or "").strip()
    if changed is not None and command:
        wrong = attack_script_problems(command, changed)
        if wrong:
            detail = (f"`Attack command:` runs {', '.join(wrong)}, which is not "
                      f"a path this change touches "
                      f"({', '.join(sorted(changed)[:6]) or 'no changed path'})")
            if any(_token_is_outside(path.replace("\\", "/")) for path in wrong):
                detail += ("; an absolute or ..-escaping path resolves outside "
                           "the repository the diff names")
            findings.append(finding("evidence-mismatched-script", detail,
                                    ", ".join(wrong)))
    return findings, {"block": block}


# --- adjudication -----------------------------------------------------------

class Adjudicator:
    """One batched, cached call for every ambiguous item on the subject."""

    def __init__(self, cache: Path | str, runner=None, at: str = "",
                 timeout: int = ADJUDICATION_TIMEOUT, dry_run: bool = False):
        self.cache = Path(cache)
        self.runner = runner
        self.at = at
        self.timeout = timeout
        self.dry_run = dry_run

    def __call__(self, request: dict) -> dict:
        if self.dry_run:
            raise agy_verdict.AdjudicationUnavailable(
                "dry-run", f"{len(request.get('items') or [])} item(s) would be "
                           f"adjudicated; a dry run is never a pass")
        kwargs = {"cache_dir": self.cache, "at": self.at, "timeout": self.timeout}
        if self.runner is not None:
            kwargs["runner"] = self.runner
        return agy_verdict.adjudicate(request, **kwargs)


def build_request(items: list[dict], model: str = agy_verdict.MODEL) -> dict:
    return {"schema": agy_verdict.REQUEST_SCHEMA,
            "rule_version": agy_verdict.RULE_VERSION, "model": model,
            "rule": PROOF_RULE, "items": items}


def _na_item(reason: str, changed: list[str], root: Path) -> dict:
    heads = {}
    for path in changed[:12]:
        try:
            heads[path] = "\n".join(
                (Path(root) / path).read_text(encoding="utf-8",
                                              errors="replace").splitlines()[:25])
        except OSError:
            heads[path] = "(unreadable)"
    return {
        "id": "not-applicable",
        "question": "Are these changed paths free of capability scripts, so that "
                    "the not-applicable claim is true?",
        "claim": reason,
        "evidence": {"definition": CAPABILITY_DEFINITION,
                     "changed_paths": changed, "file_heads": heads,
                     "reason": reason},
    }


def _attack_item(block: dict, caps: list[str]) -> dict:
    digest = sha256_text(json.dumps(block, sort_keys=True))[:12]
    return {
        "id": f"adversarial:{digest}",
        "question": "Does the recorded attack establish adversarial validation: "
                    "is the command runnable, is the output what that command "
                    "observed, and did the attack force the named change?",
        "claim": f"the attack forced: {block.get('forced change', '')}",
        "evidence": {"attack": block.get("attack", ""),
                     "command": block.get("attack command", ""),
                     "observed_output": block.get("attack output", ""),
                     "forced_change": block.get("forced change", ""),
                     "capability_paths": caps},
    }


# --- the assessment ---------------------------------------------------------

def assess(*, scope: str, subject: str, body: str, changed: list[str],
           root: Path, adjudicator, run=run_command, timeout: int = DEFAULT_TIMEOUT,
           now: str = "", transcript: list | None = None,
           in_context: list[str] | None = None, context_problems: list | None = None,
           extra_findings: list | None = None) -> dict:
    """One document for one scope. Pure but for the proof commands it runs."""
    findings = list(extra_findings or [])
    contexts = list(context_problems or [])
    changed = sorted(dict.fromkeys(path.replace("\\", "/").lstrip("./")
                                   for path in changed))
    caps = capability_paths(changed)
    parsed = parse_body(body)
    for gap in parsed["truncated"]:
        findings.append(finding(
            "block-truncated",
            f"the {gap['kind']} block's fields continue after a blank line "
            f"({', '.join(gap['fields'])}); the reader stops at the blank line, "
            f"so those fields read as absent when the body carries them"))
    items: list[dict] = []
    proofs = {"deterministic": [], "adversarial": []}
    not_applicable = None

    if scope == "session":
        verdict = _assess_session(transcript or [], list(in_context or []),
                                  contexts, items, findings)
        return _document(scope=scope, subject=subject, changed=changed, caps=caps,
                         proofs=proofs, not_applicable=verdict.get("not_applicable"),
                         items=items, findings=findings, adjudicator=adjudicator,
                         now=now, transcript=transcript, in_context=in_context)

    na = (parsed.get("not_applicable") or "").strip()
    plan = (parsed.get("plan") or "").strip()

    if caps and na:
        # The claim and the diff disagree; that is exactly the ambiguity `agy`
        # owns. One item, one ruling, never a pre-judged finding.
        items.append(_na_item(na, caps, root))
    elif caps:
        covered = {(block.get("script") or "").strip() for block in parsed["deterministic"]}
        for path in caps:
            if path not in covered:
                findings.append(finding("missing-deterministic-proof",
                                        f"{path} has no proof block (Script:, "
                                        f"Self-test:, Replay:)",
                                        path))
        for block in parsed["deterministic"]:
            script = (block.get("script") or "").strip()
            if script and script not in caps:
                # The block proves a script this change does not touch. Running
                # it would prove something about someone else's file; the claim
                # and the diff disagree, which is the finding.
                findings.append(finding(
                    "evidence-mismatched-script",
                    f"Script: {script or '(none)'} is not a path this change "
                    f"touches ({', '.join(caps[:6]) or 'no capability path'})",
                    script))
                continue
            problems, evidence = check_deterministic(block, root, run, timeout)
            findings.extend(problems)
            proofs["deterministic"].append({**evidence, "ok": not problems})
        if not parsed["adversarial"]:
            findings.append(finding("missing-adversarial-proof",
                                    "a capability script was touched and no "
                                    "attack block records one"))
        for block in parsed["adversarial"]:
            problems, evidence = check_adversarial(block, changed)
            findings.extend(problems)
            proofs["adversarial"].append({**evidence, "ok": not problems})
            if not problems:
                items.append(_attack_item(block, caps))
    elif na:
        if len(na) < NOT_APPLICABLE_MIN or PLACEHOLDER.match(na):
            findings.append(finding("not-applicable-without-reason",
                                    f"{na!r} is not a one-line reason"))
        elif parsed["deterministic"] or parsed["adversarial"]:
            findings.append(finding("contradictory-not-applicable",
                                    "not-applicable is claimed beside a proof "
                                    "block; one of the two is false"))
        else:
            not_applicable = na
    elif plan:
        for block in parsed["adversarial"]:
            problems, evidence = check_adversarial(block, changed)
            findings.extend(problems)
            proofs["adversarial"].append({**evidence, "ok": not problems})
            if not problems:
                items.append(_attack_item(block, caps))
        if not parsed["adversarial"]:
            findings.append(finding("missing-adversarial-proof",
                                    "the body states a Plan: and no adversarial "
                                    "block records an attack on it"))
    elif parsed["deterministic"] or parsed["adversarial"]:
        findings.append(finding("proof-without-capability",
                                "a proof block names no capability path this "
                                "change touches; nothing was proven"))
    else:
        findings.append(finding(
            "no-proof-evidence",
            "the change states no Plan:, carries no proof block, and records no "
            "not-applicable reason; a silent skip is indistinguishable from work"))

    document = _document(scope=scope, subject=subject, changed=changed, caps=caps,
                         proofs=proofs, not_applicable=not_applicable, items=items,
                         findings=findings, adjudicator=adjudicator, now=now,
                         transcript=transcript, in_context=in_context)
    return document


def _assess_session(transcript: list, in_context: list[str],
                    contexts: list, items: list, findings: list) -> dict:
    """Read-only and inert: the skill-use contract this scope judged is retired.

    A transcript cannot prove that a capability script was exercised — the proof
    lives in the body, which the card and pr scopes read. Kept as a scope so an
    old invocation still returns a document with a truthful verdict.
    """
    findings.extend(contexts)
    return {"not_applicable": ("no session-level contract: skill use was retired "
                               "on 2026-12-11, so a transcript proves nothing "
                               "this gate can check")}


def _document(*, scope: str, subject: str, changed: list[str], caps: list[str],
              proofs: dict, not_applicable, items: list[dict], findings: list[dict],
              adjudicator, now: str, transcript=None, in_context=None) -> dict:
    adjudication: dict = {"items": len(items)}
    verdict = "pass"
    if findings:
        verdict = "blocked"
    if items:
        request = build_request(items)
        try:
            result = adjudicator(request)
        except agy_verdict.AdjudicationUnavailable as exc:
            verdict = "adjudicator-unavailable"
            findings.append(finding("adjudicator-unavailable",
                                    f"{exc.code}: {exc.detail}"))
            adjudication = {"items": len(items), "error": exc.code,
                            "detail": exc.detail}
        except agy_verdict.AdjudicationRefused as exc:
            verdict = "adjudicator-unavailable"
            findings.append(finding("adjudication-refused",
                                    f"{exc.code}: {exc.detail}"))
            adjudication = {"items": len(items), "error": exc.code,
                            "detail": exc.detail}
        else:
            # `provider` travels with the verdicts: the run summary must say who
            # served them, and a fallback answer cached under a request the
            # record attributes to agy would otherwise look like agy's ruling.
            # A count, never a verdict change.
            adjudication = {key: result.get(key) for key in
                            ("key", "cache", "calls", "prompt_bytes", "verdicts",
                             "provider")}
            adjudication["items"] = len(items)
            for item in items:
                row = (result.get("verdicts") or {}).get(item["id"]) or {}
                value = row.get("verdict")
                if value == "FALSE":
                    code = ("not-applicable-refuted"
                            if item["id"] == "not-applicable"
                            else "adversarial-refuted")
                    findings.append(finding(code, f"{item['id']}: "
                                                  f"{row.get('reason', '')}"))
                    verdict = "blocked"
                elif value == "UNDECIDED":
                    findings.append(finding("adjudicator-undecided",
                                            f"{item['id']}: "
                                            f"{row.get('reason', '')}"))
                    verdict = "blocked"
                elif value != "TRUE":
                    findings.append(finding("adjudicator-unreadable",
                                            f"{item['id']} has no verdict"))
                    verdict = "adjudicator-unavailable"
            if verdict == "pass" and not_applicable:
                verdict = "not-applicable"
    elif not_applicable and not findings:
        verdict = "not-applicable"

    document = {
        "scope": scope,
        "subject": subject,
        "changed_paths": changed[:400],
        "capability_paths": caps[:200],
        "proofs": proofs,
        "not_applicable": not_applicable,
        "items": [{"id": item["id"], "question": item["question"]}
                  for item in items],
        "adjudication": adjudication,
        "findings": findings,
        "verdict": verdict,
    }
    if transcript is not None:
        document["transcript_messages"] = len(transcript)
    if in_context is not None:
        document["skills_in_context"] = sorted(set(in_context))
    return document


# --- scope loaders ----------------------------------------------------------

def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          text=True, timeout=60)


def card_body(db: Path, card: str) -> tuple[str, str]:
    uri = f"file:{Path(db)}?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise SystemExit(f"process_watchdog: cannot open {db}: {exc}")
    try:
        row = connection.execute("select title, body from tasks where id=?",
                                 (card,)).fetchone()
        if not row:
            raise SystemExit(f"process_watchdog: no card {card} in {db}")
        title, body = row[0], row[1] or ""
        comments = connection.execute(
            "select author, body from task_comments where task_id=? order by id",
            (card,)).fetchall()
    finally:
        connection.close()
    thread = "\n\n".join(f"<!-- comment by {author} -->\n{text}"
                         for author, text in comments)
    return title, body + "\n\n" + thread


def changed_from_git(root: Path, base: str) -> list[str]:
    paths = set()
    merge = _git(root, "merge-base", base, "HEAD")
    if merge.returncode == 0 and merge.stdout.strip():
        diff = _git(root, "diff", "--name-only", f"{merge.stdout.strip()}...HEAD")
        if diff.returncode == 0:
            paths.update(line for line in diff.stdout.splitlines() if line)
    status = _git(root, "status", "--porcelain")
    if status.returncode == 0:
        for line in status.stdout.splitlines():
            if len(line) > 3:
                paths.add(line[3:].strip().strip('"'))
    return sorted(paths)


def load_pr(event_path: Path, root: Path) -> dict:
    try:
        event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"process_watchdog: cannot read event: {exc}")
    pr = event.get("pull_request")
    if not event or not isinstance(pr, dict):
        raise SystemExit("process_watchdog: the event is not a pull_request")
    base = str((pr.get("base") or {}).get("sha") or "")
    head = str((pr.get("head") or {}).get("sha") or "")
    findings = []
    now_head = _git(root, "rev-parse", "HEAD").stdout.strip()
    # `actions/checkout` on a pull_request lands on `refs/pull/N/merge`, whose
    # second parent is the PR head. Both checkouts are the bytes under test; any
    # other HEAD is a proof against a tree the PR does not name.
    second_parent = _git(root, "rev-parse", "HEAD^2").stdout.strip()
    if not head or now_head != head and second_parent != head:
        findings.append(finding("pr-head-mismatch",
                                f"HEAD is {now_head[:12] or 'unknown'} (second "
                                f"parent {second_parent[:12] or 'none'}), the PR "
                                f"head is {head[:12] or 'unknown'}; a proof must "
                                f"run on the bytes the PR names"))
    dirty = _git(root, "status", "--porcelain").stdout.strip()
    if dirty:
        findings.append(finding("pr-tree-dirty",
                                "the checkout carries uncommitted changes; a PR is "
                                "bytes, not a workspace"))
    changed = []
    if base and head:
        diff = _git(root, "diff", "--name-only", base, head)
        if diff.returncode == 0:
            changed = [line for line in diff.stdout.splitlines() if line]
    body = str(pr.get("body") or "")
    if not body.strip():
        findings.append(finding("pr-body-empty",
                                "the pull request body is empty; the proof has no "
                                "home in the reviewed bytes"))
    return {"subject": f"pr:{pr.get('number')}", "body": body, "changed": changed,
            "extra": findings}


def load_session(session: str, db: Path, transcript_path: str = "") -> list:
    if transcript_path:
        try:
            data = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"process_watchdog: cannot read transcript: {exc}")
        return data if isinstance(data, list) else data.get("messages") or []
    if not Path(db).is_file():
        raise SystemExit(f"process_watchdog: no session database at {db}")
    uri = f"file:{Path(db)}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=30)
    try:
        rows = connection.execute(
            "select role, tool_name, content, tool_calls from messages "
            "where session_id=? order by id limit 800", (session,)).fetchall()
    finally:
        connection.close()
    return [{"role": row[0], "tool_name": row[1] or "", "text": row[2] or "",
             "calls": row[3] or ""} for row in rows]


def auto_loaded(config: Path = DEFAULT_CONFIG) -> list[str]:
    """`skills.auto_load` from the operator's config, read without YAML."""
    try:
        lines = Path(config).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    names = []
    for index, line in enumerate(lines):
        if re.match(r"^\s*auto_load:\s*(\[.*\])?\s*$", line):
            inline = re.search(r"\[(.*)\]", line)
            if inline:
                names.extend(part.strip().strip("'\"")
                             for part in inline.group(1).split(",") if part.strip())
            for follow in lines[index + 1:]:
                item = re.match(r"^\s*-\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*$", follow)
                if not item:
                    break
                names.append(item.group(1))
            break
    return names


# --- rendering --------------------------------------------------------------

def provider_mix(adjudication: dict) -> str:
    """Who served this run's rulings, as a count — never a verdict change.

    One batched adjudication has one answer, so today the mix is a single
    provider at `m of m`; the count is written per ruling so a future mixed
    batch reads truthfully instead of silently. A ruling whose entry predates
    the provider field counts as unrecorded rather than borrowing a name.
    """
    rows = adjudication.get("verdicts") or {}
    total = len(rows)
    if not total:
        return ""
    recorded = adjudication.get("provider") or ""
    counts: dict[str, int] = {}
    for row in rows.values():
        served = row.get("provider") or recorded or "(provider unrecorded)"
        counts[served] = counts.get(served, 0) + 1
    return ", ".join(f"{count} of {total} rulings via {name}"
                     for name, count in sorted(counts.items()))


def render(document: dict, stream=sys.stdout) -> None:
    head = document["header"]
    print(f"process_watchdog: {document['verdict']} — {document['scope']} "
          f"{document['subject']} — {len(document['capability_paths'])} "
          f"capability path(s) — adjudication "
          f"{document['adjudication'].get('cache', 'none')}"
          f"/{document['adjudication'].get('calls', 0)} call(s)", file=stream)
    print(f"  source {head['source']} build {head['build']} "
          f"checked {head['content_checked_at']}", file=stream)
    for path in document["capability_paths"]:
        print(f"  capability: {path}", file=stream)
    if document.get("not_applicable"):
        print(f"  not-applicable: {document['not_applicable']}", file=stream)
    for row in document["findings"]:
        where = f" [{row['path']}]" if row.get("path") else ""
        print(f"  {row['code']}{where}: {row['detail']}", file=stream)
    verdicts = document["adjudication"].get("verdicts") or {}
    for ident, row in sorted(verdicts.items()):
        print(f"  agy {ident}: {row['verdict']} — {row['reason']}", file=stream)
    mix = provider_mix(document["adjudication"])
    if mix:
        print(f"  providers: {mix}", file=stream)


# --- offline proof ----------------------------------------------------------

DEMO_SOURCE = """#!/usr/bin/env python3
import argparse, hashlib, json, sys
from pathlib import Path
BINDINGS = {"reads": {"rows": "the fixture's rows"}, "writes": ["value"]}
FIXTURE = Path(__file__).parent / "fixtures" / "demo.json"
HEADER = {"source": "testing/fixtures/demo.json"@AGE@}


def rows():
    return json.loads(FIXTURE.read_text())["rows"]


def answer():
    return {"header": HEADER, "value": sum(rows()), "rows": len(rows())}


def self_test():
    checks = [("the answer reads the fixture", answer()["rows"] == len(rows())),
              ("two runs agree", answer() == answer()),
              ("a changed row moves the value", answer()["value"] == sum(rows()))]
    failed = [name for name, ok in checks if not ok]
    @ASSERTION@print(f"self-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 0 if not failed else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--header", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.replay:
        data = json.loads(Path(args.replay).read_text())
        ok = data.get("rows") == rows()
        print(f"replay: {'PASS' if ok else 'FAIL'} {len(data.get('rows') or [])} row(s)")
        return 0 if ok else 2
    if args.check_bindings:
        moved = hashlib.sha256(json.dumps(answer(), sort_keys=True).encode()).hexdigest()
        print(f"check-bindings: rows move the answer ({moved[:12]})")
        return 0
    if args.header:
        print(json.dumps({"header": HEADER}))
        return 0
    print(json.dumps(answer(), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
"""


def demo_tree(tmp: Path, *, bindings=True, header_age=True,
              self_test_asserts=True, fixture_source=True) -> dict:
    """A real capability script, so every proof check runs for real."""
    (tmp / "testing" / "fixtures").mkdir(parents=True, exist_ok=True)
    fixture = {"source": ("farm.csv, rows hand-checked 2026-12-05"
                          if fixture_source else ""),
               "rows": [3, 5, 8]}
    (tmp / "testing" / "fixtures" / "demo.json").write_text(
        json.dumps(fixture, indent=1), encoding="utf-8")
    source = DEMO_SOURCE
    source = source.replace(
        "@AGE@", ',\n          "generated_at": "2026-12-05T00:00:00+00:00",'
        '\n          "content_checked_at": "2026-12-05T00:00:00+00:00"'
        if header_age else "")
    source = source.replace(
        "@ASSERTION@", "" if self_test_asserts
        else "print('self-test: ok'); return 0\n    ")
    if not bindings:
        source = source.replace('BINDINGS = ', 'NOT_BINDINGS = ')
    script = tmp / "testing" / "demo.py"
    script.write_text(source, encoding="utf-8")
    return {"root": tmp, "changed": ["testing/demo.py"],
            "script": "testing/demo.py"}


def deterministic_block(script="testing/demo.py") -> str:
    return f"""Script: {script}
Self-test: python3 {script} --self-test
Replay: python3 {script} --replay testing/fixtures/demo.json
Fixture source: testing/fixtures/demo.json, rows hand-checked from farm.csv
Bindings: python3 {script} --check-bindings
Header: python3 {script} --header
"""


ADVERSARIAL_BLOCK = """Attack: replay one verdict under an item id the caller did not ask for
Attack command: python3 testing/demo.py --replay testing/fixtures/demo.json
Attack output: exit 0, "replay: PASS 3 row(s)" — but the second id was never a row
Forced change: the cache key now hashes the item id, so a replayed id misses
"""


class FakeAdjudicator:
    """Recorded rulings plus the requests it was handed. No quota."""

    def __init__(self, replies=None, fail: str = ""):
        self.replies = replies or {}
        self.fail = fail
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        if self.fail:
            raise agy_verdict.AdjudicationUnavailable(self.fail, "planted")
        ids = [item["id"] for item in request["items"]]
        verdicts = {}
        for ident in ids:
            value = self.replies.get(ident, self.replies.get("*", "TRUE"))
            verdicts[ident] = {"verdict": value, "reason": f"planted {value}"}
        return {"key": agy_verdict.request_key(request), "cache": "miss",
                "calls": 1, "prompt_bytes": 1, "verdicts": verdicts}


def _assess_fixture(body: str, changed: list[str], root: Path, adjudicator,
                    scope: str = "card", transcript=None, in_context=None) -> dict:
    return assess(scope=scope, subject="fixture", body=body, changed=changed,
                  root=root, adjudicator=adjudicator,
                  transcript=transcript, in_context=in_context,
                  now="2026-12-05T23:59:00+00:00")


def self_test(quiet: bool = False) -> int:
    checks = []

    def check(name, condition, detail=""):
        checks.append((name, bool(condition), detail))

    tmp = Path(tempfile.mkdtemp(prefix="watchdog-selftest-"))
    try:
        tree = demo_tree(tmp)
        both = deterministic_block() + "\n" + ADVERSARIAL_BLOCK
        fake = FakeAdjudicator()
        document = _assess_fixture(both, tree["changed"], tree["root"], fake)
        check("a card that used both skills passes",
              document["verdict"] == "pass" and not document["findings"],
              json.dumps(document["findings"]))
        check("both items went to agy in one batched call",
              len(fake.requests) == 1 and len(fake.requests[0]["items"]) == 1)

        runner = agy_verdict.FakeRunner(
            "ITEM adversarial:"
            + sha256_text(json.dumps(parse_body(ADVERSARIAL_BLOCK)["adversarial"][0],
                                     sort_keys=True))[:12]
            + "\nVERDICT: TRUE\nREASON: planted")
        cache = Path(tempfile.mkdtemp(prefix="watchdog-cache-"))
        first = _assess_fixture(both, tree["changed"], tree["root"],
                                Adjudicator(cache, runner=runner))
        second = _assess_fixture(both, tree["changed"], tree["root"],
                                 Adjudicator(cache, runner=runner))
        check("an unchanged artifact re-checked costs zero agy calls",
              first["verdict"] == "pass"
              and second["verdict"] == "pass"
              and second["adjudication"]["calls"] == 0
              and runner.calls == 1,
              json.dumps(second["adjudication"]))

        neither = "Lane: implementation\n\nI edited the script.\n"
        fake = FakeAdjudicator()
        document = _assess_fixture(neither, tree["changed"], tree["root"], fake)
        check("a card that used neither skill blocks",
              document["verdict"] == "blocked"
              and "missing-deterministic-proof" in codes(document["findings"])
              and "missing-adversarial-proof" in codes(document["findings"]),
              json.dumps(codes(document["findings"])))
        check("a blocked card spends no adjudication",
              document["adjudication"].get("calls", 0) == 0 and not fake.requests)

        # t_0625a339: the highway toll scripts are excluded by name, but the
        # exclusion must not swallow a real answer surface. A changed
        # wow-*/router/scripts script beside them is still demanded its
        # deterministic proof; the toll scripts beside it are not.
        toll = ["testing/ci_steps.py", "testing/gates.py",
                "testing/gates_parity.py", "testing/highway.py"]
        check("the highway toll scripts are not capability paths",
              capability_paths(toll) == [],
              json.dumps(capability_paths(toll)))
        canary = "wow-auction/router/scripts/repair_cost.py"
        doc = _assess_fixture(neither, toll + [canary], tree["root"],
                              FakeAdjudicator())
        missing = [row for row in doc["findings"]
                   if row["code"] == "missing-deterministic-proof"]
        check("a real wow-*/router/scripts capability is still demanded its proof",
              doc["capability_paths"] == [canary] and bool(missing)
              and missing[0].get("path") == canary,
              json.dumps(doc["findings"]))
        check("the toll scripts beside the canary demand no proof",
              all(row.get("path") not in toll for row in missing),
              json.dumps(missing))

        # t_60f733ed (Cubert verdict C): the frozen wow-site registry. A
        # registered script is demanded its proof exactly like a testing/*
        # capability; unregistered wow-site modules are not capabilities and
        # record not-applicable; stripping BINDINGS from a registered script
        # cannot evade classification (the registry, not the declaration,
        # qualifies it) and is refused deterministic-no-bindings; a session
        # naming the registered script without a proof command is adjudicated
        # (SCRIPT_PATH capture is not the registry gate).
        registered = "wow-site/drop_heatmap.py"
        check("the registered wow-site script is a capability path",
              capability_paths([registered]) == [registered],
              json.dumps(capability_paths([registered])))
        doc = _assess_fixture(neither, [registered], tree["root"],
                              FakeAdjudicator())
        missing = [row for row in doc["findings"]
                   if row["code"] == "missing-deterministic-proof"]
        check("a registered wow-site script touched without proof demands its proof",
              doc["capability_paths"] == [registered] and bool(missing)
              and missing[0].get("path") == registered,
              json.dumps(doc["findings"]))
        fake = FakeAdjudicator({"*": "TRUE"})
        doc = _assess_fixture(
            "Not-applicable: wow-site module, no capability "
            "script touched here\n", [registered], tree["root"], fake)
        check("a not-applicable claim over the registered script states the "
              "true rule to the adjudicator",
              bool(fake.requests) and bool(fake.requests[0]["items"])
              and "WOW_SITE_CAPABILITIES" in str(
                  fake.requests[0]["items"][0]["evidence"].get("definition"))
              and registered in str(
                  fake.requests[0]["items"][0]["evidence"].get("definition")),
              json.dumps(fake.requests[0]["items"][0]["evidence"]
                         if fake.requests and fake.requests[0]["items"]
                         else doc["findings"]))
        non_caps = ["wow-site/view.py", "wow-site/search.py",
                    "wow-site/server.py", "wow-site/comments.py"]
        check("unregistered wow-site modules are not capability paths",
              capability_paths(non_caps) == [],
              json.dumps(capability_paths(non_caps)))
        wow_na = ("Not-applicable: wow-site page modules: "
                  "view/search/server/comments, no capability script\n")
        doc = _assess_fixture(wow_na, non_caps, tree["root"], FakeAdjudicator())
        check("view/search/server/comments record not-applicable with caps []",
              doc["capability_paths"] == [] and doc["verdict"] == "not-applicable",
              json.dumps({"caps": doc["capability_paths"],
                          "codes": codes(doc["findings"])}))
        check("the wow-site census passes on this tree (BINDINGS set == registry)",
              wow_site_census_drifts(ROOT) == [],
              json.dumps(wow_site_census_drifts(ROOT)))
        census_root = Path(tempfile.mkdtemp(prefix="watchdog-census-"))
        census_site = census_root / "wow-site"
        census_site.mkdir(parents=True)
        (census_site / "drop_heatmap.py").write_text("BINDINGS = {}\n",
                                                     encoding="utf-8")
        (census_site / "view.py").write_text("BINDINGS = {}\n",
                                             encoding="utf-8")
        drifts = wow_site_census_drifts(census_root)
        check("the census names an unregistered-BINDINGS wow-site file",
              any(d.startswith("unregistered-BINDINGS wow-site/view.py")
                  for d in drifts),
              json.dumps(drifts))
        (census_site / "view.py").write_text("X = 1\n", encoding="utf-8")
        (census_site / "drop_heatmap.py").write_text("X = 1\n",
                                                     encoding="utf-8")
        drifts = wow_site_census_drifts(census_root)
        check("the census names a registered-but-gone/BINDINGS-less script",
              any(d.startswith(
                  "registered-but-gone/BINDINGS-less wow-site/drop_heatmap.py")
                  for d in drifts),
              json.dumps(drifts))
        shutil.rmtree(census_root, ignore_errors=True)
        nobindings = demo_tree(
            Path(tempfile.mkdtemp(prefix="watchdog-wow-site-nobindings-")),
            bindings=False)
        no_bindings_root = nobindings["root"]
        (no_bindings_root / "wow-site" / "fixtures").mkdir(parents=True,
                                                            exist_ok=True)
        shutil.copyfile(no_bindings_root / "testing" / "fixtures" / "demo.json",
                        no_bindings_root / "wow-site" / "fixtures" / "demo.json")
        shutil.copyfile(no_bindings_root / "testing" / "demo.py",
                        no_bindings_root / "wow-site" / "drop_heatmap.py")
        doc = _assess_fixture(
            deterministic_block(registered) + "\n" + ADVERSARIAL_BLOCK,
            [registered], no_bindings_root, FakeAdjudicator())
        check("a registered script stripped of BINDINGS is still a capability "
              "and is refused deterministic-no-bindings",
              doc["capability_paths"] == [registered]
              and "deterministic-no-bindings" in codes(doc["findings"]),
              json.dumps(codes(doc["findings"])))
        shutil.rmtree(no_bindings_root, ignore_errors=True)
        def mutant(name, expect, **options):
            folder = Path(tempfile.mkdtemp(prefix=f"watchdog-{name}-"))
            demo_tree(folder, **options)
            doc = _assess_fixture(deterministic_block() + "\n" + ADVERSARIAL_BLOCK,
                                  ["testing/demo.py"], folder, FakeAdjudicator())
            check(name, expect in codes(doc["findings"]),
                  json.dumps(codes(doc["findings"])))

        mutant("a silent self-test asserts nothing",
               "deterministic-self-test-asserts-nothing", self_test_asserts=False)
        mutant("a script without BINDINGS is refused",
               "deterministic-no-bindings", bindings=False)
        mutant("a header without an age is refused",
               "deterministic-header-no-age", header_age=False)
        mutant("a replay fixture with no source is refused",
               "deterministic-replay-fixture-names-no-source", fixture_source=False)

        # Block shape, refused by name. Both faults were paid for in CI on
        # 2026-12-05, twice each, and the message named a symptom.
        gap = deterministic_block().replace(
            "Self-test: python3 testing/demo.py --self-test\n",
            "\nSelf-test: python3 testing/demo.py --self-test\n")
        doc = _assess_fixture(gap, ["testing/demo.py"], tree["root"], FakeAdjudicator())
        truncated = [row for row in doc["findings"] if row["code"] == "block-truncated"]
        check("a blank line inside a proof block is refused as block-truncated",
              doc["verdict"] == "blocked" and bool(truncated),
              json.dumps(codes(doc["findings"])))
        check("the truncation names the field stranded after the gap",
              bool(truncated) and "self-test" in truncated[0]["detail"],
              truncated[0]["detail"] if truncated else "")
        check("an intact block is not refused as block-truncated",
              "block-truncated" not in codes(_assess_fixture(
                  deterministic_block(), ["testing/demo.py"], tree["root"],
                  FakeAdjudicator())["findings"]))

        wrong = deterministic_block().replace(
            "Self-test: python3 testing/demo.py --self-test",
            "Self-test: python3 testing/other.py --self-test")
        mismatched = [row for row in _assess_fixture(
            wrong, ["testing/demo.py", "testing/other.py"], tree["root"],
            FakeAdjudicator())["findings"] if row["code"] == "evidence-mismatched-script"]
        check("a proof running another script is evidence-mismatched-script",
              bool(mismatched),
              json.dumps(codes(_assess_fixture(
                  wrong, ["testing/demo.py", "testing/other.py"], tree["root"],
                  FakeAdjudicator())["findings"])))
        check("the mismatch names the script run and the script claimed",
              bool(mismatched) and "testing/other.py" in mismatched[0]["detail"]
              and "testing/demo.py" in mismatched[0]["detail"],
              mismatched[0]["detail"] if mismatched else "")
        doc = _assess_fixture(deterministic_block(), ["testing/other.py"],
                              tree["root"], FakeAdjudicator())
        check("a proof for a script the diff does not touch is "
              "evidence-mismatched-script",
              "evidence-mismatched-script" in codes(doc["findings"]))
        check("a proof that names its own script is not evidence-mismatched",
              "evidence-mismatched-script" not in codes(_assess_fixture(
                  deterministic_block() + "\n" + ADVERSARIAL_BLOCK,
                  ["testing/demo.py"], tree["root"], FakeAdjudicator())["findings"]))

        # The authored attack (agy, 2026-12-05): name the script in a shell
        # comment and run another one. A substring check calls that a match, so
        # the command is tokenized and the script after the interpreter is what
        # counts.
        commented = deterministic_block().replace(
            "Self-test: python3 testing/demo.py --self-test",
            "Self-test: python3 testing/other.py --self-test # testing/demo.py")
        doc = _assess_fixture(commented, ["testing/demo.py", "testing/other.py"],
                              tree["root"], FakeAdjudicator())
        check("the named script in a shell comment is not a match",
              "evidence-mismatched-script" in codes(doc["findings"]),
              json.dumps(codes(doc["findings"])))
        check("executed_scripts reads the script after the interpreter",
              executed_scripts("python3 testing/demo.py --self-test # testing/other.py")
              == ["testing/demo.py"]
              and executed_scripts("cd testing && python3 demo.py") == ["demo.py"]
              and executed_scripts("pytest testing/demo.py") == [],
              json.dumps([executed_scripts("python3 testing/demo.py --x # testing/other.py"),
                          executed_scripts("cd testing && python3 demo.py"),
                          executed_scripts("pytest testing/demo.py")]))

        no_self = deterministic_block().replace(
            "Self-test: python3 testing/demo.py --self-test", "Self-test: ")
        doc = _assess_fixture(no_self + "\n" + ADVERSARIAL_BLOCK,
                              ["testing/demo.py"], tree["root"], FakeAdjudicator())
        check("a missing --self-test line blocks",
              "deterministic-missing-self-test" in codes(doc["findings"]))

        no_output = ADVERSARIAL_BLOCK.replace(
            "Attack output: exit 0, \"replay: PASS 3 row(s)\" — but the second id "
            "was never a row", "Attack output: n/a")
        doc = _assess_fixture(deterministic_block() + "\n" + no_output,
                              ["testing/demo.py"], tree["root"], FakeAdjudicator())
        check("an attack without observed output blocks",
              "adversarial-attack-output-empty" in codes(doc["findings"]))

        # The adversarial pre-filter (2026-12-11): ten of the eleven cached
        # UNDECIDED rulings over 2026-12-05..11 were adversarial items, and four
        # state exactly what a path comparison decides. A command that proves a
        # different script is refused by name, before an adjudication item exists.
        fake = FakeAdjudicator()
        wrong_command = ADVERSARIAL_BLOCK.replace(
            "Attack command: python3 testing/demo.py --replay testing/fixtures/demo.json",
            "Attack command: python3 lab/voice/echo.py --replay testing/fixtures/demo.json")
        doc = _assess_fixture(deterministic_block() + "\n" + wrong_command,
                              ["testing/demo.py"], tree["root"], fake)
        check("an attack proving another script is evidence-mismatched-script",
              "evidence-mismatched-script" in codes(doc["findings"]),
              json.dumps(codes(doc["findings"])))
        check("the mismatched attack adds zero adjudication items",
              doc["verdict"] == "blocked" and doc["adjudication"]["items"] == 0
              and not fake.requests,
              json.dumps(doc["adjudication"]))
        commented_attack = wrong_command.replace(
            "--replay testing/fixtures/demo.json",
            "--replay testing/fixtures/demo.json # testing/demo.py")
        doc = _assess_fixture(deterministic_block() + "\n" + commented_attack,
                              ["testing/demo.py"], tree["root"], FakeAdjudicator())
        check("a comment naming the changed script does not launder the attack",
              "evidence-mismatched-script" in codes(doc["findings"]),
              json.dumps(codes(doc["findings"])))
        tmp_attack = ADVERSARIAL_BLOCK.replace(
            "Attack command: python3 testing/demo.py --replay testing/fixtures/demo.json",
            "Attack command: python3 /tmp/ephemeral-attack.py --self-test")
        doc = _assess_fixture(deterministic_block() + "\n" + tmp_attack,
                              ["testing/demo.py"], tree["root"], FakeAdjudicator())
        check("an attack invoking an ephemeral /tmp script is refused by name",
              "evidence-mismatched-script" in codes(doc["findings"]),
              json.dumps(codes(doc["findings"])))
        check("attack_script_problems reads paths, not substrings",
              attack_script_problems("python3 testing/demo.py --x",
                                     ["testing/demo.py"]) == []
              and attack_script_problems("python3 lab/voice/echo.py",
                                         ["testing/demo.py"]) == ["lab/voice/echo.py"]
              and attack_script_problems("cd testing && python3 demo.py",
                                         ["testing/demo.py"]) == []
              and attack_script_problems("python3 -m pytest -q",
                                         ["testing/demo.py"]) == []
              and attack_script_problems("python3 /tmp/x.py", ["x.py"])
              == ["/tmp/x.py"],
              json.dumps([attack_script_problems(c, ["testing/demo.py"])
                          for c in ("python3 testing/demo.py --x",
                                    "python3 lab/voice/echo.py",
                                    "cd testing && python3 demo.py",
                                    "python3 -m pytest -q")]))
        fake = FakeAdjudicator()
        doc = _assess_fixture(deterministic_block() + "\n" + ADVERSARIAL_BLOCK,
                              ["testing/demo.py"], tree["root"], fake)
        check("an attack whose command runs the changed script still goes to agy",
              "evidence-mismatched-script" not in codes(doc["findings"])
              and len(fake.requests) == 1
              and fake.requests[0]["items"][0]["id"].startswith("adversarial:"),
              json.dumps(codes(doc["findings"])))
        fake = FakeAdjudicator()
        module_attack = ADVERSARIAL_BLOCK.replace(
            "Attack command: python3 testing/demo.py --replay testing/fixtures/demo.json",
            "Attack command: python3 -m pytest -q")
        doc = _assess_fixture(deterministic_block() + "\n" + module_attack,
                              ["testing/demo.py"], tree["root"], fake)
        check("a module invocation decides nothing and still goes to agy",
              "evidence-mismatched-script" not in codes(doc["findings"])
              and len(fake.requests) == 1,
              json.dumps(codes(doc["findings"])))

        doc = _assess_fixture(deterministic_block(), ["testing/demo.py"],
                              tree["root"], FakeAdjudicator())
        check("a proof with no attack blocks",
              "missing-adversarial-proof" in codes(doc["findings"]))

        doc = _assess_fixture(both, ["testing/demo.py"], tree["root"],
                              FakeAdjudicator({"*": "FALSE"}))
        check("an agy FALSE blocks the adversarial proof",
              doc["verdict"] == "blocked"
              and "adversarial-refuted" in codes(doc["findings"]))
        doc = _assess_fixture(both, ["testing/demo.py"], tree["root"],
                              FakeAdjudicator({"*": "UNDECIDED"}))
        check("an UNDECIDED ruling never reads as a pass",
              doc["verdict"] == "blocked"
              and "adjudicator-undecided" in codes(doc["findings"]))
        for code in ("no-cli", "timeout", "cli-failed", "bad-envelope"):
            doc = _assess_fixture(both, ["testing/demo.py"], tree["root"],
                                 FakeAdjudicator(fail=code))
            check(f"an unreachable adjudicator ({code}) never reads as a pass",
                  doc["verdict"] == "adjudicator-unavailable"
                  and "adjudicator-unavailable" in codes(doc["findings"]))

        na = ("Not-applicable: docs-only: two paragraphs in "
              "docs/qa/process, no script touched\n")
        fake = FakeAdjudicator()
        doc = _assess_fixture(na, ["docs/qa/PREFLIGHT.md"],
                              tree["root"], fake)
        check("a card touching no capability records not-applicable and passes",
              doc["verdict"] == "not-applicable"
              and doc["not_applicable"].startswith("docs-only")
              and not fake.requests)
        short = "Not-applicable: n/a\n"
        doc = _assess_fixture(short, ["docs/qa/PREFLIGHT.md"],
                              tree["root"], FakeAdjudicator())
        check("a not-applicable claim without a real reason blocks",
              "not-applicable-without-reason" in codes(doc["findings"]))
        doc = _assess_fixture(na, ["testing/demo.py"], tree["root"],
                              FakeAdjudicator({"*": "TRUE"}))
        check("a not-applicable claim over a capability path is adjudicated",
              doc["verdict"] == "pass"
              and doc["adjudication"]["items"] == 1)
        doc = _assess_fixture(na, ["testing/demo.py"], tree["root"],
                              FakeAdjudicator({"*": "FALSE"}))
        check("an agy-refuted not-applicable blocks",
              doc["verdict"] == "blocked"
              and "not-applicable-refuted" in codes(doc["findings"]))

        doc = _assess_fixture("Plan: add a cache key\n", ["docs/qa/process.md"],
                              tree["root"], FakeAdjudicator())
        check("a stated plan requires an attack",
              "missing-adversarial-proof" in codes(doc["findings"]))

        # The session scope is inert since the skill-use contract retired on
        # 2026-12-11: a transcript that loads a skill and edits a capability
        # script must neither be adjudicated nor block.
        retired = [
            {"role": "assistant", "tool_name": "",
             "calls": '{"name": "skill_view", "arguments": '
                      '{"name": "deterministic-answers"}}'},
            {"role": "assistant", "tool_name": "write_file",
             "text": '{"path": "testing/demo.py", "content": "..."}'},
        ]
        fake = FakeAdjudicator()
        doc = _assess_fixture("", [], tree["root"], fake, scope="session",
                              transcript=retired, in_context=[])
        check("the session scope no longer adjudicates skill use",
              doc["verdict"] == "not-applicable"
              and doc["adjudication"]["items"] == 0 and not fake.requests,
              json.dumps(doc["adjudication"]))
        check("the session scope states why it is inert",
              "retired" in (doc.get("not_applicable") or ""),
              json.dumps(doc.get("not_applicable")))

        pr_root = Path(tempfile.mkdtemp(prefix="watchdog-pr-"))
        subprocess.run(["git", "init", "-q"], cwd=pr_root, check=False)
        subprocess.run(["git", "config", "user.email", "canary@example.invalid"],
                       cwd=pr_root, check=False)
        subprocess.run(["git", "config", "user.name", "canary"], cwd=pr_root,
                       check=False)
        (pr_root / "docs").mkdir()
        (pr_root / "docs" / "x.md").write_text("one\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=pr_root, check=False)
        subprocess.run(["git", "commit", "-qm", "one"], cwd=pr_root, check=False)
        head = _git(pr_root, "rev-parse", "HEAD").stdout.strip()
        base = _git(pr_root, "rev-parse", "HEAD~0").stdout.strip()
        event = {"pull_request": {"number": 1, "body":
                                  "Not-applicable: docs-only: one line\n",
                                  "base": {"sha": head}, "head": {"sha": head}}}
        event_path = Path(tempfile.mkdtemp(prefix="watchdog-event-")) / "event.json"
        event_path.write_text(json.dumps(event), encoding="utf-8")
        pr = load_pr(event_path, pr_root)
        check("a clean PR with a not-applicable body loads",
              not pr["extra"] and pr["subject"] == "pr:1",
              json.dumps(pr["extra"]))
        (pr_root / "docs" / "x.md").write_text("two\n", encoding="utf-8")
        pr = load_pr(event_path, pr_root)
        check("a dirty PR checkout is refused",
              "pr-tree-dirty" in codes(pr["extra"]))
        (pr_root / "docs" / "x.md").write_text("one\n", encoding="utf-8")
        bad_event = dict(event)
        bad_event["pull_request"] = dict(event["pull_request"],
                                          head={"sha": "0" * 40})
        event_path.write_text(json.dumps(bad_event), encoding="utf-8")
        pr = load_pr(event_path, pr_root)
        check("a PR proof not run on its head sha is refused",
              "pr-head-mismatch" in codes(pr["extra"]))
        empty = dict(event)
        empty["pull_request"] = dict(event["pull_request"], body="")
        event_path.write_text(json.dumps(empty), encoding="utf-8")
        pr = load_pr(event_path, pr_root)
        check("a PR with an empty body is refused",
              "pr-body-empty" in codes(pr["extra"]))

        # `actions/checkout` on a pull_request lands on refs/pull/N/merge, whose
        # second parent is the PR head. That checkout is the bytes CI tests, so
        # it must be accepted, not refused as a mismatch.
        (pr_root / "docs" / "x.md").write_text("two\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-qam", "two"], cwd=pr_root, check=False)
        head2 = _git(pr_root, "rev-parse", "HEAD").stdout.strip()
        subprocess.run(["git", "checkout", "-q", "-b", "pr-base", base],
                       cwd=pr_root, check=False)
        subprocess.run(["git", "merge", "-q", "--no-ff", "-m", "merge", head2],
                       cwd=pr_root, check=False)
        event_path.write_text(json.dumps({"pull_request": {
            "number": 2, "body": "Not-applicable: docs-only: one line\n",
            "base": {"sha": base}, "head": {"sha": head2}}}), encoding="utf-8")
        pr = load_pr(event_path, pr_root)
        check("a pull_request merge checkout is accepted as the PR bytes",
              not pr["extra"], json.dumps(pr["extra"]))

        # Drive `main()`, not the helper: a canary that calls `content_age()`
        # directly stays green when the wiring is swapped back to the clock,
        # which is exactly the defect it is meant to catch (found by planting it).
        stamped = Path(tempfile.mkdtemp(prefix="watchdog-age-"))
        demo_tree(stamped)
        planted = 1796520000.0
        os.utime(stamped / "testing" / "demo.py", (planted, planted))
        na_body = Path(tempfile.mkdtemp(prefix="watchdog-age-body-")) / "body.md"
        na_body.write_text("Not-applicable: docs-only: no script here\n",
                           encoding="utf-8")
        captured = StringIO()
        with redirect_stdout(captured), redirect_stderr(captured):
            exit_code = main(["--scope", "card", "--body-file", str(na_body),
                              "--changed", "testing/demo.py", "--root", str(stamped),
                              "--dry-run", "--json"])
        document = json.loads(captured.getvalue())
        aged = document["header"]["content_checked_at"]
        check("main reports the artifact's mtime, not the clock",
              exit_code == 3 and aged == datetime.fromtimestamp(
                  planted, timezone.utc).isoformat(timespec="seconds"), aged)

        generated = demo_tree(Path(tempfile.mkdtemp(prefix="watchdog-binding-")))
        one = _assess_fixture(deterministic_block() + "\n" + ADVERSARIAL_BLOCK,
                              generated["changed"], generated["root"],
                              FakeAdjudicator())
        two = _assess_fixture(deterministic_block() + "\n" + ADVERSARIAL_BLOCK.replace(
            "the cache key now hashes", "the cache key now salts"),
            generated["changed"], generated["root"], FakeAdjudicator())
        check("a changed attack moves the adjudication request",
              one["adjudication"]["key"] != two["adjudication"]["key"])
        three = _assess_fixture(deterministic_block() + "\n" + ADVERSARIAL_BLOCK,
                               ["docs/only.md"], generated["root"],
                               FakeAdjudicator())
        check("a changed path list moves the capability set",
              three["capability_paths"] != one["capability_paths"])

        # This card (2026-12-11): 20 of that day's 30 adjudications were served
        # by the Nous fallback and nothing in the run said so — a degraded day
        # was discoverable only by reading the verdict cache by hand. Plant the
        # primary down so the chain's backup answers, and require the run
        # summary to name the provider that actually served the ruling.
        digest = sha256_text(json.dumps(
            parse_body(ADVERSARIAL_BLOCK)["adversarial"][0], sort_keys=True))[:12]

        def _primary_down(prompt, timeout=agy_verdict.DEFAULT_TIMEOUT, model=None):
            raise agy_verdict.AdjudicationUnavailable("cli-failed", "planted down")

        def _backup_up(prompt, timeout=agy_verdict.DEFAULT_TIMEOUT, model=None):
            return agy_verdict.Answer(
                f"ITEM adversarial:{digest}\nVERDICT: TRUE\n"
                "REASON: the planted fallback settles it", "nous-free")

        targets = agy_verdict.ADJUDICATOR_TARGETS
        provider_cache = Path(tempfile.mkdtemp(prefix="watchdog-provider-"))
        try:
            agy_verdict.ADJUDICATOR_TARGETS = (
                agy_verdict.AdjudicatorTarget("agy", "agy", agy_verdict.MODEL,
                                              _primary_down, primary=True),
                agy_verdict.AdjudicatorTarget("nous-free", "nous",
                                              agy_verdict.NOUS_MODEL, _backup_up))
            first = _assess_fixture(
                both, tree["changed"], tree["root"],
                Adjudicator(provider_cache, runner=agy_verdict.default_runner))
        finally:
            agy_verdict.ADJUDICATOR_TARGETS = targets
        check("a fallback ruling is recorded with the provider that served it",
              first["verdict"] == "pass"
              and first["adjudication"].get("provider") == "nous-free",
              json.dumps(first["adjudication"]))
        hit = _assess_fixture(
            both, tree["changed"], tree["root"],
            Adjudicator(provider_cache, runner=agy_verdict.default_runner))
        check("the cached ruling still names its provider",
              hit["verdict"] == "pass" and hit["adjudication"]["calls"] == 0
              and hit["adjudication"].get("provider") == "nous-free",
              json.dumps(hit["adjudication"]))
        head = header_document("2026-12-11T00:00:00+00:00")["header"]
        captured = StringIO()
        render({**first, "header": head}, stream=captured)
        printed = captured.getvalue()
        check("the run summary names the provider mix, not just the rulings",
              "1 of 1 rulings via nous-free" in printed,
              printed.strip().splitlines()[-1] if printed.strip() else "")
        plain = _assess_fixture(both, tree["changed"], tree["root"],
                                FakeAdjudicator())
        captured = StringIO()
        render({**plain, "header": head}, stream=captured)
        check("a ruling older than the provider field reads as unrecorded, "
              "never as agy's",
              "(provider unrecorded)" in captured.getvalue(),
              captured.getvalue().strip().splitlines()[-1]
              if captured.getvalue().strip() else "")
        shutil.rmtree(provider_cache, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [(name, detail) for name, ok, detail in checks if not ok]
    if not quiet:
        for name, ok, detail in checks:
            print(f"{'PASS' if ok else 'FAIL'} {name}"
                  + (f" ({detail})" if detail and not ok else ""))
        print(f"\nself-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 0 if not failed else 2


def replay(path: Path) -> int:
    """Recorded bodies and rulings, replayed. The fixture names its source."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 1
    if not str(document.get("source") or "").strip():
        print(f"replay: {path.name} names no source for its cases", file=sys.stderr)
        return 1
    failures = 0
    for case in document.get("cases") or []:
        root = Path(tempfile.mkdtemp(prefix="watchdog-replay-"))
        demo_tree(root)
        replies = case.get("replies") or {}
        got = _assess_fixture(case.get("body") or "", case.get("changed") or [],
                              root, FakeAdjudicator(replies),
                              scope=case.get("scope", "card"),
                              transcript=case.get("transcript"),
                              in_context=case.get("in_context"))
        expected = case.get("expect") or {}
        ok = (got["verdict"] == expected.get("verdict")
              and codes(got["findings"]) == sorted(expected.get("codes") or []))
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} replay {case.get('name')}: "
              f"{got['verdict']} {codes(got['findings'])}")
        shutil.rmtree(root, ignore_errors=True)
    if failures:
        return 2
    print(f"replay: {len(document.get('cases') or [])} case(s) from {Path(path).name}")
    return 0


def check_bindings() -> int:
    """Every declared varying read must move the document."""
    root = Path(tempfile.mkdtemp(prefix="watchdog-bindings-"))
    failures = 0
    try:
        demo_tree(root)
        body = deterministic_block() + "\n" + ADVERSARIAL_BLOCK
        one = _assess_fixture(body, ["testing/demo.py"], root, FakeAdjudicator())
        two = _assess_fixture(body.replace("hashes", "salts"), ["testing/demo.py"],
                              root, FakeAdjudicator())
        moved = one["adjudication"]["key"] != two["adjudication"]["key"]
        failures += 0 if moved else 1
        print(f"{'PASS' if moved else 'FAIL'} binding body: "
              f"{'moves the request key' if moved else 'is hard-coded'}")
        three = _assess_fixture(body, ["docs/only.md"], root, FakeAdjudicator())
        moved = (three["capability_paths"], three["verdict"]) != (
            one["capability_paths"], one["verdict"])
        failures += 0 if moved else 1
        print(f"{'PASS' if moved else 'FAIL'} binding changed: "
              f"{'moves the capability set' if moved else 'is hard-coded'}")
        cache = Path(tempfile.mkdtemp(prefix="watchdog-bindings-cache-"))
        runner = agy_verdict.FakeRunner(
            "ITEM adversarial:" + sha256_text(json.dumps(
                parse_body(body)["adversarial"][0], sort_keys=True))[:12]
            + "\nVERDICT: TRUE\nREASON: planted")
        a = _assess_fixture(body, ["testing/demo.py"], root, Adjudicator(cache, runner=runner))
        b = _assess_fixture(body, ["testing/demo.py"], root, Adjudicator(cache, runner=runner))
        moved = a["adjudication"]["calls"] == 1 and b["adjudication"]["calls"] == 0
        failures += 0 if moved else 1
        print(f"{'PASS' if moved else 'FAIL'} binding verdicts: "
              f"{'the cache moves with the bundle' if moved else 'is hard-coded'}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{'PASS' if not failures else 'FAIL'} bindings: 3 read(s)")
    return 0 if not failures else 2


# --- CLI --------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Refuse promotion unless the skills in context were used.")
    parser.add_argument("--scope", choices=("card", "pr", "session"))
    parser.add_argument("--card", help="kanban card id (card scope)")
    parser.add_argument("--body-file", help="a card or PR body from disk (card scope)")
    parser.add_argument("--changed", help="comma-separated paths, with --body-file")
    parser.add_argument("--db", default=os.environ.get("HERMES_KANBAN_DB")
                        or str(Path.home() / ".hermes" / "kanban" / "boards"
                               / os.environ.get("HERMES_KANBAN_BOARD", "notthott")
                               / "kanban.db"))
    parser.add_argument("--base", default="origin/main",
                        help="the ref a card diff is taken against")
    parser.add_argument("--event", help="the GitHub event JSON (pr scope)")
    parser.add_argument("--session", help="the session id (session scope)")
    parser.add_argument("--transcript", help="a transcript JSON, instead of the db")
    parser.add_argument("--state-db", default=str(DEFAULT_STATE_DB))
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--cache", default=str(agy_verdict.DEFAULT_CACHE))
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--model", default=agy_verdict.MODEL)
    parser.add_argument("--dry-run", action="store_true",
                        help="evaluate and print; a needed adjudication exits 3")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", help="replay recorded cases from this fixture")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now = utc_now()
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps(header_document(now), indent=1, sort_keys=True))
        return 0
    if not args.scope:
        print("process_watchdog: --scope is required", file=sys.stderr)
        return 2

    root = Path(args.root).resolve()
    adjudicator = Adjudicator(args.cache, at=now, timeout=args.timeout,
                              dry_run=args.dry_run)

    if args.scope == "card":
        if args.body_file:
            body = Path(args.body_file).read_text(encoding="utf-8")
            subject = Path(args.body_file).stem
            changed = [part.strip() for part in (args.changed or "").split(",")
                       if part.strip()]
            extra = []
        elif args.card:
            title, body = card_body(Path(args.db), args.card)
            subject = f"{args.card} {title}"
            changed = changed_from_git(root, args.base)
            extra = []
        else:
            print("process_watchdog: card scope needs --card or --body-file",
                  file=sys.stderr)
            return 2
        document = assess(scope="card", subject=subject, body=body, changed=changed,
                          root=root, adjudicator=adjudicator, timeout=args.timeout,
                          now=now, extra_findings=extra)
        checked = content_age(root, changed)
    elif args.scope == "pr":
        if not args.event:
            print("process_watchdog: pr scope needs --event", file=sys.stderr)
            return 2
        loaded = load_pr(Path(args.event), root)
        document = assess(scope="pr", subject=loaded["subject"], body=loaded["body"],
                          changed=loaded["changed"], root=root,
                          adjudicator=adjudicator, timeout=args.timeout, now=now,
                          extra_findings=loaded["extra"])
        checked = content_age(root, loaded["changed"])
    else:
        if not (args.session or args.transcript):
            print("process_watchdog: session scope needs --session or --transcript",
                  file=sys.stderr)
            return 2
        transcript = load_session(args.session or "", Path(args.state_db),
                                  args.transcript or "")
        document = assess(scope="session", subject=f"session:{args.session or args.transcript}",
                          body="", changed=[], root=root, adjudicator=adjudicator,
                          now=now, transcript=transcript, in_context=[])
        checked = ""
    document["header"] = header_document(now, checked)["header"]
    if args.json:
        print(json.dumps({"header": document.pop("header"), **document},
                         indent=1, sort_keys=True))
    else:
        render(document)
    return {"pass": 0, "not-applicable": 0, "blocked": 1,
            "adjudicator-unavailable": 3}.get(document["verdict"], 2)


if __name__ == "__main__":
    sys.exit(main())
