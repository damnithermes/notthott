#!/usr/bin/env python3
"""Write docs/history.md from a repository's own history.

The public repository starts at one commit, so the story of how the code got
here cannot be read from `git log` there. This renders it once, from the
development mirror, into a page the repository ships and reviews like any other
document.

Deterministic: the same mirror produces the same bytes. No clock, no network —
the "as of" line is the last commit's own date, not the day this ran.

    python3 lab/history/build_history.py --mirror ~/backups/notthott.git \
        --out docs/history.md
"""
from __future__ import annotations

import argparse
import collections
import re
import subprocess
import sys
from pathlib import Path

MODULES = ("wow-site", "wow-chat", "wow-sync", "wow-character", "wow-leveling",
           "wow-auction", "wow-timeline", "wow-learning", "testing", "lab")
KIND_ORDER = ("feat", "fix", "test", "ci", "docs", "chore", "refactor", "perf")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(("git", "-C", str(repo)) + args,
                          capture_output=True, text=True, check=True).stdout


def commits(repo: Path):
    raw = git(repo, "log", "--reverse", "--no-merges",
              "--format=%ad%x00%an%x00%s", "--date=short", "HEAD")
    for line in raw.splitlines():
        day, author, subject = line.split("\0")
        yield day, author, subject


def kind(subject: str) -> str:
    match = re.match(r"^([a-z]+)(\(|!|:)", subject)
    return match.group(1) if match else "other"


def scope(subject: str) -> str:
    """The top-level area a commit touched, from its conventional scope."""
    match = re.match(r"^[a-z]+\(([^)]+)\)", subject)
    if not match:
        return "—"
    name = match.group(1).split(",")[0].strip()
    for module in MODULES:
        if module in name:
            return module
    return name


def build(repo: Path) -> str:
    rows = list(commits(repo))
    if not rows:
        raise SystemExit("no commits on HEAD; nothing to write")
    by_day = collections.Counter(day for day, _, _ in rows)
    by_kind = collections.Counter(kind(subject) for _, _, subject in rows)
    by_scope = collections.Counter(scope(subject) for _, _, subject in rows)
    by_author = collections.Counter(author for _, author, _ in rows)
    first, last = rows[0][0], rows[-1][0]
    files = git(repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    lines = {"py": 0, "lua": 0}
    for name in files:
        suffix = name.rsplit(".", 1)[-1]
        if suffix in lines:
            body = git(repo, "show", f"HEAD:{name}")
            lines[suffix] += len(body.splitlines())

    out = ["# How this grew", "",
           "This page is generated from the development mirror by "
           "`lab/history/build_history.py`, so every number here is counted, not "
           "remembered. The public repository begins at a single commit; the "
           "work that produced it is below.", "",
           f"- **Span:** {first} to {last} ({len(by_day)} working days)",
           f"- **Commits on `main`:** {len(rows)}",
           f"- **Tracked files:** {len(files)}",
           f"- **Python:** {lines['py']:,} lines · **Lua:** {lines['lua']:,} lines",
           "", "## By day", "", "| day | commits |", "|---|---|"]
    for day in sorted(by_day):
        out.append(f"| {day} | {by_day[day]} |")
    out += ["", "## By kind", "", "| kind | commits |", "|---|---|"]
    for name in KIND_ORDER + ("other",):
        if by_kind.get(name):
            out.append(f"| `{name}` | {by_kind[name]} |")
    out += ["", "## Where the work landed", "", "| area | commits |", "|---|---|"]
    for name, count in by_scope.most_common():
        out.append(f"| `{name}` | {count} |")
    out += ["", "## Who did it", "", "| author | commits |", "|---|---|"]
    for name, count in by_author.most_common():
        out.append(f"| {name} | {count} |")
    out += ["",
            "The authors are worth naming plainly: `Farnsworth` is the agent "
            "account's working name, `damnithermes` is the same agent under its "
            "GitHub identity, and the human owner wrote the rest. Nothing here "
            "was outsourced to a person who did not review it.", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mirror", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when the file differs from the render")
    args = ap.parse_args(argv)
    text = build(Path(args.mirror).expanduser().resolve())
    target = Path(args.out)
    if args.check:
        current = target.read_text(encoding="utf-8") if target.is_file() else ""
        if current != text:
            print(f"stale: {target} does not match the mirror", file=sys.stderr)
            return 1
        print(f"ok: {target} matches the mirror")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
