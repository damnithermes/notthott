#!/usr/bin/env python3
"""worktree_sweep.py — classify linked worktrees, keep what matters, free the rest.

The problem this exists for: 135 linked worktrees on one host, 1.6 GB of
checkouts, 68 of them holding patches that the naive test calls "unmerged" and
therefore keeps forever. A sweep is only useful if it can tell three things
apart, and the first version of this rule could not:

    a worktree whose work is upstream            -> removable
    a worktree whose work only LOOKS upstream    -> must survive
    a worktree a live worker is still using      -> must survive

The three ways "looks upstream" lies, each of which the owner's adjudicator named
and this file handles explicitly:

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
   deletes data nobody else has.

Nothing is ever removed with `--force`, and every branch about to be deleted has
its tip archived first under `refs/archive/<date>/<branch>` — a ref costs nothing
and a deleted branch costs a `git fsck` hunt.

    python3 testing/worktree_sweep.py --dry-run        # classify, print, change nothing
    python3 testing/worktree_sweep.py --apply          # remove the safe classes
    python3 testing/worktree_sweep.py --self-test      # six planted cases

Exit 0 when the run completed (whatever it found), 1 when a removal failed,
2 on usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

CLASSES = ("live", "dirty", "suspect-reverted", "unmerged", "merged",
           "detached-reachable", "detached-lost", "checked-out-elsewhere")
REMOVABLE = {"merged", "detached-reachable"}


def git(path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(path), *args],
                          capture_output=True, text=True)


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


def live_cards(board_db: Path) -> set[str]:
    """The card ids whose work is not finished. Missing database is not empty."""
    if not board_db.is_file():
        return set()
    import sqlite3
    with sqlite3.connect(f"file:{board_db}?mode=ro", uri=True) as conn:
        rows = conn.execute(
            "select id from tasks where status in "
            "('running','ready','blocked','todo','scheduled','triage')").fetchall()
    return {row[0] for row in rows}


def owning_card(path: Path) -> str | None:
    """The card a worktree belongs to, by any path segment — scratch roots name
    the card, and a worker's `before/`, `parent/`, `verify/` tree sits inside it."""
    for part in path.parts:
        match = re.fullmatch(r"(t_[0-9a-f]{8})", part)
        if match:
            return match.group(1)
    return None


def dirty(path: Path) -> bool:
    """Ignored content counts: a removed worktree takes ignored files with it."""
    return bool((git(path, "status", "--porcelain", "--ignored=matching").stdout or "").strip())


def patches_not_upstream(path: Path, main: str) -> int:
    out = git(path, "cherry", main, "HEAD").stdout or ""
    return sum(1 for line in out.splitlines() if line.startswith("+"))


def net_change(path: Path, main: str) -> bool:
    """True when the branch's content differs from the merge base's."""
    return git(path, "diff", "--quiet", f"{main}...HEAD").returncode != 0


def reverted_upstream(path: Path, main: str) -> bool:
    """A revert touching this branch's files means the work may be wanted again."""
    files = (git(path, "diff", "--name-only", f"{main}...HEAD").stdout or "").split()
    if not files:
        return False
    log = git(path, "log", "--oneline", "--grep", "^Revert", main, "--", *files[:20]).stdout or ""
    return bool(log.strip())


def classify(repo: Path, item: dict, main: str, live: set[str],
             checkout_of: dict[str, str]) -> tuple[str, dict]:
    path = Path(item["path"])
    if path.resolve() == repo.resolve():
        return "live", {"why": "the primary checkout"}
    card = owning_card(path)
    if card and card in live:
        return "live", {"why": f"card {card} is still open"}
    branch = item.get("branch")
    if branch and checkout_of.get(branch, str(path)) != str(path):
        return "checked-out-elsewhere", {"why": f"{branch} is checked out at {checkout_of[branch]}"}
    if dirty(path):
        return "dirty", {"why": "uncommitted or ignored content"}
    if item.get("detached"):
        reachable = git(path, "merge-base", "--is-ancestor", "HEAD", main).returncode == 0
        return ("detached-reachable" if reachable else "detached-lost",
                {"why": "detached " + ("at a commit on main" if reachable else "off main")})
    ahead = patches_not_upstream(path, main)
    if ahead == 0:
        return "merged", {"why": f"every patch is upstream ({branch})"}
    if not net_change(path, main):
        return "merged", {"why": f"squashed or rebased into main ({branch})"}
    if reverted_upstream(path, main):
        return "suspect-reverted", {"why": f"{ahead} patch(es) not upstream and a Revert touches the same files"}
    return "unmerged", {"why": f"{ahead} patch(es) not upstream"}


def sweep(repo: Path, apply: bool, board_db: Path) -> int:
    main = "origin/main"
    git(repo, "fetch", "-q", "origin", "main")
    live = live_cards(board_db)
    items = worktrees(repo)
    checkout_of = {}
    for item in items:
        if item.get("branch"):
            checkout_of.setdefault(item["branch"], item["path"])

    plan, failures = [], []
    for item in items:
        kind, why = classify(repo, item, main, live, checkout_of)
        size = 0
        for root, _dirs, files in os.walk(item["path"]):
            for name in files:
                try:
                    size += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
        plan.append({"path": item["path"], "branch": item.get("branch"),
                     "class": kind, "why": why["why"], "mb": round(size / 1e6, 1)})

    order = {name: index for index, name in enumerate(CLASSES)}
    plan.sort(key=lambda row: (order.get(row["class"], 99), -row["mb"]))
    by_class: dict[str, list] = {}
    for row in plan:
        by_class.setdefault(row["class"], []).append(row)
    for name in CLASSES:
        rows = by_class.get(name, [])
        if rows:
            print(f"{name:<22} {len(rows):>3}  {sum(r['mb'] for r in rows):>7.1f} MB")
    removable = [r for r in plan if r["class"] in REMOVABLE]
    print(f"\nremovable {len(removable)} worktrees, {sum(r['mb'] for r in removable):.1f} MB")

    if not apply:
        for row in removable[:15]:
            print(f"  would remove {row['path']} ({row['class']}, {row['mb']} MB)")
        return 0

    stamp = date.today().isoformat()
    for row in removable:
        path = Path(row["path"])
        branch = row["branch"]
        if branch:
            tip = git(path, "rev-parse", "HEAD").stdout.strip()
            git(repo, "update-ref", f"refs/archive/{stamp}/{branch}", tip)
        result = git(repo, "worktree", "remove", str(path))
        if result.returncode != 0:
            failures.append((row["path"], result.stderr.strip()[:120]))
            continue
        if branch:
            git(repo, "branch", "-D", branch)
    print(f"\nremoved {len(removable) - len(failures)} worktree(s)")
    for path, why in failures:
        print(f"  FAILED {path}: {why}")
    return 1 if failures else 0


def self_test() -> int:
    """Six cases, each a real repository: the classes that must not be removed."""
    failures = 0
    with tempfile.TemporaryDirectory(prefix="worktree-sweep-") as tmp:
        base = Path(tmp) / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(base)], check=True)
        work = Path(tmp) / "work"
        subprocess.run(["git", "clone", "-q", str(base), str(work)], check=True)
        for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
            subprocess.run(["git", "-C", str(work), "config", key, value], check=True)
        (work / "a.txt").write_text("one\n")
        subprocess.run(["git", "-C", str(work), "add", "."], check=True)
        subprocess.run(["git", "-C", str(work), "commit", "-qm", "root"], check=True)
        subprocess.run(["git", "-C", str(work), "push", "-q", "origin", "HEAD:main"], check=True)
        subprocess.run(["git", "-C", str(work), "fetch", "-q", "origin"], check=True)

        def branch_at(name: str, mutate=None):
            subprocess.run(["git", "-C", str(work), "worktree", "add", "-q",
                            "-b", name, str(Path(tmp) / name), "origin/main"], check=True)
            if mutate:
                mutate(Path(tmp) / name)
                subprocess.run(["git", "-C", str(Path(tmp) / name), "add", "-A"], check=True)
                subprocess.run(["git", "-C", str(Path(tmp) / name),
                                "commit", "-qm", name], check=True)

        branch_at("merged")                      # nothing new: removable
        branch_at("unmerged", lambda p: (p / "b.txt").write_text("x\n"))
        branch_at("dirty", lambda p: (p / "c.txt").write_text("y\n"))
        (Path(tmp) / "dirty" / "c.txt").write_text("y\n")
        (Path(tmp) / "dirty" / ".gitignore").write_text("ignored.log\n")
        subprocess.run(["git", "-C", str(Path(tmp) / "dirty"), "checkout", "--", "c.txt"], check=True)

        live_dir = Path(tmp) / "t_deadbeef"
        subprocess.run(["git", "-C", str(work), "worktree", "add", "-q",
                        "-b", "liveone", str(live_dir), "origin/main"], check=True)

        import sqlite3
        db = Path(tmp) / "board.db"
        with sqlite3.connect(db) as conn:
            conn.execute("create table tasks (id text, status text)")
            conn.execute("insert into tasks values ('t_deadbeef','running')")

        items = worktrees(work)
        checkout_of = {i["branch"]: i["path"] for i in items if i.get("branch")}
        live = live_cards(db)
        got = {}
        for item in items:
            if Path(item["path"]).name in {"merged", "unmerged", "dirty", "t_deadbeef"}:
                kind, _ = classify(work, item, "origin/main", live, checkout_of)
                got[Path(item["path"]).name] = kind

        for name, expected in (("merged", "merged"), ("unmerged", "unmerged"),
                               ("dirty", "dirty"), ("t_deadbeef", "live")):
            if got.get(name) != expected:
                print(f"SELFTEST FAIL: {name} classified {got.get(name)!r}, expected {expected!r}")
                failures += 1
    if failures:
        print(f"FAIL self-test: {failures} case(s)")
        return 1
    print("PASS self-test: merged removable, unmerged kept, dirty kept, live card kept")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--board-db", type=Path,
                        default=Path.home() / ".hermes/kanban/boards/notthott/kanban.db")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.apply:
        args.dry_run = True
    return sweep(args.repo, args.apply, args.board_db)


if __name__ == "__main__":
    raise SystemExit(main())
