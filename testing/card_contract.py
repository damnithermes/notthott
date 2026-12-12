#!/usr/bin/env python3
"""card_contract.py — the worker-lane contract, checked instead of remembered.

`CONTRIBUTING.md` says every card declares its lane, its base, the paths it owns
and the capability it extends. Prose does not enforce that; two workers on one
path do not notice each other until one pushes. This script is the check.

Four modes:

    python3 testing/card_contract.py --board      # audit the live kanban board
    python3 testing/card_contract.py --card ID    # one card, whatever its status
    python3 testing/card_contract.py CARD.md      # audit one card body from a file
    python3 testing/card_contract.py --self-test   # canaries: prove the audit bites

Two findings are hard failures, because they cost a tree rather than a ticket:

* **a card pointed at the primary checkout** — the dispatcher can hand a card the
  working copy the owner is reading, and two lanes then interleave edits in it;
* **two live cards owning the same path** — a shared file is a split card, and
  the later card is what gets re-scoped. The one exception is `SHARED_APPEND_ONLY`
  below: a ledger every card appends to is not a shared lane.

A third is a claim rather than a collision: **a live card that says it merged
without quoting the `testing/merge_pr.py` evidence line**. `AGENTS.md` makes that
script the only merge path, so the line is how the merge is checked; a card that
skips it is asking a reviewer to take the merge on trust. Completed cards are
history and are not re-audited — review is where the check has teeth.

A fourth is about reach rather than ownership: **a card whose declared `Data`
cannot be resolved in the workspace that card actually runs in**. A card names
the paths it reads but does not own, and the audit resolves each one against
the card's own workspace. A relative path that exists only in the primary
checkout is refused by name, because the worker would otherwise meet it as a
traceback instead of a finding. An absolute host path is legal by declaration
and printed back resolved, so data outside version control is a decision
someone made rather than a guess the worker repeats.

`Owns:` and `Data:` are read the way `CONTRIBUTING.md` writes them: a trailing
parenthetical is an annotation, not part of the path, so
`wow-site/view.py (its canaries)` owns `wow-site/view.py`. Commas inside an
annotation do not split a value, which is what keeps `(absolute, read-only)`
from becoming two fake paths.

A card created before `TEMPLATE_CUTOFF` is reported as a warning: the rules
arrived after those cards did. A card created after it is a failure, because
nothing else stands between a one-line idea and a worker building a second
implementation of something the tree already has. The `Data` line arrived
later than the rest of the template, so it has its own `DATA_CUTOFF`: cards
older than it are missing-Data debt, not failures, and every card created after
it declares its data. Triage is exempt: a raw idea carries no template, and the
act of specifying it is what writes the seven lines.

Standard library only, no network, no writes.
"""

from __future__ import annotations

import fnmatch
import glob
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

# The lines a card body must carry. `Lane` decides whether the rest are mandatory.
# `Data` is the paths the card reads but does not own: an absolute host path, a
# repo-relative path that must resolve inside the card's workspace, or `-`.
TEMPLATE_FIELDS = ("Lane", "Base", "Owns", "Existing capability", "Gates", "Evidence", "Data")
# The six fields the template has always required. `Data` arrived later and has
# its own cutoff, so a card missing only `Data` is a different finding from one
# missing the template it should have carried all along.
BASE_FIELDS = ("Lane", "Base", "Owns", "Existing capability", "Gates", "Evidence")
LANES = ("analysis", "premise", "implementation", "docs", "integration")
READ_ONLY_LANES = ("analysis", "premise")
# Board columns where a worker may still be writing.
LIVE_STATUSES = ("ready", "running", "todo", "blocked", "review")
# Cards created at or after this moment must carry the template. Earlier ones are
# audited as warnings; the epoch is the commit that introduced the contract, so
# the boundary is a fact in the history rather than a date someone remembered.
TEMPLATE_CUTOFF = 1796409360
# The `Data` line arrived after the template did. A card created before this
# epoch is reported as missing-Data debt; one created after it must declare the
# data it reads. Like TEMPLATE_CUTOFF, the epoch is the commit that introduced
# the rule, so the boundary is a fact in the history rather than a date someone
# remembered.
DATA_CUTOFF = 1796523294
# Paths every writing card may touch and none may own: append-only ledgers whose
# whole convention is "add your line to the end". A card that declared one
# would collide with every other card in flight, which is not a collision, it
# is the file's job. `CONTRIBUTING.md` requires a CHANGELOG entry for any
# user-visible change, so this is the file each implementation card touches.
#
# `ATTRIBUTION.md` was considered and left out: `AGENTS.md` says its inspiration
# rows are never removed, but `CONTRIBUTING.md` states no such convention, and a
# row whose terms change is edited rather than appended. Until the append-only
# rule is written down where contributors read it, declaring it is a genuine
# collision.
# One fragment file per card, so two branches touching `changelog.d/` write
# different files and never conflict. `CHANGELOG.md` is folded at release and
# is kept for the older cards that still name it. The golden directory is the
# same shape: one file per page, each blessed through site_gates --bless, and
# two cards blessing different pages do not touch the same bytes.
SHARED_APPEND_ONLY = frozenset({"CHANGELOG.md", "changelog.d",
                                   "testing/fixtures/chat-read-model/golden"})

# A card that claims a merge has to quote the evidence `testing/merge_pr.py`
# printed. `AGENTS.md` makes that script the only merge path: `gh pr merge`
# does not read CI, and the `main protection` ruleset requires `pipeline`,
# `portability (static)` and `vendor (no client art in version control)` on
# the exact head sha (see `.github/workflows/ci.yml`). A card saying "merged
# as #170" without the line is a merge nobody can point at a green head for.
# The claim form is the one workers already write ("squash-merged as #168"); a
# mention of history ("#161 merged with a failing check") is prose, not a
# claim, and does not match.
MERGE_CLAIM = re.compile(r"(?i)\bmerg\w*\s+(?:as|in|via)\s+(?:pr\s*)?#\d+")
MERGE_EVIDENCE = re.compile(
    r"merge_pr:\s*pr=#\d+\s+head=[0-9a-f]{7,40}\s+merge=[0-9a-f]{7,40}\s+checks=\S.*"
)
EVIDENCE_PREFIX = "merge_pr:"


def parse_body(body: str) -> dict:
    """The template lines at the top of a card body, by name.

    Only the first occurrence counts: a body that quotes the template later (a
    card explaining this very contract) must not shadow its own header.
    """
    fields: dict[str, str] = {}
    for line in (body or "").splitlines():
        stripped = line.strip()
        if not stripped or ":" not in stripped:
            continue
        name, _, value = stripped.partition(":")
        name = name.strip()
        if name in TEMPLATE_FIELDS and name not in fields:
            fields[name] = value.strip()
    return fields


def missing_fields(fields: dict) -> list[str]:
    return [name for name in BASE_FIELDS if name not in fields]


# A trailing parenthetical on an `Owns:`/`Data:` entry is prose, not a path.
# `CONTRIBUTING.md` writes the template that way (`wow-site/view.py (its
# canaries)`, `(or "-" for read-only lanes)`), and the annotation can itself
# contain a comma, so a plain `split(",")` turned one documented entry into
# three fake paths and reported `data-unreachable` on the annotation instead of
# the path. Strip it once, here, so every reader agrees with the doc.
ANNOTATION = re.compile(r"\s*\([^()]*\)\s*$")


def strip_annotation(part: str) -> str:
    """One `Owns:`/`Data:` entry, with its prose annotation removed.

    Backticks are spelling, not path, so they come off too; a card may write
    `` `wow-site/view.py` (its canaries) `` and own the same path as one that
    writes `wow-site/view.py`.
    """
    part = (part or "").strip()
    for _ in range(4):  # annotation and backticks can nest in either order
        before = part
        # Several annotations in a row are still prose: strip to a fixed point.
        while True:
            stripped = ANNOTATION.sub("", part).strip()
            if stripped == part:
                break
            part = stripped
        if len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            part = part[1:-1].strip()
        if part == before:
            break
    return part


def split_value(value: str) -> list[str]:
    """The comma-separated entries of a template line.

    Commas inside parentheses belong to the annotation, not to the list, so the
    split is depth-aware: `(absolute, read-only)` stays one entry.
    """
    parts: list[str] = []
    depth = 0
    buf: list[str] = []
    for char in value or "":
        if char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(char)
    parts.append("".join(buf))
    return [part.strip() for part in parts if part.strip()]


def normalize_owns(value: str) -> list[str]:
    """`Owns:` as a list of repo-relative path prefixes. "-" means nothing.

    A card body is written by hand, so the same path arrives spelled several
    ways: `./CHANGELOG.md`, `CHANGELOG.md/`, padding spaces, a backticked path
    with a trailing annotation. Normalising here, once, is what lets the
    `SHARED_APPEND_ONLY` lookup match on the path rather than on the spelling; a
    miss there would re-create the collision this carve-out exists to end.
    """
    value = (value or "").strip()
    if value in ("", "-"):
        return []
    paths = []
    for part in split_value(value):
        part = strip_annotation(part)
        while part.startswith("./"):
            part = part[2:]
        part = part.rstrip("/")
        if part and part != "-":
            paths.append(part)
    return paths


def comparable_owns(paths: list[str]) -> list[str]:
    """Owned paths minus the append-only ledgers, for the overlap comparison.

    This is the only place the carve-out applies. Everything else — identical
    paths, directory prefixes, globs — compares exactly as it did before.
    """
    return [path for path in paths if path not in SHARED_APPEND_ONLY]


def paths_overlap(a: str, b: str) -> bool:
    """Two owned paths collide when either contains the other, or either glob
    matches the other literally. A directory prefix is the usual case."""
    a, b = a.strip("/"), b.strip("/")
    if not a or not b:
        return False
    if a == b:
        return True
    if a.startswith(b + "/") or b.startswith(a + "/"):
        return True
    if ("*" in a or "?" in a) and fnmatch.fnmatch(b, a):
        return True
    if ("*" in b or "?" in b) and fnmatch.fnmatch(a, b):
        return True
    return False


def normalize_data(value: str) -> list[str]:
    """`Data:` as the declared path strings, annotation and spelling removed.

    The audit quotes the path the card wrote, with any trailing annotation and
    backticks stripped, so a refusal names the value the author can grep for
    instead of the prose that followed it. `-` and empty parts are "reads
    nothing".
    """
    value = (value or "").strip()
    if not value or value == "-":
        return []
    paths = []
    for part in split_value(value):
        part = strip_annotation(part)
        if part and part != "-":
            paths.append(part)
    return paths


def normalize_path(path: str) -> str:
    path = (path or "").strip()
    while path.startswith("./"):
        path = path[2:]
    return path.rstrip("/")


def workspace_root(card: dict, primary: Path) -> Path:
    """The directory a card's relative `Data` paths resolve against.

    A card handed a worktree or a scratch dir resolves there, because that is
    where the worker runs. A body being audited from a file has no workspace, so
    it resolves against the checkout the audit is reading.
    """
    kind = (card.get("workspace_kind") or "").strip()
    path = (card.get("workspace_path") or "").strip()
    if kind in ("dir", "worktree", "scratch") and path:
        return Path(os.path.expanduser(path)).resolve()
    return primary


def audit_data(card: dict, fields: dict, owns: list[str], primary: Path,
               fail: list[dict], accepted: list[dict]) -> None:
    """Resolve a card's declared `Data` against the workspace it runs in.

    Three legal shapes: `-`, an absolute host path (accepted and echoed), and a
    repo-relative path that exists inside the card's workspace. A relative path
    that exists in the primary checkout but not in the card's workspace is
    `data-relative-elsewhere`; anything else that is absent is
    `data-unreachable`. A path the card also owns is `data-path-is-owned`: the
    card cannot read what it owns as if it were external data.
    """
    cid = card.get("id") or "?"
    declared = normalize_data(fields.get("Data", ""))
    if not declared:
        return
    workspace = workspace_root(card, primary)
    owned = [normalize_path(path) for path in owns]
    for value in declared:
        path = normalize_path(value)
        if any(paths_overlap(path, own) for own in owned):
            fail.append({
                "kind": "data-path-is-owned", "id": cid,
                "detail": f"{cid} declares Data: {value!r}, which is also in its Owns",
            })
            continue
        if os.path.isabs(value):
            matches = glob_expansion(value)
            if matches is not None:
                if matches:
                    accepted.append({"id": cid, "declared": value, "kind": "absolute-glob",
                                     "pattern": value, "matches": len(matches)})
                else:
                    fail.append({
                        "kind": "data-unreachable", "id": cid,
                        "detail": f"{cid} declares Data: {value!r}, a glob matching nothing "
                                  f"on this host",
                    })
                continue
            if Path(os.path.expanduser(value)).exists():
                accepted.append({"id": cid, "declared": value, "kind": "absolute"})
            else:
                fail.append({
                    "kind": "data-unreachable", "id": cid,
                    "detail": f"{cid} declares Data: {value!r}, which does not exist on this host",
                })
            continue
        inside = workspace / path
        matches = glob_expansion(str(inside))
        if matches is not None:
            if matches:
                accepted.append({"id": cid, "declared": value, "kind": "workspace-glob",
                                 "pattern": str(inside), "matches": len(matches)})
            else:
                fail.append({
                    "kind": "data-unreachable", "id": cid,
                    "detail": f"{cid} declares Data: {value!r}, a glob matching nothing "
                              f"in its workspace",
                })
            continue
        if inside.exists():
            accepted.append({"id": cid, "declared": value, "kind": "workspace",
                             "resolved": str(inside)})
            continue
        outside = primary / path
        if workspace != primary and outside.exists():
            fail.append({
                "kind": "data-relative-elsewhere", "id": cid,
                "detail": f"{cid} declares Data: {value!r}, which resolves in the primary "
                          f"checkout at {outside} but not in its workspace {workspace}",
            })
            continue
        fail.append({
            "kind": "data-unreachable", "id": cid,
            "detail": f"{cid} declares Data: {value!r}, which does not exist on this host",
        })


GLOB_CHARS = "*?["


def glob_expansion(value: str) -> list[str] | None:
    """Matches when the entry is a glob, else None.

    A `Data:` entry a contributor writes as `data/*.json` means "these files".
    `Path.exists()` is false for it because the segment holds a metacharacter,
    which reported a directory full of files as unreachable. A glob is expanded;
    an expansion with no matches is still `data-unreachable`, and the refusal
    names the pattern so the reader can see what was tried.
    """
    if not any(ch in value for ch in GLOB_CHARS):
        return None
    return sorted(glob.glob(os.path.expanduser(value)))


def repo_root() -> Path:
    """The primary checkout, as git lists it.

    Run from a lane worktree, `--show-toplevel` names the worktree; the primary
    checkout is the first entry in `git worktree list --porcelain`, which is the
    one a card must never be handed. Falls back to this file's tree.
    """
    here = Path(__file__).resolve().parent
    try:
        out = subprocess.run(
            ["git", "-C", str(here), "worktree", "list", "--porcelain"],
            capture_output=True, text=True, check=True,
        )
        for line in out.stdout.splitlines():
            if line.startswith("worktree "):
                return Path(line[len("worktree "):].strip()).resolve()
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    try:
        out = subprocess.run(
            ["git", "-C", str(here), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True,
        )
        return Path(out.stdout.strip()).resolve()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return here.parent.resolve()


def audit_needs(card: dict, primary: Path, fail: list[dict], accepted: list[dict]) -> None:
    """`Needs:` — the host data a card declares, resolved before a worker opens it.

    A card that names a need says what it cannot build without. `--board` runs
    on the host, so it asks the host's question: can this machine supply the
    build, from `NOTTHOTT_HOME` or the checkout it is reading? A card whose need
    the host cannot meet is refused here by name (`needs-unavailable`), not
    forty turns into a worker. The workspace half is the dispatcher's job — it
    provisions the build into the workspace before the worker starts, and that
    is why this audit must not accept a workspace's own copy as the answer
    (docs/qa/WORKER-ENV.md).
    """
    cid = card.get("id") or "?"
    body = card.get("body") or ""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import worker_env_gate

    try:
        names = worker_env_gate.parse_needs(body)
    except ValueError as exc:
        fail.append({"kind": "needs-unavailable", "id": cid,
                     "detail": f"{cid}: {exc}"})
        return
    if not names:
        return
    report = worker_env_gate.check(body, workspace_root(card, primary), host=True)
    for row in report["rows"]:
        if row["ok"]:
            accepted.append({"id": cid, "need": row["need"], "kind": "need",
                             "resolved": row["root"], "build": row["build"],
                             "by": row["resolved_by"]})
        else:
            fail.append({
                "kind": "needs-unavailable", "id": cid,
                "detail": f"{cid} declares Needs: {row['need']}, which is unavailable: "
                          f"{row['detail']}",
            })


def assignable_profiles() -> set[str]:
    """The assignees the dispatcher can spawn, borrowed from the board check.

    One definition, two readers: `board_health.py` reports the live board and
    this audit refuses the same name before promotion. The crew seats are Hermes
    profiles now (`fry`, `bender`, `amy`, `dwight`, `bender-seek`), so a seat
    name is exactly what belongs on a card; `teammates` is the retired lane and
    still resolves because historical rows carry it.
    """
    import board_health

    return board_health.profiles_on_disk()


def audit(cards: list[dict], primary: Path | None = None,
          include_inactive: bool = False) -> dict:
    """Audit card rows. Returns {"fail": [...], "warn": [...], "data": [...]}.

    A card row is `{id, title, status, body, workspace_kind, workspace_path}`.
    The only filesystem reads are the existence checks for declared `Data`
    paths; there is no database and no network. `data` lists the declarations
    that resolved, so the report can echo an absolute host path back at the
    worker that has to open it.

    The board audit is about live lanes, so a `done` card is history and is
    skipped. `--card ID` is a read of one body whatever its status — that is
    what the flag documents, and a finished card's `Data` line is exactly what a
    follow-up card is written against — so it passes `include_inactive=True`.
    """
    primary = (primary or repo_root()).resolve()
    fail: list[dict] = []
    warn: list[dict] = []
    accepted: list[dict] = []
    if include_inactive:
        live = list(cards)
    else:
        live = [c for c in cards if (c.get("status") or "") in LIVE_STATUSES]

    # A card assigned to a name no profile answers to is a card the dispatcher
    # skips as a terminal lane. This runs over every open card, not only the
    # live lanes: triage is exempt from the template, not from being
    # dispatchable, and triage is where a name gets typed in. A crew seat is a
    # profile the dispatcher spawns; a name no profile answers to is the finding.
    known = assignable_profiles()
    for card in cards:
        if (card.get("status") or "") in ("done", "archived"):
            continue
        cid = card.get("id") or "?"
        assignee = (card.get("assignee") or "").strip()
        if assignee and assignee not in known:
            fail.append({
                "kind": "unassignable", "id": cid,
                "detail": f"{cid} is assigned to {assignee!r}, which the dispatcher "
                          f"cannot spawn; assign a profile, which is what a crew "
                          f"seat is",
            })

    for card in live:
        cid = card.get("id") or "?"
        # The merge claim is checked before the template: a card that says it
        # merged is making the one claim a red `main` can hide behind, template
        # or no template.
        text = "\n".join(
            part for part in (card.get("body"), card.get("summary")) if part
        )
        claim = MERGE_CLAIM.search(text)
        if claim and not MERGE_EVIDENCE.search(text):
            fail.append({
                "kind": "merge-without-evidence", "id": cid,
                "detail": f"{cid} says {claim.group(0)!r} but quotes no "
                          f"{EVIDENCE_PREFIX} evidence line",
            })
        fields = parse_body(card.get("body") or "")
        lane = (fields.get("Lane") or "").split("|")[0].split()[0].lower() if fields.get("Lane") else ""

        # A worker handed the primary checkout edits the tree the owner reads.
        kind = (card.get("workspace_kind") or "").strip()
        path = (card.get("workspace_path") or "").strip()
        if kind == "dir" and path:
            try:
                resolved = Path(os.path.expanduser(path)).resolve()
            except OSError:
                resolved = None
            if resolved is not None and resolved == primary:
                fail.append({
                    "kind": "primary-checkout", "id": cid,
                    "detail": f"{cid} is given the primary checkout as its workspace",
                })

        absent = missing_fields(fields)
        created = card.get("created_at")
        # No timestamp means a body being promoted now: hold it to the contract.
        strict = created is None or int(created) >= TEMPLATE_CUTOFF
        if absent:
            entry = {
                "kind": "untemplated", "id": cid,
                "detail": f"{cid} is missing {', '.join(absent)}",
            }
            (fail if strict else warn).append(entry)
            continue

        if lane and lane not in LANES:
            fail.append({
                "kind": "bad-lane", "id": cid,
                "detail": f"{cid} declares Lane: {lane}, which is not one of {', '.join(LANES)}",
            })
            continue

        owns = normalize_owns(fields.get("Owns", ""))
        if lane in READ_ONLY_LANES and owns:
            fail.append({
                "kind": "readonly-writes", "id": cid,
                "detail": f"{cid} is a {lane} lane but owns {', '.join(owns)}",
            })
        if lane == "implementation" and not owns:
            fail.append({
                "kind": "unowned-implementation", "id": cid,
                "detail": f"{cid} is an implementation lane with no owned path",
            })

        # The data a card reads but does not own. The line arrived after the
        # template, so its own cutoff decides debt from a failure.
        if "Data" not in fields:
            data_strict = created is None or int(created) >= DATA_CUTOFF
            entry = {"kind": "untemplated", "id": cid,
                     "detail": f"{cid} is missing Data"}
            (fail if data_strict else warn).append(entry)
        else:
            audit_data(card, fields, owns, primary, fail, accepted)
        audit_needs(card, primary, fail, accepted)

    # Shared lanes: compare every live card that declares ownership.
    owned = [
        (c.get("id") or "?",
         comparable_owns(normalize_owns(parse_body(c.get("body") or "").get("Owns", ""))))
        for c in live
    ]
    owned = [(cid, paths) for cid, paths in owned if paths]
    for i in range(len(owned)):
        for j in range(i + 1, len(owned)):
            (a_id, a_paths), (b_id, b_paths) = owned[i], owned[j]
            shared = sorted({
                f"{a} with {b}"
                for a in a_paths for b in b_paths if paths_overlap(a, b)
            })
            if shared:
                fail.append({
                    "kind": "shared-lane", "ids": [a_id, b_id],
                    "detail": f"{a_id} and {b_id} both own {shared[0]}",
                })

    return {"fail": fail, "warn": warn, "data": accepted}


def card_row_from_file(path: Path) -> dict:
    return {
        "id": path.stem, "title": path.stem, "status": "ready",
        "body": path.read_text(encoding="utf-8"),
        "workspace_kind": "", "workspace_path": "", "created_at": None,
    }


def card_row_by_id(task_id: str) -> list[dict]:
    """One card by id, whatever its status — the pre-promotion read.

    Specifying a triage card moves it to `todo`; this is the check to run on the
    body that is about to make that trip.
    """
    db = os.environ.get("HERMES_KANBAN_DB") or str(board_path())
    if not Path(db).exists():
        raise SystemExit(f"no board at {db}; set HERMES_KANBAN_DB")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT id, title, status, body, workspace_kind, workspace_path, created_at, "
            "assignee, "
            "(SELECT summary FROM task_runs WHERE task_id = tasks.id "
            " ORDER BY id DESC LIMIT 1) AS summary "
            "FROM tasks WHERE id = ?", (task_id,),
        ).fetchall()
    finally:
        con.close()
    if not rows:
        raise SystemExit(f"no card {task_id} on {db}")
    return [dict(row) for row in rows]


DEFAULT_BOARD = Path.home() / ".hermes" / "kanban" / "boards" / "notthott" / "kanban.db"


def board_path() -> Path:
    """The board database: $HERMES_KANBAN_DB, else the notthott board.

    `~/.hermes/kanban.db` is a different and usually empty board. Reading it as
    the live board made `--board` print PASS on zero rows, which is worse than
    failing, so it is not a fallback here.
    """
    env = os.environ.get("HERMES_KANBAN_DB")
    return Path(env).expanduser() if env else DEFAULT_BOARD


def board_rows() -> list[dict]:
    db = board_path()
    if not Path(db).exists():
        raise SystemExit(f"no board at {db}; set HERMES_KANBAN_DB to the board you mean")
    placeholders = ",".join("?" for _ in LIVE_STATUSES)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT id, title, status, body, workspace_kind, workspace_path, created_at, "
            "assignee, "
            "(SELECT summary FROM task_runs WHERE task_id = tasks.id "
            " ORDER BY id DESC LIMIT 1) AS summary "
            f"FROM tasks WHERE status IN ({placeholders})",
            LIVE_STATUSES,
        ).fetchall()
    finally:
        con.close()
    return [dict(row) for row in rows]


def report(result: dict, source: str) -> int:
    # A declared absolute path is echoed back resolved, so the worker opens the
    # path the audit checked instead of guessing what the card meant.
    for item in result.get("data", []):
        note = f"data {item['id']}: {item['declared']!r} ({item['kind']})"
        if item.get("resolved"):
            note += f" -> {item['resolved']}"
        print(note)
    for item in result["fail"]:
        print(f"FAIL {item['kind']}: {item['detail']}")
    for item in result["warn"]:
        print(f"warn {item['kind']}: {item['detail']}")
    if not result["fail"] and not result["warn"]:
        print(f"PASS — every live card on {source} follows the lane contract")
    elif not result["fail"]:
        print(f"PASS with {len(result['warn'])} untemplated card(s) — no lane collision")
    else:
        print(f"FAIL — {len(result['fail'])} contract failure(s)")
    return 1 if result["fail"] else 0


GOOD = """Lane: implementation
Base: origin/main @ 01c525e
Owns: wow-site/view.py, testing/fixtures/chat-intent-corpus/
Data: -
Existing capability: wow-site/view.py (the item block) — grepped item, SCHEMAS, CAPABILITIES
Gates: python3 testing/site_gates.py, python3 testing/capability_gate.py
Evidence: the rendered /item/868 page and site_gates output
"""

CLEAN_SECOND = """Lane: docs
Base: origin/main @ 01c525e
Owns: CONTRIBUTING.md
Data: -
Existing capability: none — grepped worker, lane, worktree
Gates: python3 testing/docs_gate.py
Evidence: the section in CONTRIBUTING.md
"""


def self_test() -> int:
    """Canaries: each check must fire on a planted violation, and a clean pair
    must produce nothing. A check that stops firing fails here before it stops
    protecting a tree."""
    primary = Path("/srv/primary")  # synthetic: never resolved against the host
    clean = [
        {"id": "t_clean1", "status": "running", "body": GOOD,
         "workspace_kind": "dir", "workspace_path": str(primary / ".worktrees" / "t_clean1")},
        {"id": "t_clean2", "status": "ready", "body": CLEAN_SECOND,
         "workspace_kind": "dir", "workspace_path": str(primary / ".worktrees" / "t_clean2")},
    ]
    result = audit(clean, primary=primary)
    assert result["fail"] == [], f"clean pair reported failures: {result['fail']}"
    assert result["warn"] == [], f"clean pair reported warnings: {result['warn']}"

    cases = []

    at_root = [{"id": "t_root", "status": "running", "body": GOOD,
                "workspace_kind": "dir", "workspace_path": str(primary)}]
    cases.append(("primary-checkout", at_root,
                  lambda r: any(f["kind"] == "primary-checkout" for f in r["fail"])))

    shared = [
        {"id": "t_a", "status": "running", "body": GOOD,
         "workspace_kind": "dir", "workspace_path": "/elsewhere/a"},
        {"id": "t_b", "status": "ready",
         "body": GOOD.replace("wow-site/view.py", "wow-site/view.py"),
         "workspace_kind": "dir", "workspace_path": "/elsewhere/b"},
    ]
    cases.append(("shared-lane", shared,
                  lambda r: any(f["kind"] == "shared-lane" for f in r["fail"])))

    nested = [
        {"id": "t_c", "status": "running", "body": GOOD,
         "workspace_kind": "dir", "workspace_path": "/elsewhere/c"},
        {"id": "t_d", "status": "ready",
         "body": GOOD.replace("wow-site/view.py", "wow-site/"),
         "workspace_kind": "dir", "workspace_path": "/elsewhere/d"},
    ]
    cases.append(("shared-lane via prefix", nested,
                  lambda r: any(f["kind"] == "shared-lane" for f in r["fail"])))

    def with_owns(body: str, owns: str) -> str:
        return body.replace("Owns: wow-site/view.py, testing/fixtures/chat-intent-corpus/",
                            f"Owns: {owns}")

    # The append-only ledger is shared by design: two live cards both declaring
    # it are not colliding, they are both doing what CONTRIBUTING.md requires.
    ledger_pair = [
        {"id": "t_led1", "status": "running",
         "body": with_owns(GOOD, "CHANGELOG.md, wow-site/view.py"),
         "workspace_kind": "scratch", "workspace_path": ""},
        {"id": "t_led2", "status": "ready",
         "body": with_owns(GOOD, "CHANGELOG.md, wow-sync/databases/"),
         "workspace_kind": "scratch", "workspace_path": ""},
    ]
    cases.append(("append-only ledger pair passes", ledger_pair, lambda r: r["fail"] == []))

    # Per path, not per card: the ledger is ignored and the rest still compares.
    ledger_by_prefix = [
        {"id": "t_led3", "status": "running",
         "body": with_owns(GOOD, "CHANGELOG.md, testing/fixtures/chat-intent-corpus/"),
         "workspace_kind": "scratch", "workspace_path": ""},
        {"id": "t_led4", "status": "ready",
         "body": with_owns(GOOD, "wow-site/"),
         "workspace_kind": "scratch", "workspace_path": ""},
    ]
    cases.append(("append-only ledger beside a prefix passes", ledger_by_prefix,
                  lambda r: r["fail"] == []))

    # A different file with the ledger's name is still a collision: the list is
    # exact paths, never basenames.
    ledger_lookalike = [
        {"id": "t_led5", "status": "running",
         "body": with_owns(GOOD, "wow-site/CHANGELOG.md"),
         "workspace_kind": "scratch", "workspace_path": ""},
        {"id": "t_led6", "status": "ready",
         "body": with_owns(GOOD, "wow-site/CHANGELOG.md, wow-sync/databases/"),
         "workspace_kind": "scratch", "workspace_path": ""},
    ]
    cases.append(("lookalike ledger path still collides", ledger_lookalike,
                  lambda r: any(f["kind"] == "shared-lane" for f in r["fail"])))

    # A card older than the contract is debt, not a failure.
    untemplated = [{"id": "t_bare", "status": "ready", "body": "do the thing",
                    "workspace_kind": "scratch", "workspace_path": "",
                    "created_at": TEMPLATE_CUTOFF - 3600}]
    cases.append(("untemplated-legacy warns", untemplated,
                  lambda r: any(w["kind"] == "untemplated" for w in r["warn"])
                  and not any(f["kind"] == "untemplated" for f in r["fail"])))

    fresh = [{"id": "t_new", "status": "ready", "created_at": TEMPLATE_CUTOFF + 60,
              "body": "An idea with no header at all.",
              "workspace_kind": "scratch", "workspace_path": ""}]
    cases.append(("untemplated-new-card fails", fresh,
                  lambda r: any(f["kind"] == "untemplated" for f in r["fail"])))

    readonly = [{"id": "t_ro", "status": "ready",
                 "body": GOOD.replace("Lane: implementation", "Lane: analysis"),
                 "workspace_kind": "scratch", "workspace_path": ""}]
    cases.append(("readonly-writes", readonly,
                  lambda r: any(f["kind"] == "readonly-writes" for f in r["fail"])))

    unowned = [{"id": "t_no", "status": "ready",
                "body": GOOD.replace("Owns: wow-site/view.py, testing/fixtures/chat-intent-corpus/",
                                     "Owns: -"),
                "workspace_kind": "scratch", "workspace_path": ""}]
    cases.append(("unowned-implementation", unowned,
                  lambda r: any(f["kind"] == "unowned-implementation" for f in r["fail"])))

    bad_lane = [{"id": "t_lane", "status": "ready",
                 "body": GOOD.replace("Lane: implementation", "Lane: whatever"),
                 "workspace_kind": "scratch", "workspace_path": ""}]
    cases.append(("bad-lane", bad_lane,
                  lambda r: any(f["kind"] == "bad-lane" for f in r["fail"])))

    # --- Data: reach, not ownership ---------------------------------------
    # The failure this field exists for: a path that is visible from the primary
    # checkout and invisible from the workspace the worker was handed. The
    # fixture is a real tree because the audit answers with the filesystem.
    def with_data(value: str) -> str:
        return GOOD.replace("Data: -", f"Data: {value}")

    def data_card(body: str, workspace: Path) -> dict:
        return {"id": "t_data", "status": "ready", "body": body,
                "workspace_kind": "scratch", "workspace_path": str(workspace),
                "created_at": TEMPLATE_CUTOFF}

    data_cases = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        checkout = root / "primary"
        scratch = root / "scratch"
        elsewhere_value = "wow-leveling/router/polestar/polestar/data/sources/"
        (checkout / elsewhere_value).mkdir(parents=True)
        (scratch / "inside").mkdir(parents=True)
        (scratch / "inside" / "data.csv").write_text("item,buyout\n", encoding="utf-8")
        host_file = root / "live.db"
        host_file.write_bytes(b"SQLite format 3\x00")

        def audited(body: str) -> dict:
            return audit([data_card(body, scratch)], primary=checkout)

        data_cases.append((
            "data '-' reads nothing", audited(GOOD),
            lambda r: r["fail"] == [] and r["data"] == []))
        data_cases.append((
            "data inside the workspace resolves", audited(with_data("inside/data.csv")),
            lambda r: r["fail"] == [] and
            any(item["declared"] == "inside/data.csv" and item["kind"] == "workspace"
                for item in r["data"])))
        data_cases.append((
            "absolute data is accepted and echoed", audited(with_data(str(host_file))),
            lambda r: r["fail"] == [] and
            any(item["declared"] == str(host_file) and item["kind"] == "absolute"
                for item in r["data"])))
        data_cases.append((
            "data-unreachable", audited(with_data("/nonexistent/data.db")),
            lambda r: any(f["kind"] == "data-unreachable" and
                          "/nonexistent/data.db" in f["detail"] for f in r["fail"])))
        # A glob a contributor reads as "these files" is resolved, not refused.
        # `Path.exists()` is false for it because the segment holds a
        # metacharacter, which reported a directory full of files as missing.
        data_cases.append((
            "a glob over real files resolves",
            audited(with_data(str(scratch / "inside" / "*.csv"))),
            lambda r: r["fail"] == [] and
            any(item["kind"] == "absolute-glob" and item.get("matches", 0) >= 1
                and item.get("pattern", "").endswith("*.csv") for item in r["data"])))
        data_cases.append((
            "a glob matching nothing is unreachable, by pattern",
            audited(with_data(str(scratch / "inside" / "*.nope"))),
            lambda r: any(f["kind"] == "data-unreachable" and "*.nope" in f["detail"]
                          for f in r["fail"])))
        # A relative miss that is nowhere is not the primary checkout's path.
        data_cases.append((
            "relative miss is unreachable, not elsewhere",
            audited(with_data("nowhere/data.csv")),
            lambda r: any(f["kind"] == "data-unreachable" and
                          "nowhere/data.csv" in f["detail"] for f in r["fail"])
            and not any(f["kind"] == "data-relative-elsewhere" for f in r["fail"])))
        data_cases.append((
            "data-relative-elsewhere", audited(with_data(elsewhere_value)),
            lambda r: any(f["kind"] == "data-relative-elsewhere" and
                          elsewhere_value in f["detail"] for f in r["fail"])))
        data_cases.append((
            "data-path-is-owned", audited(with_data("wow-site/view.py")),
            lambda r: any(f["kind"] == "data-path-is-owned" and
                          "wow-site/view.py" in f["detail"] for f in r["fail"])))
        # The documented style annotates the value on the same line, and the
        # annotation can carry a comma. Both must read as one path.
        data_cases.append((
            "data annotation is stripped (absolute)",
            audited(with_data(f"{host_file} (absolute, read-only)")),
            lambda r: r["fail"] == [] and
            any(item["declared"] == str(host_file) and item["kind"] == "absolute"
                for item in r["data"])))
        data_cases.append((
            "data annotation is stripped (relative, comma inside)",
            audited(with_data("inside/data.csv (absolute, read-only)")),
            lambda r: r["fail"] == [] and
            any(item["declared"] == "inside/data.csv" for item in r["data"])))
        # And stripping must not turn a miss into a pass: the refusal names the
        # path, not the prose that followed it.
        data_cases.append((
            "annotated miss is still refused by path",
            audited(with_data("/nonexistent/data.db (absolute, read-only)")),
            lambda r: len(r["fail"]) == 1 and
            r["fail"][0]["kind"] == "data-unreachable" and
            "/nonexistent/data.db" in r["fail"][0]["detail"] and
            "(absolute" not in r["fail"][0]["detail"]))

        for name, result, predicate in data_cases:
            if not predicate(result):
                print(f"FAIL canary {name!r}: {json.dumps(result)}")
                return 1
            print(f"ok   canary {name}")

    # A done card is history, not a lane: it must not fail the board audit.
    closed = [{"id": "t_done", "status": "done", "body": "no template at all",
               "workspace_kind": "dir", "workspace_path": str(primary)}]
    cases.append(("closed cards are exempt", closed, lambda r: r["fail"] == [] and r["warn"] == []))

    # `--card ID` is a read of one body whatever its status, so the same card
    # must be audited by that mode. A finished card's `Data` line is exactly
    # what the follow-up card is written against.
    finished = {"id": "t_finished", "status": "done",
                "body": with_data("/nonexistent/finished.db"),
                "workspace_kind": "scratch", "workspace_path": ""}
    if audit([finished], primary=primary)["fail"]:
        print("FAIL canary finished card is exempt from the board audit")
        return 1
    card_mode = audit([finished], primary=primary, include_inactive=True)
    if not any(f["kind"] == "data-unreachable" and "/nonexistent/finished.db" in f["detail"]
               for f in card_mode["fail"]):
        print(f"FAIL canary card mode reads a finished card: {json.dumps(card_mode)}")
        return 1
    print("ok   canary card mode reads a finished card")

    # The documented `Owns:` style annotates each value on the same line, and
    # the annotation may contain a path-looking token (`"-"`, slashes). It is
    # prose: the owned set is the path alone, and two cards that annotate the
    # same path still collide.
    documented_owns = ('wow-site/view.py (its canaries), '
                       'testing/fixtures/    (or "-" for read-only lanes)')
    if normalize_owns(documented_owns) != ["wow-site/view.py", "testing/fixtures"]:
        print(f"FAIL canary owns annotation is stripped: "
              f"{normalize_owns(documented_owns)!r}")
        return 1
    print("ok   canary owns annotation is stripped")

    annotated_pair = [
        {"id": "t_ann1", "status": "running",
         "body": with_owns(GOOD, "wow-site/view.py (its canaries)"),
         "workspace_kind": "scratch", "workspace_path": ""},
        {"id": "t_ann2", "status": "ready",
         "body": with_owns(GOOD, "wow-site/view.py"),
         "workspace_kind": "scratch", "workspace_path": ""},
    ]
    cases.append(("annotated owns still collides", annotated_pair,
                  lambda r: any(f["kind"] == "shared-lane" for f in r["fail"])))

    # Spelling: the carve-out is looked up after normalisation, so a ledger named
    # with `./` or a trailing slash must still be ignored. Without this,
    # `./CHANGELOG.md` on two cards is a `shared-lane` failure over nothing.
    for raw in ("./CHANGELOG.md", "././CHANGELOG.md", "CHANGELOG.md/", "  CHANGELOG.md  "):
        if normalize_owns(raw) != ["CHANGELOG.md"]:
            print(f"FAIL canary ledger spellings: {raw!r} normalised to {normalize_owns(raw)!r}")
            return 1
    dotted_pair = [
        {"id": "t_led7", "status": "running",
         "body": with_owns(GOOD, "./CHANGELOG.md, wow-site/view.py"),
         "workspace_kind": "scratch", "workspace_path": ""},
        {"id": "t_led8", "status": "ready",
         "body": with_owns(GOOD, "./CHANGELOG.md, wow-sync/databases/"),
         "workspace_kind": "scratch", "workspace_path": ""},
    ]
    cases.append(("dotted ledger pair passes", dotted_pair, lambda r: r["fail"] == []))
    print("ok   canary ledger spellings normalise")

    # --- Needs: the host data a card declares ------------------------------
    # A card that names `Needs: client-tables` must resolve it from the host the
    # gate runs on, or be refused by name. The fixture is a host tree shaped like
    # the real one (`wow-sync/…/client-tables/<build>`), holding a build with the
    # four artefacts a reader expects; the planted defect is the same card with
    # an empty host. `NOTTHOTT_HOME` is set for both cases, so the checkout this
    # gate is reading cannot turn the planted gap green.
    with tempfile.TemporaryDirectory() as tmp_needs:
        import worker_env_gate

        need_host = Path(tmp_needs) / "host"
        need_build = need_host / worker_env_gate.CLIENT_TABLES_PATH / "1.60.1.99999"
        (need_build / "avatars").mkdir(parents=True)
        (need_build / "icons").mkdir()
        for artefact in ("client_items.sqlite3", "source.json"):
            (need_build / artefact).write_text("x", encoding="utf-8")
        need_ws = Path(tmp_needs) / "ws"
        need_ws.mkdir()
        need_card = {
            "id": "t_need", "status": "ready",
            "body": GOOD.replace("Data: -", "Data: -\nNeeds: client-tables"),
            "workspace_kind": "scratch", "workspace_path": str(need_ws),
            "created_at": TEMPLATE_CUTOFF,
        }
        need_primary = Path(tmp_needs) / "primary"
        empty_host = Path(tmp_needs) / "empty-host"
        empty_host.mkdir()
        saved_home = os.environ.get("NOTTHOTT_HOME")
        os.environ["NOTTHOTT_HOME"] = str(need_host)
        try:
            met = audit([need_card], primary=need_primary)
            os.environ["NOTTHOTT_HOME"] = str(empty_host)
            unmet = audit([need_card], primary=need_primary)
        finally:
            if saved_home is None:
                os.environ.pop("NOTTHOTT_HOME", None)
            else:
                os.environ["NOTTHOTT_HOME"] = saved_home
        if met["fail"] or not any(item.get("need") == "client-tables" for item in met["data"]):
            print(f"FAIL canary needs met: {json.dumps(met)}")
            return 1
        print("ok   canary needs met resolves from the host tree")
        if not any(f["kind"] == "needs-unavailable" and "client-tables" in f["detail"]
                   for f in unmet["fail"]):
            print(f"FAIL canary needs-unavailable: {json.dumps(unmet)}")
            return 1
        print("ok   canary needs-unavailable fires by name")

    for name, cards, predicate in cases:
        result = audit(cards, primary=primary)
        if not predicate(result):
            print(f"FAIL canary {name!r} did not fire: {json.dumps(result)}")
            return 1
        print(f"ok   canary {name}")

    # Two non-overlapping implementation cards must not be reported as sharing.
    separate = [
        {"id": "t_x", "status": "running", "body": GOOD,
         "workspace_kind": "scratch", "workspace_path": ""},
        {"id": "t_y", "status": "running",
         "body": GOOD.replace("Owns: wow-site/view.py, testing/fixtures/chat-intent-corpus/",
                              "Owns: wow-sync/databases/"),
         "workspace_kind": "scratch", "workspace_path": ""},
    ]
    result = audit(separate, primary=primary)
    if result["fail"]:
        print(f"FAIL canary separate lanes: {json.dumps(result)}")
        return 1
    print("ok   canary separate lanes")

    # A merge claim without the script's evidence line is a claim nobody
    # checked. The line is what a reviewer quotes; the card form is
    # "merged as #N", and prose about a past incident is not a claim.
    def merge_case(summary: str, body: str = GOOD) -> dict:
        return {"id": "t_merge", "status": "review", "body": body,
                "summary": summary, "workspace_kind": "scratch",
                "workspace_path": ""}

    unproven = merge_case("Squash-merged as #170; the pipeline was green.")
    result = audit([unproven], primary=primary)
    if not any(f["kind"] == "merge-without-evidence" for f in result["fail"]):
        print(f"FAIL canary merge claim without evidence: {json.dumps(result)}")
        return 1
    print("ok   canary merge claim without evidence")

    evidence = ("Squash-merged as #170. merge_pr: pr=#170 head=" + "a" * 9 +
                " merge=" + "b" * 9 +
                " checks=pipeline:SUCCESS,portability (static):SUCCESS")
    result = audit([merge_case(evidence)], primary=primary)
    if any(f["kind"] == "merge-without-evidence" for f in result["fail"]):
        print(f"FAIL canary merge claim with evidence still fired: {json.dumps(result)}")
        return 1
    print("ok   canary merge claim with evidence")

    in_body = merge_case("", body=GOOD + "\nMerged as #171 after the run.\n")
    result = audit([in_body], primary=primary)
    if not any(f["kind"] == "merge-without-evidence" for f in result["fail"]):
        print(f"FAIL canary merge claim in a body: {json.dumps(result)}")
        return 1
    print("ok   canary merge claim in a body")

    # A name no profile answers to is a card nobody picks up. The planted name is
    # deliberately not a crew seat: every seat is a profile now, so planting one
    # would prove nothing.
    named = merge_case("", body=GOOD)
    named["assignee"] = "not-a-profile"
    result = audit([named], primary=primary)
    if not any(f["kind"] == "unassignable" for f in result["fail"]):
        print(f"FAIL canary unknown assignee on the board: {json.dumps(result)}")
        return 1
    print("ok   canary unknown assignee on the board")

    # The teammate plugin is uninstalled and the seats are profiles: `teammates`
    # is no longer a lane anything can spawn, so a card left on it is stuck.
    lane = merge_case("", body=GOOD)
    lane["assignee"] = "teammates"
    result = audit([lane], primary=primary)
    if not any(f["kind"] == "unassignable" for f in result["fail"]):
        print(f"FAIL canary retired lane is refused: {json.dumps(result)}")
        return 1
    print("ok   canary retired teammates lane is refused")

    triaged = merge_case("", body=GOOD)
    triaged["assignee"] = "not-a-profile"
    triaged["status"] = "triage"
    result = audit([triaged], primary=primary)
    if not any(f["kind"] == "unassignable" for f in result["fail"]):
        print(f"FAIL canary triage unknown assignee on the board: {json.dumps(result)}")
        return 1
    print("ok   canary triage unknown assignee on the board")

    seat = merge_case("", body=GOOD)
    seat["assignee"] = "bender"
    result = audit([seat], primary=primary)
    if any(f["kind"] == "unassignable" for f in result["fail"]):
        print(f"FAIL canary crew seat is a profile: {json.dumps(result)}")
        return 1
    print("ok   canary crew seat is a profile")

    history = merge_case("The #161 head was merged with a failing check, "
                         "which is why the rule exists.")
    result = audit([history], primary=primary)
    if any(f["kind"] == "merge-without-evidence" for f in result["fail"]):
        print(f"FAIL canary merge history falsely flagged: {json.dumps(result)}")
        return 1
    print("ok   canary merge history is not a claim")

    # Board reads: the default must be the notthott board, and an empty or
    # wrong board must refuse instead of printing PASS on zero rows.

    def _write_board(path: Path, cards: list[dict]) -> None:
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, body TEXT, "
                    "status TEXT, workspace_kind TEXT, workspace_path TEXT, created_at INTEGER, "
                    "assignee TEXT)")
        con.execute("CREATE TABLE task_runs (id INTEGER PRIMARY KEY, task_id TEXT, summary TEXT)")
        for c in cards:
            con.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)",
                        (c["id"], c["title"], c["body"], c["status"],
                         c.get("workspace_kind", ""), c.get("workspace_path", ""),
                         c.get("created_at", 0), c.get("assignee", "default")))
            con.execute("INSERT INTO task_runs (task_id, summary) VALUES (?,?)",
                        (c["id"], c.get("summary", "")))
        con.commit()
        con.close()

    saved = os.environ.get("HERMES_KANBAN_DB")
    try:
        if saved is not None:
            os.environ.pop("HERMES_KANBAN_DB", None)
        if board_path() != DEFAULT_BOARD:
            print("FAIL canary default board is not the notthott board")
            return 1
        print("ok   canary default board is the notthott board")

        with tempfile.TemporaryDirectory() as td:
            empty = Path(td) / "empty.db"
            _write_board(empty, [])
            os.environ["HERMES_KANBAN_DB"] = str(empty)
            if board_rows() != []:
                print("FAIL canary empty board returned rows")
                return 1
            if main(["--board"]) != 2:
                print("FAIL canary empty board exited 0 (vacuous PASS), want 2")
                return 1
            print("ok   canary empty board refuses instead of passing")

            clean = Path(td) / "clean.db"
            _write_board(clean, [{"id": "t_clean", "title": "t", "status": "ready",
                                 "body": GOOD, "workspace_kind": "dir",
                                 "workspace_path": str(primary / ".worktrees" / "t_clean"),
                                 "created_at": TEMPLATE_CUTOFF + 60}])
            os.environ["HERMES_KANBAN_DB"] = str(clean)
            if main(["--board"]) != 0:
                print("FAIL canary clean board did not exit 0")
                return 1
            print("ok   canary clean board passes")

            bad = Path(td) / "bad.db"
            _write_board(bad, [{"id": "t_bad", "title": "t", "status": "todo",
                                "body": "no header here", "workspace_kind": "",
                                "workspace_path": "",
                                "created_at": TEMPLATE_CUTOFF + 60}])
            os.environ["HERMES_KANBAN_DB"] = str(bad)
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                bad_rc = main(["--board"])
            if bad_rc != 1:
                print("FAIL canary untemplated board did not exit 1")
                return 1
            print("ok   canary untemplated board fails")
    finally:
        if saved is None:
            os.environ.pop("HERMES_KANBAN_DB", None)
        else:
            os.environ["HERMES_KANBAN_DB"] = saved

    print(f"PASS — {len(cases) + len(data_cases) + 14} canaries")
    return 0


def main(argv: list[str]) -> int:
    if "--self-test" in argv:
        return self_test()
    if "--board" in argv:
        try:
            rows = board_rows()
        except SystemExit as exc:
            print(f"refusing: {exc}")
            return 2
        if not rows:
            print(f"refusing: no live cards on {board_path()} — an empty or wrong "
                  f"board is not a clean board")
            return 2
        return report(audit(rows), "the live board")
    if "--card" in argv:
        idx = argv.index("--card")
        if idx + 1 >= len(argv):
            print("--card needs a task id")
            return 2
        task_id = argv[idx + 1]
        return report(audit(card_row_by_id(task_id), include_inactive=True),
                      f"card {task_id}")
    paths = [a for a in argv[1:] if not a.startswith("-")]
    if not paths:
        print(__doc__)
        return 2
    worst = 0
    for name in paths:
        worst |= report(audit([card_row_from_file(Path(name))]), name)
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv))
