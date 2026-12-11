#!/usr/bin/env python3
"""roadmap_snapshot.py — project the roadmap from the doc, the matrix and the board.

`docs/roadmap.md` names the capabilities under five themes and says what is not
being done. It deliberately carries no state, no date and no card id: those are
facts of the capability matrix (`wow-site/CAPABILITIES.md`) and of the kanban
board, and this module joins the three into one committed document,
`wow-site/data/roadmap.json`, that the `/roadmap` page reads.

The pattern is `wow-site/receipts.py`'s: `--write` rebuilds the projection from
files the tree already holds true, and `--check` refuses a projection that has
drifted from them. Two differences, both stated here so the next reader does not
have to rediscover them:

* The board is a fourth input and it is read with sqlite3, read-only. A worker
  runs with `HERMES_KANBAN_TASK` set and the kanban CLI refuses to answer in
  that context, so the database is opened directly:
  `sqlite3.connect("file:<path>?mode=ro", uri=True)`. Only `id`, `status` and
  `title` are read. `body`, `result`, comments, assignees and priorities are
  internal prose and this is a public artefact.
* `--check` never opens the board. CI has no board, and a check that silently
  skips is worse than none. It rebuilds everything the doc and the matrix can
  decide, carries the committed board half forward, and compares bytes; the
  board half is audited separately by `testing/roadmap_gate.py --check-board`.

There is deliberately no route prober here or in the gate. `testing/
capability_gate.py` already fails when a `shipped` row's route does not answer
with its schema, and it already holds a CLI-first row (`route` is an em dash) to
its entry point's `--self-test`. The roadmap projection copies the matrix's
route cell byte for byte and stops there. In CI both gates run, so a 404 is red
through the gate that already owns the probe. Do not "fix" that gap by adding a
second prober: two probes disagree on the first fixture change.

Run:

    python3 testing/roadmap_snapshot.py --write --now "$(date -Iseconds)"
    python3 testing/roadmap_snapshot.py --check
    python3 testing/roadmap_snapshot.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The site's own shape declaration, loaded from where it lives. This file writes
# the site's projection, so the reader's definition is the one to hold it to.
SITE = ROOT / "wow-site"
if str(SITE) not in sys.path:
    sys.path.insert(0, str(SITE))
import shape  # noqa: E402  (the declaration under test, from the site module)
DOC = Path("docs") / "roadmap.md"
MATRIX = Path("wow-site") / "CAPABILITIES.md"
SNAPSHOT = Path("wow-site") / "data" / "roadmap.json"

SCHEMA = "notthott-roadmap/1"
# The projection is this board's, whatever database a caller points it at: the
# slug is the document's identity, the path is an input.
BOARD_SLUG = "notthott"
NO_ROUTE = "\u2014"
BLOCKED_NOTE = "waiting on data or a decision"
STATES = ("shipped", "building", "next", "considering", "shelved")
# The only board-status mapping. `done` is deliberately absent: a `done` card
# under a `not-yet` row is an unedited matrix, refused by name in `build()`
# rather than guessed at. `archived` maps explicitly to `shelved`: a public,
# explicit non-shipped state for a capability the doc still names but the
# board no longer holds live — never silently folded into a live state.
STATUS_STATE = {
    "running": "building",
    "review": "building",
    "ready": "next",
    "todo": "next",
    "scheduled": "next",
    "blocked": "next",
    "triage": "considering",
    "archived": "shelved",
}
THEME = re.compile(r"^## Theme: (?P<key>[a-z][a-z0-9-]*) \u2014 (?P<title>.+)$")
THEME_KEY = re.compile(r"^[a-z][a-z0-9-]*$")
CARD_ID = re.compile(r"\bt_[0-9a-f]{8}\b")
MATRIX_HEADER = ("capability", "module", "entry point", "schema id", "route", "status")
EM_DASH = " \u2014 "


class RoadmapError(ValueError):
    """An input the projection cannot be built from, named by its file and line."""


class BoardGap(RoadmapError):
    """A missing input rather than a malformed one: no database at the path."""


# ---------------------------------------------------------------- parsing

def _cells(line):
    return [cell.strip().strip("`").strip()
            for cell in line.strip().strip("|").split("|")]


def _matrix_rows(text, source):
    """The six-column capability matrix, as cell lists. Independent of wow-site."""
    lines = text.splitlines()
    header_at = None
    for index, line in enumerate(lines):
        if line.strip().startswith("|") and tuple(_cells(line)) == MATRIX_HEADER:
            header_at = index
            break
    if header_at is None:
        raise RoadmapError(
            f"{source}: no capability matrix with header {' | '.join(MATRIX_HEADER)!r}")
    rows = []
    index = header_at + 1
    while index < len(lines) and lines[index].strip().startswith("|"):
        cells = _cells(lines[index])
        if not all(cell and set(cell) <= set("-: ") for cell in cells):
            rows.append((index + 1, cells))
        index += 1
    return rows


def parse_matrix(text, source="wow-site/CAPABILITIES.md"):
    """capability -> {shipped, route, card}, parsed, never imported."""
    matrix = {}
    for lineno, cells in _matrix_rows(text, source):
        if len(cells) != len(MATRIX_HEADER):
            raise RoadmapError(
                f"{source}:{lineno}: {len(cells)} cell(s) in capability row "
                f"{cells[:1]}; expected {len(MATRIX_HEADER)}")
        capability, _module, _entry, _schema, route, status = cells
        if not capability:
            raise RoadmapError(f"{source}:{lineno}: a capability row has no capability cell")
        if capability in matrix:
            raise RoadmapError(
                f"{source}:{lineno}: {capability!r} is a matrix row twice")
        if status == "shipped":
            if not route:
                raise RoadmapError(
                    f"{source}:{lineno}: shipped row {capability!r} has an empty route "
                    f"cell; a CLI-first row carries {NO_ROUTE!r}")
            matrix[capability] = {"shipped": True, "route": route, "card": None}
            continue
        if status.startswith("not-yet"):
            found = CARD_ID.search(status)
            if not found:
                raise RoadmapError(
                    f"{source}:{lineno}: {capability!r} is not-yet with no card id")
            matrix[capability] = {"shipped": False, "route": NO_ROUTE,
                                  "card": found.group(0)}
            continue
        raise RoadmapError(
            f"{source}:{lineno}: {capability!r} has status {status!r}; expected "
            f"'shipped' or 'not-yet <card id>'")
    if not matrix:
        raise RoadmapError(f"{source}: the capability matrix has no rows")
    return matrix


def parse_doc(text, source="docs/roadmap.md"):
    """(themes, not_doing) from the roadmap doc. A doc that does not parse is named."""
    lines = text.splitlines()
    themes, not_doing = [], []
    current = None
    section = None                 # a theme dict, the string "not-doing", or None
    in_capabilities = False
    for index, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("## "):
            in_capabilities = False
            if stripped == "## Not doing":
                section = "not-doing"
                continue
            match = THEME.match(stripped)
            if not match:
                raise RoadmapError(
                    f"{source}:{index}: heading {stripped!r} is neither "
                    "'## Theme: <key> \u2014 <title>' nor '## Not doing'")
            key = match.group("key")
            if any(theme["key"] == key for theme in themes):
                raise RoadmapError(f"{source}:{index}: theme key {key!r} is used twice")
            current = {"key": key, "title": match.group("title").strip(),
                       "capabilities": [], "lines": [], "line": index}
            themes.append(current)
            section = current
            continue
        if stripped == "Capabilities:":
            if not isinstance(section, dict):
                raise RoadmapError(
                    f"{source}:{index}: 'Capabilities:' outside a '## Theme:' section")
            in_capabilities = True
            continue
        if stripped.startswith("- "):
            if in_capabilities and isinstance(section, dict):
                capability = stripped[2:].strip()
                if not capability:
                    raise RoadmapError(f"{source}:{index}: an empty capability bullet")
                section["capabilities"].append(capability)
                section["lines"].append(index)
            elif section == "not-doing":
                name, separator, reason = stripped[2:].partition(EM_DASH)
                if not separator or not name.strip() or not reason.strip():
                    raise RoadmapError(
                        f"{source}:{index}: 'Not doing' entry {stripped!r} is not "
                        "'<name> \u2014 <reason>'")
                not_doing.append({"name": name.strip(), "reason": reason.strip(),
                                  "line": index})
            # A bullet before the first heading is preamble, not an item.
            continue
        if stripped and in_capabilities:
            in_capabilities = False
    if not themes:
        raise RoadmapError(f"{source}: names no '## Theme:' section")
    seen = {}
    for theme in themes:
        if not theme["capabilities"]:
            raise RoadmapError(
                f"{source}:{theme['line']}: theme {theme['key']!r} names no capabilities")
        for capability, lineno in zip(theme["capabilities"], theme["lines"]):
            if capability in seen:
                raise RoadmapError(
                    f"{source}:{lineno}: {capability!r} appears under "
                    f"{seen[capability]!r} and {theme['key']!r}; a capability "
                    "belongs to one theme")
            seen[capability] = theme["key"]
    if not not_doing:
        raise RoadmapError(f"{source}: '## Not doing' names no entry")
    return themes, not_doing


# ---------------------------------------------------------------- the board

def board_path(explicit=None):
    """The board database, resolved at runtime: --board-db, $HERMES_KANBAN_DB, home."""
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("HERMES_KANBAN_DB")
    if env:
        return Path(env)
    return Path.home() / ".hermes" / "kanban" / "boards" / "notthott" / "kanban.db"


def read_board(path):
    """[(id, status, title)] from a read-only connection. No prose columns."""
    path = Path(path)
    if not path.is_file():
        raise BoardGap(f"board database not found at {path}")
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise BoardGap(f"board database at {path} could not be opened: {error}")
    try:
        rows = connection.execute(
            "SELECT id, status, title FROM tasks ORDER BY id").fetchall()
    except sqlite3.Error as error:
        raise BoardGap(f"board database at {path} has no readable tasks table: {error}")
    finally:
        connection.close()
    return [{"id": str(row[0]), "status": str(row[1]), "title": str(row[2] or "")}
            for row in rows]


def fingerprint(rows):
    """sha256 over the sorted `id\tstatus\ttitle` lines.

    Content, not a row count: an edit and a revert that restores the count are
    still two different boards, and only a content hash says so. The formula is
    repeated in `testing/roadmap_gate.py` on purpose — the gate must be able to
    disagree with this file.
    """
    lines = []
    for row in sorted(rows, key=lambda item: item["id"]):
        title = str(row["title"]).replace("\t", " ").replace("\r", " ").replace("\n", " ")
        lines.append(f"{row['id']}\t{row['status']}\t{title}")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- projection

def build(doc_text, matrix_text, board_rows, *, generated_at, source_sha,
          doc_source="docs/roadmap.md",
          matrix_source="wow-site/CAPABILITIES.md"):
    """The projection document. Pure: same inputs, same bytes, no clock, no disk."""
    themes, _not_doing = parse_doc(doc_text, doc_source)
    matrix = parse_matrix(matrix_text, matrix_source)
    board = {row["id"]: row for row in board_rows}
    items = []
    for theme in themes:
        for capability, lineno in zip(theme["capabilities"], theme["lines"]):
            row = matrix.get(capability)
            if row is None:
                raise RoadmapError(
                    f"{doc_source}:{lineno}: {capability!r} is not an exact "
                    f"capability cell in {matrix_source}")
            if row["shipped"]:
                items.append({"theme": theme["key"], "capability": capability,
                              "card": None, "state": "shipped",
                              "route": row["route"]})
                continue
            card = row["card"]
            board_row = board.get(card)
            if board_row is None:
                raise RoadmapError(
                    f"{matrix_source}: {capability!r} names card {card}, which is "
                    "not on the board; the matrix needs the edit")
            status = board_row["status"]
            if status == "done":
                raise RoadmapError(
                    f"{matrix_source}: {capability!r} is not-yet on card {card}, "
                    "but that card is done and the matrix was not updated")
            state = STATUS_STATE.get(status)
            if state is None:
                raise RoadmapError(
                    f"{matrix_source}: card {card} for {capability!r} is "
                    f"{status!r}, which the public mapping does not reach")
            item = {"theme": theme["key"], "capability": capability,
                    "card": card, "state": state, "route": None}
            if status == "blocked":
                item["note"] = BLOCKED_NOTE
            items.append(item)
    if not items:
        raise RoadmapError(f"{doc_source}: the roadmap projects no item")
    document = {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "source_sha": source_sha,
        "doc_sha256": hashlib.sha256(doc_text.encode("utf-8")).hexdigest(),
        "board": {"board": BOARD_SLUG, "fingerprint": fingerprint(board_rows)},
        "items": items,
    }
    # The writer holds its own output to the reader's declaration before it
    # writes a byte. `wow-site/shape.py` is the reader's definition, so a
    # projection the page would refuse is refused here, at the build, instead of
    # becoming a 503 on a page nobody opened.
    try:
        shape.check("roadmap:snapshot", document, shape.ROADMAP)
    except shape.DocumentShapeError as error:
        raise RoadmapError(f"{error.document}: `{error.key}` {error.problem} — the "
                           "projection is not the document the site reads")
    return document


def snapshot_text(document):
    """The committed bytes: sorted keys, two-space indent, UTF-8, trailing newline."""
    return json.dumps(document, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def _read(path):
    return Path(path).read_text(encoding="utf-8")


def git_source_sha(root):
    """`git rev-parse origin/main` at write time, or a named gap."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "origin/main"], cwd=str(root),
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        raise BoardGap(f"could not run git in {root}: {error}")
    sha = done.stdout.strip()
    if done.returncode != 0 or not re.fullmatch(r"[0-9a-f]{7,40}", sha):
        raise BoardGap(
            f"git rev-parse origin/main failed in {root}: "
            f"{(done.stderr or done.stdout).strip()[:200]}")
    return sha


# ---------------------------------------------------------------- modes

def resolve(root):
    root = Path(root)
    return root / DOC, root / MATRIX, root / SNAPSHOT


def _emit(root, rows, generated_at):
    """Build the document from `rows` and write it. The one writer both modes share."""
    doc_path, matrix_path, snapshot_path = resolve(root)
    document = build(_read(doc_path), _read(matrix_path), rows,
                     generated_at=generated_at, source_sha=git_source_sha(root))
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(snapshot_text(document), encoding="utf-8", newline="")
    return snapshot_path, document


def write(root, now, board_db=None):
    generated_at = now or datetime.now().astimezone().isoformat(timespec="seconds")
    snapshot_path, document = _emit(root, read_board(board_path(board_db)), generated_at)
    print(f"wrote {snapshot_path} ({len(document['items'])} items, "
          f"board {document['board']['board']}@"
          f"{document['board']['fingerprint'][:12]}, "
          f"source {document['source_sha'][:9]})")
    return 0


def committed_fingerprint(root):
    """The board fingerprint the committed snapshot carries, or None if unreadable."""
    try:
        document = json.loads((Path(root) / SNAPSHOT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    board = document.get("board") if isinstance(document, dict) else None
    return board.get("fingerprint") if isinstance(board, dict) else None


def refresh(root, board_db=None, now=None):
    """Rewrite the snapshot only when the board no longer hashes to it.

    The board is mutable host state and this file is a snapshot of it, so the
    loop that moves the board calls this after the move; a human's memory is
    not a runner. An unchanged board is not a reason to write: `generated_at`
    is a clock, and a rewrite per tick would churn a committed artefact with no
    change behind it.

    Silent on purpose — the caller that owns the loop reports the result, and
    one of its modes emits JSON. Returns `(changed, before, after)`; raises
    what `write` raises, so the caller can name the stale file.
    """
    rows = read_board(board_path(board_db))
    after = fingerprint(rows)
    before = committed_fingerprint(root)
    if before == after:
        return False, before, after
    generated_at = now or datetime.now().astimezone().isoformat(timespec="seconds")
    _emit(root, rows, generated_at)
    return True, before, after


def check(root):
    """The committed snapshot against a board-free rebuild. Exit 0/1/2."""
    doc_path, matrix_path, snapshot_path = resolve(root)
    doc_text = _read(doc_path)
    matrix_text = _read(matrix_path)
    try:
        themes, _not_doing = parse_doc(doc_text, str(DOC))
        matrix = parse_matrix(matrix_text, str(MATRIX))
    except RoadmapError as error:
        print(f"GAP - {error}")
        return 2
    if not snapshot_path.is_file():
        print(f"GAP - no committed snapshot at {snapshot_path}; "
              "run testing/roadmap_snapshot.py --write")
        return 2
    committed_text = _read(snapshot_path)
    try:
        committed = json.loads(committed_text)
    except json.JSONDecodeError as error:
        print(f"FAIL - {snapshot_path} is not JSON: {error}")
        return 1
    if committed.get("schema") != SCHEMA:
        print(f"FAIL - {snapshot_path} is not a {SCHEMA} document")
        return 1

    doc_sha = hashlib.sha256(doc_text.encode("utf-8")).hexdigest()
    if committed.get("doc_sha256") != doc_sha:
        print(f"FAIL - the snapshot is stale: doc_sha256 is "
              f"{str(committed.get('doc_sha256'))[:12]}..., docs/roadmap.md is "
              f"{doc_sha[:12]}...; run testing/roadmap_snapshot.py --write")
        return 1
    for field in ("generated_at", "source_sha"):
        if not committed.get(field):
            print(f"FAIL - the snapshot carries no {field}")
            return 1
    board = committed.get("board") or {}
    if not board.get("fingerprint"):
        print("FAIL - the snapshot carries no board.fingerprint")
        return 1

    items = committed.get("items")
    expected_count = sum(len(theme["capabilities"]) for theme in themes)
    if not isinstance(items, list) or len(items) != expected_count:
        print(f"FAIL - the snapshot holds {len(items) if isinstance(items, list) else 0} "
              f"item(s); docs/roadmap.md names {expected_count}")
        return 1

    expected_items = []
    position = 0
    for theme in themes:
        for capability in theme["capabilities"]:
            item = items[position]
            position += 1
            row = matrix.get(capability)
            if row is None:
                print(f"FAIL - docs/roadmap.md: {capability!r} "
                      f"is not an exact capability cell in {MATRIX}")
                return 1
            expected_route = row["route"] if row["shipped"] else None
            expected_card = None if row["shipped"] else row["card"]
            problems = []
            if item.get("theme") != theme["key"]:
                problems.append(f"theme {item.get('theme')!r}, expected {theme['key']!r}")
            if item.get("capability") != capability:
                problems.append(f"capability {item.get('capability')!r}, "
                                f"expected {capability!r}")
            if item.get("card") != expected_card:
                problems.append(f"card {item.get('card')!r}, expected {expected_card!r}")
            if item.get("route") != expected_route:
                problems.append(f"route {item.get('route')!r}, "
                                f"expected {expected_route!r}")
            state = item.get("state")
            if state not in STATES:
                problems.append(f"state {state!r} is not one of {STATES}")
            elif row["shipped"] != (state == "shipped"):
                problems.append(f"state {state!r} contradicts the matrix row")
            if "note" in item and not isinstance(item["note"], str):
                problems.append("note is not a string")
            if problems:
                print(f"FAIL - item {position} ({theme['key']}: {capability!r}): "
                      + "; ".join(problems) + "; run testing/roadmap_snapshot.py --write")
                return 1
            rebuilt = {"theme": theme["key"], "capability": capability,
                       "card": expected_card, "state": state, "route": expected_route}
            if "note" in item:
                rebuilt["note"] = item["note"]
            expected_items.append(rebuilt)

    expected = {
        "schema": SCHEMA,
        "generated_at": committed.get("generated_at"),
        "source_sha": committed.get("source_sha"),
        "doc_sha256": doc_sha,
        "board": {"board": BOARD_SLUG, "fingerprint": board.get("fingerprint")},
        "items": expected_items,
    }
    expected_text = snapshot_text(expected)
    if committed_text != expected_text:
        for number, (have, want) in enumerate(
                zip(committed_text.splitlines(), expected_text.splitlines()), 1):
            if have != want:
                print(f"FAIL - the committed snapshot does not match a rebuild "
                      f"(first difference at line {number}: {have!r} != {want!r}); "
                      "run testing/roadmap_snapshot.py --write")
                return 1
        print("FAIL - the committed snapshot does not match a rebuild "
              "(trailing bytes differ); run testing/roadmap_snapshot.py --write")
        return 1
    print(f"PASS - the snapshot matches a rebuild from docs/roadmap.md and "
          f"{MATRIX} ({len(expected_items)} items)")
    return 0


# ---------------------------------------------------------------- self-test

# One entry per canary. The count printed and any doc quoting it read this tuple;
# self_test fails if the canaries it ran differ, so a new canary cannot leave the
# number behind in prose.
CANARY_LABELS = (
    "deterministic-canary", "check-clean-canary", "fingerprint-canary", "stale-doc-canary",
    "matrix-drift-canary", "bad-theme-canary", "foreign-bullet-canary",
    "no-board-canary", "missing-card-canary", "done-card-canary",
    "archived-card-canary", "empty-doc-canary",
)

SELF_DOC = """# The roadmap

Preamble that is not an item.

## Theme: know-what-changed \u2014 Know what changed

Words about the theme.

Capabilities:
- what changed between two client builds, and when
- a spell \u2014 what it does, its ranks, what grants it

## Theme: know-what-is-true \u2014 Know what is true

More words.

Capabilities:
- repair cost on an item (what a vendor charges to repair it)
- a talent tree \u2014 the per-talent score and the evidence tier behind it

## Not doing

- A tier list of professions \u2014 it depends on the book.
"""

SELF_MATRIX = """# CAPABILITIES

| capability | module | entry point | schema id | route | status |
|---|---|---|---|---|---|
| what changed between two client builds, and when | wow-timeline | `wow-timeline/build.py` | `timeline-page` | `/timeline` | shipped |
| a spell \u2014 what it does, its ranks, what grants it | wow-site | `wow-site/search.py` | `spell-page` | `/spell/{id}` | shipped |
| repair cost on an item (what a vendor charges to repair it) | wow-site | \u2014 | \u2014 | \u2014 | not-yet t_11112222 |
| a talent tree \u2014 the per-talent score and the evidence tier behind it | wow-talents | `wow-talents/build.py` | \u2014 | \u2014 | not-yet t_33334444 |
"""

SELF_BOARD = (
    ("t_11112222", "blocked", "repair cost, waiting on data"),
    ("t_33334444", "triage", "talent trees, parked"),
    ("t_55556666", "archived", "a card nobody needs"),
)

FIXED_NOW = "2026-12-05T10:12:00-05:00"


def _plant_tree(base, doc=SELF_DOC, matrix=SELF_MATRIX, board=SELF_BOARD):
    base = Path(base)
    (base / "docs").mkdir(parents=True, exist_ok=True)
    (base / "wow-site" / "data").mkdir(parents=True, exist_ok=True)
    (base / "docs" / "roadmap.md").write_text(doc, encoding="utf-8", newline="")
    (base / "wow-site" / "CAPABILITIES.md").write_text(
        matrix, encoding="utf-8", newline="")
    db = base / "board.db"
    connection = sqlite3.connect(str(db))
    try:
        connection.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, status TEXT, title TEXT)")
        connection.executemany("INSERT INTO tasks VALUES (?, ?, ?)", board)
        connection.commit()
    finally:
        connection.close()
    # The source sha is read from git at write time, so the fixture tree has to
    # answer `git rev-parse origin/main` the way a checkout does.
    env = dict(os.environ, GIT_AUTHOR_NAME="roadmap-selftest",
               GIT_AUTHOR_EMAIL="selftest@example.invalid",
               GIT_COMMITTER_NAME="roadmap-selftest",
               GIT_COMMITTER_EMAIL="selftest@example.invalid")
    for command in (["git", "init", "-q"],
                    ["git", "add", "docs/roadmap.md", "wow-site/CAPABILITIES.md"],
                    ["git", "commit", "-qm", "fixture"],
                    ["git", "update-ref", "refs/remotes/origin/main", "HEAD"]):
        done = subprocess.run(command, cwd=str(base), env=env,
                              capture_output=True, text=True)
        if done.returncode != 0:
            raise SystemExit(f"self-test: {' '.join(command)} failed: "
                             f"{(done.stderr or done.stdout).strip()[:200]}")
    return base


def fixture_tree(base):
    """A throwaway tree `--write` accepts: doc, matrix, board and a fake origin.

    Public because a caller that drives the refresh hook needs the same board
    the projection was built from, and a copy of this fixture is the only board
    a self-test may move.
    """
    return _plant_tree(base)


def _run_child(root, *args):
    command = [sys.executable, str(Path(__file__).resolve()), "--root", str(root), *args]
    done = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True)
    return done.returncode, (done.stdout + done.stderr).strip()


def self_test():
    failures = 0
    canaries = []

    def expect(label, root, args, code, needle):
        canaries.append(label)
        nonlocal failures
        actual, output = _run_child(root, *args)
        if actual != code or needle not in output:
            print(f"FAIL {label}: exit {actual} (expected {code}), "
                  f"missing {needle!r}")
            print("  " + (output.splitlines()[-1] if output else "no output"))
            failures += 1
        else:
            print(f"PASS {label}: exit {code}, {needle!r}")

    with tempfile.TemporaryDirectory(prefix="roadmap-snapshot-selftest-") as tmp:
        tmp = Path(tmp)
        good = _plant_tree(tmp / "good")
        db = str(good / "board.db")

        # Determinism: two writes with the same inputs, byte for byte.
        first = good / "wow-site" / "data" / "roadmap.json"
        code, output = _run_child(good, "--write", "--now", FIXED_NOW, "--board-db", db)
        if code != 0 or "wrote" not in output:
            print(f"FAIL write-clean: exit {code}: {output[-300:]}")
            failures += 1
        else:
            once = first.read_bytes()
            _run_child(good, "--write", "--now", FIXED_NOW, "--board-db", db)
            twice = first.read_bytes()
            canaries.append("deterministic-canary")
            if once == twice:
                print("PASS deterministic-canary: two writes are byte-identical")
            else:
                print("FAIL deterministic-canary: two writes differ")
                failures += 1
            canaries.append("check-clean-canary")
            code, output = _run_child(good, "--check")
            if code == 0 and "PASS - the snapshot matches a rebuild" in output:
                print("PASS check-clean-canary: the committed snapshot checks clean")
            else:
                print(f"FAIL check-clean-canary: exit {code}: {output[-300:]}")
                failures += 1

        # A title edit moves the fingerprint; a revert is not the same board.
        board_a = fingerprint([{"id": i, "status": s, "title": t} for i, s, t in SELF_BOARD])
        board_b = fingerprint([{"id": i, "status": s, "title": t + " "}
                               for i, s, t in SELF_BOARD])
        canaries.append("fingerprint-canary")
        if board_a != board_b:
            print("PASS fingerprint-canary: an edited title moves the fingerprint")
        else:
            print("FAIL fingerprint-canary: an edited title did not move the fingerprint")
            failures += 1

        # --check refuses a doc edited after the snapshot was written.
        stale = _plant_tree(tmp / "stale")
        _run_child(stale, "--write", "--now", FIXED_NOW, "--board-db", str(stale / "board.db"))
        doc = stale / "docs" / "roadmap.md"
        doc.write_text(doc.read_text(encoding="utf-8") + "\nA new paragraph.\n",
                       encoding="utf-8", newline="")
        expect("stale-doc-canary", stale, ["--check"], 1, "the snapshot is stale")

        # --check refuses a matrix whose route moved under the snapshot.
        drift = _plant_tree(tmp / "drift")
        _run_child(drift, "--write", "--now", FIXED_NOW, "--board-db", str(drift / "board.db"))
        matrix = drift / "wow-site" / "CAPABILITIES.md"
        matrix.write_text(matrix.read_text(encoding="utf-8").replace(
            "| `/timeline` | shipped |", "| `/timeline/2` | shipped |"),
            encoding="utf-8", newline="")
        expect("matrix-drift-canary", drift, ["--check"], 1, "expected '/timeline/2'")

        # A theme heading the grammar cannot read, and a bullet the matrix lacks.
        bad_theme = _plant_tree(tmp / "bad-theme", doc=SELF_DOC.replace(
            "## Theme: know-what-changed \u2014 Know what changed",
            "## Theme: Know_What_Changed \u2014 Know what changed"))
        expect("bad-theme-canary", bad_theme, ["--check"], 2, "is neither")

        foreign = _plant_tree(tmp / "foreign", doc=SELF_DOC.replace(
            "- a spell \u2014 what it does, its ranks, what grants it",
            "- a spell page that the matrix does not name"))
        _run_child(foreign, "--write", "--now", FIXED_NOW, "--board-db",
                   str(foreign / "board.db"))
        expect("foreign-bullet-canary", foreign,
               ["--write", "--now", FIXED_NOW, "--board-db", str(foreign / "board.db")],
               2, "is not an exact capability cell")

        # No board is a named gap, never a quiet pass.
        expect("no-board-canary", good,
               ["--write", "--now", FIXED_NOW, "--board-db", str(tmp / "absent.db")],
               2, "board database not found at")

        # A matrix card the board does not hold, and a card already done.
        missing = _plant_tree(tmp / "missing", board=SELF_BOARD[1:])
        expect("missing-card-canary", missing,
               ["--write", "--now", FIXED_NOW, "--board-db", str(missing / "board.db")],
               2, "which is not on the board")

        done = _plant_tree(tmp / "done", board=(
            ("t_11112222", "done", "repair cost, shipped by mistake"),
            ("t_33334444", "triage", "talent trees, parked"),
        ))
        expect("done-card-canary", done,
               ["--write", "--now", FIXED_NOW, "--board-db", str(done / "board.db")],
               2, "but that card is done")

        # An archived matrix card projects explicitly to `shelved` — never a
        # guessed live state, never a refusal. The unrelated archived row in
        # SELF_BOARD (t_55556666) stays fingerprint-only; this canary puts
        # `archived` on a card the matrix actually names.
        archived = _plant_tree(tmp / "archived", board=(
            ("t_11112222", "archived", "repair cost, shelved"),
            ("t_33334444", "triage", "talent trees, parked"),
            SELF_BOARD[2],
        ))
        code, output = _run_child(archived, "--write", "--now", FIXED_NOW,
                                  "--board-db", str(archived / "board.db"))
        canaries.append("archived-card-canary")
        projected = None
        if code == 0:
            written = json.loads((archived / "wow-site" / "data" /
                                  "roadmap.json").read_text(encoding="utf-8"))
            projected = written["items"][2]
        check_code, _check_output = _run_child(archived, "--check")
        if (projected is not None and projected.get("state") == "shelved"
                and projected.get("card") == "t_11112222"
                and projected.get("route") is None
                and "note" not in projected and check_code == 0):
            print("PASS archived-card-canary: an archived card projects to "
                  "'shelved' and checks clean")
        else:
            print(f"FAIL archived-card-canary: exit {code}, item "
                  f"{projected!r}, check exit {check_code}: {output[-300:]}")
            failures += 1

        empty = _plant_tree(tmp / "empty", doc="# Empty\n\nNo themes here.\n")
        expect("empty-doc-canary", empty, ["--check"], 2, "names no '## Theme:' section")

    if tuple(canaries) != CANARY_LABELS:
        print("FAIL self-test: planted canaries do not match CANARY_LABELS")
        print(f"  executed: {list(canaries)}")
        print(f"  declared: {list(CANARY_LABELS)}")
        failures += 1
    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print(f"PASS self-test: every planted defect was caught ({len(canaries)})")
    return 0


# ---------------------------------------------------------------- runner

def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Project the roadmap from docs/roadmap.md, the capability "
                    "matrix and the kanban board.")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--now", default="",
                        help="generated_at, ISO 8601; the only clock in the tool")
    parser.add_argument("--board-db", default="",
                        help="default: $HERMES_KANBAN_DB, else ~/.hermes/kanban/"
                             "boards/notthott/kanban.db")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_test:
        return self_test()
    if not args.write and not args.check:
        print("usage: roadmap_snapshot.py --write [--now ISO8601] [--board-db PATH] "
              "| --check | --self-test")
        return 2
    try:
        if args.write:
            return write(Path(args.root), args.now or None, args.board_db or None)
        return check(Path(args.root))
    except RoadmapError as error:
        print(f"GAP - {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
