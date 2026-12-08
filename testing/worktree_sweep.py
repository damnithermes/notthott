#!/usr/bin/env python3
"""worktree_sweep.py — classify linked worktrees, keep what matters, free the rest.

Why this exists: 135 linked worktrees on one host, ~1.6 GB of checkouts, and a
naive "is it merged?" test that called 98 of them unmerged and kept all of them
forever. A sweep is only useful if it can tell four things apart:

    a worktree whose work is upstream            -> removable
    a worktree whose work only LOOKS upstream    -> must survive
    a worktree a live worker is still using      -> must survive
    a worktree holding data nobody else has      -> must survive

The ways "looks upstream" lies, each of which the owner's adjudicator named and
this file handles explicitly:

1. `git cherry` compares non-merge patch-ids, so a commit that was merged and
   later **reverted** on main prints no `+` and looks applied. A revert means the
   work is wanted again; the tree is kept and named `suspect-reverted`.
2. Squash and rebase change patch identity, so a branch merged by `testing/land.py`
   holds no upstream patch-id at all and looks unmerged. The net-change test
   (`git diff --quiet origin/main...HEAD`) is what settles that: no net difference
   from the merge base means the content is already there, however the commits got
   there.
3. `git status --porcelain` ignores ignored files, and ignored files are exactly
   what a worker leaves behind (build output, extracted pages, local data). A
   worktree with ignored content is `dirty` for this purpose, because removing it
   deletes data nobody else has. `merged-dirty` is the same fact on a tree whose
   patches are upstream: the work is safe, the data is not, so it stays.
4. Counting commits (`git rev-list --count origin/main..HEAD`) reports the fork
   distance, not the unlanded work: one stale tree reports 161 commits while
   every patch it holds is already on main. Patch identity is the test; the count
   is not.

Kanban card status decides the two merged classes. A merged tree whose card is
`done`/`archived` is `merged-closed`; a merged tree with no card id anywhere in
its path is `merged-orphan` — the leak the board never cleaned up. Both are
removable. A merged tree whose card is still open is `live`. If the board
database is missing or unreadable, every card-bearing tree is `live` and
`--apply` refuses: without card status, "closed" is a guess.

Nothing is ever removed with `--force`, and every branch about to be deleted has
its tip archived first under `refs/archive/<date>/<branch>` — a ref costs nothing
and a deleted branch costs a `git fsck` hunt. A worktree is removed first, its
branch second; a failed worktree removal never reaches the branch.

    python3 testing/worktree_sweep.py --dry-run        # classify, print, change nothing
    python3 testing/worktree_sweep.py --dry-run --json # the same plan as a document
    python3 testing/worktree_sweep.py --apply          # remove the safe classes
    python3 testing/worktree_sweep.py --self-test      # eight planted cases + the removal path
    python3 testing/worktree_sweep.py --replay testing/fixtures/worktree-sweep/replay.json
    python3 testing/worktree_sweep.py --check-bindings  # the board read moves the answer
    python3 testing/worktree_sweep.py --header          # provenance of this run

Exit 0 when the run completed (whatever it found), 1 when a removal failed,
2 on usage or a refused run.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

# Ordered least-destructive first: a reader sees what is kept before what goes.
CLASSES = (
    "live",
    "checked-out-elsewhere",
    "merged-dirty",
    "dirty",
    "suspect-reverted",
    "unmerged-work",
    "merged-closed",
    "merged-orphan",
    "detached-scratch",
    "detached-lost",
)
REMOVABLE = {"merged-closed", "merged-orphan", "detached-scratch"}
CLOSED_STATUSES = {"done", "archived"}


def git(path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(path), *args],
                          capture_output=True, text=True)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _content_checked_at(paths, fallback: str) -> str:
    """Newest mtime among paths that exist, UTC; else the run's own stamp."""
    newest = 0.0
    for path in paths:
        try:
            newest = max(newest, Path(path).stat().st_mtime)
        except OSError:
            continue
    if not newest:
        return fallback
    return datetime.fromtimestamp(newest, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def worktrees(repo: Path) -> list[dict]:
    out = git(repo, "worktree", "list", "--porcelain").stdout
    items, current = [], {}
    for line in out.splitlines():
        if line.startswith("worktree "):
            current = {"path": line.split(" ", 1)[1]}
        elif line.startswith("branch "):
            current["branch"] = line.split(" ", 1)[1].replace("refs/heads/", "")
        elif line == "detached":
            current["detached"] = True
        elif line == "":
            if current:
                items.append(current)
                current = {}
    if current:
        items.append(current)
    return items


def card_statuses(board_db: Path) -> dict[str, str] | None:
    """Every card's status, or None when the board cannot be read.

    None is not "no cards": a missing board means card ownership is unknown, and
    an unknown owner must never be swept.
    """
    if not board_db.is_file():
        return None
    try:
        with sqlite3.connect(f"file:{board_db}?mode=ro", uri=True) as conn:
            rows = conn.execute("select id, status from tasks").fetchall()
    except sqlite3.Error:
        return None
    return dict(rows)


def owning_card(path: Path) -> str | None:
    """The card a worktree belongs to, by any path segment — scratch roots name
    the card, and a worker's `before/`, `parent/`, `verify/` tree sits inside it."""
    for part in path.parts:
        match = re.fullmatch(r"(t_[0-9a-f]{8})", part)
        if match:
            return match.group(1)
    return None


def dirt(path: Path) -> tuple[bool, int, int]:
    """Tracked changes and ignored content, counted separately.

    Ignored content counts as dirty: a removed worktree takes ignored files with
    it, and that is where a worker's build output and extracted data live.
    """
    tracked = (git(path, "status", "--porcelain").stdout or "").strip()
    ignored = (git(path, "status", "--porcelain", "--ignored=matching").stdout or "").strip()
    return (bool(tracked) or bool(ignored), len(tracked.splitlines()),
            len(ignored.splitlines()))


def patches_not_upstream(path: Path, main: str) -> int:
    out = git(path, "cherry", main, "HEAD").stdout or ""
    return sum(1 for line in out.splitlines() if line.startswith("+"))


def merge_base(path: Path, main: str) -> str | None:
    """The common ancestor, or None. Post-snapshot the public main is one root
    commit, so a branch cut from the old history has no base here at all —
    patch-id cannot certify it either way and the tree is kept."""
    out = git(path, "merge-base", main, "HEAD")
    if out.returncode != 0:
        return None
    return (out.stdout or "").strip() or None


def content_landed(path: Path, main: str, base: str) -> bool:
    """True when every path this branch changed already holds the branch's bytes
    on main. This is the squash/rebase test: patch-ids change under squash, but
    the content of the files the branch touched is what landed.

    Compared two-dot (`main` vs `HEAD`, restricted to those paths) on purpose:
    `git diff main...HEAD` is merge-base..HEAD, which is the branch's own change
    and is never empty, so it cannot answer this question at all.
    """
    files = (git(path, "diff", "--name-only", f"{base}...HEAD").stdout or "").split()
    if not files:
        return True
    return git(path, "diff", "--quiet", main, "HEAD", "--", *files).returncode == 0


def reverted_upstream(path: Path, main: str, base: str) -> bool:
    """A revert touching this branch's files means the work may be wanted again."""
    files = (git(path, "diff", "--name-only", f"{base}...HEAD").stdout or "").split()
    if not files:
        return False
    log = git(path, "log", "--oneline", "--grep", "^Revert", f"{base}..{main}",
              "--", *files[:20]).stdout or ""
    return bool(log.strip())


def managed_roots(primary: Path, board_db: Path) -> list[Path]:
    """Where this tool is allowed to delete. A clean, merged checkout outside
    these roots may be somebody's manual workspace, so it is reported and kept;
    the adjudicator named that condition explicitly."""
    return [primary / ".worktrees", board_db.parent / "workspaces",
            Path.home() / ".hermes" / "cache" / "scratch"]


def is_managed(path: Path, roots: list[Path]) -> bool:
    resolved = path.resolve()
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
            return True
        except ValueError:
            continue
    return False


def in_use(path: Path) -> bool:
    """True when a live process has its working directory inside the tree."""
    target = str(path.resolve())
    proc = Path("/proc")
    if not proc.is_dir():
        return False
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cwd = os.readlink(entry / "cwd")
        except OSError:
            continue
        if cwd == target or cwd.startswith(target + os.sep):
            return True
    return False


def checkout_bytes(path: Path) -> int:
    """Bytes of the checkout itself. `.git` is skipped: a linked worktree's gitdir
    points into the shared store, so counting it charges one tree for the whole
    repository and makes every total meaningless."""
    total = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [name for name in dirs if name != ".git"]
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def classify(primary: Path, item: dict, main: str, cards: dict[str, str] | None,
             checkout_of: dict[str, str]) -> tuple[str, dict]:
    path = Path(item["path"])
    detail: dict = {"card": None, "card_status": None, "ahead": None,
                    "tracked_changes": 0, "ignored_changes": 0,
                    "tip": None, "tip_unix": None}
    if path.resolve() == primary.resolve():
        return "live", {**detail, "why": "the primary checkout"}

    card = owning_card(path)
    detail["card"] = card
    status = (cards.get(card) if card else None) if cards is not None else None
    detail["card_status"] = status
    if card:
        if cards is None:
            return "live", {**detail, "why": f"card {card}: board unavailable, ownership unknown"}
        if status is None:
            return "live", {**detail, "why": f"card {card} is not on the board"}
        if status not in CLOSED_STATUSES:
            return "live", {**detail, "why": f"card {card} is {status}"}

    branch = item.get("branch")
    if branch and checkout_of.get(branch, str(path)) != str(path):
        return "checked-out-elsewhere", {**detail,
                                         "why": f"{branch} is checked out at {checkout_of[branch]}"}

    tip = (git(path, "rev-parse", "HEAD").stdout or "").strip() or None
    detail["tip"] = tip
    if tip:
        stamp = (git(path, "log", "-1", "--format=%ct", "HEAD").stdout or "").strip()
        if stamp.isdigit():
            detail["tip_unix"] = int(stamp)

    is_dirty, tracked, ignored = dirt(path)
    detail["tracked_changes"], detail["ignored_changes"] = tracked, ignored

    if item.get("detached"):
        if is_dirty:
            return "dirty", {**detail, "why": "detached with uncommitted or ignored content"}
        reachable = git(path, "merge-base", "--is-ancestor", "HEAD", main).returncode == 0
        return (("detached-scratch" if reachable else "detached-lost"),
                {**detail, "why": "detached " + ("at a commit on main" if reachable else "off main")})

    ahead = patches_not_upstream(path, main)
    detail["ahead"] = ahead
    base = merge_base(path, main)
    detail["base"] = base
    # A revert on main touching this branch's files outranks "merged": the
    # patch-id still matches, but the owner asked for the work back.
    if base and reverted_upstream(path, main, base):
        return "suspect-reverted", {**detail,
                                    "why": f"{ahead} patch(es) not upstream and a Revert on main touches the same files"}
    merged = ahead == 0 or (base is not None and content_landed(path, main, base))
    if merged:
        why = (f"every patch is upstream ({branch})" if ahead == 0
               else f"squashed or rebased: the files {branch} changed already hold its bytes on main")
        if is_dirty:
            return "merged-dirty", {**detail,
                                    "why": "patches upstream, uncommitted or ignored content kept"}
        if card:
            return "merged-closed", {**detail, "why": f"{why}; card {card} is {status}"}
        return "merged-orphan", {**detail, "why": f"{why}; no card owns {path}"}
    if is_dirty:
        return "dirty", {**detail, "why": f"{ahead} patch(es) not upstream and uncommitted content"}
    if base is None:
        return "unmerged-work", {**detail,
                                 "why": "no common ancestor with origin/main (single-root snapshot); kept for triage"}
    return "unmerged-work", {**detail, "why": f"{ahead} patch(es) not upstream"}


def plan(repo: Path, board_db: Path, min_idle: int = 3600) -> tuple[list[dict], dict[str, str] | None]:
    cards = card_statuses(board_db)
    items = worktrees(repo)
    # `git worktree list --porcelain` names the primary checkout first. It is the
    # one holding the shared object store, and it is never a sweep candidate even
    # when the sweep is launched from a linked worktree.
    primary = Path(items[0]["path"]) if items else repo
    checkout_of: dict[str, str] = {}
    for item in items:
        if item.get("branch"):
            checkout_of.setdefault(item["branch"], item["path"])

    rows = []
    roots = managed_roots(primary, board_db)
    for item in items:
        try:
            kind, detail = classify(primary, item, "origin/main", cards, checkout_of)
        except Exception as exc:  # a tree we cannot read is kept, and named
            kind, detail = "dirty", {"why": f"classification failed: {exc}"}
        path = Path(item["path"])
        removal, note = "keep", ""
        if kind in REMOVABLE:
            removal = "remove"
            if not is_managed(path, roots):
                removal, note = "keep: unmanaged path", " (unmanaged path: reported, not removed)"
            elif kind in {"merged-orphan", "detached-scratch"}:
                tip = detail.get("tip_unix")
                if tip is None or time.time() - tip < min_idle:
                    removal, note = "keep: recent", " (tip younger than the idle gate)"
                elif in_use(path):
                    removal, note = "keep: in use", " (a live process has its cwd inside)"
        rows.append({"path": item["path"], "branch": item.get("branch"),
                     "class": kind, "mb": round(checkout_bytes(path) / 1e6, 1),
                     "primary": path.resolve() == primary.resolve(),
                     "removal": removal,
                     **{key: detail.get(key) for key in
                        ("why", "card", "card_status", "ahead", "tip", "tip_unix",
                         "tracked_changes", "ignored_changes", "base")},
                     "why": str(detail.get("why", "")) + note})
    order = {name: index for index, name in enumerate(CLASSES)}
    rows.sort(key=lambda row: (order.get(row["class"], 99), -row["mb"], row["path"]))
    return rows, cards


def summary(rows: list[dict]) -> list[dict]:
    out = []
    for name in CLASSES:
        group = [row for row in rows if row["class"] == name and not row.get("primary")]
        if group:
            out.append({"class": name, "count": len(group),
                        "mb": round(sum(row["mb"] for row in group), 1)})
    return out


def sweep(repo: Path, apply: bool, board_db: Path, as_json: bool = False,
          min_idle: int = 3600) -> int:
    git(repo, "fetch", "-q", "origin", "main")
    rows, cards = plan(repo, board_db, min_idle)
    linked = [row for row in rows if not row.get("primary")]
    primary = [row for row in rows if row.get("primary")]
    removable = [row for row in rows if row["removal"] == "remove"]
    guarded = [row for row in rows if row["class"] in REMOVABLE and row["removal"] != "remove"]
    generated_at = _utc_now()
    document = {
        "header": {
            "tool": "testing/worktree_sweep.py",
            "source": "git worktree list --porcelain; kanban board status by card id",
            "build": (git(repo, "rev-parse", "--short", "HEAD").stdout or "").strip() or "no-git",
            "repo": str(repo.resolve()),
            "main": (git(repo, "rev-parse", "origin/main").stdout or "").strip(),
            "board": str(board_db),
            "board_readable": cards is not None,
            "generated_at": generated_at,
            "content_checked_at": _content_checked_at(
                [repo / "testing" / "worktree_sweep.py",
                 Path(__file__).resolve()], generated_at),
            "classes": list(CLASSES),
            "removable": sorted(REMOVABLE),
            "primary": primary[0]["path"] if primary else None,
            "primary_mb": primary[0]["mb"] if primary else 0.0,
        },
        "totals": {"worktrees": len(rows),
                   "linked": len(linked),
                   "mb": round(sum(row["mb"] for row in linked), 1),
                   "removable": len(removable),
                   "removable_mb": round(sum(row["mb"] for row in removable), 1),
                   "guarded": len(guarded)},
        "by_class": summary(rows),
        "rows": rows,
    }

    if apply and cards is None:
        print(f"REFUSED: board database {board_db} is not readable; card ownership is "
              "unknown, so no tree can be proven closed.", file=sys.stderr)
        return 2

    if as_json and not apply:
        print(json.dumps(document, indent=2))
        return 0

    for group in document["by_class"]:
        print(f"{group['class']:<22} {group['count']:>3}  {group['mb']:>8.1f} MB")
    print(f"\n{len(linked)} linked worktrees, {document['totals']['mb']:.1f} MB of checkouts "
          f"(primary {document['header']['primary_mb']:.1f} MB not counted); "
          f"removable {len(removable)} ({document['totals']['removable_mb']:.1f} MB)")

    if not apply:
        for row in removable[:20]:
            print(f"  would remove {row['path']} ({row['class']}, {row['mb']} MB)")
        if len(removable) > 20:
            print(f"  ... and {len(removable) - 20} more")
        for row in guarded:
            print(f"  guarded {row['path']} ({row['class']}, {row['mb']} MB): {row['removal']}")
        return 0

    stamp = date.today().isoformat()
    removed, failures = [], []
    for row in removable:
        path = Path(row["path"])
        branch = row["branch"]
        if branch:
            tip = (git(path, "rev-parse", "HEAD").stdout or "").strip()
            if tip:
                # Collision-proof and never overwritten: the ref names the tip.
                git(repo, "update-ref", f"refs/archive/{stamp}/{branch}-{tip[:7]}", tip, "")
        result = git(repo, "worktree", "remove", str(path))  # never --force
        if result.returncode != 0:
            failures.append((row["path"], (result.stderr or "").strip()[:160]))
            continue
        if branch:
            deleted = git(repo, "branch", "-D", branch)
            if deleted.returncode != 0:
                failures.append((row["path"], "worktree removed, branch kept: "
                                              f"{(deleted.stderr or '').strip()[:120]}"))
                continue
        removed.append(row)
        if not as_json:
            print(f"  removed {row['path']} ({row['class']}, {row['mb']} MB)")
    print(f"\nremoved {len(removed)} worktree(s), {sum(row['mb'] for row in removed):.1f} MB")
    for path, why in failures:
        print(f"  FAILED {path}: {why}")
    return 1 if failures else 0


PLANTED = ("merged-closed", "merged-orphan", "unmerged-work", "merged-dirty",
           "dirty", "liveone", "detached", "manual-orphan")

BINDINGS = {
    "reads": [
        {"name": "repo", "kind": "source", "varies": False,
         "note": "git worktree list --porcelain; the tree set is the input"},
        {"name": "origin/main", "kind": "source", "varies": False,
         "note": "the fetched comparison point; classification is against it"},
        {"name": "board.cards", "kind": "request", "varies": True,
         "note": "card status decides live vs merged-closed; the bindings audit flips it"},
    ],
    "writes": ["path", "branch", "class", "mb", "removal", "why", "card",
               "card_status", "ahead", "base", "tip", "tip_unix",
               "tracked_changes", "ignored_changes"],
}


def planted(root: Path, card_status: str = "done") -> dict:
    """One real repository with the eight cases the rule has to tell apart.

    `card_status` is the request value the bindings audit moves: the same merged
    tree is `merged-closed` when its card is done and `live` when it is running.
    """
    base = root / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(base)], check=True)
    work = root / "work"
    subprocess.run(["git", "clone", "-q", str(base), str(work)],
                   capture_output=True, check=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
        subprocess.run(["git", "-C", str(work), "config", key, value], check=True)
    (work / "a.txt").write_text("one\n")
    (work / ".gitignore").write_text("*.log\n")
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-qm", "root"], check=True)
    subprocess.run(["git", "-C", str(work), "push", "-q", "origin", "HEAD:main"], check=True)
    subprocess.run(["git", "-C", str(work), "fetch", "-q", "origin"], check=True)

    def tree(name: str, mutate=None, card: str | None = None) -> Path:
        parent = work / ".worktrees" / card if card else work / ".worktrees"
        parent.mkdir(parents=True, exist_ok=True)
        target = parent / name
        subprocess.run(["git", "-C", str(work), "worktree", "add", "-q",
                        "-b", name, str(target), "origin/main"], check=True)
        if mutate:
            mutate(target)
            subprocess.run(["git", "-C", str(target), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(target), "commit", "-qm", name], check=True)
        return target

    paths = {}
    paths["merged-closed"] = tree("merged-closed", card="t_aaaaaaaa")
    paths["merged-orphan"] = tree("merged-orphan")
    paths["unmerged-work"] = tree("unmerged-work", lambda p: (p / "b.txt").write_text("x\n"))
    paths["merged-dirty"] = tree("merged-dirty")
    (paths["merged-dirty"] / "build.log").write_text("noise\n")   # ignored, not tracked
    paths["dirty"] = tree("dirty", lambda p: (p / "c.txt").write_text("y\n"))
    (paths["dirty"] / "c.txt").write_text("edited\n")              # tracked change, kept
    paths["liveone"] = tree("liveone", card="t_deadbeef")
    # A clean, merged checkout outside every managed root: reported, kept.
    manual_dir = tempfile.mkdtemp(prefix="worktree-manual-", dir="/tmp")
    paths["manual-orphan"] = Path(manual_dir) / "manual-orphan"
    subprocess.run(["git", "-C", str(work), "worktree", "add", "-q", "-b",
                    "manual-orphan", str(paths["manual-orphan"]), "origin/main"], check=True)
    paths["detached"] = work / ".worktrees" / "detached"
    subprocess.run(["git", "-C", str(work), "worktree", "add", "-q", "--detach",
                    str(paths["detached"]), "origin/main"], check=True)

    db = root / "board.db"
    with sqlite3.connect(db) as conn:
        conn.execute("create table tasks (id text, status text)")
        conn.execute("insert into tasks values ('t_aaaaaaaa', ?)", (card_status,))
        conn.execute("insert into tasks values ('t_deadbeef','running')")
    return {"work": work, "db": db, "manual": manual_dir, "paths": paths}


def plan_map(work: Path, db: Path, min_idle: int = 0) -> dict:
    """`{basename: {class, removal, card}}` for the planted cases only."""
    rows, _ = plan(work, db, min_idle)
    return {Path(row["path"]).name: {"class": row["class"],
                                     "removal": row["removal"],
                                     "card": row["card"]}
            for row in rows if Path(row["path"]).name in PLANTED}


def self_test() -> int:
    """Eight planted cases in a real repository, and the removal path is run.

    Three of them are the card's canaries: a tree holding a unique patch must
    survive, a tree checked out elsewhere must survive, and a merged tree owned
    by a closed card must go. The other five guard the classes that look
    removable and are not.
    """
    failures = 0

    def expect(name: str, got: str | None, want: str):
        nonlocal failures
        if got != want:
            print(f"SELFTEST FAIL: {name} classified {got!r}, expected {want!r}")
            failures += 1

    with tempfile.TemporaryDirectory(prefix="worktree-sweep-") as tmp:
        p = planted(Path(tmp))
        work, db, manual_dir = p["work"], p["db"], p["manual"]
        items = worktrees(work)
        checkout_of = {i["branch"]: i["path"] for i in items if i.get("branch")}
        cards = card_statuses(db)
        got = {}
        for item in items:
            name = Path(item["path"]).name
            if name in PLANTED:
                got[name] = classify(work, item, "origin/main", cards, checkout_of)[0]
        # A branch checked out in the primary cannot belong to a second tree.
        primary_branch = next(name for name, path in checkout_of.items()
                              if Path(path).resolve() == work.resolve())
        elsewhere = {"path": str(p["paths"]["unmerged-work"]), "branch": primary_branch}
        expect("checked-out-elsewhere",
               classify(work, elsewhere, "origin/main", cards, checkout_of)[0],
               "checked-out-elsewhere")
        expect("merged-closed", got.get("merged-closed"), "merged-closed")
        expect("merged-orphan", got.get("merged-orphan"), "merged-orphan")
        expect("detached", got.get("detached"), "detached-scratch")
        expect("manual-orphan", got.get("manual-orphan"), "merged-orphan")
        expect("unmerged-work", got.get("unmerged-work"), "unmerged-work")
        expect("merged-dirty", got.get("merged-dirty"), "merged-dirty")
        expect("dirty", got.get("dirty"), "dirty")
        expect("liveone", got.get("liveone"), "live")

        # The removal path, run for real, on the same tree.
        with contextlib.redirect_stdout(io.StringIO()):
            code = sweep(work, apply=True, board_db=db, min_idle=0)
        if code != 0:
            print(f"SELFTEST FAIL: --apply exited {code}")
            failures += 1
        for gone in (p["paths"]["merged-closed"], p["paths"]["merged-orphan"],
                     p["paths"]["detached"]):
            if gone.exists():
                print(f"SELFTEST FAIL: {gone} survived --apply")
                failures += 1
        for kept in ("unmerged-work", "merged-dirty", "dirty", "liveone",
                     "manual-orphan"):
            if not p["paths"][kept].exists():
                print(f"SELFTEST FAIL: {kept} was removed by --apply")
                failures += 1
        if git(work, "rev-parse", "--verify", "refs/heads/merged-closed").returncode == 0:
            print("SELFTEST FAIL: merged-closed branch survived")
            failures += 1
        archived = (git(work, "for-each-ref", "--format=%(refname)",
                        "refs/archive/").stdout or "")
        if "merged-closed" not in archived:
            print("SELFTEST FAIL: no archive ref for the removed branch")
            failures += 1
        if git(work, "rev-parse", "--verify", "refs/heads/unmerged-work").returncode != 0:
            print("SELFTEST FAIL: unmerged-work branch was deleted")
            failures += 1

        # A board that cannot be read must refuse, not guess.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = sweep(work, apply=True, board_db=Path(tmp) / "missing.db", min_idle=0)
        if code != 2:
            print(f"SELFTEST FAIL: missing board exited {code}, expected 2 (refusal)")
            failures += 1

    shutil.rmtree(manual_dir, ignore_errors=True)

    if failures:
        print(f"FAIL self-test: {failures} case(s)")
        return 1
    print("PASS self-test: 9 cases — merged-closed/merged-orphan/detached-scratch "
          "removed; unmerged-work, merged-dirty, dirty, checked-out-elsewhere and "
          "live kept; missing board refused")
    return 0


def replay(fixture: Path) -> int:
    """The planted repository's rows against a hand-written expectation."""
    try:
        data = json.loads(fixture.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"FAIL replay: cannot read {fixture}: {exc}")
        return 2
    expected = data.get("rows") or {}
    if not expected:
        print(f"FAIL replay: {fixture} names no rows")
        return 2
    with tempfile.TemporaryDirectory(prefix="worktree-sweep-replay-") as tmp:
        p = planted(Path(tmp))
        got = plan_map(p["work"], p["db"])
        shutil.rmtree(p["manual"], ignore_errors=True)
    failures = 0
    for name in sorted(expected):
        want = expected[name]
        have = got.get(name) or {}
        for field in ("class", "removal"):
            if have.get(field) != want.get(field):
                print(f"REPLAY FAIL: {name}.{field} is {have.get(field)!r}, "
                      f"expected {want.get(field)!r}")
                failures += 1
    if failures:
        print(f"FAIL replay: {failures} field(s)")
        return 1
    print(f"PASS replay: {len(expected)} planted rows match {fixture}")
    return 0


def check_bindings() -> int:
    """Move the request read and require the answer to move with it.

    `board.cards` is the read that decides `merged-closed`; a program that froze
    it would pass the self-test and the replay while deleting a live card's tree.
    """
    with tempfile.TemporaryDirectory(prefix="worktree-sweep-bindings-") as tmp:
        p = planted(Path(tmp), card_status="done")
        before = plan_map(p["work"], p["db"])["merged-closed"]["class"]
        with sqlite3.connect(p["db"]) as conn:
            conn.execute("update tasks set status='running' where id='t_aaaaaaaa'")
        after = plan_map(p["work"], p["db"])["merged-closed"]["class"]
        shutil.rmtree(p["manual"], ignore_errors=True)
    if before == "merged-closed" and after == "live":
        print("PASS check-bindings: board.cards moves merged-closed -> live")
        return 0
    print(f"FAIL check-bindings: done={before!r}, running={after!r}; the board read "
          "is not bound to the classification")
    return 1


def header(repo: Path, board_db: Path) -> int:
    """The provenance of any answer this tool prints."""
    generated_at = _utc_now()
    document = {"header": {
        "source": "git worktree list --porcelain; kanban board status by card id",
        "build": (git(repo, "rev-parse", "--short", "HEAD").stdout or "").strip() or "no-git",
        "repo": str(repo.resolve()),
        "main": (git(repo, "rev-parse", "origin/main").stdout or "").strip(),
        "board": str(board_db),
        "generated_at": generated_at,
        "content_checked_at": _content_checked_at(
            [repo / "testing" / "worktree_sweep.py",
             Path(__file__).resolve()], generated_at),
        "classes": list(CLASSES),
        "removable": sorted(REMOVABLE),
        "bindings": BINDINGS,
    }}
    print(json.dumps(document, indent=2))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--board-db", type=Path,
                        default=Path.home() / ".hermes/kanban/boards/notthott/kanban.db")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json", action="store_true",
                        help="print the plan as one JSON document (ignored with --apply)")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", type=Path, metavar="FIXTURE",
                        help="compare the planted repository's rows to a hand-written expectation")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove the board read moves the classification")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header as JSON")
    parser.add_argument("--min-idle-seconds", type=int, default=3600,
                        help="an orphan/detached tree younger than this is kept (default 3600)")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.header:
        return header(args.repo, args.board_db)
    if args.replay:
        return replay(args.replay)
    if not args.apply:
        args.dry_run = True
    return sweep(args.repo, args.apply, args.board_db, args.json, args.min_idle_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
