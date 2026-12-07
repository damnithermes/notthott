#!/usr/bin/env python3
"""promote.py — what the beta serves is a pinned commit, and promoting is one act.

`docs/branching.md` decided this on 2026-12-05: there is no `beta` branch. The
beta is the commit the deploy checkout is *told* to serve, and the record of what
it actually built is a separate file, because a record that is also the
instruction cannot be handed in — the next tick would overwrite it.

The demo's default ref is `origin/bleeding-edge`, moved by the land tick's sync
step from `origin/main`; the pin is a freeze, not the default. A promotion is
still one act: it writes the pin, the deploy tick serves the pin, and removing
the pin returns the host to the edge — never to main directly, because the edge
is what the owner and Dwight watch.

Three files on the deploy host, one job each:

  `.pinned-commit`  the sha the tick must serve. Written by this command, read by
                    `~/.hermes/scripts/notthott-deploy.sh`. Absent = follow
                    `origin/bleeding-edge`, which is what an unpinned host does.
  `.promotion`      the record: when the pin was written, from which ref, and the
                    rows the notes page states. Written by this command.
  `.served-commit`  what the tick last extracted. The deploy script's record, and
                    never this command's input to "what should be served".

    python3 testing/promote.py --tag v0.9.1     # the commit a release tag peels to
    python3 testing/promote.py --tip            # origin/main as it stands now
    python3 testing/promote.py <sha>            # one commit

What it refuses, naming the reason:

  * a commit that is not an ancestor of the demo ref, `origin/bleeding-edge`
    (`not-an-ancestor`). The edge carries main plus whatever Dwight committed
    there, so a tested Dwight sha is promotable; a commit that is on neither the
    edge nor main is not. A tag that peels to such a commit
    (`tag-away-from-main`), naming the sha and the ref it peeled to — a tag is
    a release snapshot, and one cut off the trunk is not servable.
  * a name that resolves to no commit, or to a tree or a blob (`not-a-commit`).
  * two pins that are neither's ancestor (`diverged`): the notes page is a range
    between the old pin and the new one, and a range with no common line would
    list PRs that neither entered nor left the served build.
  * no deploy checkout (`no-live`): a promotion is host state, and a host with no
    checkout has nothing to promote.

It never tags, merges or pushes. `--self-test` hashes every ref before and after
each case and requires the hash to be unchanged, so that claim is checked rather
than asserted.

The notes page (`<live>/docs/beta-notes.md`) is generated, never hand-written. It
states the pin, the previous pin, the time it was promoted, and every merged PR
between the two with its number, title and card id (a `t_xxxxxxxx` the PR body
names). Card ids come from the PR record through `gh`; with no token the page
falls back to the squash-commit bodies and says on its face which source it used,
because a card column that is silently empty reads as "no card" rather than "not
looked up". A page that is wrong is worse than no page — that is the cost the
decision record named — so `--check` re-derives the range and fails on drift.

    python3 testing/promote.py --check             # page matches the pin and the range
    python3 testing/promote.py --notes             # regenerate from the record
    python3 testing/promote.py --show              # pin, served, and whether they agree
    python3 testing/promote.py --self-test

Exit codes: 0 promoted (or a clean check), 1 refused or the page drifted, 2 usage
or no deploy checkout.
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
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIVE = Path(os.environ.get("NOTTHOTT_LIVE", str(Path.home() / "notthott-live")))
PIN_FILE = ".pinned-commit"
RECORD_FILE = ".promotion"
SERVED_FILE = ".served-commit"
NOTES_PATH = "docs/beta-notes.md"
# A squash-merged PR keeps its number in the subject: `fix(site): ... (#90)`.
PR_SUBJECT = re.compile(r"\(#(\d+)\)\s*$")
# Kanban ids are `t_` and eight hex digits; anything else is a different number
# and must not be printed in the card column.
CARD_ID = re.compile(r"\bt_[0-9a-f]{8}\b")
# The record the page carries, so `--check` never has to re-ask the network what
# the page already wrote down.
RECORD_MARK = "<!-- promote "


class Refused(Exception):
    """A promotion that cannot be made, with a code and the reason in words."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"[{code}] {detail}")
        self.code = code
        self.detail = detail


# ------------------------------------------------------------------ git and gh

def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise Refused("git", f"git {' '.join(args)} failed: "
                             f"{(result.stderr or result.stdout).strip()}")
    return result.stdout


def try_git(repo: Path, *args: str) -> str | None:
    result = subprocess.run(["git", "-C", str(repo), *args],
                            capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def resolve_commit(repo: Path, spec: str) -> str:
    """The commit a name holds, peeling tags; a tree or a blob is not a pin."""
    sha = try_git(repo, "rev-parse", "--verify", "--quiet", f"{spec}^{{commit}}")
    if not sha:
        raise Refused("not-a-commit", f"{spec!r} does not resolve to a commit; a pin "
                                      "names a commit, and a tag must peel to one")
    return sha


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    result = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor",
                             older, newer], capture_output=True, text=True)
    if result.returncode not in (0, 1):
        raise Refused("git", f"merge-base --is-ancestor {older[:9]} {newer[:9]} "
                             f"failed: {result.stderr.strip()}")
    return result.returncode == 0


def refs(repo: Path) -> str:
    """Every ref and the commit it points at: what a promote must leave alone."""
    return git(repo, "for-each-ref", "--format=%(refname) %(objectname)")


def merged_pulls(repo: Path, limit: int = 200) -> tuple[dict[int, dict], str]:
    """The PR record by number, and the source line the page prints.

    `gh` is the authority for a PR body: the card id lives there, and a squash
    commit does not always carry it. No token, no `gh`, or a slow answer is not a
    failure — the page says it read commit bodies instead, which holds the same
    number and title for every merged PR and a card id only where the body
    survived into the commit.
    """
    if not shutil.which("gh"):
        return {}, "commit bodies (`gh` is not installed)"
    slug = repo_slug(repo)
    if not slug:
        return {}, "commit bodies (this tree's origin names no `owner/name`)"
    try:
        result = subprocess.run(
            ["gh", "pr", "list", "--repo", slug, "--state", "merged",
             "--limit", str(limit), "--json", "number,title,body"],
            capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return {}, "commit bodies (`gh pr list` did not answer in 60s)"
    if result.returncode != 0:
        first = (result.stderr or result.stdout).strip().splitlines()
        return {}, f"commit bodies (`gh pr list` refused: {first[0] if first else 'no output'})"
    try:
        pulls = {int(row["number"]): row for row in json.loads(result.stdout)}
    except (ValueError, KeyError, TypeError):
        return {}, "commit bodies (`gh pr list` did not return the PR record)"
    if not pulls:
        return {}, "commit bodies (`gh pr list` returned no merged PR)"
    return pulls, "the PR record (`gh pr list --state merged`)"


def repo_slug(repo: Path) -> str:
    """`owner/name` for `gh --repo`; a tree with no origin answers "" and gh
    then fails, which is a stated fallback, not a wrong answer."""
    url = (try_git(repo, "remote", "get-url", "origin") or "").strip()
    match = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?$", url)
    return f"{match.group(1)}/{match.group(2)}" if match else ""


# ------------------------------------------------------------- the range, rows

def commits(repo: Path, older: str, newer: str) -> list[dict]:
    """Every commit in `older..newer`, newest first, with its body."""
    out = git(repo, "log", "--format=%H%x1f%s%x1f%b%x1e", f"{older}..{newer}")
    rows = []
    for record in out.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        sha, subject, body = (record.split("\x1f") + ["", ""])[:3]
        rows.append({"sha": sha.strip(), "subject": subject.strip(), "body": body})
    return rows


def rows_for(repo: Path, older: str, newer: str, pulls: dict[int, dict]) -> list[dict]:
    """The PRs a range adds, in log order, each with the card id its body names.

    Two bodies can name a card and they are not always the same document: a PR
    body edited after the merge carries the card, and a squash commit body keeps
    the text as it was at the merge. Either one naming a card is evidence about
    that PR, so the id is taken from the PR record first and the commit body
    second — taking only the first lost a card id on two of the PRs measured
    when this was written (#82 and #100 have it only in the commit).
    """
    rows = []
    for commit in commits(repo, older, newer):
        match = PR_SUBJECT.search(commit["subject"])
        if not match:
            continue
        number = int(match.group(1))
        title = PR_SUBJECT.sub("", commit["subject"]).strip()
        pull = pulls.get(number) or {}
        if pull.get("title"):
            title = str(pull["title"]).strip()
        card = ""
        for body in (pull.get("body") or "", commit["body"] or ""):
            found = CARD_ID.search(body)
            if found:
                card = found.group(0)
                break
        rows.append({"pr": number, "title": title, "card": card,
                     "sha": commit["sha"]})
    return rows


def direction(repo: Path, old: str, new: str) -> tuple[str, str, str]:
    """(older, newer, 'forward'|'back'): a promotion can move the pin either way."""
    if not old or old == new:
        return old, new, "forward"
    if is_ancestor(repo, old, new):
        return old, new, "forward"
    if is_ancestor(repo, new, old):
        return new, old, "back"
    raise Refused("diverged", f"{old[:9]} and {new[:9]} are neither's ancestor; the "
                              "notes are a range between two pins on one line, and "
                              "these two have no common line to walk")


def promotion_rows(repo: Path, old: str, new: str, pulls: dict[int, dict]
                   ) -> tuple[str, list[dict], list[dict]]:
    """(direction, added, dropped): what enters and what leaves the served build."""
    older, newer, way = direction(repo, old, new)
    if not older:
        return way, rows_for(repo, older, newer, pulls), []
    if way == "forward":
        return way, rows_for(repo, older, newer, pulls), []
    return way, [], rows_for(repo, older, newer, pulls)


# ------------------------------------------------------------------- the state

def read_state(live: Path, name: str) -> str:
    try:
        return (live / name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def read_record(live: Path) -> dict:
    try:
        return json.loads((live / RECORD_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_state(live: Path, name: str, text: str) -> None:
    """Replace a state file atomically: a half-written pin is a tick with no pin."""
    path = live / name
    path.parent.mkdir(parents=True, exist_ok=True)
    hold = path.with_name(path.name + ".tmp")
    hold.write_text(text, encoding="utf-8")
    hold.replace(path)


def short(sha: str) -> str:
    return sha[:9] if sha else ""


def stamp(now: str | None) -> str:
    if now:
        return now
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------- the notes page

def moved_text(old: str, new: str, way: str, count: int) -> str:
    if not old:
        return f"the first pin, {count} commits into the served line"
    if old == new:
        return "no commit moved; the pin is unchanged"
    if way == "back":
        return f"{count} commits back"
    return f"{count} commits forward"


def render(record: dict, added: list[dict], dropped: list[dict]) -> str:
    """The page a person reads: what the pin is, and what changed at the pin."""
    old, new = record.get("previous") or "", record["pin"]
    lines = [
        "# Beta notes: what this host serves",
        "",
        "The beta is a pinned commit, not a branch. This page is generated by",
        "`testing/promote.py`; a hand edit is overwritten by the next promotion, and",
        "`--check` refuses a page that has drifted from the pin it names.",
        "",
        "| | |",
        "|---|---|",
        f"| served pin | `{new}` |",
        f"| previous pin | {'`' + old + '`' if old else 'none (the host followed `origin/main`)'} |",
        f"| promoted from | `{record.get('ref', '')}` |",
        f"| promoted at | {record.get('promoted_at', '')} |",
        f"| moved | {moved_text(old, new, record.get('direction', ''), record.get('commits', 0))} |",
        f"| PRs | {len(added)} added, {len(dropped)} dropped |",
        f"| card ids read from | {record.get('source', '')} |",
        "",
    ]
    if record.get("direction") == "back":
        lines += [
            f"The pin moved back from `{short(old)}` to `{short(new)}`: the served build is",
            "older than the one it replaces, so nothing was added to it and the PRs below",
            "left it. A promotion to a release snapshot looks like this, and the release",
            "document for that snapshot is the record of what it contains.",
            "",
            "## Added by this promotion",
            "",
            "None: the pin moved back, so no merged PR enters the served build.",
            "",
        ]
    else:
        lines += ["## Added by this promotion", ""]
        if added:
            lines += ["| PR | Title | Card |", "|---|---|---|"]
            lines += [f"| #{row['pr']} | {row['title']} | {row['card'] or '—'} |"
                      for row in added]
        else:
            lines += ["None: no merged PR is between the previous pin and this one."]
        lines += [""]
    if dropped:
        lines += ["## Dropped by this promotion", "",
                  "These merged PRs were in the previous build and are not in this one.",
                  "", "| PR | Title | Card |", "|---|---|---|"]
        lines += [f"| #{row['pr']} | {row['title']} | {row['card'] or '—'} |"
                  for row in dropped]
        lines += [""]
    lines += [
        "## How to read this",
        "",
        "- *Merged* is a squash merge into `main`. *Promoted* is",
        "  `git merge-base --is-ancestor <merge commit> <pin>`: the PR is inside what",
        "  this host serves. *Released* is a tag that carries it. This page reports",
        "  promoted, because that is the state a visitor of this host can observe.",
        "- A card id is printed where the PR body names one (`t_xxxxxxxx`). An em dash",
        "  is a PR body that names no card, not a missing lookup.",
        f"- The range is `{short(old) or '(first pin)'}..{short(new)}` on the line that",
        "  promoted, joined to the merged-PR record. The source line above says whether",
        "  `gh` answered or the squash-commit bodies had to.",
        "",
        RECORD_MARK + json.dumps(record, sort_keys=True) + " -->",
    ]
    return "\n".join(lines) + "\n"


def page_rows(text: str) -> dict[int, str]:
    """PR number -> the card cell printed beside it (`—` when the cell is empty)."""
    out = {}
    for match in re.finditer(r"^\|\s*#(\d+)\s*\|(.*)\|\s*([^|]*?)\s*\|\s*$",
                             text, re.MULTILINE):
        out[int(match.group(1))] = match.group(3) or "—"
    return out


def check_page(repo: Path, live: Path, notes: Path) -> list[str]:
    """Every way a generated page can be wrong, named. Empty means it is true."""
    pin = read_state(live, PIN_FILE)
    try:
        text = notes.read_text(encoding="utf-8")
    except OSError:
        if not pin:
            return []  # branch mode: no page is the correct state
        return [f"no notes page at {notes}"]
    start = text.find(RECORD_MARK)
    if start < 0:
        return [f"{notes.name} carries no promotion record; it was not written by "
                "`testing/promote.py`"]
    end = text.find("-->", start)
    try:
        record = json.loads(text[start + len(RECORD_MARK):end])
    except ValueError:
        return [f"{notes.name} carries a promotion record that does not parse"]

    pin = read_state(live, PIN_FILE)
    record_pin = record.get("pin") or ""
    problems = []
    if not pin:
        if record_pin:
            problems.append("the host is on the bleeding edge (no pin) but the notes "
                            f"page still describes pin {short(record_pin)}; the page "
                            "is drift — remove it or re-pin deliberately")
    elif pin != record_pin:
        problems.append(f"the page states pin {short(record_pin)}, the host's pin is "
                        f"{short(pin)}")

    recorded = {row["pr"]: row for row in record.get("rows") or []}
    dropped = {row["pr"]: row for row in record.get("dropped") or []}
    # The range is re-derived from git alone: no network, same answer twice.
    try:
        older, newer, way = direction(repo, record.get("previous") or "", record_pin)
    except Refused as refused:
        problems.append(f"the recorded range cannot be walked: {refused.detail}")
        return problems
    expected = rows_for(repo, older, newer, {})
    expected_numbers = {row["pr"] for row in expected}
    if way == "back":
        recorded_numbers, dropped_numbers = set(), expected_numbers
    else:
        recorded_numbers, dropped_numbers = expected_numbers, set()
    for number in recorded_numbers - set(recorded):
        problems.append(f"PR #{number} is in the range and not in the page")
    for number in dropped_numbers - set(dropped):
        problems.append(f"PR #{number} left the served build and is not in the page")
    for number in set(recorded) - recorded_numbers:
        problems.append(f"PR #{number} is on the page and not in the range")
    for number in set(dropped) - dropped_numbers:
        problems.append(f"PR #{number} is printed as dropped and did not leave the build")

    # A card id a commit body names must appear on the page. The check reads the
    # commit bodies, which are in git, so this half needs no token; the PR body
    # can only add a card the commit lacks, never remove one.
    body_cards = {row["pr"]: row["card"] for row in expected}
    printed = page_rows(text)
    for number, row in {**recorded, **dropped}.items():
        want = row.get("card") or "—"
        body = body_cards.get(number)
        if body and want == "—":
            problems.append(f"PR #{number} names card {body} in its commit body and "
                            f"— on the page")
        if number not in printed:
            problems.append(f"PR #{number} is recorded and its row is missing from the table")
        elif printed[number] != want:
            problems.append(f"PR #{number} names card {want} in the record and "
                            f"{printed[number]} in the table")
    return problems


# -------------------------------------------------------------------- the act

def demo_tip(repo: Path) -> tuple[str, str]:
    """The ref a commit must be an ancestor of to be promotable.

    The demo ref when the clone has it — it carries main plus whatever Dwight
    committed there, so a tested Dwight sha is promotable — else main. Returns
    (sha, ref) so every refusal can name what it checked against.
    """
    for ref in ("origin/bleeding-edge", "origin/main"):
        try:
            return resolve_commit(repo, ref), ref
        except Refused:
            continue
    raise Refused("no-demo-ref", "the clone has neither origin/bleeding-edge nor "
                               "origin/main; nothing to promote against")


def promote(repo: Path, live: Path, target: str, ref: str, now: str | None,
            notes: Path) -> dict:
    """Write the pin, the record and the page. Returns what a caller prints."""
    if not live.is_dir():
        raise Refused("no-live", f"no deploy checkout at {live}; a promotion is host "
                                 "state, and there is no host here to write it to")
    tip, tip_ref = demo_tip(repo)
    sha = resolve_commit(repo, target)
    if not is_ancestor(repo, sha, tip):
        if ref.startswith("--tag"):
            raise Refused("tag-away-from-main",
                          f"tag {ref.split()[-1]} peels to {short(sha)}, which is not an "
                          f"ancestor of {tip_ref} ({short(tip)}); a tag cut off the "
                          f"trunk is not a servable pin")
        raise Refused("not-an-ancestor",
                      f"{short(sha)} is not an ancestor of {tip_ref} ({short(tip)}). "
                      "The pin must be on the demo: merging is not promoting, and a "
                      "commit the edge does not carry cannot be promoted")
    old = read_state(live, PIN_FILE) or read_state(live, SERVED_FILE)
    pulls, source = merged_pulls(repo)
    way, added, dropped = promotion_rows(repo, old, sha, pulls)
    older, newer, _ = direction(repo, old, sha)
    count = 0
    if older:
        count = int(git(repo, "rev-list", "--count", f"{older}..{newer}").strip())
    record = {"pin": sha, "previous": old, "ref": ref, "promoted_at": stamp(now),
              "direction": way, "commits": count,
              "rows": added, "dropped": dropped, "source": source}
    text = render(record, added, dropped)
    # Write only after every refusal has had its chance: a refused promotion must
    # leave the host exactly as it found it.
    write_state(live, RECORD_FILE, json.dumps(record, indent=1, sort_keys=True) + "\n")
    write_state(live, PIN_FILE, sha + "\n")
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text(text, encoding="utf-8")
    return {"record": record, "added": added, "dropped": dropped, "notes": str(notes),
            "served": read_state(live, SERVED_FILE), "old": old}


def line(out: dict) -> str:
    """One evidence line, the shape a card quotes."""
    record = out["record"]
    return (f"promote: {short(out['old']) or '(none)'} -> {record['pin']} "
            f"({record['ref']}); {len(out['added'])} PRs added, "
            f"{len(out['dropped'])} dropped, {record['commits']} commits "
            f"{'back' if record['direction'] == 'back' else 'forward'}; "
            f"pin written; served={short(out['served']) or '(nothing recorded)'}; "
            f"notes={out['notes']}")


# ------------------------------------------------------------------ self-test

def _seed_repo(base: Path) -> dict:
    """A throwaway repository: three PRs on main, one commit off it, one tag each."""
    repo = base / "repo"
    repo.mkdir()
    env = {**os.environ,
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
           "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}

    def run(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), *args], check=True,
                              capture_output=True, text=True, env=env).stdout.strip()

    run("init", "-q", "-b", "main")
    (repo / "f").write_text("one\n")
    run("add", "f")
    run("commit", "-q", "-m", "feat(one): the first thing (#10)\n\nCard: t_aaaaaaaa")
    first = run("rev-parse", "HEAD")
    (repo / "f").write_text("two\n")
    run("commit", "-q", "-am", "fix(two): the second thing (#11)\n\nCard: t_0ab81c74")
    second = run("rev-parse", "HEAD")
    run("tag", "v1.0")
    (repo / "f").write_text("three\n")
    run("commit", "-q", "-am", "feat(three): the third thing (#12)\n\nCard: t_bbbbbbbb")
    third = run("rev-parse", "HEAD")
    run("checkout", "-q", "-b", "side")
    (repo / "f").write_text("side\n")
    run("commit", "-q", "-am", "feat(side): off main, never servable")
    side = run("rev-parse", "HEAD")
    run("tag", "v-side")
    run("checkout", "-q", "main")
    (repo / "f").write_text("four\n")
    run("commit", "-q", "-am", "chore(four): a direct commit, no PR number")
    fourth = run("rev-parse", "HEAD")
    run("update-ref", "refs/remotes/origin/main", fourth)
    live = base / "live"
    (live / "docs").mkdir(parents=True)
    (live / SERVED_FILE).write_text(first + "\n")
    return {"repo": repo, "live": live, "first": first, "second": second,
            "third": third, "fourth": fourth, "side": side}


def self_test() -> int:
    """Every refusal and every drift the page can carry, planted and caught."""
    failures, passed = [], 0
    base = Path(tempfile.mkdtemp(prefix="promote-selftest-"))
    try:
        case = _seed_repo(base)
        repo, live = case["repo"], case["live"]
        notes = live / NOTES_PATH
        untouched = refs(repo)

        # 1. Forward to the tip: pin written, both PRs above the served commit listed.
        out = promote(repo, live, "origin/main", "--tip", "2026-01-02T03:04:05+00:00", notes)
        pin = read_state(live, PIN_FILE)
        numbers = [row["pr"] for row in out["added"]]
        if pin != case["fourth"]:
            failures.append(f"forward: pin is {short(pin)}, not {short(case['fourth'])}")
        elif numbers != [12, 11]:
            failures.append(f"forward: rows are {numbers}, not [12, 11]")
        elif out["record"]["commits"] != 3:
            failures.append(f"forward: moved {out['record']['commits']} commits, not 3")
        elif "t_0ab81c74" not in notes.read_text():
            failures.append("forward: the card id in the commit body is not on the page")
        elif check_page(repo, live, notes):
            failures.append(f"forward: a fresh page does not check: "
                            f"{check_page(repo, live, notes)}")
        else:
            passed += 1

        # 2. A sha off main is refused, naming the ancestor rule, and moves nothing.
        before = read_state(live, PIN_FILE)
        try:
            promote(repo, live, case["side"], case["side"], None, notes)
            failures.append("off-main: a sha not on main was promoted")
        except Refused as refused:
            if refused.code != "not-an-ancestor":
                failures.append(f"off-main: refused {refused.code}, not not-an-ancestor")
            elif "ancestor of origin/main" not in refused.detail:
                failures.append("off-main: the refusal does not name the ancestor rule")
            elif read_state(live, PIN_FILE) != before:
                failures.append("off-main: the refusal moved the pin anyway")
            else:
                passed += 1

        # 3. A tag that peels off main is refused, naming the sha it peeled to.
        try:
            promote(repo, live, "v-side", "--tag v-side", None, notes)
            failures.append("off-main tag: a tag off main was promoted")
        except Refused as refused:
            if refused.code != "tag-away-from-main":
                failures.append(f"off-main tag: refused {refused.code}, not tag-away-from-main")
            elif short(case["side"]) not in refused.detail:
                failures.append("off-main tag: the refusal does not name the peeled sha")
            else:
                passed += 1

        # 4. A tag on main peels to its commit; moving back reports what left.
        out = promote(repo, live, "v1.0", "--tag v1.0", "2026-01-02T03:04:05+00:00", notes)
        dropped = [row["pr"] for row in out["dropped"]]
        if out["record"]["pin"] != case["second"]:
            failures.append(f"tag: pin is {short(out['record']['pin'])}, not {short(case['second'])}")
        elif out["record"]["direction"] != "back" or dropped != [12]:
            failures.append(f"tag: a backward move reported {dropped}, not [12]")
        elif "moved back" not in notes.read_text():
            failures.append("tag: the page for a backward move does not say it moved back")
        elif check_page(repo, live, notes):
            failures.append(f"tag: the page after a backward move does not check: "
                            f"{check_page(repo, live, notes)}")
        else:
            passed += 1

        clean = notes.read_text()
        row = [ln for ln in clean.splitlines() if ln.startswith("| #12 ")][0]

        # 5a. A table row deleted from the page.
        notes.write_text(clean.replace(row + "\n", ""))
        if not any("PR #12" in problem for problem in check_page(repo, live, notes)):
            failures.append("drift: a deleted table row was not caught")
        else:
            passed += 1

        # 5b. A card id the body names, erased from both the record and the table.
        record = json.loads(json.dumps(read_record(live)))
        for entry in record.get("dropped") or []:
            entry["card"] = ""
        start = clean.find(RECORD_MARK)
        end = clean.find("-->", start)
        planted = (clean[:start] + RECORD_MARK
                   + json.dumps(record, sort_keys=True) + clean[end:])
        planted = planted.replace(row, row.replace("t_bbbbbbbb", "—"))
        notes.write_text(planted)
        caught = any("names card t_bbbbbbbb" in problem
                     for problem in check_page(repo, live, notes))
        notes.write_text(clean)
        if not caught:
            failures.append("drift: a card id the body names, erased from the page, "
                            "was not caught")
        else:
            passed += 1

        # 5c. The host's pin moved under the page.
        (live / PIN_FILE).write_text(case["first"] + "\n")
        if not any("the host's pin is" in problem for problem in check_page(repo, live, notes)):
            failures.append("drift: a pin that moved under the page was not caught")
        else:
            passed += 1
        (live / PIN_FILE).write_text(case["second"] + "\n")

        # 5d. A range row missing from the record the page carries.
        original = notes.read_text()
        trimmed = json.loads(json.dumps(read_record(live)))
        trimmed["dropped"] = []
        start = original.find(RECORD_MARK)
        end = original.find("-->", start)
        notes.write_text(original[:start] + RECORD_MARK
                         + json.dumps(trimmed, sort_keys=True) + original[end:])
        if not any("PR #12" in problem for problem in check_page(repo, live, notes)):
            failures.append("record: a range row dropped from the record was not caught")
        else:
            passed += 1
        notes.write_text(original)

        # 6. The two bodies are joined, and neither one alone is enough: a PR body
        #    edited after the merge names a card the squash commit lacks, and a
        #    squash commit body names one the PR record came back without (that is
        #    what #82 and #100 looked like when this was written).
        commit_only = rows_for(repo, case["first"], case["second"],
                              {11: {"body": "no card in this body"}})
        body_only = rows_for(repo, case["first"], case["second"],
                            {11: {"body": "Card: t_cccccccc"}})
        if [row["card"] for row in commit_only] != ["t_0ab81c74"]:
            failures.append(f"union: a card only the commit body names was lost: {commit_only}")
        elif [row["card"] for row in body_only] != ["t_cccccccc"]:
            failures.append(f"union: a card only the PR body names was lost: {body_only}")
        else:
            passed += 1

        # 7. No deploy checkout: named, not guessed at.
        try:
            promote(repo, base / "absent", "origin/main", "--tip", None, notes)
            failures.append("no live: a promotion with no deploy checkout was made")
        except Refused as refused:
            if refused.code != "no-live":
                failures.append(f"no live: refused {refused.code}, not no-live")
            else:
                passed += 1

        # 7. A name that is not a commit.
        try:
            promote(repo, live, "v-side^{tree}", "v-side^{tree}", None, notes)
            failures.append("not-a-commit: a tree was accepted as a pin")
        except Refused as refused:
            if refused.code != "not-a-commit":
                failures.append(f"not-a-commit: refused {refused.code}")
            else:
                passed += 1

        # 8. Nothing here touched a ref, a tag or a branch.
        if refs(repo) != untouched:
            failures.append("refs: a promotion moved a ref; the script must not tag, "
                            "merge or push")
        else:
            passed += 1
    finally:
        shutil.rmtree(base, ignore_errors=True)

    for failure in failures:
        print(f"FAIL {failure}")
    print(f"promote self-test: {passed} passed, {len(failures)} failed")
    return 1 if failures else 0


# ----------------------------------------------------------------------- entry

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pin what the beta serves, and write the page that says so.")
    parser.add_argument("sha", nargs="?", help="the commit to pin")
    parser.add_argument("--tip", action="store_true", help="pin origin/main")
    parser.add_argument("--tag", metavar="TAG", help="pin the commit a tag peels to")
    parser.add_argument("--notes", action="store_true",
                        help="regenerate the notes page from the recorded promotion")
    parser.add_argument("--check", action="store_true",
                        help="fail when the notes page has drifted from the pin")
    parser.add_argument("--show", action="store_true",
                        help="print the pin, what was served, and whether they agree")
    parser.add_argument("--self-test", action="store_true", help="plant every defect")
    parser.add_argument("--repo", default=str(ROOT), help="the git tree (default: this one)")
    parser.add_argument("--live", default=str(DEFAULT_LIVE), help="the deploy checkout")
    parser.add_argument("--now", default=None,
                        help="the promotion time, ISO-8601 (default: now)")
    args = parser.parse_args(argv)
    repo, live = Path(args.repo), Path(args.live)
    notes = live / NOTES_PATH

    try:
        if args.self_test:
            return self_test()
        if args.show:
            pin, served = read_state(live, PIN_FILE), read_state(live, SERVED_FILE)
            if pin:
                print(f"pin:    {pin}")
                tick = "rebuild" if pin != served else "nothing to do"
            else:
                print("pin:    (none — the host follows origin/bleeding-edge)")
                try:
                    edge = resolve_commit(repo, "origin/bleeding-edge")
                    tick = "rebuild" if served != edge else "nothing to do"
                except Refused:
                    tick = "rebuild"
            print(f"served: {served or '(nothing recorded)'}")
            print(f"next tick: {tick}")
            record = read_record(live)
            if record:
                print(f"promoted: {record.get('ref', '?')} at {record.get('promoted_at', '?')}")
            return 0
        if args.check:
            problems = check_page(repo, live, notes)
            for problem in problems:
                print(f"notes-drift: {problem}")
            if not problems:
                if read_state(live, PIN_FILE):
                    print(f"promote check: {notes} matches the pin and the range")
                else:
                    print("promote check: branch mode — no pin, no page, nothing drifting")
            return 1 if problems else 0
        if args.notes:
            record = read_record(live)
            if not record:
                raise Refused("no-record", f"no promotion record at {live / RECORD_FILE}; "
                                           "there is nothing to regenerate from")
            pulls, source = merged_pulls(repo)
            way, added, dropped = promotion_rows(repo, record.get("previous") or "",
                                                 record["pin"], pulls)
            record.update(rows=added, dropped=dropped, source=source)
            notes.parent.mkdir(parents=True, exist_ok=True)
            notes.write_text(render(record, added, dropped), encoding="utf-8")
            write_state(live, RECORD_FILE, json.dumps(record, indent=1, sort_keys=True) + "\n")
            print(f"promote notes: {notes} regenerated from the {short(record['pin'])} pin")
            return 0
        named = [bool(args.sha), args.tip, bool(args.tag)]
        if sum(named) != 1:
            raise Refused("usage", "name one target: a sha, --tip, or --tag <tag>")
        if args.sha:
            target, ref = args.sha, args.sha
        elif args.tip:
            subprocess.run(["git", "-C", str(repo), "fetch", "--quiet", "origin"],
                           capture_output=True, text=True)
            target, ref = "origin/main", "--tip"
        else:
            target, ref = args.tag, f"--tag {args.tag}"
        print(line(promote(repo, live, target, ref, args.now, notes)))
        return 0
    except Refused as refused:
        print(f"promote refused: {refused}", file=sys.stderr)
        return 2 if refused.code in ("usage", "no-live", "no-record") else 1


if __name__ == "__main__":
    sys.exit(main())
