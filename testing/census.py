#!/usr/bin/env python3
"""census.py — the enforcement half: one implementation, two entry points.

`--tree` runs the deterministic checks this repository already gates on.
`--live URL` runs the same functions against the running server, plus the
checks that only a running server can answer. There is exactly one copy of
each rule: every check below is imported from the gate that owns it
(`site_gates`, `numbers_gate`, `issue_links`, `link_gate`, `refusal_census`,
`live_read`, `data_census`). A check with no reusable function gets one there;
it is never copied here.

The census is not an audit. It cannot judge whether a fallback is honest, and
it does not try. It files one issue per *class* of failure — every instance of
`(case, class)` in one issue — closes that issue once the class has been absent
from two consecutive healthy runs, and creates at most three cards a day. It
never dispatches, promotes, blocks or completes a card.

A create call that returns is not a card created: the board is idempotent on
the class key, so a re-detected class whose earlier card is *done* gets that
card's id back (#417). Only a card carrying this run's id counts in
`cards_created`; a done card holding the class key does not block the refile —
a fresh card is filed under the run-scoped key `census:<case>:<class>#<run>`,
because no CLI move reopens a done card — and a returned open card is reported
as reused, never as created.

A class is `(case, class)`: the gate case that failed (`links-resolve`,
`gaps-matrix-agreement`, `age-arithmetic`) and the failure class the producer
measured — the HTTP status a link answered, the refusal kind a route reported,
or the gate's own name when it measured nothing finer. Its key is
`census:<case>:<class>`, built by `class_key()` and by nothing else, and that
key is the issue's identity *and* the card's idempotency key. The issue body
lists every instance with the value the gate measured, so one root cause is one
issue with sixteen lines, not sixteen issues.

Instance identity is still `sha256(check + "\x00" + subject)[:16]`: the subject
is a route, an item id or a dependency name, never the message, so rewording a
failure cannot open a second issue. The fingerprint is book-keeping (first and
last sighting); it is not the filing key.

State lives in ~/.hermes/state/notthott-census.json, written atomically: the
last run id, every seen fingerprint with its first/last sighting, the cards
created today, and the close candidates. An unreachable server is one finding
of its own, suppresses every live check (no "everything is broken" storm) and
disables closing: a census that cannot see must not claim anything is fixed.

A collector that raises is not a reason to stop the run. The guard files it as
`census:gate-crash:<collector>` carrying the collector's name and the
exception's class and message, then runs the next collector and `apply()`, so
the rest of the night's defects still file. An empty collector set files the
same way, because "nothing ran" is not "checked and clean". Only `Exception`
is caught: `KeyboardInterrupt` and `SystemExit` reach the process.

The board is mutable host state and `wow-site/data/roadmap.json` is a committed
snapshot of it, so the loop that moves the board refreshes the projection in
the same run, after the write. A card created and a projection left stale is a
gate nobody is told about: a refresh that fails exits 3 naming the file, and a
run that created no card does not touch it at all.

Exit codes: 0 clean, 1 findings filed (or found, for --tree), 2 usage, 3 could
not run (no server, no gh auth, an unreadable config, or a board move it could
not project). A collector that raises
is filed like any other finding and the run continues; only a census that
could not run at all is exit 3. A report-only `--live` run exits 0: nothing
was filed, so there is nothing for the scheduler to deliver. Cron treats a
non-zero exit as a failure to notify, so every non-zero path prints its report
on stdout first: exit 1 is a delivered report, not a silent failure.

The tracker of record has to be this checkout's own `origin`. `gh` follows a
renamed repository for `issue view`, but not for `gh issue list --label`: the
filter answers zero rows, so `open_issues()` sees none of the census's issues
while the run still reports healthy. A configured repo that differs refuses
with `repo-not-origin` (exit 3) before any run starts; a tree with no git (the
deploy copy the cron reads) reports the skip instead (#381).

Run:  python3 testing/census.py --tree --json
      python3 testing/census.py --live http://127.0.0.1:8080
      python3 testing/census.py --live URL --file-issues --close-fixed
      python3 testing/census.py --self-test
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = "notthott-census/1"
ROOT = Path(__file__).resolve().parents[1]
TESTING = ROOT / "testing"
DEFAULT_CONFIG = TESTING / "census.toml"
DEFAULT_STATE = Path.home() / ".hermes" / "state" / "notthott-census.json"
DEFAULT_URL = "http://127.0.0.1:8080"
DEFAULT_REPO = "ianweedlun/notthott"
DEFAULT_ASSIGNEE = "default"
DEFAULT_BOARD = "notthott"
DEFAULT_CARD_CAP = 3
DEFAULT_CARD_PRIORITY = 2
GATE_CRASH = "census:gate-crash"
PROJECTION = Path("wow-site") / "data" / "roadmap.json"
FINGERPRINT_RE = re.compile(r"<!-- census-fingerprint: ([0-9a-f]{16}) -->")
KEY_RE = re.compile(r"<!-- census-key: (census:.*?) -->")
SOURCE_RE = re.compile(r"<!-- census-source: (.*?) -->")
HOME_PATH = re.compile(r"/(?:home/[^\s/]+|root)/")


# ------------------------------------------------------------------- findings

@dataclass(frozen=True)
class Finding:
    """One thing the census can see, named by what it is about.

    `check` is the gate's own check id, `<gate>:<case>`. `klass` is the failure
    class the producer measured — a link's HTTP status, a refusal's kind — and
    is empty when the producer measured nothing finer than the gate itself.
    """

    check: str
    subject: str
    evidence: str
    klass: str = ""

    @property
    def case(self) -> str:
        gate, _, case = self.check.partition(":")
        return case or gate

    @property
    def failure_class(self) -> str:
        gate, _, _case = self.check.partition(":")
        return self.klass or gate

    @property
    def key(self) -> str:
        return class_key(self.case, self.failure_class)

    @property
    def fingerprint(self) -> str:
        basis = f"{self.check}\x00{self.subject}".encode("utf-8")
        return hashlib.sha256(basis).hexdigest()[:16]

    def order(self):
        return (self.check, self.subject)


def class_key(case, failure_class) -> str:
    """The one place an issue's identity is built (#97).

    A card carries this key, the issue carries it in `<!-- census-key: … -->`,
    and the self-test holds the two in lockstep: a key the census would never
    compute fails the run instead of looking like a card nobody filed.
    """
    case = " ".join(str(case).split())
    failure_class = " ".join(str(failure_class).split())
    return f"census:{case}:{failure_class}"


@dataclass(frozen=True)
class ClassIssue:
    """Every instance of one `(case, class)`, filed as one issue."""

    case: str
    failure_class: str
    instances: tuple[Finding, ...]

    @property
    def key(self) -> str:
        return class_key(self.case, self.failure_class)

    def order(self):
        return (self.case, self.failure_class)


def group_findings(findings) -> list[ClassIssue]:
    """One issue per `(case, class)`, instances sorted by their own identity."""
    grouped: dict[tuple[str, str], list[Finding]] = {}
    for finding in findings:
        grouped.setdefault((finding.case, finding.failure_class), []).append(finding)
    groups = []
    for (case, failure_class) in sorted(grouped):
        instances = sorted(grouped[(case, failure_class)],
                           key=lambda finding: (finding.subject, finding.check))
        groups.append(ClassIssue(case, failure_class, tuple(instances)))
    return groups


def sanitize(text: str) -> str:
    """A path under this machine's home becomes `<home>/`, before GitHub sees it."""
    return HOME_PATH.sub("<home>/", str(text))


def finding_row(finding: Finding) -> dict:
    return {"check": finding.check, "subject": finding.subject,
            "class": finding.failure_class, "case": finding.case,
            "key": finding.key, "fingerprint": finding.fingerprint,
            "evidence": finding.evidence}


def class_row(group: ClassIssue) -> dict:
    return {"key": group.key, "case": group.case, "class": group.failure_class,
            "instances": [finding_row(finding) for finding in group.instances]}


# --------------------------------------------------------------------- config

@dataclass
class Config:
    url: str = DEFAULT_URL
    repo: str = DEFAULT_REPO
    assignee: str = DEFAULT_ASSIGNEE
    board: str = DEFAULT_BOARD
    card_cap: int = DEFAULT_CARD_CAP
    card_priority: int = DEFAULT_CARD_PRIORITY
    state: Path = DEFAULT_STATE
    timeout: int = 10
    path: Path | None = None

    @classmethod
    def load(cls, path):
        path = Path(path).expanduser()
        values = {}
        if path.is_file():
            try:
                import tomllib
                values = tomllib.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise Unreadable(f"{path}: {exc}") from exc
        known = {name: values[name] for name in values if name in cls.__dataclass_fields__}
        known["state"] = Path(str(known.get("state", DEFAULT_STATE))).expanduser()
        known["path"] = path
        return cls(**known)


class Unreadable(RuntimeError):
    """The census cannot read what it needs, so it cannot decide: exit 3."""


# ---------------------------------------------------------------------- state

@dataclass
class State:
    path: Path
    document: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.document:
            try:
                self.document = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                self.document = {}
            except (OSError, ValueError) as exc:
                raise Unreadable(f"{self.path}: {exc}") from exc
            self.document.setdefault("schema", SCHEMA)
            self.document.setdefault("seen", {})
            self.document.setdefault("cards", {})
            self.document.setdefault("close_candidates", {})
            self.document.setdefault("last_run", "")

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.document, indent=2, sort_keys=True) + "\n"
        handle = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=str(self.path.parent),
            prefix=self.path.name + ".", delete=False)
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(handle.name, self.path)
        finally:
            if not handle.closed:
                handle.close()
            if Path(handle.name).exists():
                Path(handle.name).unlink()


# ------------------------------------------------------------ tracker identity

def parse_remote_slug(url):
    """`OWNER/REPO` from a git remote URL, or "" when it names no such slug.

    Only the shapes git writes for GitHub remotes are read: an `http://`,
    `https://`, `ssh://` or `git://` URL, or the scp-like `git@host:owner/repo`.
    Anything else — a local path, a bare name — answers "", because a slug
    invented from a path would be compared as if it meant something.
    """
    text = str(url or "").strip()
    if not text:
        return ""
    if "://" in text:
        scheme = text.split("://", 1)[0].lower()
        if scheme not in ("http", "https", "ssh", "git"):
            return ""
        path = urlsplit(text).path
    elif re.match(r"^[^/@\s]+@[^/:\s]+:", text):
        path = text.split(":", 1)[1]
    else:
        return ""
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    if len(parts) < 2:
        return ""
    owner, name = parts[-2], parts[-1]
    if name.endswith(".git"):
        name = name[:-4]
    return f"{owner}/{name}" if owner and name else ""


def origin_slug(root, git="git"):
    """The `origin` remote's slug for `root`, or "" when it cannot be compared.

    "" is "no answer", never a pass: a tree with no git (the deploy copy the
    cron runs, `~/notthott-live`) and a checkout with no `origin` both answer it,
    and the caller reports the skip.
    """
    root = Path(root)
    if not root.is_dir():
        return ""
    try:
        done = subprocess.run([git, "-C", str(root), "config", "--get",
                               "remote.origin.url"],
                              capture_output=True, text=True)
    except OSError as exc:
        raise Unreadable(f"repo-origin: cannot run {git!r}: {exc}") from exc
    if done.returncode != 0:
        return ""
    return parse_remote_slug(done.stdout)


def repo_origin_check(root, repo):
    """Refuse a tracker that is not this checkout's own origin (#381).

    `gh` follows a renamed or transferred repository for `issue view`, but the
    `--label` filter on `gh issue list` does not survive that redirect: it
    answers zero rows, so `Tracker.open_issues()` sees none of the census's own
    issues and both `--close-fixed` and the `already_open` dedupe go blind while
    every run still says healthy. Nothing at runtime notices, so a mismatch
    refuses here instead of warning.

    Returns the note the report prints. A comparison that cannot be made — no
    git, no origin, no configured repo — is a named skip, never a pass.
    """
    if not repo:
        return "repo-origin: skipped — no tracker repo is configured"
    slug = origin_slug(root)
    if not slug:
        return (f"repo-origin: skipped — no git origin under {root} to compare "
                f"{repo!r} against; the tracker was not verified")
    if slug != repo:
        raise Unreadable(
            f"repo-not-origin: the tracker of record is {repo!r}, but this "
            f"checkout's origin is {slug!r}. gh's --label filter does not "
            f"survive a repository redirect, so every census issue would be "
            f"invisible and --close-fixed could never close one (#381)")
    return f"repo-origin: {repo} is this checkout's origin"


# -------------------------------------------------------------------- tracker

class Tracker:
    """The GitHub issue tracker, through `gh` and nothing else."""

    def __init__(self, gh, repo, run_id, board=""):
        self.gh = gh
        self.repo = repo
        self.run_id = run_id
        self.board = board

    def _gh(self, *args, stdin=None):
        command = [self.gh, *args]
        if self.repo:
            command += ["--repo", self.repo]
        done = subprocess.run(command, input=stdin, capture_output=True, text=True)
        if done.returncode != 0:
            raise Unreadable(f"{' '.join(command[:3])} failed: "
                             f"{(done.stderr or done.stdout).strip()[:400]}")
        return done.stdout

    def auth_ok(self):
        done = subprocess.run([self.gh, "auth", "status"],
                              capture_output=True, text=True)
        return done.returncode == 0

    def ensure_label(self):
        # A repo without the label refuses `issue create --label census`; the
        # label is part of this census's contract, so it creates it once.
        subprocess.run([self.gh, "label", "create", "census",
                        "--description", "filed by testing/census.py",
                        "--color", "fbca04"] + (["--repo", self.repo] if self.repo else []),
                       capture_output=True, text=True)

    def open_issues(self, source, findings=()):
        """Open issues this census filed for this source, keyed by class key.

        The source is part of the issue's identity. Two sites (the live one and
        a fixture on another port) produce different findings from the same
        keys, and a clean fixture run must never close an issue the live site
        opened.

        An issue filed before keys (`<!-- census-fingerprint: … -->`) is
        claimed by the class of the instance it names, so the run that starts
        filing per class rewrites one legacy issue instead of filing a new one
        beside it. A legacy issue whose instance is gone from this run cannot
        be placed in a class and is left alone.
        """
        raw = self._gh("issue", "list", "--state", "open", "--label", "census",
                       "--json", "number,url,body", "--limit", "500")
        try:
            rows = json.loads(raw or "[]")
        except ValueError as exc:
            raise Unreadable(f"gh issue list is not JSON: {exc}") from exc
        legacy = {finding.fingerprint: finding.key for finding in findings}
        issues = {}
        for row in rows:
            body = row.get("body") or ""
            origin = SOURCE_RE.search(body)
            if not origin or origin.group(1) != sanitize(source):
                continue
            key = KEY_RE.search(body)
            fingerprint = FINGERPRINT_RE.search(body)
            if key:
                issues[key.group(1)] = {"number": row["number"],
                                        "url": row.get("url", ""), "legacy": False}
                continue
            if not fingerprint:
                continue
            fp = fingerprint.group(1)
            claimed = legacy.get(fp, "")
            if claimed and claimed not in issues:
                issues[claimed] = {"number": row["number"],
                                   "url": row.get("url", ""), "legacy": True}
                continue
            # An issue whose instance has disappeared (or a wider set of legacy
            # instances of one class than one class issue can hold) keeps its
            # own key, so the two-run close can retire it instead of leaving it
            # open forever.
            issues[f"legacy:{fp}"] = {"number": row["number"],
                                      "url": row.get("url", ""), "legacy": True}
        return issues

    def file(self, group, source):
        url = self._gh("issue", "create", "--title", issue_title(group),
                       "--body-file", "-", "--label", "census",
                       stdin=issue_body(group, source, self.run_id)).strip()
        number = url.rstrip("/").rsplit("/", 1)[-1]
        return {"number": int(number) if number.isdigit() else number, "url": url}

    def update(self, number, group, source, refused=""):
        self._gh("issue", "edit", str(number), "--title", issue_title(group),
                 "--body-file", "-",
                 stdin=issue_body(group, source, self.run_id, refused=refused))

    def comment(self, number, body):
        self._gh("issue", "comment", str(number), "--body-file", "-", stdin=body)

    def close(self, number, body):
        self._gh("issue", "close", str(number), "--comment", body)


def issue_title(group):
    count = len(group.instances)
    title = (f"census: {group.case}: {group.failure_class} — "
             f"{count} instance{'s' if count != 1 else ''}")
    return title if len(title) <= 240 else title[:237] + "..."


def _instance_line(finding):
    measured = str(finding.evidence).splitlines()[0] if finding.evidence else ""
    return f"- `{sanitize(finding.subject)}` — {sanitize(measured)}"


def refusal_note(why):
    return (f"\n### Card refused\n\nThe board refused this class's card, so the "
            f"issue is the only record of the work:\n\n```\n{sanitize(why)}\n```\n")


def issue_body(group, source, run_id, refused=""):
    instances = "\n".join(_instance_line(finding) for finding in group.instances)
    evidence = "\n\n".join(f"{sanitize(finding.subject)}:\n{sanitize(finding.evidence)}"
                           for finding in group.instances)
    body = (
        f"<!-- census-key: {sanitize(group.key)} -->\n"
        f"<!-- census-case: {sanitize(group.case)} -->\n"
        f"<!-- census-class: {sanitize(group.failure_class)} -->\n"
        f"<!-- census-source: {sanitize(source)} -->\n\n"
        f"The census saw {len(group.instances)} instance(s) of this class on "
        f"`{sanitize(source)}` (run `{run_id}`).\n\n"
        f"**Case:** `{sanitize(group.case)}`\n\n"
        f"**Class:** `{sanitize(group.failure_class)}`\n\n"
        f"### Instances\n\n{instances}\n\n"
        f"### Evidence\n\n```\n{evidence}\n```\n"
    )
    return body + (refusal_note(refused) if refused else "")


def card_title(group):
    count = len(group.instances)
    title = (f"census: {group.case}: {group.failure_class} — "
             f"{count} instance{'s' if count != 1 else ''}")
    return title if len(title) <= 240 else title[:237] + "..."


def card_body(group, issue, source, run_id):
    instances = "\n".join(_instance_line(finding) for finding in group.instances)
    evidence = "\n\n".join(f"{sanitize(finding.subject)}:\n{sanitize(finding.evidence)}"
                           for finding in group.instances)
    return (
        f"Filed by `testing/census.py` run `{run_id}` from {sanitize(source)}.\n\n"
        f"Refs #{issue['number']}\n\n"
        f"- class key: `{sanitize(group.key)}`\n"
        f"- case: `{sanitize(group.case)}`\n"
        f"- class: `{sanitize(group.failure_class)}`\n"
        f"- instances: {len(group.instances)}\n\n"
        f"### Instances\n\n{instances}\n\n"
        f"### Evidence\n\n```\n{evidence}\n```\n"
    )


# ------------------------------------------------------------------- live side

def reachable(base, timeout):
    """(True, "") when the site answers /healthz; (False, why) when it does not."""
    parts = urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Unreadable(f"--live is not an http(s) URL: {base!r}")
    connection = (http.client.HTTPSConnection if parts.scheme == "https"
                  else http.client.HTTPConnection)(
        parts.hostname, parts.port or (443 if parts.scheme == "https" else 80),
        timeout=timeout)
    try:
        connection.request("GET", "/healthz",
                           headers={"User-Agent": f"notthott-census/{SCHEMA}"})
        response = connection.getresponse()
        response.read()
        if response.status == 200:
            return True, ""
        return False, f"/healthz answered {response.status}"
    except OSError as exc:
        return False, str(exc)
    finally:
        connection.close()


# One finding per page a human has to fix. `links-resolve` names the dead
# target it could not reach; the two page-shaped rules name the page whose
# rendering is wrong, and their evidence lists every row that is wrong on it.
# Without this a single root cause (twelve removed items on one page) becomes
# twelve issues, and the first run of the census reads as a storm.
LINK_SUBJECTS = {
    "links-resolve": lambda problem: problem.subject,
    "roadmap-routes": lambda problem: "/roadmap",
    "timeline-rows": lambda problem: "/timeline",
    "dead-anchor-reason": lambda problem: problem.subject,
}


def link_findings(base, root):
    """Every rule `testing/link_gate.py` owns, against the served instance."""
    import link_gate
    site = link_gate.Site(base)
    findings = []
    for name, check in link_gate.CHECKS:
        policy = LINK_SUBJECTS.get(name)
        if policy is None:
            raise Unreadable(f"link_gate gained a check the census cannot "
                             f"fingerprint: {name!r}")
        problems, _note = check(site, root)
        for problem in problems:
            subject = getattr(problem, "subject", None)
            if not subject:
                raise Unreadable(
                    f"link_gate.{name} returned a failure with no subject; the "
                    "census fingerprints the subject, never the message, and "
                    "will not guess it from prose")
            findings.append(Finding(f"link:{name}", str(policy(problem)),
                                    str(problem),
                                    klass=str(getattr(problem, "klass", "") or "")))
    return findings


def refusal_findings(base):
    """Every rule `testing/refusal_census.py` owns, against the served instance."""
    import refusal_census as rc
    pages = rc.probe_live(base)
    moment = rc.utc_now()
    findings = []
    report = rc.Census()
    for route in rc.CENSUS:
        page = pages.get(route.path)
        if page is None:
            findings.append(Finding("refusal:route-answers", route.path,
                                    f"{route.path} was not probed",
                                    klass="not-probed"))
            continue
        status, body = page
        record = rc.read_page(route, status, body, moment, tolerance=1)
        report.records.append(record)
        for check, detail in rc.check_record(route, record, 1):
            findings.append(Finding(f"refusal:{check}", route.path, detail,
                                    klass=record.klass))
    for check, detail in rc.check_documented_bounds():
        findings.append(Finding(f"refusal:{check}", "docs/AH-CONTRACT.md", detail))
    try:
        for check, detail in rc.check_gaps(report, pages["/gaps"][1]):
            findings.append(Finding(f"refusal:{check}", "/gaps", detail))
    except rc.GateGap as gap:
        findings.append(Finding("refusal:gaps-freshness", "/gaps", str(gap)))
    return findings


def read_findings(base, root, timeout):
    """Every rule `testing/live_read.py` owns, against the served instance.

    The two failures here are the ones a visitor sees and the link/refusal
    checks cannot: a published route that stopped answering, and a fact cell
    filled with a placeholder instead of the value.
    """
    import live_read
    try:
        return [Finding(f"live:{check}", subject, evidence)
                for check, subject, evidence in live_read.findings(base, root, timeout)]
    except live_read.Unreadable as gap:
        raise Unreadable(str(gap)) from gap


def merge_duplicates(findings):
    """One finding per fingerprint: the same subject seen twice is one issue."""
    merged = {}
    order = []
    for finding in findings:
        key = finding.fingerprint
        if key not in merged:
            merged[key] = finding
            order.append(key)
            continue
        first = merged[key]
        lines = []
        for line in (first.evidence + "\n" + finding.evidence).splitlines():
            if line not in lines:
                lines.append(line)
        merged[key] = Finding(first.check, first.subject, "\n".join(lines),
                              first.klass or finding.klass)
    return [merged[key] for key in order]


def _gate_crash(collector, exc):
    """The finding for a collector that could not run.

    The key is `census:gate-crash:<collector>`: one issue per collector that
    failed, so a broken gate is visible as itself and not as a site defect.
    The evidence carries the exception's class and message, which is the only
    thing that says why the collector stopped.
    """
    detail = f"{type(exc).__name__}: {exc}".rstrip()
    return Finding(GATE_CRASH, collector,
                  f"{detail}\nthis collector did not run, so nothing it would "
                  f"have checked was checked", klass=collector)


def _guarded(collector, fn, args, kwargs):
    """Run one collector; a crash becomes a finding and the run continues.

    Only `Exception` is caught. KeyboardInterrupt and SystemExit are the
    interpreter's to raise and must not be hidden behind a finding.
    """
    try:
        return list(fn(*args, **kwargs)), False
    except Exception as exc:  # noqa: BLE001 - a crashed collector is a finding
        return [_gate_crash(collector, exc)], True


def _live_collectors(base, root, timeout):
    """The live checks this run owes, each one under its own guard."""
    return (
        ("link_findings", link_findings, (base, root), {}),
        ("refusal_findings", refusal_findings, (base,), {}),
        ("read_findings", read_findings, (base, root, timeout), {}),
    )


def live_findings(base, root, timeout):
    """Every live check, with a crash in one of them filed rather than fatal.

    Returns `(findings, healthy, crashed)`. `healthy` is false when the site
    did not answer *or* a collector did not run: either way the run is not a
    clean run, and nothing may be closed on its word. `crashed` is false only
    when the site answered and every collector ran, so the caller can tell
    "could not see the site" (exit 3) from "checked, and here is what broke"
    (a finding, filed like any other).
    """
    ok, why = reachable(base, timeout)
    if not ok:
        # One finding, not one per route. See the docstring: a census that
        # cannot see suppresses every live check and disables closing.
        return ([Finding("live", base, f"no site answered at {base}: {why}")],
                False, False)
    collectors = _live_collectors(base, root, timeout)
    if not collectors:
        # An empty registry is not "checked and clean": nothing ran, so the
        # bill of health would be a lie. It files exactly what a crash files.
        return ([_gate_crash("collectors", RuntimeError(
            "the census has no live collectors; nothing was checked"))],
            False, True)
    findings = []
    crashed = False
    for name, fn, args, kwargs in collectors:
        collected, here = _guarded(name, fn, args, kwargs)
        findings.extend(collected)
        crashed = crashed or here
    return merge_duplicates(findings), not crashed, crashed


def _unguarded_live_findings(base, root, timeout):
    """The live collectors composed with no guard.

    Kept only for the self-test: it proves a planted crash is fatal here and
    the guard is what stops it. With the guard gone the exception reaches the
    caller and `apply()` never runs.
    """
    findings = []
    for _name, fn, args, kwargs in _live_collectors(base, root, timeout):
        findings.extend(fn(*args, **kwargs))
    return findings


# ------------------------------------------------------------------- tree side

def site_gate_findings(ctx, only=""):
    import site_gates as sg
    findings = []
    for result in sg.case_results(ctx, only):
        if result["outcome"] == "pass":
            continue
        evidence = f"expected: {result['expected']}\ngot: {result['got']}"
        if result.get("artifact"):
            evidence += f"\nartifact: {result['artifact']}"
        findings.append(Finding(f"site-gates:{result['case']}", result["case"],
                                evidence))
    return findings


def numbers_findings(ctx):
    import numbers_gate as ng
    return [Finding(f"numbers:{rule}", str(where), str(detail))
            for rule, where, detail in ng.check(ctx)]


def issue_link_findings():
    import issue_links
    numbers, _problems = issue_links.baseline()
    problems, _covered, _planted = issue_links.check_cases()
    findings = [Finding("issue-links:fixtures", "testing/issue_links.py", line)
                for line in problems]
    return findings, {"issue-links": f"{len(numbers)} pre-rule merge(s) recorded"}


def data_census_findings():
    """The data census t_57fe7cbc owns, when this tree carries it."""
    try:
        import data_census as dc
    except ImportError:
        return [], {"data-census": "not in this tree (t_57fe7cbc)"}
    try:
        document = dc.census()
        findings = []
        for row in document.get("rows") or []:
            if row.get("status") in ("bad", "stale"):
                findings.append(Finding(f"data-census:{row['id']}", str(row["id"]),
                                        str(row.get("detail", row.get("status")))))
        doc = ROOT / dc.DOC
        problems = dc.check_doc(doc.read_text(encoding="utf-8")) if doc.is_file() else []
        for problem in problems:
            subject = problem.split(":", 1)[1].split(" ", 1)[0] if ":" in problem else dc.DOC
            findings.append(Finding("data-census:doc", subject, problem))
        return findings, {"data-census": f"{len(document.get('rows') or [])} rows"}
    except Exception as exc:  # noqa: BLE001 - a gate that cannot run is a gap
        raise Unreadable(f"data_census could not run: {exc}") from exc


def tree_findings(root):
    """Every deterministic check CI gates on, through the gates' own functions."""
    import site_gates as sg
    module_dir = Path(getattr(sg, "DEFAULT_MODULE"))
    fixture = Path(getattr(sg, "DEFAULT_FIXTURE"))
    client_fixture = Path(getattr(sg, "CLIENT_FIXTURE"))

    def run(_args):
        ctx = sg.load_context(module_dir, fixture, client_fixture=client_fixture)
        return (site_gate_findings(ctx)
                + numbers_findings(ctx))

    # The gates resolve the client build and the import home from NOTTHOTT_HOME;
    # this wrapper is the same one their own entry points use.
    holder = type("Args", (), {"client_fixture": client_fixture})()
    # The gate cases print their own PASS lines, and the crash fixture logs the
    # engine's stderr; with --json the census owns its output, and cron reads an
    # empty stdout as "nothing to report". Both streams are captured here and
    # summarised; a failing case carries its own evidence.
    captured, noise = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(noise):
        findings = sg._with_fixture_home(run, holder)
    issue_findings, notes = issue_link_findings()
    notes["site-gates"] = f"{len(sg.CASES)} case(s), {len(findings)} finding(s)"
    findings += issue_findings
    data_findings, data_notes = data_census_findings()
    findings += data_findings
    notes.update(data_notes)
    return findings, notes


# ------------------------------------------------------------------ lifecycle

def utc_stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_id():
    return datetime.now(timezone.utc).strftime("r-%Y%m%dT%H%M%SZ-") + secrets.token_hex(2)


def today():
    return datetime.now().astimezone().date().isoformat()


def run_scoped_key(key, run_id_value):
    """The refile key for a class whose card is done (#417).

    `census:<case>:<class>#<run>` collides with neither the class key nor
    another run's refile, so the create call behind it always makes a card.
    """
    return f"{key}#{run_id_value}"


def card_created_by(task, run_id_value):
    """True when the task dict is a card this run's create call wrote (#417).

    The board is idempotent on the key: an existing non-archived card comes
    back whole on a hit, shaped exactly like a fresh create, so the return
    value alone cannot say which happened. The card body census writes names
    the run that filed it, so the run's own id inside the returned body is
    the proof — a body carrying another run's id is an older card handed
    back, whatever its status. A task with no readable body proves nothing
    and counts as not created: an unprovable create is never reported as
    work the board gained.
    """
    body = task.get("body") if isinstance(task, dict) else None
    if not isinstance(body, str) or not body:
        return False
    return f"run `{run_id_value}`" in body


def create_card(hermes, board, assignee, priority, group, issue, source,
                run_id_value, key):
    """Create this class's card under the key the census computed for it.

    `key` is passed in, never rebuilt here: the card's idempotency key and the
    issue's identity are the same string, so a card can only carry a key the
    census computed for a class it is filing (#97) — or, for a refile after a
    done card (#417), its run-scoped variant.

    Returns the task dict the CLI printed. The return value is *not* a
    creation: on an idempotency hit the board hands back an older card under
    the same key, so callers prove the create with `card_created_by` (#417).
    """
    if key != group.key and key != run_scoped_key(group.key, run_id_value):
        raise Unreadable(f"card key {key!r} is not the class key {group.key!r} "
                         f"nor its run-scoped refile")
    command = [hermes, "kanban", "--board", board, "create",
               "--assignee", assignee, "--priority", str(priority),
               "--idempotency-key", key,
               "--body-file", "-", "--json", card_title(group)]
    done = subprocess.run(command, input=card_body(group, issue, source, run_id_value),
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise Unreadable(f"hermes kanban create failed: "
                         f"{(done.stderr or done.stdout).strip()[:400]}")
    try:
        task = json.loads(done.stdout)
    except ValueError as exc:
        raise Unreadable(f"hermes kanban create returned no readable task: "
                         f"{done.stdout.strip()[:200]!r}") from exc
    if not isinstance(task, dict) or not task.get("id"):
        raise Unreadable(f"hermes kanban create returned no card id: "
                         f"{done.stdout.strip()[:200]!r}")
    return task


def verify_card_keys(created, groups):
    """Every created card carries a key this run computed, or the run fails.

    A card carrying a key the census never produces would look, on the next
    run, like a card nobody filed — the dedupe misses silently and the board
    duplicates the work (#97). The row's `key` is always the class key; a
    run-scoped refile (#417) records its actual board key in `idempotency_key`
    and is checked against the class it claims to serve.
    """
    expected = {group.key for group in groups}
    for row in created:
        key = row.get("key")
        used = row.get("idempotency_key", key)
        if key not in expected:
            raise Unreadable(
                f"a card was created with key {key!r}, which this run "
                f"did not compute; computed: {sorted(expected)}")
        run = row.get("run", "")
        if used != key and not (run and used == run_scoped_key(key, run)):
            raise Unreadable(
                f"a card filed for class {key!r} carries board key {used!r}, "
                f"which is neither that key nor its run-scoped refile")


def refuse_card(tracker, actions, issue, group, source, run, key, detail):
    """Record a card the board refused; the filed issue keeps the record (#79).

    The issue is filed and is the durable record; a board that refuses the
    card must not erase that, and the refusal is part of the record a reader
    needs.
    """
    actions.setdefault("card_errors", []).append(
        {"key": key, "issue": issue["number"], "detail": detail})
    tracker.comment(
        issue["number"],
        f"census: the card for this class was refused in run "
        f"`{run}` — {detail}")
    tracker.update(issue["number"], group, source, refused=detail)


def file_card(tracker, args, cfg, group, issue, source, run, key,
              created_today, actions):
    """Create this class's card and record what the board actually did.

    Every outcome lands in `actions`; the create's return value is never
    trusted as a creation (#417), because the board is idempotent on the key
    and hands an older card back on a hit. Only a task whose body carries
    this run's id (`card_created_by`) is counted in `cards_created`. A done
    card holding the class key triggers a refile under the run-scoped key —
    the recorded choice, because no CLI move reopens a done card. An open
    card holding the class key means the work is already on the board: it is
    reported as reused and commented on the issue, never counted.
    """
    try:
        task = create_card(args.hermes, cfg.board, cfg.assignee,
                           cfg.card_priority, group, issue, source,
                           run, key)
    except Unreadable as exc:
        refuse_card(tracker, actions, issue, group, source, run, key,
                    str(exc))
        return
    if card_created_by(task, run):
        # The create wrote this card: the board gained work, the count is
        # honest.
        created_today.append(key)
        actions["cards_created"].append(
            {"key": key, "issue": issue["number"],
             "card": task.get("id", ""), "idempotency_key": key,
             "run": run})
        return
    if task.get("status") == "done":
        # #417: a re-detected class whose earlier card is done gets that
        # card back instead of a new one. Refile under a run-scoped key,
        # which collides with no earlier card.
        scoped = run_scoped_key(key, run)
        replaced = task.get("id", "")
        try:
            task = create_card(args.hermes, cfg.board, cfg.assignee,
                               cfg.card_priority, group, issue, source,
                               run, scoped)
        except Unreadable as exc:
            refuse_card(tracker, actions, issue, group, source, run, key,
                        str(exc))
            return
        if card_created_by(task, run):
            created_today.append(scoped)
            actions["cards_created"].append(
                {"key": key, "issue": issue["number"],
                 "card": task.get("id", ""), "idempotency_key": scoped,
                 "run": run, "replaces": replaced})
        else:
            # Only a reused --run-id could land here: a card under this
            # run's scoped key that this run did not write. Count nothing,
            # claim nothing.
            actions.setdefault("cards_reused", []).append(
                {"key": key, "issue": issue["number"],
                 "card": task.get("id", ""),
                 "status": task.get("status", "")})
        return
    # An open card already holds the class key: the work is on the board.
    # Nothing was created, so nothing is counted — say so instead of
    # claiming the board gained work it did not (#417).
    actions.setdefault("cards_reused", []).append(
        {"key": key, "issue": issue["number"],
         "card": task.get("id", ""),
         "status": task.get("status", "")})
    tracker.comment(
        issue["number"],
        f"census: the card for this class is already open "
        f"({task.get('id', '?')}, {task.get('status', '?')}) — "
        f"no card was created in run `{run}` (#417).")


def apply(state, findings, source, healthy, args, cfg) -> dict:
    """File, comment, close and create cards; return the actions and exit code."""
    actions = {"filed": [], "already_open": [], "updated": [], "closed": [],
               "cards_created": [], "cards_reused": [],
               "card_cap_reached": [], "card_errors": []}
    run = args.run_id
    groups = group_findings(findings)
    tracker = None
    if args.file_issues or args.close_fixed:
        if not args.gh:
            raise Unreadable("no gh on PATH; the census cannot read or write issues")
        tracker = Tracker(args.gh, args.repo or cfg.repo, run, cfg.board)
        if not tracker.auth_ok():
            raise Unreadable("gh is not authenticated (gh auth status is red)")

    open_issues = tracker.open_issues(source, findings) if tracker else {}
    current = {group.key for group in groups}

    if args.file_issues:
        if tracker is None:
            raise Unreadable("--file-issues needs a tracker")
        tracker.ensure_label()
        for group in sorted(groups, key=ClassIssue.order):
            key = group.key
            if key in open_issues:
                issue = open_issues[key]
                # The class is open; this run's instances are the truth, so the
                # body is rewritten rather than a second issue filed.
                tracker.update(issue["number"], group, source)
                actions["already_open"].append(
                    {"key": key, "number": issue["number"], "url": issue["url"],
                     "instances": len(group.instances),
                     "legacy": issue.get("legacy", False)})
                actions["updated"].append(
                    {"key": key, "number": issue["number"],
                     "instances": len(group.instances)})
                continue
            issue = tracker.file(group, source)
            actions["filed"].append({"key": key, **issue})
            open_issues[key] = issue
            created_today = state.document["cards"].setdefault(today(), [])
            if len(created_today) < cfg.card_cap:
                file_card(tracker, args, cfg, group, issue, source, run, key,
                          created_today, actions)
            else:
                actions["card_cap_reached"].append(
                    {"key": key, "issue": issue["number"]})
                tracker.comment(
                    issue["number"],
                    f"census: card cap reached ({cfg.card_cap}/day). The issue is "
                    f"filed; no card was created for it in run `{run}`.")
        verify_card_keys(actions["cards_created"], groups)

    # Closing needs two consecutive healthy runs, and only healthy runs count.
    previous = state.document.get("previous_healthy_run") or ""
    if not healthy:
        # A run that could not see breaks the pair: the next healthy run is the
        # first of a new pair, not the second of an old one.
        state.document["close_candidates"] = {}
        state.document["previous_healthy_run"] = ""
        previous = ""
    elif args.close_fixed and tracker:
        candidates = state.document["close_candidates"]
        for key, issue in sorted(open_issues.items()):
            if key in current:
                candidates.pop(key, None)
                continue
            if candidates.get(key) and candidates[key] == previous:
                tracker.close(
                    issue["number"],
                    f"census: closed by run `{run}` — class `{key}` had no "
                    f"instance in two consecutive healthy runs (`{previous}`, "
                    f"`{run}`).")
                actions["closed"].append({"key": key, **issue})
                candidates.pop(key, None)
            else:
                candidates[key] = run
        for key in list(candidates):
            if key not in open_issues:
                candidates.pop(key, None)
    if healthy:
        state.document["previous_healthy_run"] = run

    # Book-keeping: first/last sighting per fingerprint, pruned after 30 days.
    seen = state.document["seen"]
    stamp = utc_stamp()
    for finding in findings:
        row = seen.setdefault(finding.fingerprint,
                              {"check": finding.check, "subject": finding.subject,
                               "first": stamp})
        row["last"] = stamp
    for fp in list(seen):
        if fp not in current and _days_old(seen[fp].get("last", "")) > 30:
            seen.pop(fp)
    state.document["last_run"] = run
    state.document["last_healthy_run"] = run if healthy else state.document.get(
        "last_healthy_run", "")
    state.document["last_source"] = source
    return actions


def projection_root(root, explicit=""):
    """The checkout whose committed projection a board move has to refresh.

    The board is host state, but the projection is a committed file. The hourly
    census runs from the deploy extract (`git archive <pin>`, no `.git`), where
    a write would only be thrown away by the next deploy tick, so the working
    checkout is the target. An explicit path wins (a worker's own worktree, a
    self-test fixture); then `$NOTTHOTT_REPO`; then the tree the census runs
    from when it is itself a checkout; then `~/notthott`, the canonical one.
    """
    if explicit:
        candidate = Path(explicit).expanduser()
        if not (candidate / PROJECTION).is_file():
            raise Unreadable(
                f"--projection-root {candidate} holds no {PROJECTION}")
        return candidate
    candidates = []
    env = os.environ.get("NOTTHOTT_REPO")
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(Path(root))
    candidates.append(Path.home() / "notthott")
    looked = []
    for candidate in candidates:
        if str(candidate) in looked:
            continue
        looked.append(str(candidate))
        if (candidate / ".git").exists() and (candidate / PROJECTION).is_file():
            return candidate
    raise Unreadable(
        f"the board moved but no checkout holding {PROJECTION} was found "
        f"(looked in {', '.join(looked)}); the projection is stale and needs "
        f"`python3 testing/roadmap_snapshot.py --write`")


def board_database(args, cfg):
    """The database this run's cards went into: --board-db, the env, else the slug's."""
    explicit = getattr(args, "board_db", "") or os.environ.get("HERMES_KANBAN_DB")
    if explicit:
        return str(Path(explicit).expanduser())
    return str(Path.home() / ".hermes" / "kanban" / "boards" / cfg.board / "kanban.db")


def refresh_projection(args, cfg, actions):
    """Refresh the projection the cards this run created just made stale.

    Only a created card moves the board: a refused card and the daily cap write
    nothing, and neither gets here. The refresh compares the board's hash with
    the committed one, so a run whose board already matches is a no-op rather
    than a rewrite with a new `generated_at`. A failure is the census's own —
    the caller exits 3 naming the file — never a green run over a projection
    that no longer matches the board it shows.
    """
    import roadmap_snapshot

    root = projection_root(Path(args.root), getattr(args, "projection_root", "") or "")
    path = root / PROJECTION
    try:
        changed, before, after = roadmap_snapshot.refresh(
            root, board_database(args, cfg))
    except (roadmap_snapshot.RoadmapError, OSError) as exc:
        raise Unreadable(
            f"the census created {len(actions['cards_created'])} card(s) but "
            f"{path} is stale and could not be refreshed: {exc}") from exc
    return {"path": str(path), "root": str(root), "changed": changed,
            "before": before or "", "after": after}


def _days_old(stamp):
    try:
        moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return 0
    return (datetime.now(timezone.utc) - moment).days


# --------------------------------------------------------------------- report

def human_report(mode, source, findings, healthy, actions, notes, crashed=False):
    lines = []
    groups = group_findings(findings)
    head = (f"census {mode} {source}: {len(findings)} finding(s) in "
            f"{len(groups)} class(es)")
    if actions:
        head += (f"; {len(actions['filed'])} filed, "
                 f"{len(actions['already_open'])} already open, "
                 f"{len(actions['closed'])} closed, "
                 f"{len(actions['cards_created'])} card(s) created")
        reused = len(actions.get("cards_reused", []))
        if reused:
            head += f", {reused} card(s) already open"
    lines.append(head)
    for group in groups:
        lines.append(f"  {group.key}  {len(group.instances)} instance(s)")
        for finding in group.instances:
            lines.append(f"      {finding.subject}")
            for line in str(finding.evidence).splitlines()[:4]:
                lines.append(f"        {line}")
    for row in actions.get("card_cap_reached", []):
        lines.append(f"  card cap reached: #{row['issue']} ({row['key']})")
    # A card the board handed back instead of making (#417): the issue is
    # filed, the work is already on the board, and the run created nothing.
    for row in actions.get("cards_reused", []):
        lines.append(f"  card already open: #{row['issue']} ({row['key']}) — "
                     f"{row.get('card', '?')} ({row.get('status', '?')}) "
                     f"holds the class key; nothing was created")
    # A refused card is a finding the census already knows about (#79): the
    # report is what cron delivers, so the reason has to travel in it.
    for row in actions.get("card_errors", []):
        lines.append(f"  card refused: #{row['issue']} ({row['key']}) — "
                     f"{row['detail']}")
    projection = actions.get("projection")
    if projection:
        movement = "refreshed" if projection["changed"] else "already current"
        lines.append(f"  projection: {projection['path']} {movement} "
                     f"({projection['before'][:12] or 'none'} -> "
                     f"{projection['after'][:12]})")
    if not healthy:
        if crashed:
            lines.append("  a collector crashed; its census:gate-crash finding "
                         "names what did not run, and nothing may be closed "
                         "in this run")
        else:
            lines.append("  the site did not answer: every live check is "
                         "suppressed and nothing may be closed in this run")
    for name, note in sorted(notes.items()):
        lines.append(f"  note {name}: {note}")
    return "\n".join(lines)


def document(mode, source, run, findings, healthy, actions, notes, skipped):
    stamp = utc_stamp()
    return {
        "schema": SCHEMA,
        "header": {
            "mode": mode,
            "source": source,
            "generated_at": stamp,
            "content_checked_at": stamp,
            "run": run,
            "healthy": healthy,
        },
        "findings": [finding_row(finding) for finding in
                     sorted(findings, key=Finding.order)],
        "classes": [class_row(group) for group in group_findings(findings)],
        "actions": actions,
        "notes": notes,
        "skipped": skipped,
    }


# ------------------------------------------------------------------ self-test

FAKE_GH = '''#!/usr/bin/env python3
"""A `gh` shaped exactly like the calls census makes, against a JSON store."""
import json, os, sys
from pathlib import Path
store = Path(os.environ["CENSUS_FAKE_GH_STORE"])
data = json.loads(store.read_text()) if store.is_file() else {"issues": [], "next": 100}
args = sys.argv[1:]
def save():
    store.write_text(json.dumps(data, indent=2))
def body_from(argv):
    if "--body-file" in argv:
        at = argv.index("--body-file")
        if argv[at + 1] == "-":
            return sys.stdin.read()
        return Path(argv[at + 1]).read_text()
    return ""
def flag(argv, name, default=""):
    return argv[argv.index(name) + 1] if name in argv else default
if args[:2] == ["auth", "status"]:
    sys.exit(0)
if args[:2] == ["label", "create"]:
    sys.exit(0)
if args[:2] == ["issue", "list"]:
    print(json.dumps([{"number": row["number"], "url": row["url"],
                       "body": row["body"]} for row in data["issues"]
                      if row["state"] == "open"]))
    sys.exit(0)
if args[:2] == ["issue", "create"]:
    number = data["next"]; data["next"] += 1
    row = {"number": number, "url": f"https://example.invalid/issues/{number}",
           "title": flag(args, "--title"), "body": body_from(args), "state": "open"}
    data["issues"].append(row); save()
    print(row["url"]); sys.exit(0)
if args[:2] == ["issue", "edit"]:
    for row in data["issues"]:
        if str(row["number"]) == args[2]:
            if "--title" in args:
                row["title"] = flag(args, "--title")
            if "--body-file" in args:
                row["body"] = body_from(args)
            row["edits"] = row.get("edits", 0) + 1
    save(); sys.exit(0)
if args[:2] == ["issue", "comment"]:
    for row in data["issues"]:
        if str(row["number"]) == args[2]:
            row.setdefault("comments", []).append(flag(args, "--body") or body_from(args))
    save(); sys.exit(0)
if args[:2] == ["issue", "close"]:
    for row in data["issues"]:
        if str(row["number"]) == args[2]:
            row["state"] = "closed"
            row.setdefault("comments", []).append(flag(args, "--comment"))
    save(); sys.exit(0)
sys.exit(f"fake gh: unhandled {args}")
'''

FAKE_HERMES = '''#!/usr/bin/env python3
"""A `hermes kanban` shaped like the create call census makes.

The real CLI prints the whole task dict on create, and on an idempotency hit
it hands the existing card's dict back — done card included (#417) — shaped
exactly like a fresh create. So the fake returns {id, title, body, status}
on both paths and never a bare id: the census proves its creates from the
returned body, and that proof has to be testable.
"""
import json, os, sys
from pathlib import Path
store = Path(os.environ["CENSUS_FAKE_HERMES_STORE"])
data = json.loads(store.read_text()) if store.is_file() else {"cards": []}
args = sys.argv[1:]
def flag(name, default=""):
    return args[args.index(name) + 1] if name in args else default
def task_dict(card):
    return {"id": card["id"], "title": card.get("title", ""),
            "body": card.get("body", ""),
            "status": card.get("status", "ready")}
if "create" in args:
    refusal = os.environ.get("CENSUS_FAKE_HERMES_REFUSE", "")
    if refusal:
        sys.exit(refusal)
    key = flag("--idempotency-key")
    for card in data["cards"]:
        # The real lookup skips archived cards; anything else — ready,
        # running, done — comes back whole instead of a new card (#417).
        if card["idempotency_key"] == key and card.get("status") != "archived":
            print(json.dumps(task_dict(card))); sys.exit(0)
    card = {"id": f"t_{len(data['cards']) + 1:08x}",
            "idempotency_key": key, "title": args[-1],
            "body": sys.stdin.read() if "--body-file" in args else "",
            "status": "ready"}
    data["cards"].append(card); store.write_text(json.dumps(data, indent=2))
    # The real CLI writes the card into the board database; a fake that only
    # wrote a JSON store could never move a fingerprint, and the refresh hook
    # is exactly what reads it.
    board_db = os.environ.get("CENSUS_FAKE_HERMES_BOARD_DB", "")
    if board_db:
        import sqlite3
        connection = sqlite3.connect(board_db)
        try:
            connection.execute(
                "INSERT OR REPLACE INTO tasks (id, status, title) VALUES (?, ?, ?)",
                (card["id"], card["status"], card["title"]))
            connection.commit()
        finally:
            connection.close()
    print(json.dumps(task_dict(card))); sys.exit(0)
sys.exit(f"fake hermes: unhandled {args}")
'''


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


@contextlib.contextmanager
def patched(**replacements):
    """Temporarily replace module globals for a self-test canary."""
    saved = {name: globals()[name] for name in replacements}
    globals().update(replacements)
    try:
        yield
    finally:
        globals().update(saved)


def self_test():
    """The lifecycle, with a fake tracker: no network and no board pollution."""
    import issue_links

    failures = 0
    canaries = []

    def check(label, condition, detail=None):
        nonlocal failures
        canaries.append(label)
        if condition:
            print(f"PASS {label}")
        else:
            failures += 1
            print(f"FAIL {label}: {detail}")

    with tempfile.TemporaryDirectory(prefix="census-selftest-") as tmp:
        tmp = Path(tmp)
        gh = tmp / "gh"
        hermes = tmp / "hermes"
        _write_executable(gh, FAKE_GH)
        _write_executable(hermes, FAKE_HERMES)
        os.environ["CENSUS_FAKE_GH_STORE"] = str(tmp / "issues.json")
        os.environ["CENSUS_FAKE_HERMES_STORE"] = str(tmp / "cards.json")
        os.environ.pop("CENSUS_FAKE_HERMES_REFUSE", None)

        cfg = Config(state=tmp / "state.json", repo="", card_cap=3)
        cfg.board = "selftest"

        def issues():
            path = Path(os.environ["CENSUS_FAKE_GH_STORE"])
            return json.loads(path.read_text())["issues"] if path.is_file() else []

        def cards():
            path = Path(os.environ["CENSUS_FAKE_HERMES_STORE"])
            return json.loads(path.read_text())["cards"] if path.is_file() else []

        def reset(document=None):
            Path(cfg.state).write_text(json.dumps(document or {
                "schema": SCHEMA, "seen": {}, "cards": {},
                "close_candidates": {}, "last_run": ""}))

        def run(findings, healthy=True, file_issues=True, close_fixed=True,
                run="r-test-1", source="fixture://site"):
            state = State(cfg.state)
            args = type("Args", (), {
                "run_id": run, "file_issues": file_issues,
                "close_fixed": close_fixed, "gh": str(gh),
                "hermes": str(hermes), "repo": ""})()
            actions = apply(state, findings, source, healthy, args, cfg)
            state.save()
            return actions

        # ---------------------------------------------------------- identity
        first = Finding("link:links-resolve", "/credits",
                        "/credits answers 404 (linked from /)", klass="404")
        same_after_reword = Finding("link:links-resolve", "/credits",
                                    "/credits did not answer: HTTP 404", klass="404")
        check("fingerprint ignores the message",
              first.fingerprint == same_after_reword.fingerprint,
              f"{first.fingerprint} != {same_after_reword.fingerprint}")
        check("a class key is `<case>:<class>`, not a hash (#97)",
              first.key == "census:links-resolve:404", first.key)
        check("the same class is one key whatever the instance",
              same_after_reword.key == first.key, same_after_reword.key)
        check("a finding that measured no class falls back to its gate",
              Finding("link:roadmap-routes", "/roadmap", "x").key
              == "census:roadmap-routes:link",
              Finding("link:roadmap-routes", "/roadmap", "x").key)
        check("sanitization", sanitize(
            "read /home/ian/notthott/wow-site/view.py") ==
            "read <home>/notthott/wow-site/view.py", sanitize("x"))

        # The planted class: three instances of one failure, one issue.
        planted = (
            first,
            Finding("link:links-resolve", "/item/999",
                    "/item/999 answers 404 (linked from /timeline)", klass="404"),
            Finding("link:links-resolve", "/timeline",
                    "/timeline answers 404", klass="404"),
        )
        group = group_findings(planted)[0]
        check("three instances of one class are one group",
              len(group_findings(planted)) == 1 and len(group.instances) == 3,
              group_findings(planted))
        check("the title names the class",
              group.case in issue_title(group)
              and group.failure_class in issue_title(group),
              issue_title(group))
        planted_body = issue_body(group, "fixture://site", "r-test-1")
        check("the issue body lists every instance with its measured value",
              all(f"- `{finding.subject}` — {finding.evidence}" in planted_body
                  for finding in group.instances), planted_body)
        check("the issue body carries the class key",
              f"<!-- census-key: {group.key} -->" in planted_body, planted_body[:200])
        check("the card body references its issue the way issue_links reads",
              issue_links.references(card_body(group, {"number": 101, "url": ""},
                                               "fixture://site", "r-test-1")) == [101],
              card_body(group, {"number": 101, "url": ""}, "fixture://site", "r-test-1"))

        # ------------------------------------------------- the filing canary
        filed_keys = set()
        actions = run(planted, run="r-class-1", source="fixture://site")
        filed_keys |= {row["key"] for row in actions["filed"]}
        check("a class files exactly one issue",
              len(actions["filed"]) == 1, actions)
        store = issues()
        check("the tracker holds one issue for three instances",
              len(store) == 1, store)
        check("the filed issue carries the one class key",
              f"<!-- census-key: {group.key} -->" in store[0]["body"],
              store[0]["body"][:200])
        check("the filed issue lists all three instances",
              all(f"`{finding.subject}`" in store[0]["body"]
                  for finding in group.instances), store[0]["body"])
        check("the filed issue's title names the class",
              store[0]["title"] == issue_title(group), store[0]["title"])
        check("the card carries the class key, not a fingerprint",
              [card["idempotency_key"] for card in cards()] == [group.key], cards())
        first_key = store[0]["body"].split("census-key: ", 1)[1].split(" -->", 1)[0]

        actions = run(planted, run="r-class-2", source="fixture://site")
        check("a second run over the same instances files nothing",
              not actions["filed"] and len(actions["already_open"]) == 1, actions)
        check("the second run updates the existing issue instead",
              len(actions["updated"]) == 1, actions)
        store = issues()
        check("two runs still hold one issue", len(store) == 1, store)
        second_key = store[0]["body"].split("census-key: ", 1)[1].split(" -->", 1)[0]
        check("both runs carry the identical key", first_key == second_key == group.key,
              (first_key, second_key))
        check("a second run creates no second card",
              len(cards()) == 1, cards())

        # A fourth instance of the same class joins the same issue.
        actions = run(planted + (Finding("link:links-resolve", "/item/1001",
                                         "/item/1001 answers 404", klass="404"),),
                      run="r-class-3", source="fixture://site")
        store = issues()
        check("a new instance of an open class files nothing",
              not actions["filed"] and len(store) == 1, actions)
        check("the open issue's body now lists four instances",
              all(subject in store[0]["body"]
                  for subject in ("/credits", "/item/999", "/timeline", "/item/1001")),
              store[0]["body"])

        # A different measured class under the same case is its own issue.
        actions = run(planted + (Finding("link:links-resolve", "/vendor-watch",
                                         "/vendor-watch answers 409", klass="409"),),
                      run="r-class-4", source="fixture://site")
        filed_keys |= {row["key"] for row in actions["filed"]}
        store = issues()
        check("a different class of the same case is a second issue",
              len(actions["filed"]) == 1 and len(store) == 2
              and actions["filed"][0]["key"] == "census:links-resolve:409", actions)
        check("every card carries a key this census computed (#97)",
              {card["idempotency_key"] for card in cards()} == filed_keys,
              (cards(), filed_keys))

        # ------------------------------------------------- #79: a refusal
        reset()
        refusing = Finding("site-gates:gaps-matrix-agreement", "/gaps",
                           "expected: one row\ngot: none")
        os.environ["CENSUS_FAKE_HERMES_REFUSE"] = (
            "kanban: delegate_task child contexts cannot mutate Kanban tasks "
            "via the CLI")
        actions = run([refusing], run="r-refuse-1", source="fixture://refuse")
        os.environ.pop("CENSUS_FAKE_HERMES_REFUSE", None)
        check("a refused card is recorded with its reason",
              len(actions["card_errors"]) == 1
              and "cannot mutate Kanban tasks" in actions["card_errors"][0]["detail"],
              actions)
        report = human_report("live", "fixture://refuse", [refusing], True,
                              actions, {})
        check("the rendered report carries the refused card's reason",
              "card refused" in report
              and "cannot mutate Kanban tasks" in report, report)
        store = issues()
        refused_issue = [row for row in store if "census-key: census:gaps-matrix-agreement"
                         in row["body"]][0]
        check("the filed issue body states what the card was refused for",
              "cannot mutate Kanban tasks" in refused_issue["body"]
              and "### Card refused" in refused_issue["body"], refused_issue["body"])

        # ---------------------------------------- #97: key/filing lockstep
        check("a refused card creates no card under any key",
              len(cards()) == len(filed_keys), cards())
        caught = ""
        try:
            verify_card_keys([{"key": "census:gaps-matrix-agreement:never"}],
                             group_findings([refusing]))
        except Unreadable as exc:
            caught = str(exc)
        check("a card carrying a key the census never computes is caught (#97)",
              "did not compute" in caught, caught or "no refusal raised")
        bad_body = issue_body(group, "fixture://site", "r-test-1")
        check("the key in a body round-trips through the tracker's reader",
              KEY_RE.search(bad_body).group(1) == group.key, bad_body[:120])

        # --------------------------------------------- #417: a done card holds
        # the class key. The board is idempotent on the key, so the create call
        # hands the done card back instead of making one. The run must not count
        # that return as a creation, and it must not leave the re-detected class
        # without a card. The recorded choice — no CLI move reopens a done card
        # (promote is todo/blocked, reopen-review is review) — is to refile under
        # a run-scoped key, which collides with no earlier card.
        reset()
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(
            json.dumps({"next": 250, "issues": []}))
        Path(os.environ["CENSUS_FAKE_HERMES_STORE"]).write_text(json.dumps({
            "cards": [{"id": "t_done417", "idempotency_key": group.key,
                       "title": "census: links-resolve: 404 — 3 instances",
                       "body": ("Filed by `testing/census.py` run `r-old` "
                                "from fixture://site.\n\nRefs #1\n"),
                       "status": "done"}]}))
        actions = run(planted, run="r-417-1", source="fixture://site")
        created = actions["cards_created"]
        check("a done card holding the class key is not counted as created (#417)",
              all(row["card"] != "t_done417" for row in created), created)
        check("the re-detected class is refiled under a run-scoped key (#417)",
              len(created) == 1
              and created[0]["key"] == group.key
              and created[0]["idempotency_key"]
              == run_scoped_key(group.key, "r-417-1")
              and created[0]["replaces"] == "t_done417",
              created)
        store_cards = cards()
        check("the done card is left done and the refile is a fresh open card (#417)",
              len(store_cards) == 2
              and [c for c in store_cards if c["id"] == "t_done417"][0]["status"]
              == "done"
              and [c for c in store_cards if c["id"] != "t_done417"][0]["status"]
              == "ready",
              store_cards)
        report = human_report("live", "fixture://site", list(planted), True,
                              actions, {})
        check("the report counts the refiled card, not the done one (#417)",
              "1 card(s) created" in report
              and "card already open" not in report, report)

        # An open card holding the class key means the work is already on the
        # board: the run creates nothing, counts nothing, and says so on the
        # issue instead of claiming the board gained work it did not (#417).
        reset()
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(
            json.dumps({"next": 260, "issues": []}))
        Path(os.environ["CENSUS_FAKE_HERMES_STORE"]).write_text(json.dumps({
            "cards": [{"id": "t_open417", "idempotency_key": group.key,
                       "title": "census: links-resolve: 404 — 3 instances",
                       "body": ("Filed by `testing/census.py` run `r-old` "
                                "from fixture://site.\n\nRefs #1\n"),
                       "status": "ready"}]}))
        actions = run(planted, run="r-417-2", source="fixture://site")
        check("an open card returned by the board is not counted as created (#417)",
              not actions["cards_created"]
              and len(actions["cards_reused"]) == 1
              and actions["cards_reused"][0]["card"] == "t_open417",
              actions)
        check("the issue records that the card was already open (#417)",
              any("already open" in c for row in issues()
                  for c in row.get("comments", [])), issues())

        # ------------------------------- a legacy issue is claimed, not doubled
        reset()
        legacy_fp = first.fingerprint
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(json.dumps({
            "next": 200, "issues": [{
                "number": 150, "url": "https://example.invalid/issues/150",
                "title": "census: link:links-resolve: /credits",
                "state": "open",
                "body": (f"<!-- census-fingerprint: {legacy_fp} -->\n"
                         f"<!-- census-source: fixture://legacy -->\n\nold body\n")}]}))
        actions = run(planted, run="r-legacy-1", source="fixture://legacy")
        store = issues()
        check("a pre-key issue is claimed by its instance's class, not duplicated",
              not actions["filed"] and len(store) == 1
              and actions["already_open"][0]["legacy"] is True, actions)
        check("the claimed issue is rewritten under the class key",
              f"<!-- census-key: {group.key} -->" in store[0]["body"],
              store[0]["body"][:200])

        # An orphaned pre-key issue (its instance is gone) is retired by the
        # same two-run close instead of staying open forever.
        reset()
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(json.dumps({
            "next": 300, "issues": [{
                "number": 160, "url": "https://example.invalid/issues/160",
                "title": "census: link:links-resolve: /gone",
                "state": "open",
                "body": ("<!-- census-fingerprint: 0000000000000000 -->\n"
                         "<!-- census-source: fixture://orphan -->\n\nold body\n")}]}))
        run(planted, run="r-orphan-1", source="fixture://orphan")
        run([], run="r-orphan-2", source="fixture://orphan")
        run([], run="r-orphan-3", source="fixture://orphan")
        orphan = [row for row in issues() if row["number"] == 160][0]
        check("a pre-key issue whose instance is gone is retired, not orphaned",
              orphan["state"] == "closed", orphan)

        # ------------------------------------------------ closing, by class
        reset()
        actions = run(planted, run="r-close-1", source="fixture://close")
        check("the first close run files the class",
              len(actions["filed"]) == 1, actions)
        actions = run([], run="r-close-2", source="fixture://close")
        check("one clean run does not close", not actions["closed"], actions)
        actions = run([], run="r-close-3", source="fixture://close")
        check("two consecutive clean runs close the class issue",
              len(actions["closed"]) == 1
              and actions["closed"][0]["key"] == group.key, actions)

        # ------------------------------------- the card cap, and the refusal
        reset({"schema": SCHEMA, "seen": {}, "close_candidates": {},
               "cards": {today(): ["a", "b", "c"]}, "last_run": ""})
        fourth = Finding("link:timeline-rows", "/timeline",
                         "row 999 links /item/999; /item/999 answers 404")
        actions = run([fourth], run="r-cap-1", source="fixture://cap")
        check("the cap files the issue", len(actions["filed"]) == 1, actions)
        check("the cap refuses the fourth card",
              not actions["cards_created"] and len(actions["card_cap_reached"]) == 1,
              actions)

        # An unhealthy run neither closes nor lets a candidate survive it.
        reset({"schema": SCHEMA, "seen": {}, "cards": {},
               "close_candidates": {fourth.key: "r-cap-1"},
               "previous_healthy_run": "r-cap-1", "last_run": "r-cap-1"})
        actions = run([], healthy=False, run="r-outage-1", source="fixture://cap")
        check("an outage closes nothing", not actions["closed"], actions)
        actions = run([], run="r-outage-2", source="fixture://cap")
        check("the outage broke the pair", not actions["closed"], actions)
        actions = run([], run="r-outage-3", source="fixture://cap")
        check("the pair starts again after the outage",
              len(actions["closed"]) == 1, actions)

        # Two sites do not share a ledger: a clean fixture run must not close an
        # issue the live site opened, even when the keys are unrelated.
        reset()
        other = Finding("link:links-resolve", "/other-site", "/other-site answers 404",
                        klass="404")
        run([other], source="fixture://other", run="r-other-1")
        actions = run([], source="fixture://site", run="r-other-2")
        check("a clean run on another source closes nothing",
              not actions["closed"], str(actions))

        # ------------------------------------- a collector that crashes
        reset()
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(
            json.dumps({"next": 1000, "issues": []}))
        crash_text = ("No such file or directory: "
                      "'wow-site/data/roadmap.json'")

        def boom(base, root):
            raise FileNotFoundError(2, crash_text)

        def refusal_one(base):
            return [Finding("refusal:route-answers", "/roadmap",
                            "/roadmap answered 503", klass="503")]

        def read_none(base, root, timeout):
            return []

        def reachable_ok(base, timeout):
            return True, ""

        def none(base, *args):
            return []

        with patched(reachable=reachable_ok, link_findings=boom,
                     refusal_findings=refusal_one, read_findings=read_none):
            findings, healthy, crashed = live_findings(
                "http://fixture.invalid", tmp, 1)
            keys = [finding.key for finding in findings]
            crash = [finding for finding in findings if finding.check == GATE_CRASH]
            check("a crashing collector is filed, not fatal",
                  crashed and not healthy and len(crash) == 1, findings)
            check("the crash names the collector",
                  [finding.key for finding in crash]
                  == ["census:gate-crash:link_findings"], keys)
            check("the crash carries the exception class and message",
                  bool(crash) and "FileNotFoundError" in crash[0].evidence
                  and crash_text in crash[0].evidence,
                  crash[0].evidence if crash else findings)
            check("the other collectors still ran",
                  "census:route-answers:503" in keys, str(keys))

            actions = run(findings, healthy=healthy, run="r-crash-1",
                          source="fixture://crash")
            store = issues()

            def body_key(row):
                match = KEY_RE.search(row["body"])
                return match.group(1) if match else ""

            filed = [body_key(row) for row in store]
            check("apply() ran after the crash and filed everything else",
                  len(actions["filed"]) == 2 and len(store) == 2, str(actions))
            check("apply filed the crash under census:gate-crash:<collector>",
                  "census:gate-crash:link_findings" in filed, str(filed))
            check("apply filed the other collector's finding too",
                  "census:route-answers:503" in filed, str(filed))
            check("nothing from the crashed run is closed",
                  all(row["state"] == "open" for row in store), str(store))

        # The projection hook's fixtures: a real sqlite board behind the fake
        # CLI, so a created card moves a fingerprint the way the live board
        # does, and a throwaway checkout that holds the projection.
        import roadmap_snapshot
        projection = roadmap_snapshot.fixture_tree(tmp / "projection")
        projection_db = projection / "board.db"
        projection_file = projection / "wow-site" / "data" / "roadmap.json"
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            roadmap_snapshot.write(projection, roadmap_snapshot.FIXED_NOW,
                                   str(projection_db))

        # The same crash through the real entry point must file, not exit 3.
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(
            json.dumps({"next": 2000, "issues": []}))
        cli_stdout = io.StringIO()
        with patched(reachable=reachable_ok, link_findings=boom,
                     refusal_findings=refusal_one, read_findings=read_none):
            with contextlib.redirect_stdout(cli_stdout):
                cli_rc = main(["--live", "http://fixture.invalid",
                               "--file-issues", "--close-fixed",
                               "--state", str(tmp / "cli-state.json"),
                               "--gh", str(gh), "--hermes", str(hermes),
                               "--root", str(tmp),
                               "--projection-root", str(projection),
                               "--board-db", str(projection_db)])
        cli_report = cli_stdout.getvalue()
        cli_store = issues()
        check("the real entry point files a crash instead of exiting 3",
              cli_rc == 1, str(cli_rc))
        check("the real entry point's report names the crash",
              "census:gate-crash:link_findings" in cli_report, cli_report[:400])
        check("the real entry point filed the crash",
              any("census:gate-crash:link_findings" in row["body"]
                  for row in cli_store), str(cli_store))

        # --------------------------- a created card refreshes the projection
        # The board is host state and `wow-site/data/roadmap.json` is a snapshot
        # of it: a run that creates a card has to refresh it in the same run, or
        # `--check-board` is red until somebody remembers `--write`.
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(
            json.dumps({"next": 3000, "issues": []}))
        before_fingerprint = roadmap_snapshot.committed_fingerprint(projection)
        before_bytes = projection_file.read_bytes()
        landed = Finding("link:roadmap-routes", "/roadmap",
                         "/roadmap answers 404", klass="404")
        os.environ["CENSUS_FAKE_HERMES_BOARD_DB"] = str(projection_db)
        hook_out = io.StringIO()
        with patched(reachable=reachable_ok,
                     link_findings=lambda base, root: [landed],
                     refusal_findings=none, read_findings=none):
            with contextlib.redirect_stdout(hook_out):
                hook_rc = main(["--live", "http://fixture.invalid",
                                "--file-issues", "--close-fixed",
                                "--state", str(tmp / "hook-state.json"),
                                "--gh", str(gh), "--hermes", str(hermes),
                                "--root", str(tmp),
                                "--projection-root", str(projection),
                                "--board-db", str(projection_db)])
        os.environ.pop("CENSUS_FAKE_HERMES_BOARD_DB", None)
        after_fingerprint = roadmap_snapshot.committed_fingerprint(projection)
        after_bytes = projection_file.read_bytes()
        check("a card created by the entry point moves the board's digest",
              hook_rc == 1 and before_fingerprint != after_fingerprint,
              f"rc={hook_rc} {before_fingerprint} -> {after_fingerprint}")
        check("the run refreshed the projection in the same run",
              after_bytes != before_bytes
              and "projection: " in hook_out.getvalue()
              and "refreshed" in hook_out.getvalue(),
              hook_out.getvalue()[-400:])

        gate = subprocess.run(
            [sys.executable, str(TESTING / "roadmap_gate.py"),
             "--root", str(projection), "--check-board",
             "--board-db", str(projection_db)],
            capture_output=True, text=True)
        check("--check-board passes on the board the census just touched",
              gate.returncode == 0 and "PASS board-fingerprint" in gate.stdout,
              f"rc={gate.returncode} {(gate.stdout + gate.stderr)[-400:]}")
        snapshot_check = subprocess.run(
            [sys.executable, str(TESTING / "roadmap_snapshot.py"),
             "--root", str(projection), "--check"],
            capture_output=True, text=True)
        check("--check is green without anybody running --write",
              snapshot_check.returncode == 0
              and "PASS - the snapshot matches a rebuild" in snapshot_check.stdout,
              f"rc={snapshot_check.returncode} "
              f"{(snapshot_check.stdout + snapshot_check.stderr)[-400:]}")

        # The churn guard: a run that creates no card leaves the file alone, so
        # an hourly loop is not a rewrite with a fresh `generated_at`.
        churn_out = io.StringIO()
        with patched(reachable=reachable_ok,
                     link_findings=lambda base, root: [landed],
                     refusal_findings=none, read_findings=none):
            with contextlib.redirect_stdout(churn_out):
                churn_rc = main(["--live", "http://fixture.invalid",
                                 "--file-issues", "--close-fixed",
                                 "--state", str(tmp / "hook-state.json"),
                                 "--gh", str(gh), "--hermes", str(hermes),
                                 "--root", str(tmp),
                                 "--projection-root", str(projection),
                                 "--board-db", str(projection_db)])
        check("a run that creates no card rewrites nothing",
              churn_rc == 0 and projection_file.read_bytes() == after_bytes
              and "projection: " not in churn_out.getvalue(),
              f"rc={churn_rc} {churn_out.getvalue()[-300:]}")

        # A projection that cannot be refreshed fails the run by name, never a
        # green run over a board it no longer shows.
        broken = roadmap_snapshot.fixture_tree(tmp / "broken")
        broken_db = broken / "board.db"
        with contextlib.redirect_stdout(quiet):
            roadmap_snapshot.write(broken, roadmap_snapshot.FIXED_NOW,
                                   str(broken_db))
        (broken / "docs" / "roadmap.md").unlink()
        Path(os.environ["CENSUS_FAKE_GH_STORE"]).write_text(
            json.dumps({"next": 4000, "issues": []}))
        os.environ["CENSUS_FAKE_HERMES_BOARD_DB"] = str(broken_db)
        broken_out = io.StringIO()
        with patched(reachable=reachable_ok,
                     link_findings=lambda base, root: [
                         Finding("link:roadmap-routes", "/roadmap",
                                 "/roadmap answers 500", klass="500")],
                     refusal_findings=none, read_findings=none):
            with contextlib.redirect_stdout(broken_out):
                broken_rc = main(["--live", "http://fixture.invalid",
                                  "--file-issues", "--close-fixed",
                                  "--state", str(tmp / "broken-state.json"),
                                  "--gh", str(gh), "--hermes", str(hermes),
                                  "--root", str(tmp),
                                  "--projection-root", str(broken),
                                  "--board-db", str(broken_db)])
        os.environ.pop("CENSUS_FAKE_HERMES_BOARD_DB", None)
        check("a stale projection that cannot be refreshed is exit 3",
              broken_rc == 3, f"rc={broken_rc} {broken_out.getvalue()[-300:]}")
        check("the failure names the stale file",
              "wow-site/data/roadmap.json" in broken_out.getvalue()
              and "could not be refreshed" in broken_out.getvalue(),
              broken_out.getvalue()[-400:])

        with patched(reachable=reachable_ok, link_findings=boom,
                     refusal_findings=none, read_findings=none):
            guarded, healthy, crashed = live_findings(
                "http://fixture.invalid", tmp, 1)
            check("the same crash is contained by the guard",
                  crashed and not healthy
                  and [f.key for f in guarded]
                  == ["census:gate-crash:link_findings"], str(guarded))
            try:
                _unguarded_live_findings("http://fixture.invalid", tmp, 1)
            except FileNotFoundError as exc:
                unguarded = str(exc)
            else:
                unguarded = ""
        check("with the guard removed the same crash takes the run down",
              crash_text in unguarded, unguarded)

        with patched(reachable=reachable_ok,
                     _live_collectors=lambda base, root, timeout: ()):
            empty_findings, empty_healthy, empty_crashed = live_findings(
                "http://fixture.invalid", tmp, 1)
        check("an empty collector set is not a clean bill of health",
              bool(empty_findings) and not empty_healthy and empty_crashed,
              str((empty_findings, empty_healthy, empty_crashed)))
        check("the empty collector set names that nothing ran",
              [f.key for f in empty_findings]
              == ["census:gate-crash:collectors"], str(empty_findings))

        def interrupt(base, root):
            raise KeyboardInterrupt("stop")

        def terminate(base, root):
            raise SystemExit(3)

        for label, collector in (("KeyboardInterrupt", interrupt),
                                 ("SystemExit", terminate)):
            with patched(reachable=reachable_ok, link_findings=collector,
                         refusal_findings=none, read_findings=none):
                try:
                    live_findings("http://fixture.invalid", tmp, 1)
                except BaseException as caught:
                    passed = type(caught).__name__ == label
                else:
                    passed = False
            check(f"{label} is not swallowed by the guard", passed)

        # The machine form carries the class, not one row per instance.
        reset()
        document_ = document("live", "fixture://site", "r-json-1", list(planted),
                             True, {}, {}, {})
        check("--json carries one class row with every instance",
              len(document_["classes"]) == 1
              and len(document_["classes"][0]["instances"]) == 3
              and document_["classes"][0]["key"] == group.key,
              document_["classes"])

        # ------------------------- the tracker must be this checkout's origin
        # A redirected repository answers 0 rows to `issue list --label`, so a
        # slug that is not the origin blinds every run (#381). Plant the old
        # name on a real checkout and require the refusal by name.
        origin_tree = tmp / "origin-tree"
        origin_tree.mkdir()
        subprocess.run(["git", "init", "-q", str(origin_tree)], check=True,
                       capture_output=True)
        subprocess.run(["git", "-C", str(origin_tree), "remote", "add",
                        "origin", "https://github.com/ianweedlun/notthott.git"],
                       check=True, capture_output=True)
        for url, slug in (
                ("https://github.com/ianweedlun/notthott.git", "ianweedlun/notthott"),
                ("https://github.com/ianweedlun/notthott", "ianweedlun/notthott"),
                ("git@github.com:ianweedlun/notthott.git", "ianweedlun/notthott"),
                ("ssh://git@github.com/ianweedlun/notthott.git", "ianweedlun/notthott"),
                ("/srv/git/notthott.git", "")):
            check(f"a remote URL parses to its slug: {url}",
                  parse_remote_slug(url) == slug, parse_remote_slug(url))
        check("the origin of a real checkout is read from git",
              origin_slug(origin_tree) == "ianweedlun/notthott",
              origin_slug(origin_tree))
        check("the origin check passes on a matching tracker",
              "is this checkout's origin" in repo_origin_check(
                  origin_tree, "ianweedlun/notthott"))
        try:
            repo_origin_check(origin_tree, "damnithermes/notthott")
        except Unreadable as exc:
            refused = str(exc)
        else:
            refused = ""
        check("a redirected tracker name refuses by name",
              refused.startswith("repo-not-origin") and "ianweedlun/notthott" in refused,
              refused)
        no_git = tmp / "no-git"
        no_git.mkdir()
        skip = repo_origin_check(no_git, "ianweedlun/notthott")
        check("a tree with no git reports a skip, never a pass",
              "skipped" in skip and "is this checkout's origin" not in skip, skip)
        # The wiring, through the real entry point: --tree refuses before any
        # gate runs, so a renamed repository cannot stay silently blind.
        wiring = io.StringIO()
        with contextlib.redirect_stdout(wiring):
            wiring_rc = main(["--tree", "--root", str(origin_tree),
                              "--repo", "damnithermes/notthott",
                              "--config", str(tmp / "absent.toml"),
                              "--state", str(tmp / "wiring-state.json")])
        check("--tree refuses a tracker that is not the origin",
              wiring_rc == 3 and "repo-not-origin" in wiring.getvalue(),
              f"rc={wiring_rc} {wiring.getvalue()[:300]}")

    if failures:
        print(f"self-test FAILED: {failures} of {len(canaries)} checks")
        return 1
    print(f"self-test ok: {len(canaries)} checks")
    return 0


# ----------------------------------------------------------------------- main

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="The site's hourly enforcement half: one implementation, "
                    "two entry points (--tree, --live).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tree", action="store_true",
                      help="run the deterministic checks CI gates on")
    mode.add_argument("--live", nargs="?", const="", metavar="URL",
                      help="run the live checks against a running site "
                           "(default: the url in the config file)")
    mode.add_argument("--self-test", action="store_true",
                      help="drive the lifecycle against a fake tracker")
    parser.add_argument("--json", action="store_true", help="machine form")
    parser.add_argument("--file-issues", action="store_true",
                        help="file a labelled issue per new fingerprint")
    parser.add_argument("--close-fixed", action="store_true",
                        help="close census issues absent from two healthy runs")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--state", help="override the state file")
    parser.add_argument("--root", default=str(ROOT),
                        help="the checkout the live checks read")
    parser.add_argument("--repo", help="OWNER/REPO for the issue tracker")
    parser.add_argument("--gh", default=os.environ.get("NOTTHOTT_CENSUS_GH", "gh"))
    parser.add_argument("--hermes", default=os.environ.get("NOTTHOTT_CENSUS_HERMES",
                                                          "hermes"))
    parser.add_argument("--projection-root", default="",
                        help="the checkout whose wow-site/data/roadmap.json a "
                             "board move refreshes (default: $NOTTHOTT_REPO, "
                             "then this tree, then ~/notthott)")
    parser.add_argument("--board-db", default="",
                        help="the board database the projection is refreshed "
                             "against (default: $HERMES_KANBAN_DB, else the "
                             "board slug's path under ~/.hermes/kanban/boards)")
    parser.add_argument("--run-id", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        cfg = Config.load(args.config)
        if args.state:
            cfg.state = Path(args.state).expanduser()
        args.run_id = args.run_id or run_id()
        # The tracker must be the repository this checkout pushes to, or the
        # label filter goes blind behind a redirect (#381). Runs before either
        # entry point: --tree is where a rename has to be loud.
        notes = {"repo-origin": repo_origin_check(Path(args.root),
                                                  args.repo or cfg.repo)}
        crashed = False
        if args.live is not None:
            source = args.live or cfg.url
            findings, healthy, crashed = live_findings(source, Path(args.root),
                                                      cfg.timeout)
            mode = "live"
        else:
            source = "tree"
            findings, tree_notes = tree_findings(Path(args.root))
            notes.update(tree_notes)
            healthy, mode = True, "tree"

            if args.file_issues:
                raise Usage("--file-issues needs --live: a finding a gate already "
                            "blocks is a red CI, not a census issue")
        state = State(cfg.state)
        actions = {}
        if args.file_issues or args.close_fixed:
            actions = apply(state, findings, source, healthy, args, cfg)
            state.save()
            if actions.get("cards_created"):
                actions["projection"] = refresh_projection(args, cfg, actions)
        else:
            state.document["last_run"] = args.run_id
            state.save()
        skipped = notes
        if args.json:
            print(json.dumps(document(mode, source, args.run_id, findings,
                                      healthy, actions, skipped, {}),
                             indent=2, sort_keys=True))
        elif findings or actions.get("closed"):
            print(human_report(mode, source, findings, healthy, actions,
                               skipped, crashed))
        if mode == "live" and not healthy and not crashed:
            return 3
        if mode == "tree":
            # The gate entry point: a finding is a red gate.
            return 1 if findings else 0
        # The live entry point is silent while its findings are already open:
        # the issue is the record, and the census only notifies on new work.
        return 1 if actions.get("filed") else 0
    except Usage as exc:
        print(f"census: {exc}", file=sys.stderr)
        return 2
    except Unreadable as exc:
        print(f"census: could not run — {exc}")
        return 3


class Usage(RuntimeError):
    """The invocation cannot mean anything: exit 2."""


if __name__ == "__main__":
    sys.exit(main())
