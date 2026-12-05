#!/usr/bin/env python3
"""changelog.py — one fragment per change, folded into CHANGELOG.md at release.

Why fragments: every card used to append to `CHANGELOG.md` under `## [Unreleased]`.
Two branches that both append to one region conflict by construction — N parallel
branches guarantee N-1 conflicts, and on 2026-12-05 seven of eight open PRs were
`DIRTY` on that file alone. A fragment is a new file per card, so two branches
touching different fragments never conflict. The assembled file is written once,
at release, by this script.

A fragment is `changelog.d/<card>-<slug>.md` and holds one or more Keep a
Changelog sections, each with at least one bullet:

    ### Fixed

    - **A lead sentence.** What changed, and the evidence that proves it.

The headings are Keep a Changelog's, and the assembler emits them in the
documented order: Added, Changed, Deprecated, Removed, Fixed, Security.

    python3 testing/changelog.py --check       # every fragment parses
    python3 testing/changelog.py --extract     # move THIS branch's CHANGELOG entry into a fragment
    python3 testing/changelog.py --assemble    # print the folded CHANGELOG.md
    python3 testing/changelog.py --write       # fold into CHANGELOG.md, delete the fragments
    python3 testing/changelog.py --self-test

`--extract` is the migration a card runs on its own branch when it predates the
convention: it reads the entries the branch added under `## [Unreleased]`, writes
them to `changelog.d/`, and restores `CHANGELOG.md` to the merge base so the
branch merges with no conflict. It never touches another branch, and it refuses
rather than guess when the branch added no entry or used a heading outside the
set.

`--write` is a release act, not a build step: it rewrites the Unreleased block
and deletes the fragments it consumed, so running it twice does nothing the
second time. With no fragments it does not touch the file at all, which is what
keeps a release commit from carrying whitespace churn.

Exit codes: 0 clean, 1 a fragment or the assembled file is malformed, 2 usage.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRAGMENTS = "changelog.d"
ASSEMBLED = "CHANGELOG.md"
README = "README.md"
UNRELEASED = "## [Unreleased]"
# Keep a Changelog's order. A fragment naming any other heading is refused
# rather than guessed at: an entry in the wrong section is a claim the release
# notes get wrong, and no reader can tell it apart from a deliberate one.
CATEGORIES = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")
HEADING = re.compile(r"^###\s+(.+?)\s*$")
H2 = re.compile(r"^##\s")
BULLET = re.compile(r"^-\s+\S")
# `<card>-<slug>.md`: at least one hyphen, so a bare `notes.md` cannot
# pass for an entry with a card behind it.
NAME = re.compile(r"^[a-z0-9][a-z0-9_.]*-[a-z0-9][a-z0-9.-]*\.md$")


class Problem(Exception):
    """A fragment or a changelog that cannot be folded, with a named code."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"[{code}] {detail}")
        self.code = code
        self.detail = detail


def fragment_files(root: Path) -> list[Path]:
    """Every fragment, sorted by filename: the one ordering the fold uses."""
    base = root / FRAGMENTS
    if not base.is_dir():
        return []
    return sorted(
        path for path in base.iterdir()
        if path.is_file() and path.suffix == ".md" and path.name != README
    )


def parse_fragment(name: str, text: str) -> list[tuple[str, list[str]]]:
    """`[(category, [bullet, ...]), ...]` in file order, or a named Problem.

    A bullet is a `- ` line plus its indented continuation lines, kept verbatim
    so the assembled file reads like the entries around it. Blank lines separate
    bullets; they carry no text of their own.
    """
    if not NAME.match(name):
        raise Problem(
            "fragment-name",
            f"{name!r} is not `<card>-<slug>.md`; the name is what proves which "
            f"card wrote the entry")
    sections: list[tuple[str, list[str]]] = []
    category: str | None = None
    bullets: list[str] = []
    current: list[str] | None = None

    def flush_bullet() -> None:
        nonlocal current
        if current is not None:
            while current and not current[-1].strip():
                current.pop()
            if current:
                bullets.append("\n".join(current))
            current = None

    def flush_section() -> None:
        nonlocal bullets, category
        flush_bullet()
        if category is not None:
            sections.append((category, bullets))
        bullets = []

    for lineno, line in enumerate(text.splitlines(), 1):
        heading = HEADING.match(line)
        if heading:
            flush_section()
            found = heading.group(1).strip()
            if found not in CATEGORIES:
                raise Problem(
                    "fragment-heading",
                    f"{name}:{lineno}: `### {found}` is not one of "
                    f"{', '.join(CATEGORIES)}")
            category = found
            continue
        if H2.match(line) or line.startswith("# "):
            raise Problem(
                "fragment-heading",
                f"{name}:{lineno}: a fragment holds `### <category>` sections, "
                f"never `{line.strip()}`")
        if category is None:
            if line.strip():
                raise Problem(
                    "fragment-heading",
                    f"{name}:{lineno}: text before the first `### <category>`; "
                    f"the section is what files the entry")
            continue
        if line.startswith("- "):
            flush_bullet()
            current = [line]
        elif not line.strip():
            flush_bullet()
        elif line[:1] in (" ", "\t"):
            if current is None:
                raise Problem(
                    "fragment-bullet",
                    f"{name}:{lineno}: an indented line continues a bullet, and "
                    f"there is no bullet above it")
            current.append(line)
        else:
            raise Problem(
                "fragment-bullet",
                f"{name}:{lineno}: {line.strip()[:60]!r} is not a `- ` bullet "
                f"or its continuation")
    flush_section()
    if not sections:
        raise Problem("fragment-empty", f"{name}: no `### <category>` section")
    for category_name, items in sections:
        if not items:
            raise Problem(
                "fragment-empty",
                f"{name}: `### {category_name}` has no bullet; a heading alone "
                f"says nothing")
    return sections


def read_fragments(root: Path) -> list[tuple[str, list[tuple[str, list[str]]]]]:
    """Parsed fragments in filename order; the first Problem wins."""
    parsed = []
    for path in fragment_files(root):
        parsed.append((path.name, parse_fragment(path.name, path.read_text(encoding="utf-8"))))
    return parsed


def find_unreleased(lines: Sequence[str]) -> tuple[int, int]:
    start = None
    for index, line in enumerate(lines):
        if line.strip().lower() == UNRELEASED.lower():
            start = index
            break
    if start is None:
        raise Problem("changelog-unreleased", f"{ASSEMBLED} has no `{UNRELEASED}` section")
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if H2.match(lines[index]):
            end = index
            break
    return start, end


def parse_sections(body: list[str]) -> tuple[list[str], list[str], dict[str, list[str]], list[str]]:
    """(preamble, section order, raw body per section) for an Unreleased block.

    Section bodies stay raw lines so folding appends to what is there instead of
    re-flowing prose nobody asked this script to reformat.
    """
    preamble: list[str] = []
    order: list[str] = []
    bodies: dict[str, list[str]] = {}
    current: str | None = None
    for line in body:
        heading = HEADING.match(line)
        if heading:
            found = heading.group(1).strip()
            current = found
            if found not in bodies:
                bodies[found] = []
                order.append(found)
            continue
        if current is None:
            preamble.append(line)
        else:
            bodies[current].append(line)
    for name in bodies:
        while bodies[name] and not bodies[name][0].strip():
            bodies[name].pop(0)
        while bodies[name] and not bodies[name][-1].strip():
            bodies[name].pop()
    while preamble and not preamble[-1].strip():
        preamble.pop()
    while preamble and not preamble[0].strip():
        preamble.pop(0)
    return preamble, order, bodies, list(order)


def assemble(changelog_text: str, fragments: list[tuple[str, list[tuple[str, list[str]]]]]) -> str:
    """The folded changelog. Deterministic: filename order within an entry list."""
    if not fragments:
        return changelog_text
    lines = changelog_text.splitlines()
    start, end = find_unreleased(lines)
    preamble, order, bodies, _ = parse_sections(lines[start + 1:end])

    incoming: dict[str, list[str]] = {}
    for _name, sections in fragments:
        for category, bullets in sections:
            incoming.setdefault(category, []).extend(bullets)
            if category not in bodies:
                bodies[category] = []
                order.append(category)

    known = [name for name in CATEGORIES if name in bodies]
    rest = [name for name in order if name not in CATEGORIES]

    out = [UNRELEASED, ""]
    if preamble:
        out.extend(preamble)
        out.append("")
    for name in known + rest:
        out.append(f"### {name}")
        out.append("")
        body = bodies[name]
        added = incoming.get(name, [])
        if body:
            out.extend(body)
            if added:
                out.append("")
        if added:
            for index, bullet in enumerate(added):
                if index:
                    out.append("")
                out.extend(bullet.splitlines())
        out.append("")
    while out and not out[-1].strip():
        out.pop()
    out.append("")
    return "\n".join(lines[:start] + out + lines[end:]) + "\n"


def split_bullets(lines: list[str]) -> list[str]:
    """The bullets in a section body, verbatim and in order.

    Prose between bullets is skipped, not refused: the assembled file may carry
    a paragraph the fragments never do.
    """
    bullets: list[str] = []
    current: list[str] | None = None
    for line in lines:
        if line.startswith("- "):
            if current:
                bullets.append("\n".join(current).rstrip())
            current = [line]
        elif not line.strip():
            if current:
                bullets.append("\n".join(current).rstrip())
                current = None
        elif line[:1] in (" ", "\t") and current is not None:
            current.append(line)
        elif current:
            bullets.append("\n".join(current).rstrip())
            current = None
    if current:
        bullets.append("\n".join(current).rstrip())
    return bullets


def changelog_entries(text: str) -> dict[str, list[str]]:
    """`{category: [bullet, ...]}` for the Unreleased block of an assembled file."""
    lines = text.splitlines()
    start, end = find_unreleased(lines)
    _preamble, _order, bodies, _seen = parse_sections(lines[start + 1:end])
    return {name: split_bullets(body) for name, body in bodies.items()}


class Git:
    """The three git questions `--extract` needs, in one place."""

    def __init__(self, root: Path):
        self.root = root

    def run(self, args: list[str]) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                ["git"] + args, cwd=self.root, capture_output=True, text=True)
        except FileNotFoundError:
            return subprocess.CompletedProcess(["git"] + args, 127, "", "git missing")

    def out(self, args: list[str]) -> str:
        proc = self.run(args)
        if proc.returncode:
            raise Problem(
                "git-failed",
                f"`git {' '.join(args)}` failed: "
                f"{(proc.stderr or proc.stdout).strip().splitlines()[0] if (proc.stderr or proc.stdout).strip() else 'no output'}")
        return proc.stdout


def extract(root: Path, name: str | None = None, base: str | None = None,
            branch: str | None = None) -> tuple[str, list[str]]:
    """Move this branch's Unreleased entries into a fragment. Returns (file, categories).

    The base is the merge base with `origin/main`, so "what this branch added" is
    exactly what main does not already have. Restoring `CHANGELOG.md` to that
    base is what makes the later `update-branch` a clean merge: the file stops
    being the branch's change at all.
    """
    git = Git(root)
    branch = branch or git.out(["rev-parse", "--abbrev-ref", "HEAD"]).strip() or "HEAD"
    if base is None:
        base = git.out(["merge-base", branch, "origin/main"]).strip()
    if not base:
        raise Problem("git-failed", "no merge base with origin/main to extract from")
    head_text = git.out(["show", f"{branch}:{ASSEMBLED}"])
    base_text = git.out(["show", f"{base}:{ASSEMBLED}"])
    head, before = changelog_entries(head_text), changelog_entries(base_text)
    deltas: dict[str, list[str]] = {}
    for category, items in head.items():
        added = [bullet for bullet in items if bullet not in before.get(category, [])]
        if not added:
            continue
        if category not in CATEGORIES:
            raise Problem(
                "fragment-heading",
                f"{branch}: {ASSEMBLED} adds an entry under `### {category}`, which "
                f"is not one of {', '.join(CATEGORIES)}; move it by hand")
        deltas[category] = added
    if not deltas:
        raise Problem(
            "nothing-to-extract",
            f"{branch} adds no entry under `## [Unreleased]`; there is nothing to "
            f"move out of {ASSEMBLED}")
    if name is None:
        stem = re.sub(r"[^a-z0-9.-]+", "-", branch.lower()).strip("-") or "head"
        name = f"{stem}.md"
    if not NAME.match(name):
        raise Problem(
            "fragment-name",
            f"{name!r} is not `<card>-<slug>.md`; pass --name <card>-<slug>.md")
    target = root / FRAGMENTS / name
    if target.exists():
        raise Problem("fragment-exists", f"{FRAGMENTS}/{name} is already here")
    target.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(
        f"### {category}\n\n" + "\n\n".join(deltas[category]) + "\n\n"
        for category in CATEGORIES if category in deltas)
    target.write_text(body, encoding="utf-8")
    restored = git.run(["checkout", base, "--", ASSEMBLED])
    if restored.returncode:
        raise Problem(
            "git-failed",
            f"wrote {FRAGMENTS}/{name} but restoring {ASSEMBLED} to "
            f"{base[:9]} failed: {(restored.stderr or restored.stdout).strip()[:200]}")
    return name, [category for category in CATEGORIES if category in deltas]


def check(root: Path) -> list[str]:
    """Named problems in the fragments and the assembled file; empty is clean."""
    problems: list[str] = []
    # One line per broken fragment, each under its own path: a gate that stops
    # at the first bad file hides the rest of them behind a second run.
    for path in fragment_files(root):
        try:
            parse_fragment(path.name, path.read_text(encoding="utf-8"))
        except Problem as exc:
            problems.append(f"{FRAGMENTS}/{path.name}: {exc.code}: {exc.detail}")
    text = (root / ASSEMBLED).read_text(encoding="utf-8") if (root / ASSEMBLED).is_file() else None
    if text is None:
        problems.append(f"{ASSEMBLED}: changelog-missing: the assembled changelog is gone")
    else:
        try:
            find_unreleased(text.splitlines())
        except Problem as exc:
            problems.append(f"{ASSEMBLED}: {exc.code}: {exc.detail}")
    return problems


def write(root: Path) -> list[str]:
    """Fold and consume. Returns the fragment names that were folded."""
    fragments = read_fragments(root)
    if not fragments:
        return []
    path = root / ASSEMBLED
    path.write_text(assemble(path.read_text(encoding="utf-8"), fragments), encoding="utf-8")
    for name, _sections in fragments:
        (root / FRAGMENTS / name).unlink()
    return [name for name, _ in fragments]


def self_test() -> int:
    failures = 0

    def expect(name: str, condition: bool, detail: str = "") -> None:
        nonlocal failures
        if not condition:
            print(f"SELFTEST FAIL - {name}{': ' + detail if detail else ''}")
            failures += 1

    good = ("### Fixed\n\n"
            "- **The first fix.** Why it was wrong, and what proves it now.\n\n"
            "- **The second fix.** Its continuation line\n"
            "  wraps like the assembled file.\n")
    heading = ("# Changelog\n\nIntro.\n\n## [Unreleased]\n\n### Added\n\n"
               "- **An older entry.** It stays where it is.\n\n"
               "## [0.9.0]\n\n### Fixed\n\n- **A shipped entry.** Unreleased folding never touches it.\n")

    with tempfile.TemporaryDirectory(prefix="changelog-selftest-") as tmp:
        root = Path(tmp)
        (root / FRAGMENTS).mkdir()
        (root / ASSEMBLED).write_text(heading, encoding="utf-8")

        # 1. A well-formed fragment parses into its category, bullet by bullet.
        sections = parse_fragment("t_abc123-a-fix.md", good)
        expect("a good fragment parses",
               [category for category, _ in sections] == ["Fixed"]
               and len(sections[0][1]) == 2
               and "wraps like the assembled file" in sections[0][1][1])

        # 2. Two fragments fold in filename order, after the entry already there.
        (root / FRAGMENTS / "t_aaa-first.md").write_text(
            "### Fixed\n\n- **Alpha.** From the first file.\n", encoding="utf-8")
        (root / FRAGMENTS / "t_bbb-second.md").write_text(
            "### Fixed\n\n- **Beta.** From the second file.\n", encoding="utf-8")
        (root / FRAGMENTS / "t_ccc-added.md").write_text(
            "### Added\n\n- **Gamma.** A new entry in an existing section.\n",
            encoding="utf-8")
        folded = assemble(heading, read_fragments(root))
        order = [folded.index(text) for text in
                 ("An older entry", "Gamma", "Alpha", "Beta", "A shipped entry")]
        expect("the fold is ordered, category by category", order == sorted(order),
               str(order))
        expect("the shipped section is untouched",
               "**A shipped entry.** Unreleased folding never touches it." in folded)
        expect("the heading stays Keep a Changelog",
               folded.startswith("# Changelog") and "## [0.9.0]" in folded)

        # 3. Idempotent: folding the folded file with no fragments is a no-op.
        expect("a second fold is a no-op", assemble(folded, []) == folded)
        expect("no fragments means the bytes do not move", assemble(heading, []) == heading)

        # 4. --write consumes what it folded and deletes the files.
        written = write(root)
        expect("write names what it consumed", written ==
               ["t_aaa-first.md", "t_bbb-second.md", "t_ccc-added.md"], str(written))
        expect("the fragments are gone", fragment_files(root) == [])
        expect("the assembled file carries the entries",
               "Alpha" in (root / ASSEMBLED).read_text(encoding="utf-8"))

        # 5. Planted defects, each named.
        for label, name, text, code in (
            ("an unknown category", "t_x-misc.md", "### Misc\n\n- **A.** entry\n", "fragment-heading"),
            ("an H2 in a fragment", "t_x-h2.md", "## Added\n\n- **A.** entry\n", "fragment-heading"),
            ("prose before a section", "t_x-prose.md", "A sentence.\n\n### Added\n\n- **A.** entry\n", "fragment-heading"),
            ("a heading with no bullet", "t_x-empty.md", "### Added\n", "fragment-empty"),
            ("a bare paragraph", "t_x-para.md", "### Added\n\nA sentence.\n", "fragment-bullet"),
            ("a name that proves nothing", "notes.md", good, "fragment-name"),
        ):
            try:
                parse_fragment(name, text)
            except Problem as exc:
                expect(label, exc.code == code, f"got {exc.code}")
            else:
                expect(label, False, "no Problem raised")

        # 6. A changelog with no Unreleased section is refused, not invented.
        try:
            find_unreleased("# Changelog\n\n## [0.1.0]\n".splitlines())
        except Problem as exc:
            expect("a changelog with no Unreleased section", exc.code == "changelog-unreleased")
        else:
            expect("a changelog with no Unreleased section", False, "no Problem raised")

        # 7. README.md is documentation, never a fragment.
        (root / FRAGMENTS / README).write_text("# fragments\n", encoding="utf-8")
        expect("README is not a fragment", fragment_files(root) == [])

        # 8. --extract moves this branch's entries out of CHANGELOG.md and
        #    restores the file to the merge base. A real repository, because the
        #    thing being proved is a git operation.
        repo = root / "extract-repo"
        repo.mkdir()

        def git(*args: str) -> str:
            done = subprocess.run(
                ["git", "-c", "user.email=t@example.com", "-c", "user.name=t"] + list(args),
                cwd=repo, capture_output=True, text=True)
            if done.returncode:
                raise AssertionError(f"git {' '.join(args)}: {done.stderr}")
            return done.stdout

        git("init", "-q", "-b", "main")
        (repo / ASSEMBLED).write_text(heading, encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "main")
        base_sha = git("rev-parse", "HEAD").strip()
        base_bytes = (repo / ASSEMBLED).read_text(encoding="utf-8")
        git("checkout", "-q", "-b", "site/a-fix")
        grown = heading.replace(
            "- **An older entry.** It stays where it is.\n",
            "- **An older entry.** It stays where it is.\n\n"
            "- **This branch's fix.** It belongs in a fragment.\n")
        # A second category inside the same Unreleased block, not after the
        # released section: an entry under a shipped version is history.
        grown = grown.replace(
            "## [0.9.0]",
            "### Fixed\n\n- **A second entry.** Under its own heading.\n\n## [0.9.0]")
        (repo / ASSEMBLED).write_text(grown, encoding="utf-8")
        git("commit", "-qam", "a fix")

        written, categories = extract(repo, name="t_a-fix.md", base=base_sha)
        expect("extract names the fragment and its categories",
               written == "t_a-fix.md" and categories == ["Added", "Fixed"],
               f"{written} {categories}")
        fragment = (repo / FRAGMENTS / "t_a-fix.md").read_text(encoding="utf-8")
        expect("extract writes both entries under their headings",
               "This branch's fix" in fragment and "A second entry" in fragment
               and fragment.index("### Added") < fragment.index("### Fixed"))
        expect("extract restores the base bytes",
               (repo / ASSEMBLED).read_text(encoding="utf-8") == base_bytes)
        expect("the extracted fragment parses",
               [c for c, _ in parse_fragment("t_a-fix.md", fragment)] == ["Added", "Fixed"])

        git("add", "-A")
        git("commit", "-qm", "the fragment, and the restored changelog")
        try:
            extract(repo, name="t_a-fix-again.md", base=base_sha)
        except Problem as exc:
            expect("a branch with nothing left is refused", exc.code == "nothing-to-extract",
                   exc.code)
        else:
            expect("a branch with nothing left is refused", False, "no Problem raised")

        (repo / ASSEMBLED).write_text(
            grown.replace(
                "## [0.9.0]",
                "### Notes\n\n- **An unknown section.** It cannot be filed.\n\n"
                "## [0.9.0]"),
            encoding="utf-8")
        git("commit", "-qam", "an unknown section")
        try:
            extract(repo, name="t_b-unknown.md", base=base_sha)
        except Problem as exc:
            expect("an unknown category is refused, not filed",
                   exc.code == "fragment-heading", exc.code)
        else:
            expect("an unknown category is refused, not filed", False, "no Problem raised")

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print("PASS - fragments parse, fold in order, and are consumed once")
    return 0


def main(argv: list[str]) -> int:
    argv = argv[1:]
    if "--self-test" in argv:
        return self_test()
    root = ROOT
    if "--root" in argv:
        root = Path(argv[argv.index("--root") + 1]).resolve()
    if "--check" in argv:
        problems = check(root)
        if problems:
            print(f"FAIL - {len(problems)} changelog problem(s)")
            for line in problems:
                print(f"  {line}")
            return 1
        count = len(fragment_files(root))
        print(f"PASS - {count} fragment(s) parse and {ASSEMBLED} has an "
              f"Unreleased section")
        return 0
    if "--extract" in argv:
        def value(flag):
            return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else None

        try:
            name, categories = extract(
                root, name=value("--name"), base=value("--base"),
                branch=value("--branch"))
        except Problem as exc:
            print(f"FAIL - [{exc.code}] {exc.detail}", file=sys.stderr)
            return 1
        print(f"extracted {len(categories)} section(s) into {FRAGMENTS}/{name} "
              f"({', '.join(categories)}); restored {ASSEMBLED} to the base")
        return 0
    if "--assemble" in argv or "--write" in argv:
        try:
            if "--write" in argv:
                consumed = write(root)
                print(f"folded {len(consumed)} fragment(s) into {ASSEMBLED}")
                for name in consumed:
                    print(f"  consumed {FRAGMENTS}/{name}")
                return 0
            sys.stdout.write(assemble(
                (root / ASSEMBLED).read_text(encoding="utf-8"), read_fragments(root)))
            return 0
        except Problem as exc:
            print(f"FAIL - [{exc.code}] {exc.detail}", file=sys.stderr)
            return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
