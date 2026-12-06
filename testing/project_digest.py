#!/usr/bin/env python3
"""project_digest.py — build the evidence pack a whole-tree review is fed.

A reviewer asked "is this tree coherent" over 300 KB of prose will answer from
whichever file it read last. This module builds one document out of the tree's
own bytes and nothing else:

  * **documents of record** — `README.md`, `AGENTS.md`, `docs/roadmap.md`,
    copied byte for byte, because a paraphrase of a claim is a different claim;
  * **decisions index** — one row per file in `docs/decisions/`: path, title,
    line count, sha256. The file is named, not quoted: the 130 KB transport wall
    in `docs/decisions/agy-as-adjudicator.md` puts large evidence behind a
    path + commit + sha256, and the reviewer may ask for one by name;
  * **gate table** — every `python3 testing/...` invocation found in
    `testing/README.md`, with the line it sits on and whether the script exists.
    A gate nobody can run is a sentence, so the table says which it is;
  * **board export** — the kanban board read with sqlite3, read-only, and
    written beside the digest as `BOARD-<date>.json`. Only `id`, `status`,
    `title` and the last block reason are read. `body`, `result`, comments and
    assignees are internal prose and this repository is public; the rule is
    `testing/roadmap_snapshot.py`'s, not a new one. The owner's real name, if a
    card carries it, prints as "the owner" and the export counts the redactions:
    `testing/docs_gate.py` refuses that name in any docs/ page, and a silent
    redaction would be a different document than the one the reviewer read;
  * **torture ledger summary** — counts, keys and states out of
    `docs/qa/torture/ledger.json`, never the 60 KB of probe transcripts;
  * **changelog window** — the `## [...]` sections of `CHANGELOG.md` dated
    inside the last 60 days, plus `Unreleased`, copied verbatim.

Every section carries `- source: <path> sha256=<hash> bytes=<n> lines=<n>` for
each file it came from, and `--verify` re-hashes those paths against the tree.
A digest whose numbers no longer describe the tree is worse than no digest: it
is a comfortable fiction in the reviewer's only window, so `--verify` fails
when a cited path is gone or a cited byte moved.

There is no authored prose in the output beyond headings and the mechanical
key/value lines. Where a section would need a sentence ("this looks healthy"),
it prints counts instead.

    python3 testing/project_digest.py --write --now "2026-12-05T12:00:00+00:00"
    python3 testing/project_digest.py --verify docs/review/DIGEST-2026-12-05.md
    python3 testing/project_digest.py --check-findings docs/review/FINDINGS-2026-12-05.json
    python3 testing/project_digest.py --self-test
    python3 testing/project_digest.py --replay docs/review/fixtures/replay.json
    python3 testing/project_digest.py --check-bindings
    python3 testing/project_digest.py --header

Exit codes: 0 the digest verifies (or was written), 1 a verification finding or
a discarded finding, 2 usage or a failed self-test/replay, 3 an input the tool
cannot answer without (board database, evidence file) — a named gap, never a
silent skip.

Standard library only. No clock in the build path: `--now` is the only time the
digest knows, so the self-test and the replay are byte-identical across runs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

SCHEMA = "review-digest/1"
BOARD_SCHEMA = "review-board-export/1"
BOARD_SLUG = "notthott"
DAYS = 60
BLOCK_REASON_MAX = 240

DOCUMENTS = ("README.md", "AGENTS.md", "docs/roadmap.md")
DECISIONS_DIR = "docs/decisions"
GATE_DOC = "testing/README.md"
CHANGELOG = "CHANGELOG.md"
LEDGER = "docs/qa/torture/ledger.json"
LEDGER_DOC = "docs/qa/torture/LEDGER.md"
OUT_DIR = "docs/review"

# Order the board is printed in: what closed, what is stuck, what is live, what
# is queued. `archived` is a prune state and only its count is printed.
BOARD_GROUPS = ("done", "blocked", "running", "review", "ready", "todo",
                "scheduled", "triage")
BOARD_LISTED = ("done", "blocked", "running", "review", "ready", "todo",
                "scheduled", "triage")

# The reads this digest is built on, and the fields every section record
# carries. `--check-bindings` re-runs the build with a sentinel in each varying
# read and requires the bytes to move: a source frozen into the module would
# keep printing the first tree while `<path> sha256=` still looked honest.
BINDINGS = {
    "reads": {
        "documents": {"kind": "source", "varies": True,
                      "names": "the verbatim document set"},
        "decisions": {"kind": "source", "varies": True,
                      "names": "the decisions index rows"},
        "gates": {"kind": "source", "varies": True,
                  "names": "the testing/README.md command table"},
        "board_rows": {"kind": "source", "varies": True,
                       "names": "the exported kanban rows"},
        "ledger": {"kind": "source", "varies": True,
                   "names": "the torture ledger counts"},
        "changelog": {"kind": "source", "varies": True,
                      "names": "the changelog sections in the window"},
        "window": {"kind": "request", "varies": True,
                   "names": "--now and --days, which decide the window"},
    },
    "writes": ["slug", "title", "sources", "body"],
}

SOURCE_LINE = re.compile(r"^- source: `([^`]+)` sha256=`([0-9a-f]{64})` "
                         r"bytes=`(\d+)` lines=`(\d+)`$")
SECTION_HEADING = re.compile(r"^## (\d+)\. ([a-z0-9-]+)$")
FENCE = re.compile(r"^(`{3,}|~{3,})\s*$")
CHANGELOG_SECTION = re.compile(r"^## \[([^\]]+)\](?:\s*-\s*(\d{4}-\d{2}-\d{2}))?\s*$")
GATE_COMMAND = re.compile(r"^\s*(?:python3?|python)\s+(testing/[A-Za-z0-9_./-]+\.py)")
SHA = re.compile(r"^[0-9a-f]{64}$")
# The board is internal prose and this digest is committed to a public
# repository, where `testing/docs_gate.py` refuses the owner's real name in any
# docs/ page. A card title or a block reason may carry it; the digest prints
# "the owner" and counts what it changed, because a silent redaction is a
# different document than the one the reviewer read.
OWNER_NAME = re.compile(r"\bIan's\b|\bIan\b")


def redact_owner(text: str) -> tuple[str, int]:
    found = OWNER_NAME.findall(text or "")
    if not found:
        return text, 0
    return OWNER_NAME.sub(
        lambda hit: "the owner's" if hit.group(0).endswith("'s") else "the owner",
        text), len(found)


class Gap(Exception):
    """An input the digest cannot be built without. Exit 3, never a skip."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# --- small helpers -----------------------------------------------------------

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def read_text(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace")


def line_count(text: str) -> int:
    return len(text.splitlines())


def _within(root: Path, rel: str) -> Path | None:
    """A digest source path is repo-relative and may not climb out of the tree."""
    if not rel or rel.startswith(("/", "~")) or ".." in Path(rel).parts:
        return None
    return Path(root) / rel


def source_row(root: Path, rel: str) -> dict:
    path = _within(root, rel)
    if path is None or not path.is_file():
        raise Gap("source-missing", rel)
    data = path.read_bytes()
    return {"path": rel, "sha256": sha256_bytes(data), "bytes": len(data),
            "lines": len(data.decode("utf-8", "replace").splitlines())}


def source_line(row: dict) -> str:
    return (f"- source: `{row['path']}` sha256=`{row['sha256']}` "
            f"bytes=`{row['bytes']}` lines=`{row['lines']}`")


def fence_for(body: str) -> str:
    """A fence longer than any fence-like run inside the body."""
    longest = 0
    for match in re.finditer(r"^(`{3,}|~{3,})\s*$", body, re.M):
        longest = max(longest, len(match.group(1)))
    return "~" * max(4, longest + 1)


def table(header: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(header) + " |",
           "|" + "|".join("---" for _ in header) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return out


def clean_inline(text: str) -> str:
    """One table cell from arbitrary text: no newlines, no column breaks."""
    return " ".join(str(text or "").split()).replace("|", "\\|")


# --- the board ---------------------------------------------------------------

def board_path(explicit: str | None = None) -> Path:
    """--board-db, then $HERMES_KANBAN_DB, then this board's home path."""
    if explicit:
        return Path(explicit)
    env = os.environ.get("HERMES_KANBAN_DB")
    if env:
        return Path(env)
    return Path.home() / ".hermes" / "kanban" / "boards" / BOARD_SLUG / "kanban.db"


def read_export(path: Path) -> dict:
    """The rows a digest was built on, so a rebuild is not a new read.

    A review cites line numbers, and a rebuild from a moved board would shift
    every one of them. `--board-export` re-derives the digest from the export it
    was built on, redaction included, and the export's own `captured_at` is
    carried by the caller.
    """
    try:
        document = json.loads(read_text(path))
    except (OSError, ValueError) as error:
        raise Gap("board-export-unreadable", f"{path}: {error}")
    rows = document.get("rows") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        raise Gap("board-export-unreadable", f"{path}: no `rows` list")
    # The export's own text is already single-line and truncated; re-cleaning it
    # would move a byte (a trailing space) and a rebuild would stop matching the
    # digest the review was made against.
    out = [{"id": row.get("id") or "", "status": row.get("status") or "",
            "title": row.get("title") or "",
            "blocked_reason": row.get("blocked_reason") or ""} for row in rows]
    counts = document.get("counts")
    return {"rows": out,
            "counts": counts if isinstance(counts, dict) else None}


def read_board(path: Path) -> list[dict]:
    """Rows of id/status/title/blocked_reason. Read-only, no body, no comments."""
    if not Path(path).is_file():
        raise Gap("board-not-found", str(path))
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise Gap("board-unreadable", f"{path}: {error}")
    try:
        rows = conn.execute(
            "select id, status, title from tasks order by id").fetchall()
    except sqlite3.Error as error:
        conn.close()
        raise Gap("board-unreadable", f"{path}: {error}")
    reasons: dict[str, str] = {}
    try:
        for task_id, payload in conn.execute(
                "select task_id, payload from task_events "
                "where kind = 'blocked' order by id asc"):
            try:
                reason = json.loads(payload or "{}").get("reason") or ""
            except ValueError:
                reason = ""
            reason = clean_inline(reason)[:BLOCK_REASON_MAX]
            if task_id not in reasons or reason:
                reasons[task_id] = reason
    except sqlite3.Error:
        # No event table: a board too old to record reasons is still a board.
        reasons = {}
    finally:
        conn.close()
    out = []
    for task_id, status, title in rows:
        out.append({"id": task_id, "status": status or "unknown",
                    "title": clean_inline(title or ""),
                    "blocked_reason": reasons.get(task_id, "")})
    out.sort(key=lambda row: (row["status"], row["id"]))
    return out


def board_export(rows: list[dict], captured_at: str,
                 pinned_counts: dict | None = None) -> dict:
    counts: dict[str, int] = dict(pinned_counts or {})
    derived: dict[str, int] = {}
    for row in rows:
        derived[row["status"]] = derived.get(row["status"], 0) + 1
    # The pinned counts carry what the export deliberately does not list
    # (`archived`), and the rows are authoritative for everything they do carry.
    counts.update(derived)
    listed, redactions = [], 0
    for row in rows:
        if row["status"] not in BOARD_LISTED:
            continue
        title, title_hits = redact_owner(row["title"])
        reason, reason_hits = redact_owner(row["blocked_reason"])
        redactions += title_hits + reason_hits
        listed.append({"id": row["id"], "status": row["status"], "title": title,
                       "blocked_reason": reason})
    listed.sort(key=lambda row: (BOARD_LISTED.index(row["status"]), row["id"]))
    canonical = json.dumps(listed, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return {"schema": BOARD_SCHEMA, "board": BOARD_SLUG,
            "captured_at": captured_at, "source": "kanban.db",
            "fingerprint": sha256_bytes(canonical.encode("utf-8")),
            "redactions": redactions,
            "counts": {status: counts[status] for status in
                       sorted(counts)},
            "rows": listed}


# --- the sections ------------------------------------------------------------

def documents_section(root: Path, documents=DOCUMENTS) -> dict:
    sources, body = [], []
    for rel in documents:
        row = source_row(root, rel)
        sources.append(row)
        text = read_text(root / rel)
        fence = fence_for(text)
        body.extend([f"### `{rel}`", "", fence,
                     text.rstrip("\n"), fence, ""])
    return {"slug": "documents-of-record",
            "title": "Documents of record, verbatim",
            "sources": sources, "body": body}


def decisions_section(root: Path) -> dict:
    directory = root / DECISIONS_DIR
    if not directory.is_dir():
        raise Gap("source-missing", DECISIONS_DIR)
    rows, sources = [], []
    for path in sorted(directory.glob("*.md")):
        rel = path.relative_to(root).as_posix()
        row = source_row(root, rel)
        sources.append(row)
        title = ""
        for line in read_text(path).splitlines():
            if line.startswith("# "):
                title = clean_inline(line[2:])
                break
        rows.append([f"`{rel}`", title or "-", row["lines"], f"`{row['sha256']}`"])
    body = table(["path", "title", "lines", "sha256"], rows) + [""]
    return {"slug": "decisions-index", "title": "Decisions index",
            "sources": sources, "body": body}


def gates_section(root: Path) -> dict:
    rel = GATE_DOC
    source = source_row(root, rel)
    rows, seen = [], set()
    for number, line in enumerate(read_text(root / rel).splitlines(), 1):
        match = GATE_COMMAND.match(line)
        if not match:
            continue
        script = match.group(1)
        command = clean_inline(line).split("#")[0].strip()
        key = (script, command)
        if key in seen:
            continue
        seen.add(key)
        rows.append([f"`{script}`", f"`{command}`", number,
                     "yes" if (root / script).is_file() else "no"])
    body = table(["script", "command", "readme line", "in tree"], rows) + [""]
    return {"slug": "gate-table", "title": "Gate table from testing/README.md",
            "sources": [source], "body": body}


def export_bytes(export: dict) -> bytes:
    return (json.dumps(export, indent=1, sort_keys=True) + "\n").encode("utf-8")


def board_section(root: Path, rows: list[dict], captured_at: str,
                  export_rel: str, export: dict) -> dict:
    # The export is serialised here, not read back: the digest's hash is over the
    # bytes `--write` puts on disk, so a build that never wrote the file still
    # names the same hash the written file will have.
    data = export_bytes(export)
    source = {"path": export_rel, "sha256": sha256_bytes(data),
              "bytes": len(data), "lines": len(data.decode("utf-8").splitlines())}
    counts = export["counts"]
    count_rows = [[status, counts.get(status, 0)] for status in
                  sorted(counts)]
    count_rows.append(["total", sum(counts.values())])
    body = table(["status", "cards"], count_rows) + [""]
    row_table = []
    for row in export["rows"]:
        name = f"`{row['id']}`"
        reason = row["blocked_reason"] or "-"
        row_table.append([name, row["status"], row["title"] or "-", reason])
    body += table(["card", "status", "title", "blocked reason"], row_table) + [""]
    return {"slug": "board-export",
            "title": "Board state, exported read-only",
            "sources": [source], "body": body}


def ledger_section(root: Path) -> dict:
    sources = [source_row(root, LEDGER), source_row(root, LEDGER_DOC)]
    try:
        data = json.loads(read_text(root / LEDGER))
    except ValueError as error:
        raise Gap("ledger-unparseable", f"{LEDGER}: {error}")
    if not isinstance(data, dict):
        raise Gap("ledger-unparseable", f"{LEDGER}: top level is not an object")
    body: list[str] = []
    fields = []
    for key in ("schema", "run_at", "run_id", "base", "corpus", "probes",
                "pass_rate", "cadence", "reachable"):
        if key in data:
            fields.append([key, clean_inline(data[key])])
    body += table(["field", "value"], fields) + [""]
    for key in ("outcomes", "verdicts", "states"):
        block = data.get(key)
        if isinstance(block, dict) and block:
            body += table([key, "count"],
                          [[clean_inline(name), block[name]]
                           for name in sorted(block)]) + [""]
    defects: dict[str, int] = {}
    if isinstance(data.get("defects"), dict):
        for name, row in data["defects"].items():
            state = row.get("state") if isinstance(row, dict) else None
            defects[f"{name} [{state or 'unknown'}]"] = defects.get(
                f"{name} [{state or 'unknown'}]", 0) + 1
    elif isinstance(data.get("results"), list):
        for row in data["results"]:
            for name in (row.get("defect_keys") or []):
                defects[name] = defects.get(name, 0) + 1
    if defects:
        ordered = sorted(defects.items(), key=lambda item: (-item[1], item[0]))
        body += table(["defect", "sightings"],
                      [[f"`{clean_inline(name)}`", count] for name, count in ordered]) + [""]
    else:
        body += table(["defect", "sightings"], []) + [""]
    return {"slug": "torture-ledger", "title": "Torture ledger summary",
            "sources": sources, "body": body}


def changelog_sections(root: Path, now: datetime, days: int) -> tuple[dict, dict]:
    text = read_text(root / CHANGELOG)
    source = source_row(root, CHANGELOG)
    blocks: list[tuple[str, str, list[str]]] = []
    current = None
    for line in text.splitlines():
        match = CHANGELOG_SECTION.match(line)
        if match:
            current = (match.group(1), match.group(2) or "", [line])
            blocks.append(current)
            continue
        if current is not None:
            current[2].append(line)
    start = now.date() - timedelta(days=days)
    included, excluded = [], []
    for name, date, lines in blocks:
        if date:
            try:
                dated = datetime.strptime(date, "%Y-%m-%d").date()
            except ValueError:
                included.append(name)
                continue
            (included if dated >= start else excluded).append(name)
        else:
            included.append(name)
    body: list[str] = [f"- window: `{start.isoformat()}..{now.date().isoformat()}`",
                       f"- sections in window: `{len(included)}` of `{len(blocks)}`",
                       f"- excluded by the window: `{', '.join(excluded) or '-'}`",
                       ""]
    for name, date, lines in blocks:
        if name not in included:
            continue
        chunk = "\n".join(lines).rstrip("\n")
        fence = fence_for(chunk)
        body.extend([f"### `[{name}]`" + (f" `{date}`" if date else ""), "",
                     fence, chunk, fence, ""])
    section = {"slug": "changelog-window",
               "title": f"CHANGELOG.md, sections in the last {days} days",
               "sources": [source], "body": body}
    facts = {"included": included, "excluded": excluded,
             "sections": len(blocks), "window_start": start.isoformat()}
    return section, facts


# --- the document ------------------------------------------------------------

def build(root: Path, now: datetime, days: int = DAYS,
          board_rows: list[dict] | None = None,
          export_rel: str | None = None,
          documents=DOCUMENTS,
          pinned_counts: dict | None = None) -> tuple[str, dict]:
    """The digest text and the facts it is supposed to be about."""
    root = Path(root)
    captured_at = now.isoformat(timespec="seconds")
    stamp = now.date().isoformat()
    export_rel = export_rel or f"{OUT_DIR}/BOARD-{stamp}.json"

    sections: list[dict] = []
    sections.append(documents_section(root, documents))
    sections.append(decisions_section(root))
    sections.append(gates_section(root))
    export = board_export(board_rows or [], captured_at, pinned_counts)
    sections.append(board_section(root, board_rows or [], captured_at,
                                  export_rel, export))
    sections.append(ledger_section(root))
    changelog, changelog_facts = changelog_sections(root, now, days)
    sections.append(changelog)

    lines = [f"# Project digest — {stamp}", "",
             f"- schema: `{SCHEMA}`",
             f"- generated_at: `{captured_at}`",
             f"- days: `{days}`",
             f"- board: `{BOARD_SLUG}` rows: `{len(export['rows'])}`",
             f"- sections: `{len(sections)}`",
             ""]
    for number, section in enumerate(sections, 1):
        lines.append(f"## {number}. {section['slug']}")
        lines.append("")
        lines.extend(source_line(row) for row in section["sources"])
        lines.append("")
        lines.extend(section["body"])
    text = "\n".join(lines).rstrip("\n") + "\n"

    facts = {
        "sections": [section["slug"] for section in sections],
        "records": sections,
        "documents": [row for row in sections[0]["sources"]],
        "decisions": [{"path": row["path"], "sha256": row["sha256"],
                       "lines": row["lines"]} for row in sections[1]["sources"]],
        "board": {"counts": export["counts"],
                  "rows": [{"id": row["id"], "status": row["status"]}
                           for row in export["rows"]]},
        "ledger": {"path": sections[4]["sources"][0]["path"],
                   "sha256": sections[4]["sources"][0]["sha256"]},
        "changelog": changelog_facts,
        "digest_bytes": len(text.encode("utf-8")),
        "export": export,
        "export_rel": export_rel,
    }
    return text, facts


def gates_facts(root: Path) -> list[dict]:
    rel = GATE_DOC
    rows, seen = [], set()
    for number, line in enumerate(read_text(Path(root) / rel).splitlines(), 1):
        match = GATE_COMMAND.match(line)
        if not match:
            continue
        script = match.group(1)
        command = clean_inline(line).split("#")[0].strip()
        if (script, command) in seen:
            continue
        seen.add((script, command))
        rows.append({"script": script, "command": command, "line": number,
                     "present": (Path(root) / script).is_file()})
    return rows


# --- verification ------------------------------------------------------------

def parse_digest(text: str) -> tuple[dict, list[str]]:
    """Sections with their declared sources, plus parse findings."""
    findings: list[str] = []
    header: dict[str, str] = {}
    sections: list[dict] = []
    current: dict | None = None
    fence: str | None = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        match = FENCE.match(stripped)
        if match:
            token = match.group(1)
            if fence is None:
                fence = token[0] * len(token)
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
            continue
        if fence is not None:
            continue
        head = SECTION_HEADING.match(stripped)
        if head:
            current = {"number": int(head.group(1)),
                       "slug": head.group(2), "sources": [],
                       "line": lineno}
            sections.append(current)
            continue
        if stripped.startswith("## "):
            current = None
            continue
        if current is not None:
            source = SOURCE_LINE.match(stripped)
            if source:
                current["sources"].append(
                    {"path": source.group(1), "sha256": source.group(2),
                     "bytes": int(source.group(3)),
                     "lines": int(source.group(4))})
                continue
            if stripped.startswith("- source:"):
                findings.append(
                    f"digest:{lineno}: source-unreadable: {stripped[:120]}")
        elif stripped.startswith("- ") and ":" in stripped:
            key, value = stripped[2:].split(":", 1)
            header[key.strip()] = value.strip().strip("`")
    if fence is not None:
        findings.append("digest: unterminated fence")
    return {"header": header, "sections": sections}, findings


def verify(path: Path, root: Path) -> tuple[list[str], dict]:
    path = Path(path)
    if not path.is_file():
        return [f"{path}: digest-missing"], {}
    text = read_text(path)
    parsed, findings = parse_digest(text)
    sections = parsed["sections"]
    declared = parsed["header"].get("sections")
    if declared and declared.isdigit() and int(declared) != len(sections):
        findings.append(f"{path}: section-count: header says {declared}, "
                        f"document holds {len(sections)}")
    required = {"documents-of-record", "decisions-index", "gate-table",
                "board-export", "torture-ledger", "changelog-window"}
    found = {section["slug"] for section in sections}
    for slug in sorted(required - found):
        findings.append(f"{path}: section-missing: {slug}")
    for section in sections:
        if not section["sources"]:
            findings.append(f"{path}:{section['line']}: section-unnamed: "
                            f"{section['slug']} cites no source")
        for row in section["sources"]:
            place = _within(root, row["path"])
            if place is None:
                findings.append(f"{path}:{section['line']}: path-outside: "
                                f"{row['path']}")
                continue
            if not place.is_file():
                findings.append(f"{path}:{section['line']}: path-missing: "
                                f"{row['path']}")
                continue
            data = place.read_bytes()
            if sha256_bytes(data) != row["sha256"]:
                findings.append(
                    f"{path}:{section['line']}: hash-moved: {row['path']} "
                    f"digest says {row['sha256'][:12]}, tree holds "
                    f"{sha256_bytes(data)[:12]}")
            elif len(data) != row["bytes"]:
                findings.append(
                    f"{path}:{section['line']}: size-moved: {row['path']} "
                    f"digest says {row['bytes']}, tree holds {len(data)}")
    facts = {"digest": str(path), "digest_sha256": sha256_bytes(
        Path(path).read_bytes()), "sections": [s["slug"] for s in sections],
        "sources": sum(len(s["sources"]) for s in sections),
        "findings": findings, "verified": not findings}
    return findings, facts


# --- findings receipts -------------------------------------------------------

FINDING_FIELDS = ("id", "question", "severity", "claim", "evidence", "falsifier")
QUESTIONS = ("coherence", "direction", "risk", "contradiction")
SEVERITIES = ("high", "medium", "low")


def check_findings(path: Path, root: Path) -> tuple[list[str], dict]:
    """Every finding must cite `path:line` (or a command) that survives a read.

    A finding that cannot cite a line is discarded on receipt: the review
    protocol cannot record what the tree does not show, or the next review
    audits a claim nobody can re-run.
    """
    path = Path(path)
    try:
        document = json.loads(read_text(path))
    except (OSError, ValueError) as error:
        return [f"{path}: findings-unreadable: {error}"], {}
    rows = document.get("findings") if isinstance(document, dict) else None
    if not isinstance(rows, list) or not rows:
        return [f"{path}: findings-empty: no findings to receipt"], {}
    findings, receipts = [], []
    for row in rows:
        ident = str(row.get("id") or "?")
        missing = [field for field in FINDING_FIELDS if not str(
            row.get(field) or "").strip()]
        if missing:
            findings.append(f"{path}: {ident}: finding-incomplete: missing "
                            f"{', '.join(missing)}; discarded on receipt")
            receipts.append({"id": ident, "cited": False,
                             "why": f"missing {', '.join(missing)}"})
            continue
        if row.get("question") not in QUESTIONS:
            findings.append(f"{path}: {ident}: question-outside-remit: "
                            f"{row.get('question')!r}; discarded on receipt")
            receipts.append({"id": ident, "cited": False,
                             "why": "outside the four questions"})
            continue
        if row.get("severity") not in SEVERITIES:
            findings.append(f"{path}: {ident}: severity-unknown: "
                            f"{row.get('severity')!r}")
        evidence = str(row["evidence"]).strip()
        receipt = _citation(evidence, root)
        receipts.append({"id": ident, **receipt})
        if not receipt["cited"]:
            findings.append(f"{path}: {ident}: uncited: {receipt['why']}; "
                            f"discarded on receipt")
    return findings, {"findings": len(rows), "receipts": receipts}


CITATION = re.compile(
    r"`((?:\.{1,2}/)?[A-Za-z0-9_][A-Za-z0-9_./-]*?):(\d+(?:[-,]\d+)*)`")


def _lines_of(spec: str, length: int) -> tuple[list[int], str]:
    """`12`, `12-14` and `12,14` are all one citation's line list."""
    picked: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            low, high = part.split("-", 1)
            low, high = int(low), int(high)
            if high < low:
                return [], f"{part} is a backwards range"
            picked.extend([low, high])
            continue
        picked.append(int(part))
    for number in picked:
        if number < 1 or number > length:
            return [], f"line {number} is past the file's {length} lines"
    return picked, ""


def _citation(evidence: str, root: Path) -> dict:
    """A citation is a backticked path:line (or a command) that survives a read.

    A range (`path:22-23`) and a list (`path:623,625,634`) are read as the two
    halving lines they name, because a claim that spans a section cannot be
    pinned to one line without lying about where it ends.
    """
    if evidence.strip().startswith("command:"):
        body = evidence.split(":", 1)[1].strip()
        if len(body) < 8:
            return {"cited": False, "why": "command too short to re-run"}
        return {"cited": True, "kind": "command", "text": body[:400]}
    tokens = CITATION.findall(evidence)
    if not tokens:
        return {"cited": False,
                "why": "no `path:line` and no `command:` prefix"}
    cited, missing = [], []
    for rel, spec in tokens:
        place = _within(root, rel)
        if place is None:
            missing.append(f"{rel} climbs out of the tree")
            continue
        if not place.is_file():
            missing.append(f"{rel} is not in the tree")
            continue
        lines = read_text(place).splitlines()
        picked, why = _lines_of(spec, len(lines))
        if why:
            missing.append(f"{rel}:{spec} — {why}")
            continue
        cited.append({"path": rel, "lines": picked,
                      "text": [lines[n - 1].strip()[:160] for n in picked]})
    if missing:
        return {"cited": False, "why": "; ".join(missing),
                "resolved": cited}
    return {"cited": True, "kind": "line", "citations": cited}


# --- proof surfaces ----------------------------------------------------------

def header_document(now: str, root: Path, content_checked_at: str = "") -> dict:
    try:
        build_sha = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build_sha = ""
    return {"header": {"source": "testing/project_digest.py",
                       "build": build_sha or "no-git",
                       "generated_at": now,
                       "content_checked_at": content_checked_at or now,
                       "bindings": BINDINGS}}


def write(root: Path, now: datetime, days: int = DAYS,
          board_db: str | None = None,
          documents=DOCUMENTS,
          board_export: str | None = None) -> tuple[Path, Path, dict]:
    root = Path(root)
    pinned = read_export(root / board_export) if board_export else None
    rows = pinned["rows"] if pinned else read_board(board_path(board_db))
    pinned_counts = pinned["counts"] if pinned else None
    text, facts = build(root, now, days, rows, None, documents, pinned_counts)
    out = root / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    digest = out / f"DIGEST-{now.date().isoformat()}.md"
    export = out / f"BOARD-{now.date().isoformat()}.json"
    export.write_bytes(export_bytes(facts["export"]))
    text, facts = build(root, now, days, rows, None, documents, pinned_counts)
    digest.write_text(text, encoding="utf-8")
    return digest, export, facts


def plants(root: Path) -> None:
    """A throwaway tree shaped like the fixture: one defect per self-test case."""
    (root / "docs" / "decisions").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "qa" / "torture").mkdir(parents=True, exist_ok=True)
    (root / "testing").mkdir(parents=True, exist_ok=True)
    (root / "README.md").write_text("# Planted\n\n- shipped: everything\n",
                                    encoding="utf-8")
    (root / "AGENTS.md").write_text("# Agents\n\n~~~\nfenced\n~~~\n",
                                    encoding="utf-8")
    (root / "docs" / "roadmap.md").write_text(
        "# Roadmap\n\n- a thing\n- another thing\n", encoding="utf-8")
    (root / "docs" / "decisions" / "one.md").write_text(
        "# One decision\n\nBecause.\n", encoding="utf-8")
    (root / "docs" / "decisions" / "two.md").write_text(
        "# Two decision\n\nAlso because.\n", encoding="utf-8")
    (root / "testing" / "README.md").write_text(
        "# Gates\n\n```bash\npython3 testing/planted_gate.py --self-test\n"
        "python3 testing/absent_gate.py\n```\n", encoding="utf-8")
    (root / "testing" / "planted_gate.py").write_text("print('x')\n",
                                                      encoding="utf-8")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n- in flight\n\n"
        "## [0.2] - 2026-12-01\n\n### Fixed\n- a thing\n\n"
        "## [0.1] - 2026-10-01\n\n### Added\n- old thing\n", encoding="utf-8")
    (root / "docs" / "qa" / "torture" / "LEDGER.md").write_text(
        "# Ledger\n\nStates.\n", encoding="utf-8")
    (root / "docs" / "qa" / "torture" / "ledger.json").write_text(
        json.dumps({"schema": "torture-ledger/2", "probes": 2,
                    "pass_rate": 0.5, "outcomes": {"refused": 2},
                    "verdicts": {"unscored": 2},
                    "results": [{"defect_keys": ["ask:a#b"]},
                                {"defect_keys": ["ask:a#b", "ask:c#d"]}]},
                   indent=1) + "\n", encoding="utf-8")


def fixture_board() -> list[dict]:
    return [
        {"id": "t_a", "status": "done", "title": "shipped thing",
         "blocked_reason": ""},
        {"id": "t_b", "status": "blocked", "title": "stuck thing",
         "blocked_reason": "needs a decision"},
        {"id": "t_c", "status": "running", "title": "live thing",
         "blocked_reason": ""},
        {"id": "t_d", "status": "archived", "title": "pruned thing",
         "blocked_reason": ""},
        {"id": "t_e", "status": "blocked", "title": "owner words",
         "blocked_reason": "Only Ian writes this block."},
    ]


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        checks.append((name, bool(condition), detail))

    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    sandbox = Path(tempfile.mkdtemp(prefix="digest-selftest-"))
    try:
        plants(sandbox)
        rows = fixture_board()
        first, facts = build(sandbox, now, DAYS, rows)
        second, _ = build(sandbox, now, DAYS, rows)
        check("two builds at one instant are byte-identical", first == second)
        check("every required section is present",
              facts["sections"] == ["documents-of-record", "decisions-index",
                                    "gate-table", "board-export",
                                    "torture-ledger", "changelog-window"],
              str(facts["sections"]))
        check("documents are copied verbatim",
              "- shipped: everything" in first and "fenced" in first)
        check("the gate table keeps a gate whose script is missing",
              "`testing/absent_gate.py`" in first and "| no |" in first)
        check("the blocked reason reaches the export",
              "needs a decision" in first)
        check("the owner's real name prints as the owner, and is counted",
              "Only the owner writes this block." in first
              and "Ian" not in first
              and facts["export"]["redactions"] == 1,
              str(facts["export"].get("redactions")))
        check("archived cards are counted, not listed",
              "pruned thing" not in first and "| archived | 1 |" in first)
        check("the ledger's defect sightings are summed",
              "| `ask:a#b` | 2 |" in first, first[-400:])
        check("the changelog window drops the old section",
              facts["changelog"]["included"] == ["Unreleased", "0.2"]
              and facts["changelog"]["excluded"] == ["0.1"],
              str(facts["changelog"]))
        check("an old section's body is not copied",
              "old thing" not in first)
        check("every section declares at least one source",
              all(section["sources"] for section in
                  _sections_of(first)))

        digest_dir = sandbox / OUT_DIR
        digest_dir.mkdir(parents=True, exist_ok=True)
        (digest_dir / f"BOARD-{now.date()}.json").write_bytes(
            export_bytes(facts["export"]))
        text, facts = build(sandbox, now, DAYS, rows)
        digest = digest_dir / f"DIGEST-{now.date()}.md"
        digest.write_text(text, encoding="utf-8")
        findings, verified = verify(digest, sandbox)
        check("a fresh digest verifies", not findings, "; ".join(findings))
        check("verification reports the digest's own hash",
              SHA.match(verified.get("digest_sha256", "")) is not None)

        moved = sandbox / "docs" / "roadmap.md"
        moved.write_text(moved.read_text(encoding="utf-8") + "- planted\n",
                         encoding="utf-8")
        findings, _ = verify(digest, sandbox)
        check("a moved hash is named", any("hash-moved" in row for row in findings),
              "; ".join(findings))
        moved.write_text(moved.read_text(encoding="utf-8")[:-len("- planted\n")],
                         encoding="utf-8")

        (sandbox / "docs" / "decisions" / "two.md").unlink()
        findings, _ = verify(digest, sandbox)
        check("a removed cited path is named",
              any("path-missing" in row and "two.md" in row for row in findings),
              "; ".join(findings))
        (sandbox / "docs" / "decisions" / "two.md").write_text(
            "# Two decision\n\nAlso because.\n", encoding="utf-8")

        stripped = "\n".join(
            line for line in text.splitlines()
            if not line.startswith("- source: `testing/README.md`")) + "\n"
        digest.write_text(stripped, encoding="utf-8")
        findings, _ = verify(digest, sandbox)
        check("a section with no readable source is refused",
              any("source-unreadable" in row or "section-unnamed" in row
                  for row in findings), "; ".join(findings))
        digest.write_text(text, encoding="utf-8")

        receipt = sandbox / "findings.json"
        receipt.write_text(json.dumps({"findings": [
            {"id": "f1", "question": "coherence", "severity": "high",
             "claim": "two docs disagree", "evidence": "`README.md:3` says shipped",
             "falsifier": "a route that answers"},
            {"id": "f2", "question": "risk", "severity": "low",
             "claim": "vibes", "evidence": "this feels fragile",
             "falsifier": "nothing"},
            {"id": "f3", "question": "direction", "severity": "high",
             "claim": "gone", "evidence": "`docs/ghost.md:4`",
             "falsifier": "the file"},
            {"id": "f4", "question": "direction", "severity": "high",
             "claim": "past the end", "evidence": "`README.md:99`",
             "falsifier": "a shorter line"},
        ]}), encoding="utf-8")
        findings, facts_f = check_findings(receipt, sandbox)
        cited = [row for row in facts_f["receipts"] if row["cited"]]
        check("a cited line is receipted, an uncited finding discarded",
              len(cited) == 1 and len(facts_f["receipts"]) == 4,
              json.dumps(facts_f["receipts"]))
        check("discarded findings name their reason",
              any("uncited" in row for row in findings)
              and any("past the file" in row for row in findings),
              "; ".join(findings))

        bound = check_bindings(sandbox, now, rows)
        check("every declared read moves the digest", not bound, "; ".join(bound))

        header = header_document(now.isoformat(), ROOT)["header"]
        check("the header names a source and an age",
              header["source"] == "testing/project_digest.py"
              and bool(header["generated_at"]))
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    passed = sum(1 for _, ok, _ in checks if ok)
    for name, ok, detail in checks:
        if not ok:
            print(f"FAIL {name}" + (f" — {detail}" if detail else ""))
    print(f"{passed}/{len(checks)} checks passed")
    return 0 if passed == len(checks) else 2


def _sections_of(text: str) -> list[dict]:
    return parse_digest(text)[0]["sections"]


def check_bindings(root: Path, now: datetime, rows: list[dict]) -> list[str]:
    """Each varying read, sentineled, must move the digest's bytes."""
    findings: list[str] = []
    base, base_facts = build(root, now, DAYS, rows)
    probes = {
        "documents": lambda tree: _append(tree, "README.md", "- sentinel\n"),
        "decisions": lambda tree: _append(tree, "docs/decisions/one.md",
                                          "- sentinel\n"),
        "gates": lambda tree: _append(tree, GATE_DOC,
                                      "python3 testing/sentinel_gate.py\n"),
        "ledger": lambda tree: _rewrite_json(tree, LEDGER, "pass_rate", 0.99),
        "changelog": lambda tree: _append(tree, CHANGELOG,
                                          "\n## [0.3] - 2026-12-04\n\n- sentinel\n"),
        "board_rows": lambda tree: rows + [
            {"id": "t_sentinel", "status": "triage",
             "title": "sentinel", "blocked_reason": ""}],
        "window": lambda tree: None,
    }
    declared = {name for name, spec in BINDINGS["reads"].items()
                if spec.get("varies")}
    for name in sorted(declared - set(probes)):
        findings.append(f"binding-unproven: {name} is declared and has no probe")
    for name, plant in probes.items():
        if name not in declared:
            continue
        tree = Path(tempfile.mkdtemp(prefix=f"digest-bind-{name}-"))
        try:
            shutil.copytree(root, tree / "t")
            inner = tree / "t"
            value = plant(inner)
            if name == "window":
                text, _ = build(inner, now + timedelta(days=400), DAYS, rows)
            else:
                text, _ = build(inner, now, DAYS,
                                value if name == "board_rows" else rows)
            if text == base:
                findings.append(f"binding-frozen: {name} did not move the digest")
        finally:
            shutil.rmtree(tree, ignore_errors=True)
    for row in base_facts["records"]:
        if not set(row) >= set(BINDINGS["writes"]):
            findings.append(f"write-drift: section {row.get('slug')} lacks "
                            f"{sorted(set(BINDINGS['writes']) - set(row))}")
    return findings


def _append(root: Path, rel: str, text: str) -> None:
    path = Path(root) / rel
    data = path.read_text(encoding="utf-8")
    if not data.endswith("\n"):
        data += "\n"
    path.write_text(data + text, encoding="utf-8")


def _rewrite_json(root: Path, rel: str, key: str, value) -> None:
    path = Path(root) / rel
    document = json.loads(path.read_text(encoding="utf-8"))
    document[key] = value
    path.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")


REPLAY_KEYS = ("sections", "documents", "decisions", "gates", "board", "ledger",
               "changelog")


def replay(fixture_path: Path, root: Path) -> tuple[list[str], dict]:
    """Compare the built facts to the fixture's hand-written expectations."""
    try:
        fixture = json.loads(read_text(fixture_path))
    except (OSError, ValueError) as error:
        return [f"{fixture_path}: fixture-unreadable: {error}"], {}
    source = str(fixture.get("source") or "").strip()
    if not source:
        return [f"{fixture_path}: fixture-names-no-source"], {}
    tree = fixture.get("tree") or "."
    tree_root = (Path(root) / tree).resolve()
    now = _parse_now(fixture.get("now"))
    days = int(fixture.get("days") or DAYS)
    rows = fixture.get("board_rows") or []
    documents = tuple(fixture.get("document_set") or DOCUMENTS)
    text, facts = build(tree_root, now, days, rows, None, documents)
    facts["gates"] = gates_facts(tree_root)
    findings: list[str] = []
    expected = fixture.get("expect") or {}
    for key in REPLAY_KEYS:
        if key not in expected:
            findings.append(f"expectation-missing: {key}")
            continue
        if _fact(facts, key) != expected[key]:
            findings.append(f"expectation-moved: {key}: expected "
                            f"{json.dumps(expected[key], sort_keys=True)[:200]}, "
                            f"built "
                            f"{json.dumps(_fact(facts, key), sort_keys=True)[:200]}")
    return findings, {"fixture": str(fixture_path), "source": source,
                      "facts": facts, "digest_bytes": len(text.encode())}


def _fact(facts: dict, key: str):
    if key == "documents":
        return [{"path": row["path"], "sha256": row["sha256"],
                 "bytes": row["bytes"], "lines": row["lines"]}
                for row in facts["documents"]]
    return facts.get(key)


def _parse_now(value) -> datetime:
    if not value:
        return datetime.now(timezone.utc).replace(microsecond=0)
    text = str(value).replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# --- main --------------------------------------------------------------------

def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Build and verify a mechanical digest of this tree.")
    parser.add_argument("--write", action="store_true",
                        help="write docs/review/DIGEST-<date>.md and the board export")
    parser.add_argument("--verify", metavar="DIGEST",
                        help="re-hash every cited source of a digest")
    parser.add_argument("--check-findings", metavar="FINDINGS",
                        help="receipt a review's findings; uncited ones are discarded")
    parser.add_argument("--replay", metavar="FIXTURE",
                        help="compare a build over a fixture tree to its expectation")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove every declared read moves the digest")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header as JSON")
    parser.add_argument("--json", action="store_true", help="machine output")
    parser.add_argument("--root", default=None, help="tree root (default: this repo)")
    parser.add_argument("--board-db", default=None)
    parser.add_argument("--board-export", default=None,
                        help="rebuild from a pinned docs/review/BOARD-*.json")
    parser.add_argument("--now", default=None,
                        help="the instant the digest is built at, ISO 8601")
    parser.add_argument("--days", type=int, default=DAYS)
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else ROOT
    now = _parse_now(args.now)

    try:
        if args.self_test:
            return self_test()
        if args.header:
            print(json.dumps(header_document(now.isoformat(timespec="seconds"),
                                             root), indent=1, sort_keys=True))
            return 0
        if args.check_bindings:
            sandbox = Path(tempfile.mkdtemp(prefix="digest-bindings-"))
            try:
                plants(sandbox)
                findings = check_bindings(sandbox, now, fixture_board())
            finally:
                shutil.rmtree(sandbox, ignore_errors=True)
            return _report(findings, {"checks": "bindings"}, args.json)
        if args.replay:
            findings, facts = replay(Path(args.replay), root)
            return _report(findings, facts, args.json)
        if args.verify:
            findings, facts = verify(Path(args.verify), root)
            return _report(findings, facts, args.json)
        if args.check_findings:
            findings, facts = check_findings(Path(args.check_findings), root)
            return _report(findings, facts, args.json)
        if args.write:
            digest, export, facts = write(root, now, args.days, args.board_db,
                                          DOCUMENTS, args.board_export)
            findings, _ = verify(digest, root)
            summary = {"digest": str(digest), "export": str(export),
                       "digest_sha256": sha256_file(digest),
                       "sections": facts["sections"],
                       "digest_bytes": facts["digest_bytes"],
                       "board_rows": len(facts["export"]["rows"])}
            if args.json:
                print(json.dumps({**summary, "findings": findings}, indent=1,
                                 sort_keys=True))
            else:
                print(f"wrote {digest} ({facts['digest_bytes']} B, "
                      f"sha256 {summary['digest_sha256'][:12]})")
                print(f"wrote {export}")
                for finding in findings:
                    print(f"FINDING {finding}")
            return 0 if not findings else 1
    except Gap as gap:
        print(f"cannot answer: {gap.code}: {gap.detail}", file=sys.stderr)
        return 3
    parser.print_help()
    return 2


def _report(findings: list[str], facts: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps({**facts, "findings": findings,
                          "verdict": "pass" if not findings else "fail"},
                         indent=1, sort_keys=True, default=str))
    else:
        for finding in findings:
            print(f"FINDING {finding}")
        print(f"{'PASS' if not findings else 'FAIL'} — {len(findings)} finding(s)")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
