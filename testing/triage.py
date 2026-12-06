#!/usr/bin/env python3
"""triage.py — which parked cards the loop may pick up, by check and by measured budget.

The triage column is a parking lot: an idea lands there and nothing in the loop
asks *may this be picked up yet?*. On 2026-12-05 the pile held 42 cards and the
answer was "none", decided by nobody in particular. The cost of guessing wrong is
paid twice: `t_170e3cb6` was cut twenty minutes before two cards
(`t_a323f301`, `t_9672a1db`) already covered its ideas, and `t_ae09bafe` burned a
worker on a path its workspace could not reach.

This script asks the question once, per card, and prints the verdict with the
evidence for it. It promotes only through the native path — `hermes kanban
specify` — so a card that path cannot specify cannot be promoted here either.
It writes no status: the database is opened read-only.

    python3 testing/triage.py                      # verdicts for the live pile
    python3 testing/triage.py --promote --budget    # promote at most the measured budget
    python3 testing/triage.py --json                # the same document, machine-readable
    python3 testing/triage.py --header              # the provenance header alone
    python3 testing/triage.py --self-test           # planted cards, each named
    python3 testing/triage.py --replay testing/fixtures/triage/cases.json
    python3 testing/triage.py --check-bindings
    python3 testing/triage.py --attack fenced-example-id   # a recorded attack
    python3 testing/triage.py --deopt               # the plan, or the step that failed

The four refusals, each with a canary in `--self-test`:

  premise-missing  the body names a path or a card id that does not exist on this
                   host: every path in `Data:` (a read, so it must be there) and
                   every path in `Owns:` that is not marked `(new)` or deferred to
                   promotion, plus every `t_xxxxxxxx` the body names. This is
                   `t_ae09bafe`'s failure, caught before dispatch instead of at
                   step one.
  duplicate-of     an older open card already owns the same surface: an `Owns:`
                   path that overlaps (exact, directory prefix, or glob), or a
                   title of which at least `JACCARD` of the significant words are
                   shared. Refused with the incumbent's id, so the owner can merge
                   them instead of discovering it twice.
  owner-gated      the body says a decision is outstanding. The markers are a
                   closed list in `OWNER_MARKERS`; a marker inside backticks or a
                   fenced block does not count, because a card that *describes*
                   this rule is not a card waiting on a person.
  over-budget      the promotion budget is spent. The budget is not an appetite:
                   it is `drain - fill` measured over the trailing window, from
                   the board's own events. When the board takes in more cards per
                   hour than it finishes, the budget is negative and a correct run
                   promotes nothing. The arithmetic is printed, never a bare
                   refusal.

Within the budget, a card whose `Owns:` touches a file an open pull request is
already editing goes last, because that is the collision this board actually
pays for (`wow-site/comments.py`, twice, on 2026-12-05).

What it will not do: run as a daemon or install a timer; write a card's status;
promote more than the budget even when the arithmetic is positive.

Two of the four kinds of premise the card names are resolved mechanically —
paths and card ids. A route or a table named in prose is not, because a false
match there parks a good card, which is the expensive direction to be wrong.

Exit codes: 0 ran, nothing promoted (or nothing to do); 1 at least one card was
promoted (the repo's "findings" convention); 2 usage, a named gap, or a promotion
the native path refused; 3 the gate failed its own self-test.
"""
from __future__ import annotations

import argparse
import fnmatch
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from card_contract import parse_body, paths_overlap  # noqa: E402 — the body grammar lives there

ROOT = Path(__file__).resolve().parents[1]

# The trailing window the budget is measured over. A number in this file rather
# than a habit, printed by every run, so moving it shows up in the diff.
WINDOW_HOURS = 3.0
# Title similarity that counts as the same surface. Two cards from the same
# sitting ("site: ...") share a prefix, not a subject; 0.60 leaves those alone.
JACCARD = 0.60
SHORT = 9

VERDICTS = ("promote", "premise-missing", "duplicate-of", "owner-gated",
            "over-budget")
REFUSALS = ("premise-missing", "duplicate-of", "owner-gated", "over-budget")
# A card in one of these columns is still open, so it can be the incumbent a
# duplicate is refused against. `done`/`archived` cards are history: they cannot
# own a surface any more, and refusing against them would park a good card.
OPEN_STATUSES = ("triage", "todo", "ready", "running", "review", "blocked",
                 "scheduled")

# The mark that a declared path is the card's own new file. Without it a path
# that does not exist yet is a premise the worker cannot meet.
NEW_MARK = re.compile(r"(?i)\(\s*(?:new|created)\b|\bnew file\b|\bnew directory\b")
# `Owns: filled at promotion (...)` — ownership decided by the specifier, so
# there are no paths to resolve and nothing to collide on until then.
DEFERRED = re.compile(r"(?i)^[\s\-–—*]*\(?\s*filled (?:at|in) (?:promotion|specify)")

# Words a title comparison ignores: articles, prepositions, and the site's own
# verb ("make"). They are what every card has in common.
STOPWORDS = frozenset(
    "a an and are as at be but by do does for from has have how in into is it its "
    "make makes not no of on one or our over per so that the their them then there "
    "this to two up us was we what when where which who why will with without you "
    "your every each all any".split())

# The markers a card uses to say it is waiting on a person. The first four are
# the card's own list; the rest are the same fact in the words this board's
# cards actually used on 2026-12-05 ("the owner's switch", "the owner applies").
OWNER_MARKERS = (
    ("awaiting", re.compile(r"(?i)\bawaiting\b")),
    ("owner decides", re.compile(r"(?i)\bowner\s+decides\b")),
    ("needs a ruling", re.compile(r"(?i)\bneeds?\s+(?:a\s+)?ruling\b")),
    ("needs you first", re.compile(r"(?i)\bneeds?\s+you\s+first\b")),
    ("owner decision", re.compile(r"(?i)\bowner(?:'s)?\s+decisions?\b")),
    ("owner's switch", re.compile(r"(?i)\bowner(?:'s)?\s+switch\b")),
    ("owner's call", re.compile(r"(?i)\bowner(?:'s)?\s+call\b")),
    ("owner applies", re.compile(r"(?i)\bowner\s+applies\b")),
    ("needs a decision", re.compile(r"(?i)\bneeds?\s+(?:a\s+)?decision\b")),
)
OPEN_QUESTIONS = re.compile(r"(?i)^#{1,6}\s*open questions\b")
FENCED = re.compile(r"(?ms)^```.*?^```")
INLINE = re.compile(r"`[^`]*`")

# Command shapes this file must never contain. The scan is over the source text,
# so each pattern is written so the table itself does not spell the shape; the
# one character class is how `--self-test` plants each of them and requires a name.
FORBIDDEN = (
    (re.compile(r"(?i)\bupdate\s+\w+\s+set\s+\w"), "writes columns"),
    (re.compile(r"(?i)\bdelete\s+from\s+\w"), "deletes rows"),
    (re.compile(r"(?i)\bdrop\s+table\s+\w"), "drops a table"),
    (re.compile(r"(?i)[\"']kanban[\"']\s*,\s*[\"']promote[\"']"),
     "uses the promote verb instead of specify"),
    (re.compile(r"(?i)\bPRAGMA\s+journal_mode\b"), "changes the database's mode"),
)
# The fixture builder writes rows into a throwaway database, which is the one
# place a row may be created: it never touches a board. Everywhere else in this
# file an insert is the prohibition coming true, so the scan allows them only
# inside that function and names one it finds elsewhere.
ROWS = re.compile(r"(?i)\binsert\s+(?:or\s+\w+\s+)?into\s+\w")
BUILDER = "def build_board("

# What this reader takes from outside and the fields every row carries. Each
# varying read is exercised by --check-bindings: a value hard-coded into the
# query would pass a self-test and answer every later pile wrongly.
BINDINGS = {
    "reads": [
        {"name": "cards", "kind": "source", "varies": True,
         "why": "the pile is the question"},
        {"name": "now", "kind": "request", "varies": True,
         "why": "the window's end decides which events are inside it"},
        {"name": "window_hours", "kind": "request", "varies": True,
         "why": "the drain is measured over this much history"},
        {"name": "cap", "kind": "request", "varies": True,
         "why": "a cap can only lower the measured budget"},
        {"name": "pr_files", "kind": "source", "varies": True,
         "why": "an open PR editing an owned file orders a card last"},
        {"name": "repo", "kind": "source", "varies": False,
         "why": "premise paths resolve against this checkout; another checkout "
                "is another run, not another answer"},
    ],
    "writes": ["id", "title", "verdict", "evidence", "collides", "pr",
               "created_at"],
}
ROW_FIELDS = tuple(BINDINGS["writes"])


class Gap(Exception):
    """The question cannot be answered: no board, or a board with no schema."""


# --- small helpers ----------------------------------------------------------

def utc(text: str) -> datetime:
    text = (text or "").strip()
    if not text:
        raise ValueError("empty instant")
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def epoch(moment: datetime) -> int:
    return int(moment.timestamp())


def git(*args: str) -> str:
    proc = subprocess.run(["git", "-C", str(ROOT), *args],
                          capture_output=True, text=True)
    return proc.stdout.strip()


def forbidden_verbs(text: str) -> list[str]:
    """Every prohibition the source (or a planted sample) trips, by name."""
    problems = [why for pattern, why in FORBIDDEN if pattern.search(text)]
    elsewhere = text
    # The leading newline keeps this from finding the BUILDER constant itself.
    start = elsewhere.find("\n" + BUILDER)
    if start >= 0:
        end = elsewhere.find("\ndef ", start + 1)
        elsewhere = elsewhere[:start] + (elsewhere[end:] if end > 0 else "")
    if ROWS.search(elsewhere):
        problems.append("writes rows outside the fixture builder")
    return problems


def check_writes(rows: list[dict]) -> list[str]:
    problems = []
    for row in rows:
        extra = sorted(set(row) - set(ROW_FIELDS))
        missing = sorted(set(ROW_FIELDS) - set(row))
        if extra or missing:
            problems.append(f"{row.get('id', '?')}: extra {extra}, missing {missing}")
    return problems


# --- reading the pile -------------------------------------------------------

def kanban_home() -> Path:
    return Path(os.environ.get("HERMES_KANBAN_HOME")
                or Path.home() / ".hermes").expanduser()


def board_path(board: str | None) -> Path:
    board = (board or os.environ.get("HERMES_KANBAN_BOARD") or "default").strip()
    path = kanban_home() / "kanban" / "boards" / board / "kanban.db"
    if not path.is_file():
        raise Gap(f"no board database at {path} (board {board!r}); "
                  f"--board names one, --board-db names a file")
    return path


def open_readonly(path: Path) -> sqlite3.Connection:
    """The pile is read, never written: this is the no-status-write rule."""
    conn = sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")
    conn.row_factory = sqlite3.Row
    return conn


def has_tasks(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' "
                       "AND name='tasks'").fetchone()
    return row is not None


def collect(conn: sqlite3.Connection) -> tuple[set[str], list[dict]]:
    """Every card id on the board, and the open cards in board order."""
    ids = {row["id"] for row in conn.execute("SELECT id FROM tasks")}
    placeholders = ",".join("?" for _ in OPEN_STATUSES)
    cards = [dict(row) for row in conn.execute(
        "SELECT id, title, body, status, created_at FROM tasks "
        f"WHERE status IN ({placeholders}) ORDER BY created_at, id",
        OPEN_STATUSES)]
    return ids, cards


def pile(cards: list[dict]) -> list[dict]:
    return [card for card in cards if card["status"] == "triage"]


def measure(conn: sqlite3.Connection, now: datetime,
            window_hours: float) -> dict:
    """Arrivals, completions and specifications inside the trailing window.

    Each count is one query, so the ordering claim is the SQL's and not a
    Python sort that could disagree with it. `arrivals` is the board's intake
    (`tasks.created_at`, the same field `fill_budget.py` reads as "filed");
    `completions` is a distinct task, because a card that finished twice is one
    card drained.
    """
    since = epoch(now - timedelta(hours=window_hours))
    until = epoch(now)
    arrivals = conn.execute(
        "SELECT count(*) AS n FROM tasks WHERE created_at >= ? AND created_at <= ?",
        (since, until)).fetchone()["n"]
    completions = conn.execute(
        "SELECT count(DISTINCT task_id) AS n FROM task_events "
        "WHERE kind = 'completed' AND created_at >= ? AND created_at <= ?",
        (since, until)).fetchone()["n"]
    specified = conn.execute(
        "SELECT count(*) AS n FROM task_events "
        "WHERE kind = 'specified' AND created_at >= ? AND created_at <= ?",
        (since, until)).fetchone()["n"]
    in_flight = conn.execute(
        "SELECT count(*) AS n FROM tasks WHERE status IN ('ready', 'running')"
    ).fetchone()["n"]
    return {"arrivals": int(arrivals), "completions": int(completions),
            "specified": int(specified), "in_flight": int(in_flight),
            "window_hours": float(window_hours),
            "since": iso(now - timedelta(hours=window_hours)), "until": iso(now)}


def allowance(use: dict, cap: int | None) -> dict:
    """The budget: `drain - fill` over the window, less what was already spent.

    `budget` is an integer count of promotions for this window, so the
    arithmetic that produced it is printable. A negative rate is a refusal, not
    a floor at zero: the board is taking in more than it finishes, and
    promoting into that is what saturates the loop.
    """
    hours = use["window_hours"] or 1.0
    drain = use["completions"] / hours
    fill = use["arrivals"] / hours
    window_budget = use["completions"] - use["arrivals"]
    spent = use["specified"]
    measured = max(0, window_budget - spent)
    # The bootstrap floor. `drain - fill` is zero on a board that has finished
    # nothing recently, so a stalled board can never restart itself: nothing is
    # promoted, so nothing completes, so the next window measures zero again.
    # One promotion is allowed when the board is empty in flight — one, not a
    # standing allowance, and it is printed so the arithmetic stays inspectable.
    bootstrap = 1 if (use["completions"] == 0 and use.get("in_flight", 0) == 0) else 0
    measured = max(measured, bootstrap)
    allowed = measured if cap is None else min(measured, max(0, cap))
    return {
        # The measurement travels with the answer: a rate without its window
        # and its counts is a rumour, and the render prints all three.
        "arrivals": use["arrivals"],
        "completions": use["completions"],
        "window_hours": hours,
        "since": use["since"],
        "until": use["until"],
        "drain_per_hour": round(drain, 1),
        "fill_per_hour": round(fill, 1),
        "budget_per_hour": round(drain - fill, 1),
        "window_budget": window_budget,
        "specified": spent,
        "bootstrap_floor": bootstrap,
        "in_flight": use.get("in_flight", 0),
        "measured_allowed": measured,
        "cap": cap,
        "allowed": allowed,
        "capped": cap is not None and allowed < measured,
        "why": (f"completions {use['completions']} - arrivals {use['arrivals']} "
                f"= {window_budget} promotion(s) over {hours:.1f} h; "
                f"spent {spent}; measured {measured}"
                + (f"; cap {cap}" if cap is not None else "")),
    }


# --- the four checks --------------------------------------------------------

def split_segments(value: str) -> list[str]:
    """Split on commas that are not inside parentheses or backticks.

    `Owns: a.py (one of two, or three), b.py` is two segments, not three: a
    comma inside an annotation is prose.
    """
    out, depth, tick, start = [], 0, False, 0
    for index, char in enumerate(value):
        if char == "`":
            tick = not tick
        elif not tick and char == "(":
            depth += 1
        elif not tick and char == ")" and depth:
            depth -= 1
        elif char == "," and not depth and not tick:
            out.append(value[start:index])
            start = index + 1
    out.append(value[start:])
    return [part for part in (chunk.strip() for chunk in out) if part]


def looks_like_path(token: str) -> bool:
    if token in ("-", "+", "*", "and", "or"):
        return False
    if "/" in token:
        return True
    if re.fullmatch(r"\.[A-Za-z0-9_][A-Za-z0-9_.-]*", token):
        return True  # a dotfile: `.gitignore`, `.editorconfig`
    return bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:py|md|json|toml|lua|"
                             r"yml|yaml|txt|db|html|css|js|ts|sh|cfg|ini)", token))


def owned_paths(value: str) -> tuple[list[dict], bool]:
    """`Owns:` as [{path, created, qualified}] and whether it is deferred.

    Backticked spans win when a line has them: the repo's style is that the
    path is in backticks and the prose is outside, so `the module-table row in
    `AGENTS.md`` is one path and "row" is not. A segment without backticks is
    tokenised, with the markdown bullet and diff prefixes stripped, because the
    pile spells a list both ways (`-README.md -CONTRIBUTING.md`).

    Three facts travel per path, because the check needs all three:

    * `created` — the segment marks it new, or it sits under a path that does
      (`wow-talents/` (new) makes `wow-talents/router/view.py` new too);
    * `qualified` — the token names a place (`wow-site/view.py`, `/abs/path`,
      `~/dir/file`), so a missing one is a premise the worker cannot meet. A
      bare `view.py` in prose does not name a place, and guessing the directory
      would refuse a good card.
    """
    value = (value or "").strip()
    if not value or value.strip("- ").strip() == "":
        return [], False
    if DEFERRED.match(value):
        return [], True
    paths: list[dict] = []
    for segment in split_segments(value):
        created = bool(NEW_MARK.search(segment))
        if "`" in segment:
            tokens = re.findall(r"`([^`]+)`", segment)
        else:
            tokens = re.findall(r"[.~A-Za-z0-9_@][A-Za-z0-9_.@~/*-]*", segment)
        for token in tokens:
            # A trailing period/comma is prose; a leading dot is not. `.github`
            # and `.gitignore` are real declared paths, and stripping the dot
            # reported `.github/workflows/ci.yml` as premise-missing on a card
            # whose path exists.
            token = token.rstrip(".,;:")
            while token.startswith(("+", "-")) and len(token) > 1:
                token = token[1:]
            if not looks_like_path(token):
                continue
            qualified = ("/" in token or token.startswith(("~", "."))
                         or os.path.isabs(token))
            paths.append({"path": normalize_path(token), "created": created,
                          "qualified": qualified})
    # A path under a created directory is created: the pile writes the module
    # once as `(new)` and then lists the files inside it.
    made = [item["path"] for item in paths if item["created"]]
    for item in paths:
        if item["created"]:
            continue
        if any(item["path"].startswith(parent + "/") for parent in made):
            item["created"] = True
    return paths, False


def declared_data(value: str) -> list[str]:
    return [part.strip().strip("`").strip() for part in split_segments(value or "")
            if part.strip().strip("`").strip() not in ("", "-")]


def normalize_path(path: str) -> str:
    path = (path or "").strip()
    while path.startswith("./"):
        path = path[2:]
    return path.rstrip("/")


def resolves(value: str, root: Path) -> bool:
    """Whether a declared path exists on this host, from this checkout.

    A glob is expanded: `docs/qa/autonomy/permits/*.json` is a real directory
    claim, and a glob that matches nothing is a premise the worker cannot meet.
    """
    value = normalize_path(value)
    if not value:
        return True
    if value.startswith("~"):
        return Path(os.path.expanduser(value)).exists()
    if os.path.isabs(value):
        return Path(value).exists()
    if "*" in value or "?" in value or "[" in value:
        try:
            return any(root.glob(value))
        except (ValueError, OSError):
            return False
    return (root / value).exists()


FENCE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$")


def referenced_ids(body: str) -> list[str]:
    """The card ids this body names as a dependency, not as an example.

    A fenced block quotes: it is where a card shows the shape of a rule
    ("`t_deadbeef` was refused") without asking for that id to exist. Scanning
    it made a card that documents this tool unpromotable, which is the same
    false positive the owner-marker check already refuses to make. An inline
    backticked id still counts: a card that depends on another says so that way.
    """
    return sorted(set(re.findall(r"\bt_[0-9a-f]{8}\b",
                                 FENCE.sub("", body or ""))))


def premise(card: dict, ids: set[str], root: Path) -> tuple[str | None, list[str]]:
    """The premises this body cannot meet, and the names too bare to judge.

    An unqualified `view.py` is reported as a note rather than a refusal: it
    names a file, not a place, and refusing on a guess would park a good card.
    """
    fields = parse_body(card.get("body") or "")
    problems, notes = [], []
    owned, _ = owned_paths(fields.get("Owns", ""))
    for item in owned:
        path = item["path"]
        if item["created"] or resolves(path, root):
            continue
        if not item["qualified"]:
            notes.append(path)
            continue
        problems.append(f"Owns: {path} does not exist and is not marked (new)")
    for value in declared_data(fields.get("Data", "")):
        if not resolves(value, root):
            problems.append(f"Data: {value} does not exist on this host")
    for ref in referenced_ids(card.get("body") or ""):
        if ref == card.get("id"):
            continue
        if ref not in ids:
            problems.append(f"names {ref}, which is not on this board")
    return ("; ".join(problems) or None), notes


def title_tokens(text: str) -> frozenset[str]:
    words = []
    for word in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if word in STOPWORDS or len(word) < 3 or word.isdigit():
            continue
        # One inflection, not a stemmer: "stats"/"stat" and "numbers"/"number"
        # are the same word to a reader, and a real stemmer would decide more
        # than this check has evidence for.
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)
    return frozenset(words)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def duplicate(card: dict, cards: list[dict]) -> tuple[str, str] | None:
    """The oldest open card that already owns this one's surface, and why.

    Only cards older than this one can be the incumbent, ordered by
    `(created_at, id)`, so two duplicates always resolve the same way whichever
    order the pile is listed in: the later card is the one refused.
    """
    fields = parse_body(card.get("body") or "")
    mine, mine_deferred = owned_paths(fields.get("Owns", ""))
    my_paths = [] if mine_deferred else [item["path"] for item in mine]
    my_title = title_tokens(card.get("title") or "")
    for other in cards:
        if other["id"] == card["id"]:
            continue
        if (other["created_at"], other["id"]) >= (card["created_at"], card["id"]):
            continue
        other_fields = parse_body(other.get("body") or "")
        theirs, theirs_deferred = owned_paths(other_fields.get("Owns", ""))
        their_paths = [] if theirs_deferred else [item["path"] for item in theirs]
        for path in my_paths:
            for their in their_paths:
                if paths_overlap(path, their):
                    return other["id"], (f"owns {path}, which {other['id']} "
                                         f"({short_title(other['title'])}) also owns")
        score = jaccard(my_title, title_tokens(other.get("title") or ""))
        if score >= JACCARD:
            return other["id"], (f"title shares {score:.2f} of its significant words "
                                 f"with {other['id']} ({short_title(other['title'])}) "
                                 f">= {JACCARD:.2f}")
    return None


def short_title(title: str, limit: int = 46) -> str:
    title = (title or "").strip()
    return title if len(title) <= limit else title[:limit - 1] + "…"


def owner_marker(body: str) -> tuple[str, int, str] | None:
    """The first line that says a person owes a decision, and what it said.

    Backticked spans and fenced blocks are removed first: this rule's own
    description quotes every marker, and a card that explains the rule is not a
    card waiting on a person.
    """
    text = FENCED.sub(lambda match: "\n" * match.group(0).count("\n"),
                      body or "")
    for lineno, line in enumerate(text.splitlines(), 1):
        bare = INLINE.sub(" ", line)
        if OPEN_QUESTIONS.match(bare.strip()) or OPEN_QUESTIONS.match(line.strip()):
            return "open questions", lineno, line.strip()
        for name, pattern in OWNER_MARKERS:
            if pattern.search(bare):
                return name, lineno, line.strip()
        # A fenced block leaves its blank lines behind; the loop above already
        # saw them, so nothing else to do here.
    return None


def collisions(paths: list[str], pr_files: dict[str, list[str]]) -> list[str]:
    """Open PR numbers whose changed files overlap the card's owned paths."""
    hits = []
    for number in sorted(pr_files, key=lambda value: str(value)):
        for changed in pr_files[number] or []:
            if any(paths_overlap(path, normalize_path(changed)) or
                   fnmatch.fnmatch(normalize_path(changed), path)
                   for path in paths):
                hits.append(number)
                break
    return hits


# --- the verdict ------------------------------------------------------------

def judge(card: dict, cards: list[dict], ids: set[str], root: Path,
          pr_files: dict[str, list[str]]) -> dict:
    """One row: the first refusal that applies, or `promote` with its ordering.

    Precedence is fixed and printed in the header: a card that is both a
    duplicate and over budget is a duplicate, because merging is the cheaper
    answer and it is the one a human has to look at anyway.
    """
    row = {"id": card["id"], "title": card.get("title") or "",
           "verdict": "promote", "evidence": "", "collides": False, "pr": "",
           "created_at": card["created_at"]}
    fields = parse_body(card.get("body") or "")
    owned, deferred = owned_paths(fields.get("Owns", ""))
    paths = [] if deferred else [item["path"] for item in owned]
    hits = collisions(paths, pr_files) if paths else []
    row["collides"] = bool(hits)
    row["pr"] = ",".join(str(number) for number in hits)

    missing, unqualified = premise(card, ids, root)
    if missing:
        row["verdict"] = "premise-missing"
        row["evidence"] = missing
        return row
    dup = duplicate(card, cards)
    if dup:
        row["verdict"] = "duplicate-of"
        row["evidence"] = f"duplicate of {dup[0]}: {dup[1]}"
        return row
    gated = owner_marker(card.get("body") or "")
    if gated:
        row["verdict"] = "owner-gated"
        row["evidence"] = (f"line {gated[1]} says {gated[2]!r} "
                           f"(marker {gated[0]!r})")
        return row
    if deferred:
        row["evidence"] = "no refusal; Owns: is deferred to promotion"
    elif not paths:
        row["evidence"] = "no refusal; owns no path yet, so no collision to avoid"
    elif unqualified:
        row["evidence"] = (f"no refusal; own paths resolve; unqualified names not "
                          f"resolved: {', '.join(unqualified)}")
    else:
        row["evidence"] = "no refusal; own paths resolve"
    return row


def order(rows: list[dict]) -> list[dict]:
    """Promotable rows in the order the budget is spent: collisions last.

    Then oldest first, then id: a card does not jump the queue by being edited.
    """
    return sorted((row for row in rows if row["verdict"] == "promote"),
                  key=lambda row: (row["collides"], row["created_at"], row["id"]))


def apply_budget(rows: list[dict], budget: dict) -> list[dict]:
    """`promote` for the first `allowed` in budget order, `over-budget` for the rest.

    The budget is a hard cap even when it is large: the failure being prevented
    is saturation, not idleness, so a card the budget cannot cover says so with
    the arithmetic that stopped it.
    """
    allowed = budget.get("allowed") or 0
    ranked = order(rows)
    why = budget.get("why") or ""
    for index, row in enumerate(ranked):
        if index < allowed:
            row["evidence"] = (f"{row['evidence']}; budget allows {allowed}, "
                               f"this is promotion {index + 1}")
            continue
        row["verdict"] = "over-budget"
        row["evidence"] = (f"{row['evidence']}; {why}; "
                           f"{index} card(s) ahead of it")
    return rows


def triage(cards: list[dict], ids: set[str], root: Path,
           pr_files: dict[str, list[str]], budget: dict) -> list[dict]:
    rows = [judge(card, cards, ids, root, pr_files) for card in pile(cards)]
    apply_budget(rows, budget)
    return rows


# --- the header and the document -------------------------------------------

def header(source: str, board: str, now: datetime, window_hours: float,
           budget: dict | None = None, checked_at: datetime | None = None,
           extra: dict | None = None) -> dict:
    document = {
        "source": source,
        "board": board,
        "build": git("rev-parse", "--short", "HEAD") or "unknown",
        "generated_at": iso(now),
        "content_checked_at": iso(checked_at or now),
        "repo": str(ROOT),
        "window_hours": window_hours,
        "jaccard": JACCARD,
        "verdicts": list(VERDICTS),
        "refusals": list(REFUSALS),
        "precedence": ["premise-missing", "duplicate-of", "owner-gated",
                       "over-budget"],
        "markers": [name for name, _ in OWNER_MARKERS] + ["open questions"],
        "prohibitions": ["no daemon and no timer",
                         "no status is written; specify is the only promote path",
                         "no more than the budget, even when it is positive"],
    }
    if budget is not None:
        document["budget"] = budget
    document.update(extra or {})
    return document


def as_document(rows: list[dict], head: dict) -> dict:
    return {"header": head, "rows": rows}


def render(rows: list[dict], budget: dict, board: str,
           promoted: list[dict] | None = None) -> str:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    promotable = counts.get("promote", 0)
    out = [f"triage — board {board}, {len(rows)} parked card(s), "
           f"{promotable} promotable, budget allows {budget['allowed']}",
           "",
           f"  budget — window {budget['window_hours']:.1f} h ending {budget['until']}",
           f"    arrivals    {budget['arrivals']:>3}  ({budget['fill_per_hour']}/h)"
           f"  tasks.created_at",
           f"    completions {budget['completions']:>3}  ({budget['drain_per_hour']}/h)"
           f"  task_events.kind='completed'",
           f"    per hour: completions {budget['drain_per_hour']} - arrivals "
           f"{budget['fill_per_hour']} = {budget['budget_per_hour']}",
           f"    window {budget['window_hours']:.1f} h -> budget "
           f"{budget['window_budget']} promotion(s)",
           f"    specified   {budget['specified']:>3}  "
           f"({budget['specified'] / (budget['window_hours'] or 1.0):.1f}/h)"
           f"  task_events.kind='specified'",
           f"    allowed     {budget['allowed']:>3}  = max(0, "
           f"{budget['window_budget']} - {budget['specified']})"
           + (f", capped at {budget['cap']}" if budget.get("capped") else ""),
           ""]
    for row in rows:
        mark = "*" if row["collides"] else " "
        out.append(f"  {mark} {row['id']}  {row['verdict']:<15} {row['evidence']}")
        if row["collides"]:
            out.append(f"      owned paths are edited by PR {row['pr']}: ordered last")
    if rows:
        out.append("")
        out.append("  " + ", ".join(f"{code} {counts[code]}"
                                    for code in VERDICTS if counts.get(code)))
    for item in promoted or []:
        if item.get("ok"):
            out.append(f"  promoted {item['id']} -> {item.get('title') or ''}")
        else:
            out.append(f"  specify refused {item['id']}: {item.get('reason') or ''}")
    return "\n".join(out)


# --- the one write it may perform ------------------------------------------

def specify_argv(board: str, override: str | None) -> list[str]:
    """The native promote path, and the only one.

    `--specify-cmd` exists so `--self-test` can prove the call without a model
    and without a board; a run without it never has one.
    """
    if override:
        return shlex.split(override)
    return ["hermes", "kanban", "--board", board, "specify"]


def promote(rows: list[dict], argv: list[str]) -> list[dict]:
    """Ask the native path to specify each promotable card, in budget order.

    Nothing here changes a card: the CLI does that, in its own transaction, and
    a refusal from it is reported rather than worked around.
    """
    results = []
    for row in order(rows):
        proc = subprocess.run([*argv, row["id"]], capture_output=True, text=True)
        title, reason = None, None
        line = (proc.stdout or "").strip().splitlines()
        if line:
            try:
                payload = json.loads(line[-1])
                title = payload.get("new_title")
                reason = payload.get("reason")
                ok = bool(payload.get("ok")) and proc.returncode == 0
            except ValueError:
                ok = proc.returncode == 0
        else:
            ok = proc.returncode == 0
        if not ok and not reason:
            text = (proc.stderr or proc.stdout or "").strip()
            reason = text.splitlines()[-1] if text else f"exit {proc.returncode}"
        results.append({"id": row["id"], "ok": ok, "title": title,
                        "reason": reason, "exit": proc.returncode})
    return results


# --- fixture cases ----------------------------------------------------------

def build_board(spec: dict, path: Path) -> None:
    """A board of the card rows a case declares, plus the events it counts.

    The rows are written so the real queries run against them unchanged: the
    fixture is data, not a second implementation of the measurement.
    """
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, body TEXT, "
                 "status TEXT, priority INTEGER, created_at INTEGER, "
                 "completed_at INTEGER)")
    conn.execute("CREATE TABLE task_events (id INTEGER PRIMARY KEY, task_id TEXT, "
                 "kind TEXT, payload TEXT, created_at INTEGER)")
    cards = spec.get("cards") or []
    for card in cards:
        conn.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?)",
                     (card["id"], card.get("title", ""), card.get("body", ""),
                      card.get("status", "triage"), card.get("priority", 0),
                      epoch(utc(card["created_at"])), None))
    queue = spec.get("queue") or []
    for card in queue:
        completed = card.get("completed_at")
        conn.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?)",
                     (card["id"], card.get("title", ""), "", card.get("status", "done"),
                      0, epoch(utc(card["created_at"])),
                      epoch(utc(completed)) if completed else None))
        if completed:
            conn.execute("INSERT INTO task_events (task_id, kind, payload, created_at) "
                         "VALUES (?,?,?,?)", (card["id"], "completed", None,
                                              epoch(utc(completed))))
    # Bulk arrivals and completions, so a case can state a rate without writing
    # twenty rows by hand. The stamps hang off `built_at` — the instant the case
    # was authored — so moving `now` moves the measurement and not the data.
    anchor = utc(spec.get("built_at") or spec.get("now")
                 or "2026-12-06T04:00:00Z")
    now = anchor
    for index in range(int(spec.get("arrivals") or 0)):
        conn.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?)",
                     (f"t_a{index:07d}", f"arrival {index}", "", "blocked", 0,
                      epoch(now - timedelta(minutes=30)), None))
    for index in range(int(spec.get("completions") or 0)):
        conn.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?)",
                     (f"t_c{index:07d}", f"completion {index}", "", "done", 0,
                      epoch(now - timedelta(hours=5)),
                      epoch(now - timedelta(minutes=20))))
        conn.execute("INSERT INTO task_events (task_id, kind, payload, created_at) "
                     "VALUES (?,?,?,?)", (f"t_c{index:07d}", "completed", None,
                                          epoch(now - timedelta(minutes=20))))
    for index in range(int(spec.get("specified") or 0)):
        conn.execute("INSERT INTO task_events (task_id, kind, payload, created_at) "
                     "VALUES (?,?,?,?)", (f"t_s{index:07d}", "specified", None,
                                          epoch(now - timedelta(minutes=40))))
    conn.commit()
    conn.close()


def run_case(spec: dict, root: Path) -> dict:
    """One case, through the same functions the live run uses."""
    working = Path(tempfile.mkdtemp(prefix="triage-case-"))
    try:
        db = working / "kanban.db"
        build_board(spec, db)
        now = utc(spec.get("now") or "2026-12-06T04:00:00Z")
        window = float(spec.get("window_hours", WINDOW_HOURS))
        conn = open_readonly(db)
        try:
            ids, cards = collect(conn)
            use = measure(conn, now, window)
        finally:
            conn.close()
        budget = allowance(use, spec.get("cap"))
        rows = triage(cards, ids, root, spec.get("pr_files") or {}, budget)
        return {"rows": rows, "budget": budget, "ids": ids, "cards": cards,
                "now": now, "window": window}
    finally:
        shutil.rmtree(working, ignore_errors=True)


def load_cases(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cases_path() -> Path:
    return ROOT / "testing" / "fixtures" / "triage" / "cases.json"


# --- replays, canaries, bindings --------------------------------------------

def digest(rows: list[dict]) -> str:
    return json.dumps([{key: row[key] for key in ROW_FIELDS} for row in rows],
                      sort_keys=True)


def verify_case(spec: dict, root: Path) -> list[str]:
    result = run_case(spec, root)
    problems = []
    by_id = {row["id"]: row for row in result["rows"]}
    for want in spec.get("expected") or []:
        row = by_id.get(want["id"])
        if row is None:
            problems.append(f"{spec['name']}/{want['id']}: no row (the card is not "
                            f"in triage or was not collected)")
            continue
        if row["verdict"] != want["verdict"]:
            problems.append(f"{spec['name']}/{want['id']}: verdict "
                            f"{row['verdict']!r}, expected {want['verdict']!r} "
                            f"({row['evidence']})")
            continue
        for phrase in want.get("evidence_contains") or []:
            if phrase not in row["evidence"]:
                problems.append(f"{spec['name']}/{want['id']}: evidence lacks "
                                f"{phrase!r} ({row['evidence']})")
    expect_budget = spec.get("expected_budget") or {}
    for field, want in sorted(expect_budget.items()):
        got = result["budget"].get(field)
        if got != want:
            problems.append(f"{spec['name']}/budget.{field}: {got!r}, expected {want!r}")
    return problems


def replay(path: Path) -> int:
    document = load_cases(path)
    problems = []
    names = []
    for spec in document.get("cases") or []:
        names.append(spec["name"])
        problems.extend(verify_case(spec, ROOT))
    for problem in problems:
        print(f"triage: replay MISMATCH — {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"triage: replay PASS {len(names)}/{len(names)} cases match {path}")
    return 0


def probe(name: str, spec: dict) -> dict | None:
    """One sentinel for one declared read. None means the read cannot vary."""
    probed = json.loads(json.dumps(spec))
    now = utc(probed.get("now") or "2026-12-06T04:00:00Z")
    if name == "cards":
        probed.setdefault("cards", []).append(
            {"id": "t_5e17c0de", "title": "sentinel: a card nobody asked for",
             "body": "Lane: implementation\nOwns: -", "status": "triage",
             "created_at": iso(now - timedelta(hours=6))})
    elif name == "now":
        # The data must not move with the clock, or the probe proves nothing:
        # `built_at` pins the rows the case authored, `now` moves alone.
        probed["built_at"] = probed.get("built_at") or probed.get("now")
        probed["now"] = iso(now + timedelta(days=30))
    elif name == "window_hours":
        probed["window_hours"] = 0.01
    elif name == "cap":
        probed["cap"] = 0
    elif name == "pr_files":
        files = probed.setdefault("pr_files", {})
        files["999999"] = ["testing/triage.py"]
    else:
        return None
    return probed


def audit_bindings(path: Path) -> int:
    document = load_cases(path)
    name = document.get("bindings_case")
    spec = next((case for case in document.get("cases") or []
                 if case.get("name") == name), None)
    if spec is None:
        print(f"triage: bindings — the fixture names no case {name!r}", file=sys.stderr)
        return 1
    baseline = digest(run_case(spec, ROOT)["rows"])
    problems = []
    for read in BINDINGS["reads"]:
        if not read["varies"]:
            print(f"PASS binding {read['name']}: fixed — {read['why']}")
            continue
        changed = probe(read["name"], spec)
        if changed is None:
            problems.append(f"{read['name']}: no probe exists for a read declared "
                            f"to vary")
            continue
        moved = digest(run_case(changed, ROOT)["rows"]) != baseline
        if not moved:
            problems.append(f"{read['name']}: a different value produced the same "
                            f"answer")
        print(f"{'PASS' if moved else 'FAIL'} binding {read['name']}: "
              f"{'a different value moves the answer' if moved else 'no movement'}")
    for problem in problems:
        print(f"triage: bindings — {problem}", file=sys.stderr)
    return 1 if problems else 0


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    document = load_cases(cases_path())
    cases = {case["name"]: case for case in document.get("cases") or []}

    # 1. Each refusal is proven by a planted card, and by the near miss beside
    #    it: a rule that stops biting leaves the planted card unrefused, and a
    #    rule that bites too wide turns the near miss red. One-sided canaries
    #    only catch the first.
    canaries = [
        ("premise", "t_pm000001", "premise-missing", "does not exist"),
        ("premise", "t_pm000003", "premise-missing", "not on this board"),
        ("premise", "t_pm000002", "promote", "Owns: is deferred"),
        ("duplicate", "t_bbb00001", "duplicate-of", "t_a323f301"),
        ("duplicate", "t_bbb00003", "duplicate-of", "t_bbb00002"),
        ("duplicate", "t_bbb00004", "promote", "no refusal"),
        ("owner", "t_ow000001", "owner-gated", "Needs you first"),
        ("owner", "t_ow000002", "promote", "no refusal"),
    ]
    for case_name, card_id, verdict, phrase in canaries:
        spec = cases.get(case_name)
        if spec is None:
            check(f"{case_name}: case present", False, "no such case in the fixture")
            continue
        rows = {row["id"]: row for row in run_case(spec, ROOT)["rows"]}
        row = rows.get(card_id)
        if row is None:
            check(f"{case_name}/{card_id}: row present", False,
                  f"rows were {sorted(rows)}")
            continue
        check(f"{case_name}/{card_id}: {verdict}", row["verdict"] == verdict,
              f"verdict was {row['verdict']} ({row['evidence']})")
        check(f"{case_name}/{card_id}: evidence says {phrase!r}",
              phrase in row["evidence"], row["evidence"])

    # 2a. A quoted id inside a fence is an example, not a dependency: the card
    #     that documents this rule must pass its own check.
    spec, row = attack_row("fenced-example-id")
    check("premise: a fenced example id is not a premise",
          row["verdict"] != "premise-missing"
          or spec["quoted"] not in row["evidence"], row["evidence"])

    # 2. The budget: a negative rate promotes nothing and prints why; a positive
    #    rate promotes exactly what it allows and no more.
    spec = cases.get("budget-negative")
    if spec is None:
        check("budget-negative: case present", False, "no such case")
    else:
        result = run_case(spec, ROOT)
        budget = result["budget"]
        check("budget-negative: zero allowed", budget["allowed"] == 0, str(budget))
        check("budget-negative: arithmetic is negative",
              budget["window_budget"] < 0, str(budget["window_budget"]))
        check("budget-negative: prints drain - fill",
              "completions" in budget["why"] and "arrivals" in budget["why"],
              budget["why"])
        check("budget-negative: every promotable card says over-budget",
              all(row["verdict"] == "over-budget" for row in result["rows"]),
              str([(row["id"], row["verdict"]) for row in result["rows"]]))
        check("budget-negative: refusal quotes the budget",
              all(str(budget["window_budget"]) in row["evidence"]
                  for row in result["rows"]),
              str([row["evidence"] for row in result["rows"]]))
    spec = cases.get("budget-positive")
    if spec is None:
        check("budget-positive: case present", False, "no such case")
    else:
        result = run_case(spec, ROOT)
        budget = result["budget"]
        promoted = [row for row in result["rows"] if row["verdict"] == "promote"]
        check("budget-positive: allowed is the cap", budget["allowed"] == 2, str(budget))
        check("budget-positive: promotes exactly the budget", len(promoted) == 2,
              str([(row["id"], row["verdict"]) for row in result["rows"]]))
        check("budget-positive: the next card says over-budget",
              any(row["verdict"] == "over-budget" and "ahead of it" in row["evidence"]
                  for row in result["rows"]), str(result["rows"]))
        over = [row for row in result["rows"] if row["verdict"] == "over-budget"]
        check("budget-positive: over-budget names the count ahead",
              bool(over) and "2 card(s) ahead of it" in over[0]["evidence"],
              over[0]["evidence"] if over else "")

    # 3. A card whose owned path an open PR is editing goes last: with one slot,
    #    the older colliding card is not the one promoted.
    spec = cases.get("collision")
    if spec is None:
        check("collision: case present", False, "no such case")
    else:
        result = run_case(spec, ROOT)
        by_id = {row["id"]: row for row in result["rows"]}
        hit = by_id.get("t_cl000001")
        clean = by_id.get("t_cl000002")
        check("collision: the colliding card is marked",
              bool(hit and hit["collides"] and hit["pr"] == "199"), str(hit))
        check("collision: the colliding card is not promoted",
              bool(hit and hit["verdict"] == "over-budget"), str(hit))
        check("collision: the clean younger card is promoted",
              bool(clean and clean["verdict"] == "promote"), str(clean))

    # 4. A clean card promotes through the native path — and the fixture board is
    #    unchanged, because this file writes no status.
    spec = cases.get("promote-one")
    if spec is None:
        check("promote-one: case present", False, "no such case")
    else:
        working = Path(tempfile.mkdtemp(prefix="triage-promote-"))
        stub_log = working / "calls.jsonl"
        stub = working / "specify"
        stub.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            f"open({str(stub_log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "print(json.dumps({'task_id': sys.argv[-1], 'ok': True, "
            "'reason': 'specified', 'new_title': 'stubbed'}))\n",
            encoding="utf-8")
        stub.chmod(0o755)
        db = working / "kanban.db"
        try:
            build_board(spec, db)
            before = hashlib.sha256(db.read_bytes()).hexdigest()
            now = utc(spec["now"])
            conn = open_readonly(db)
            try:
                ids, cards = collect(conn)
                use = measure(conn, now, float(spec.get("window_hours", WINDOW_HOURS)))
            finally:
                conn.close()
            budget = allowance(use, spec.get("cap"))
            rows = triage(cards, ids, ROOT, spec.get("pr_files") or {}, budget)
            results = promote(rows, specify_argv("probe", str(stub)))
            after = hashlib.sha256(db.read_bytes()).hexdigest()
            calls = [json.loads(line) for line in
                     stub_log.read_text(encoding="utf-8").splitlines() if line.strip()] \
                if stub_log.exists() else []
            check("promote-one: one card promoted", len(results) == 1
                  and results[0]["ok"], str(results))
            check("promote-one: the stub was called with the card id",
                  calls == [[results[0]["id"]]] if results else False,
                  str(calls))
            check("promote-one: the default command is the native specify path",
                  specify_argv("probe", None) ==
                  ["hermes", "kanban", "--board", "probe", "specify"],
                  str(specify_argv("probe", None)))
            check("promote-one: the board is byte-identical (no status write)",
                  before == after, f"{before} != {after}")
            check("promote-one: the render names the promotion",
                  "promoted" in render(rows, budget, "probe", results), "")
        finally:
            shutil.rmtree(working, ignore_errors=True)

    # 5. The source carries no write and no second promote verb, and the scan
    #    bites when one is planted. The planted strings are assembled rather
    #    than written, because a literal here would trip the scan it proves.
    source = Path(__file__).read_text(encoding="utf-8")
    check("source: no forbidden command shape", not forbidden_verbs(source),
          str(forbidden_verbs(source)))
    for planted, why in (
            ("UP" + "DATE tasks SE" + "T status = 'todo'", "writes columns"),
            ("INS" + "ERT IN" + "TO tasks VALUES (1)",
             "writes rows outside the fixture builder"),
            ('["kan' + 'ban", "pro' + 'mote", row]',
             "uses the promote verb instead of specify")):
        check(f"source canary: names {why!r}", forbidden_verbs(planted) == [why],
              f"{planted!r} -> {forbidden_verbs(planted)}")

    # 5b. A declared path starting with a dot is a real path. Stripping the
    #     leading dot turned `.github/workflows/ci.yml` into
    #     `github/workflows/ci.yml` and reported the card premise-missing on a
    #     file that exists.
    declared, _ = owned_paths("`.github/workflows/ci.yml`")
    check("paths: the leading dot is kept on a declared path",
          [item["path"] for item in declared] == [".github/workflows/ci.yml"],
          str(declared))
    check("paths: a declared dotfile is a path",
          [item["path"] for item in owned_paths("- .gitignore")[0]] == [".gitignore"],
          str(owned_paths("- .gitignore")))
    check("paths: the declared .github path resolves from this checkout",
          resolves(".github/workflows/ci.yml", ROOT),
          str(ROOT / ".github" / "workflows" / "ci.yml"))
    check("paths: a trailing period is still prose",
          [item["path"] for item in owned_paths("wow-site/view.py.")[0]]
          == ["wow-site/view.py"], str(owned_paths("wow-site/view.py.")))

    # 6. Same input, same output: the document is a function of its inputs, and
    #    the rows are in a stated order rather than in iteration order.
    spec = cases.get("budget-positive")
    if spec is not None:
        first = run_case(spec, ROOT)["rows"]
        second = run_case(spec, ROOT)["rows"]
        check("determinism: two runs are byte-identical",
              json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True),
              "")
        check("determinism: rows follow board order",
              [row["id"] for row in first] ==
              [row["id"] for row in sorted(first, key=lambda r: (r["created_at"], r["id"]))],
              str([row["id"] for row in first]))
        check("determinism: every row has exactly the declared fields",
              not check_writes(first), str(check_writes(first)))

    failures = [item for item in checks if not item[1]]
    for name, _, detail in failures:
        print(f"FAIL {name}: {detail}", file=sys.stderr)
    if failures:
        print(f"triage: self-test FAILED — {len(failures)} of {len(checks)} checks",
              file=sys.stderr)
        return 3
    print(f"triage: self-test PASS — {len(checks)} checks, "
          f"{len(cases)} fixture case(s)")
    return 0


# --- deoptimization ---------------------------------------------------------

STEPS = ("usage", "read", "measure", "judge", "budget", "order", "promote",
         "render")


ATTACKS = {
    # A card that quotes an id inside a fence is describing the rule, not
    # depending on that card. The first version of `referenced_ids` scanned the
    # whole body and refused it, so the card that documents this tool could not
    # be promoted by it.
    "fenced-example-id": {
        "id": "t_aa000001",
        "title": "docs: write the triage rule down",
        "body": """Lane: implementation
Base: origin/main @ ef0549b
Data: -
Owns: `docs/qa/TRIAGE.md`
Existing capability: `hermes kanban specify`
Gates: the rule is written down

This card quotes an example so a reader knows the shape:

```text
t_deadbeef was refused by premise-missing
```

Evidence: quoted, not referenced.
""",
        "quoted": "t_deadbeef",
    },
}


def attack_row(name: str) -> tuple[dict, dict]:
    """The planted card's verdict, run through the live functions."""
    spec = ATTACKS[name]
    card = {key: spec[key] for key in ("id", "title", "body")}
    board = {"cards": [dict(card, created_at="2026-12-06T03:00:00Z")],
             "completions": 30, "specified": 0,
             "built_at": "2026-12-06T04:00:00Z"}
    result = run_case(board, ROOT)
    return spec, next(row for row in result["rows"] if row["id"] == spec["id"])


def attack(name: str) -> int:
    """Run one recorded attack against the rule it was written to break.

    Exit 1 when the attack still gets through, 0 when the rule holds. The
    command is in the pull request's `Skill-use: adversarial` block, so the
    claim is re-measured rather than read.
    """
    if name not in ATTACKS:
        print(f"triage: no attack named {name!r}; have {sorted(ATTACKS)}",
              file=sys.stderr)
        return 2
    spec, row = attack_row(name)
    if row["verdict"] == "premise-missing" and spec["quoted"] in row["evidence"]:
        print(f"attack {name}: BROKEN — {row['verdict']}: {row['evidence']}")
        return 1
    print(f"attack {name}: PASS — the quoted id is not a premise; "
          f"verdict {row['verdict']}: {row['evidence']}")
    return 0


def plan() -> str:
    return "\n".join(f"  {index + 1}. {name}" for index, name in enumerate(STEPS))


def run_step(name: str, argv: list[str]) -> int:
    """One step, with the bindings it ran with and the ones already proven.

    Repairing a step is cheaper than re-deriving the run, so a failure names the
    step, the request, and the steps that were already answered on this input.
    """
    args = parse_args([arg for arg in argv if arg != "--deopt"])
    try:
        document, board, _ = live_document(args)
    except Gap as exc:
        print(json.dumps({"step": name, "ok": False, "gap": str(exc),
                          "proven": [], "bindings": declared_reads(args)}))
        return 2
    proven = list(STEPS[:STEPS.index(name)]) if name in STEPS else []
    print(json.dumps({"step": name, "ok": True, "proven": proven,
                      "bindings": declared_reads(args),
                      "header": document["header"],
                      "rows": len(document.get("rows") or [])}))
    return 0


def declared_reads(args) -> dict:
    return {"cards": args.board_db or args.board,
            "now": args.now or "", "window_hours": args.window_hours,
            "cap": args.max, "pr_files": args.pr_files or "gh pr list",
            "repo": str(ROOT)}


# --- the live run -----------------------------------------------------------

def pr_files_from_gh() -> tuple[dict[str, list[str]], str]:
    """Every open PR's changed files, one call. A failure is a named skip."""
    proc = subprocess.run(["gh", "pr", "list", "--state", "open", "--limit", "40",
                           "--json", "number,files"], capture_output=True, text=True)
    if proc.returncode != 0:
        return {}, f"gh refused: {(proc.stderr or '').strip().splitlines()[-1:] or 'no output'}"
    try:
        rows = json.loads(proc.stdout or "[]")
    except ValueError:
        return {}, "gh printed no JSON"
    out = {str(row.get("number")): [item.get("path") for item in row.get("files") or []]
           for row in rows}
    return out, f"gh pr list ({len(out)} open)"


def live_document(args) -> tuple[dict, str, datetime]:
    board = (args.board or os.environ.get("HERMES_KANBAN_BOARD") or "default").strip()
    path = Path(args.board_db) if args.board_db else board_path(board)
    if not path.is_file():
        raise Gap(f"no board database at {path}")
    now = utc(args.now) if args.now else datetime.now(timezone.utc)
    conn = open_readonly(path)
    try:
        if not has_tasks(conn):
            raise Gap(f"{path} has no tasks table")
        ids, cards = collect(conn)
        use = measure(conn, now, args.window_hours)
    finally:
        conn.close()
    budget = allowance(use, args.max)
    if args.pr_files:
        raw = json.loads(Path(args.pr_files).read_text(encoding="utf-8"))
        pr_files = {str(key): list(value) for key, value in raw.items()}
        source = f"{args.pr_files} (recorded)"
    elif args.no_network:
        pr_files, source = {}, "none (--no-network: collision order not used)"
    else:
        pr_files, source = pr_files_from_gh()
    rows = triage(cards, ids, ROOT, pr_files, budget)
    newest = max((card["created_at"] for card in cards), default=None)
    checked = (datetime.fromtimestamp(newest, timezone.utc)
               if newest is not None else now)
    head = header(f"{path} + {source}", board, now, args.window_hours, budget,
                  checked_at=checked,
                  extra={"cards": len(cards), "pr_files": sorted(pr_files)})
    return as_document(rows, head), board, now


# --- main -------------------------------------------------------------------

def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="triage.py",
        description="Which parked cards the loop may pick up, and why not.")
    parser.add_argument("--board", help="board slug (default: $HERMES_KANBAN_BOARD)")
    parser.add_argument("--board-db", help="read this database instead of a board slug")
    parser.add_argument("--now", help="pin the instant (ISO 8601, UTC)")
    parser.add_argument("--window-hours", type=float, default=WINDOW_HOURS,
                        help=f"the trailing window the budget measures "
                             f"(default {WINDOW_HOURS})")
    parser.add_argument("--max", type=int, default=None,
                        help="cap the measured budget (can only lower it)")
    parser.add_argument("--pr-files", help="recorded {pr: [paths]} instead of gh")
    parser.add_argument("--no-network", action="store_true",
                        help="do not ask gh for open pull requests")
    parser.add_argument("--promote", action="store_true",
                        help="promote the budget's worth through kanban specify")
    parser.add_argument("--budget", action="store_true",
                        help="print the budget arithmetic (it is printed anyway)")
    parser.add_argument("--specify-cmd", default=None,
                        help="override the native promote command (for the self-test)")
    parser.add_argument("--json", action="store_true", help="print the document")
    parser.add_argument("--header", action="store_true", help="print the header alone")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", nargs="?", const=str(cases_path()),
                        help="replay the fixture cases")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--attack", metavar="NAME",
                        help=f"run one recorded attack: {', '.join(ATTACKS)}")
    parser.add_argument("--deopt", nargs="?", const="plan",
                        help="print the plan, or one step's bindings and failures")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    source = Path(__file__).read_text(encoding="utf-8")
    bad = forbidden_verbs(source)
    if bad:
        print(f"triage: the source contains a forbidden shape: {bad}", file=sys.stderr)
        return 2
    if "--deopt" in argv:
        args = parse_args(argv)
        if args.deopt == "plan" or not args.deopt:
            print(plan())
            return 0
        return run_step(args.deopt, argv)
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return audit_bindings(cases_path())
    if args.attack:
        return attack(args.attack)
    if args.header:
        # The header answers "where would this come from and how old is it",
        # which a runner with no board still has to be able to ask: the proof
        # gate runs this command on a checkout, and a checkout has no board.
        board = (args.board or os.environ.get("HERMES_KANBAN_BOARD")
                 or "default").strip()
        now = utc(args.now) if args.now else datetime.now(timezone.utc)
        try:
            path = Path(args.board_db) if args.board_db else board_path(board)
            present = path.is_file()
        except Gap:
            path, present = Path(args.board_db or f"board {board}"), False
        head = header(f"{path}", board, now, args.window_hours,
                      extra={"board_present": present})
        print(json.dumps({"header": head}, indent=2, sort_keys=True))
        return 0
    try:
        document, board, _ = live_document(args)
    except Gap as exc:
        print(f"triage: {exc}", file=sys.stderr)
        return 2
    rows = document["rows"]
    budget = document["header"]["budget"]
    promoted = None
    if args.promote:
        promoted = promote(rows, specify_argv(board, args.specify_cmd))
        document["promoted"] = promoted
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        print(render(rows, budget, board, promoted))
    if any(not item["ok"] for item in promoted or []):
        return 2
    if promoted:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
