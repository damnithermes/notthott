#!/usr/bin/env python3
"""refusal_census.py — a route that refuses must say so where a reader looks.

`/professions` answered 409 `stale_snapshot` for 21 hours while `/roadmap` kept
calling it `shipped` and `/gaps` said nothing at all. Every one of those three
facts was individually correct and nothing joined them, so the only person who
could refresh the book found out by clicking the link. This gate joins them.

The census (fixed route list, one page per route):

  route-answers      a route that expected no refusal answered, or refused with
                     the code it was supposed to refuse with
  expected-refusal   a bare `/plan` or `/flips` probes `409 settings_incomplete`.
                     That is the design: the visitor supplies the character, the
                     professions and the faction or race, and a route that stops
                     refusing has started guessing with the operator's defaults
  refusal-class      every refusal is exactly one of two kinds. `request` means
                     the request did not say enough; `operational` means this
                     host's data went bad (`stale_snapshot`, `missing_snapshot`,
                     `market_mismatch`, ...). An unclassified code is a failure,
                     not a shrug: a new code the gate has never seen is a new
                     way for the site to be quietly unusable
  age-arithmetic     a refusal that carries a timestamp and a bound is recomputed
                     from its own timestamp. `1500 min old, past the 180 min
                     bound` is checked field by field: the stamp must parse, the
                     reported age must be the age (to the minute), and the bound
                     must be the documented one. A refusal that misreports its
                     own age is worse than no refusal, because it can be quoted
  bound-consistency  `stale_snapshot` at an age *inside* the bound it declares is
                     a contradiction — the engine refused a snapshot it called
                     fresh — and it is reported as such, not as rot

Then the two pages that are supposed to surface it:

  roadmap-truth      a route refusing for an operational reason may not be
                     advertised as `shipped` on `/roadmap`. The gate does not
                     choose the fix: refresh the data or correct the roadmap, but
                     the two may not disagree on a page a visitor reads
  gaps-freshness     `/gaps` carries one line per stale dependency — the source,
                     the snapshot id, its age in minutes and the command that
                     refreshes it — and the age on that line is the live age, not
                     a remembered one

And the same census as a monitor the owner can schedule:

  --monitor          exit 1 when an operational refusal has been live past a
                     pinned threshold (default 6 h), printing route, reason,
                     snapshot id and age. It reports only. It never syncs, never
                     schedules, never writes and never opens the auction cache;
                     it reads HTTP, the same words a visitor reads

Modes:

  python3 testing/refusal_census.py                 # a fixture world, CI-safe
  python3 testing/refusal_census.py --live          # the running site
  python3 testing/refusal_census.py --monitor       # the running site, rotted?
  python3 testing/refusal_census.py --self-test     # planted defects, must go red

Writes: none. The fixture mode materialises a canary market in a temp directory
with the auction module's own builder and deletes it; the live and monitor
modes issue GET requests and open no database, no cache and no snapshot. The
gate never touches the auction cache it is judging — reading it would make the
gate a second reader of the thing `ah_contract.py` owns. `PYTHONDONTWRITEBYTECODE`
is forced before any import.

Exit 0 clean, 1 a finding, 2 a named gap (a page the gate cannot read, so it
cannot decide). `--self-test` plants one defect per rule — including the 181/179
minute pair either side of the bound, a roadmap that contradicts the census, a
`/gaps` that has no freshness line, and the monitor both ways — and requires
each to go red naming its own check.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "wow-site"
READ_DB = ROOT / "testing" / "fixtures" / "chat-read-model" / "read.db"
KB_DB = ROOT / "testing" / "fixtures" / "chat-read-model" / "kb.db"
CHARACTER_DIR = ROOT / "testing" / "fixtures" / "character-state"
DOC = ROOT / "wow-auction" / "AH-CONTRACT.md"

SCHEMA = "notthott-refusal-census/1"
STAMP = "%Y%m%dT%H%M%SZ"
DEFAULT_URL = "http://127.0.0.1:8080"
DEFAULT_THRESHOLD_HOURS = 6.0
# The documented freshness bounds. `wow-auction/AH-CONTRACT.md` is the authority:
# "default 180", and "`wow_vendor_watch.py` deliberately passes 70". They are
# pinned here rather than imported so a change to the engine's default is a
# deliberate change to this gate too — a contract the site is judged against
# should not move when a function's default does.
DEFAULT_BOUND_MIN = 180
VENDOR_BOUND_MIN = 70
REFRESH_COMMAND = "wow_ah_sync.py"


@dataclass(frozen=True)
class Route:
    path: str
    # "request-refusal": the bare probe must refuse with settings_incomplete.
    # "answer-or-operational": the probe supplies everything the route needs, so
    # it must answer, or refuse because this host's data is bad.
    expect: str
    bound_min: int | None
    why: str


CENSUS = (
    Route("/plan", "request-refusal", None,
          "a bare plan has no character, profession, faction or race to price"),
    Route("/flips", "request-refusal", None,
          "a bare flip list has the same missing visitor fields as /plan"),
    Route("/professions", "answer-or-operational", DEFAULT_BOUND_MIN,
          "which professions pay on one house's book"),
    Route("/flip-scan", "answer-or-operational", DEFAULT_BOUND_MIN,
          "one house's book, screened"),
    Route("/vendor-watch", "answer-or-operational", VENDOR_BOUND_MIN,
          "the vendor watch deliberately prices a 70 min file, not the 180 min book"),
)
ROUTE_BY_PATH = {route.path: route for route in CENSUS}

# The refusal codes, split by whose fault they are. `settings_incomplete` and
# its neighbours are the visitor's: the request did not supply a field. The
# operational set is this host's: the data is absent, foreign, undated or old.
# Anything else is unclassified and fails — a code nobody taught the gate is a
# code that could be hiding a dead route.
REQUEST_CODES = frozenset({
    "settings_incomplete", "settings_shape", "bad_budget", "bad_character",
    "bad_professions", "unknown_profession", "unknown_race",
    "faction_race_conflict", "unknown_kind",
})
OPERATIONAL_CODES = frozenset({
    "stale_snapshot", "missing_snapshot", "no_player_snapshot",
    "market_mismatch", "no_data", "not_synced", "refused_schema",
    "missing_credentials", "missing_dependency", "api_failed",
    "unknown_house", "unknown_ruleset",
})

REFUSED_TEXT = re.compile(r"Refused:\s*(?P<code>[a-z_]+)\.\s*(?P<detail>[^<]*)")
REFUSED_ATTR = re.compile(r'data-refusal="(?P<code>[a-z_]+)"')
# A composed page draws one refusal per section; the route a section answers is
# on its tag, so `/vendor-watch`'s record reads the vendor sentence and not the
# flip scan's on the same page.
REFUSAL_DIV = re.compile(r'<div class="refusal"(?P<attrs>[^>]*)>(?P<body>.*?)</div>',
                         re.S)
SECTION_ATTR = re.compile(r'data-section="(?P<route>[^"]+)"')
STALE_DETAIL = re.compile(
    r"(?P<source>houses|commodities|professions) snapshot "
    r"(?P<stamp>\d{8}T\d{6}Z) is (?P<age>\d+) min old, past the "
    r"(?P<bound>\d+) min bound; run (?P<command>[\w.-]+\.py)")
ROADMAP_ITEM = re.compile(
    r'<li class="roadmap__item" data-roadmap-state="(?P<state>[a-z]+)">'
    r'(?P<body>.*?)</li>', re.S)
ROADMAP_ROUTE = re.compile(r'<a class="roadmap__route" href="(?P<href>[^"]*)"')
# A route the page names without linking it: a template, the CLI-first em dash,
# or a market screen whose data the static page cannot promise. The census reads
# it too, because the claim ("shipped") is what it judges, not the anchor.
ROADMAP_ROUTE_TEXT = re.compile(
    r'<span class="roadmap__route">(?P<route>.*?)</span>', re.S)
ROADMAP_CAPABILITY = re.compile(
    r'<span class="roadmap__capability">(?P<capability>.*?)</span>', re.S)
LINE_BREAK = re.compile(r"</(?:p|li|h[1-6]|div|section|tr|td|span)>|<br\s*/?>", re.I)
TAG = re.compile(r"<[^>]+>")
AGE_TOKEN = re.compile(r"(?P<age>\d+)\s*(?:min|minute)")


class GateGap(RuntimeError):
    """A page the gate cannot read, so it cannot decide: named, exit 2."""


@dataclass
class Record:
    route: str
    status: int
    code: str = ""
    detail: str = ""
    klass: str = "answer"          # answer|request|operational|inconsistent|
                                   # unclassified|unparsed|status
    source: str = ""
    stamp: str = ""
    age_reported: int | None = None
    age_computed: int | None = None
    bound_reported: int | None = None
    command: str = ""

    @property
    def rot(self) -> bool:
        return self.klass == "operational"

    def age_line(self) -> str:
        if self.age_computed is None:
            return "no age in the refusal"
        return f"{self.stamp} is {self.age_computed} min old"

    def as_json(self) -> dict:
        return {
            "route": self.route, "status": self.status, "code": self.code,
            "class": self.klass, "detail": self.detail,
            "source": self.source, "snapshot": self.stamp,
            "age_min": self.age_computed, "age_reported_min": self.age_reported,
            "bound_min": self.bound_reported,
        }


@dataclass
class Census:
    records: list[Record] = field(default_factory=list)
    findings: list[tuple[str, str]] = field(default_factory=list)

    def classes(self) -> dict[str, list[Record]]:
        out: dict[str, list[Record]] = {}
        for record in self.records:
            out.setdefault(record.klass, []).append(record)
        return out

    def stale_dependencies(self) -> list[Record]:
        """One record per (source, snapshot) so a line is asserted once."""
        seen: dict[tuple[str, str], Record] = {}
        for record in self.records:
            if record.klass in ("operational", "inconsistent") and record.stamp:
                seen.setdefault((record.source, record.stamp), record)
        return [seen[key] for key in sorted(seen)]


# ------------------------------------------------------------------ parsing

def parse_instant(text, what="--now"):
    """An ISO-8601 instant, UTC. A bad one is a gap, never a quiet zero."""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GateGap(f"{what} is not an ISO-8601 instant: {text!r} ({exc})") from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def age_minutes(stamp, now):
    """Minutes between a snapshot id and an instant, floored as the engine does."""
    try:
        then = datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise GateGap(f"snapshot id {stamp!r} is not {STAMP}: {exc}") from exc
    return int((now - then).total_seconds() // 60)


def rot_state(stamp, now, bound_min):
    """`stale` when the snapshot is past the bound it is judged by, else `fresh`.

    The one arithmetic both the census and the monitor use. 181 against 180 is
    rot; 179 against 180 is not — the engine has no business refusing there.
    """
    age = age_minutes(stamp, now)
    return ("stale" if age > bound_min else "fresh"), age


def refusal_text(page, path=""):
    """(code, detail, attribute code) from a rendered refusal page.

    The visible sentence is the authority (`Refused: <code>. <detail>`); the
    `data-refusal` attribute is returned beside it, because a page whose
    attribute and prose disagree is lying to one of its two audiences.

    `path` is the route being read. A composed page answers two routes from one
    book and carries a section per refusal, so the sentence read is the one a
    section tagged with this route drew; a page with one refusal, or none
    tagged, reads as it always did.
    """
    scope = page
    sections = list(REFUSAL_DIV.finditer(page))
    tagged = [(SECTION_ATTR.search(s.group("attrs") or ""), s) for s in sections]
    mine = [s for tag, s in tagged if tag and path and tag.group("route") == path]
    if mine:
        scope = mine[0].group(0)
    elif any(tag for tag, _ in tagged):
        # Sections are tagged but none answers this route: the page is not
        # talking to this route, so read its first refusal rather than nothing.
        scope = sections[0].group(0)
    text = REFUSED_TEXT.search(scope)
    attr = REFUSED_ATTR.search(scope)
    attribute = attr.group("code") if attr else ""
    if text is None:
        # A page that only tags the refusal still carries one; a page with
        # neither is an answer.
        return (attribute or None), "", attribute
    return text.group("code"), unescape(text.group("detail")).strip(), attribute


def read_page(route, status, page, now, tolerance):
    """One route's record: what it answered, and whether that holds up."""
    record = Record(route=route.path, status=int(status))
    code, detail, attribute = refusal_text(page, route.path)
    if code is None:
        record.klass = "answer" if record.status in (200, 204) else "status"
        return record
    record.code = code
    record.detail = detail
    if attribute and attribute != code:
        record.klass = "unclassified"
        record.detail += (f" (the markup tag says {attribute!r}, the prose says "
                          f"{code!r})")
        return record

    if code in REQUEST_CODES:
        record.klass = "request"
        return record
    if code not in OPERATIONAL_CODES:
        record.klass = "unclassified"
        return record

    record.klass = "operational"
    if code != "stale_snapshot":
        return record
    match = STALE_DETAIL.search(detail)
    if match is None:
        record.klass = "unparsed"
        return record
    record.source = match.group("source")
    record.stamp = match.group("stamp")
    record.age_reported = int(match.group("age"))
    record.bound_reported = int(match.group("bound"))
    record.command = match.group("command")
    state, age = rot_state(record.stamp, now, record.bound_reported)
    record.age_computed = age
    if state == "fresh" and abs(record.age_reported - age) <= tolerance:
        # It refused a snapshot its own bound calls fresh. Not rot — a bug.
        record.klass = "inconsistent"
    return record


def text_lines(page):
    """The page as a reader sees it: one line per block, tags gone."""
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    lines = []
    for chunk in LINE_BREAK.split(body):
        line = re.sub(r"\s+", " ", unescape(TAG.sub(" ", chunk))).strip()
        if line:
            lines.append(line)
    return lines


# ------------------------------------------------------------------- checks

def check_record(route, record, tolerance):
    findings = []
    if route.expect == "request-refusal":
        if record.klass == "answer":
            findings.append((
                "expected-refusal",
                f"{route.path} answered {record.status} on a bare probe: the visitor "
                f"supplied no character, professions or faction/race, so a page that "
                f"prices anyway is pricing the operator's defaults for a stranger "
                f"({route.why})"))
        elif record.code == "settings_incomplete":
            pass            # exactly the refusal this route is supposed to give
        elif record.klass == "request":
            findings.append((
                "expected-refusal",
                f"{route.path} refused {record.code}, expected settings_incomplete: "
                f"{route.why}"))
        else:
            findings.append((
                "expected-refusal",
                f"{route.path} refused {record.code or record.klass!r} before it "
                f"checked the visitor's fields: a bare request must be refused for "
                f"what it did not supply, not for the state of this host's data "
                f"({route.why})"))
    elif route.expect == "answer-or-operational":
        if record.klass == "request":
            findings.append((
                "route-answers",
                f"{route.path} refused {record.code} for a reason about the request, "
                f"but this probe supplies everything the route needs ({route.why})"))
        elif record.klass == "status":
            findings.append((
                "route-answers",
                f"{route.path} answered {record.status} and drew no refusal: a status "
                f"outside 200/409 is an error page, not an answer"))

    if record.klass == "unclassified":
        findings.append((
            "refusal-class",
            f"{record.route} refused {record.code!r}, which is neither a request code "
            f"nor a known operational one: teach the census this code or fix the route"))
    if record.klass == "unparsed":
        findings.append((
            "age-arithmetic",
            f"{record.route} refused stale_snapshot with a detail the gate cannot read "
            f"a timestamp and a bound from: {record.detail!r}"))
    if record.klass == "inconsistent":
        findings.append((
            "bound-consistency",
            f"{record.route} refused stale_snapshot for {record.source} {record.stamp} "
            f"at {record.age_computed} min against its own {record.bound_reported} min "
            f"bound: inside the bound it declares, so the engine refused a snapshot it "
            f"calls fresh"))
    if route.bound_min is not None and record.bound_reported is not None:
        if record.bound_reported != route.bound_min:
            findings.append((
                "age-arithmetic",
                f"{route.path} reports a "
                f"{record.bound_reported} min bound; the documented bound for this "
                f"route is {route.bound_min} min"))
    if (record.age_reported is not None and record.age_computed is not None
            and abs(record.age_reported - record.age_computed) > tolerance):
        findings.append((
            "age-arithmetic",
            f"{record.route} says {record.source} snapshot {record.stamp} is "
            f"{record.age_reported} min old; from that same timestamp it is "
            f"{record.age_computed} min old (delta "
            f"{record.age_computed - record.age_reported})"))
    if record.klass == "operational" and record.code == "stale_snapshot" \
            and record.command and record.command != REFRESH_COMMAND:
        findings.append((
            "age-arithmetic",
            f"{record.route} names {record.command!r} as the refresh; the documented "
            f"command is {REFRESH_COMMAND}"))
    return findings


def census(pages, now, tolerance=0, routes=CENSUS):
    """Every route's record plus every finding, from one dict of pages."""
    report = Census()
    for route in routes:
        page = pages.get(route.path)
        if page is None:
            report.findings.append(("route-answers", f"{route.path} was not probed"))
            continue
        status, body = page
        record = read_page(route, status, body, now, tolerance)
        report.records.append(record)
        report.findings.extend(check_record(route, record, tolerance))
    return report


def check_documented_bounds():
    """The pinned bounds are the ones `wow-auction/AH-CONTRACT.md` states.

    The page is judged against the document, not against a memory: `default
    180` and `deliberately passes 70` are the two sentences this repo's contract
    makes, and a change to either is a deliberate change to this gate too.
    """
    if not DOC.is_file():
        raise GateGap(f"{DOC.relative_to(ROOT)} is missing, so the documented "
                      f"freshness bounds cannot be read")
    text = DOC.read_text(encoding="utf-8")
    findings = []
    for bound, phrase, route in (
            (DEFAULT_BOUND_MIN, f"default {DEFAULT_BOUND_MIN}", "/professions"),
            (VENDOR_BOUND_MIN, f"deliberately passes {VENDOR_BOUND_MIN}",
             "/vendor-watch")):
        if phrase not in text:
            findings.append((
                "age-arithmetic",
                f"AH-CONTRACT.md no longer states {phrase!r}, so the {bound} min "
                f"bound this gate holds {route} to has no document behind it"))
    return findings


def roadmap_items(page):
    """(capability, state, route) per `/roadmap` item, in page order."""
    items = []
    for match in ROADMAP_ITEM.finditer(page):
        href = ROADMAP_ROUTE.search(match.group("body"))
        route = unescape(href.group("href")) if href else ""
        if not route:
            named = ROADMAP_ROUTE_TEXT.search(match.group("body"))
            route = (re.sub(r"\s+", " ", unescape(TAG.sub("", named.group("route"))))
                     .strip() if named else "")
        name = ROADMAP_CAPABILITY.search(match.group("body"))
        capability = re.sub(r"\s+", " ",
                            unescape(TAG.sub("", name.group("capability")))
                            if name else "").strip()
        items.append((capability, match.group("state"), route))
    return items


def check_roadmap(report, page):
    """A route refusing for an operational reason may not read `shipped`."""
    items = roadmap_items(page)
    if not items:
        raise GateGap("/roadmap carries no roadmap items, so the gate cannot tell "
                      "what the page claims")
    findings = []
    for record in report.records:
        if record.klass not in ("operational", "inconsistent"):
            continue
        for capability, state, route in items:
            if route.split("?")[0] != record.route or state != "shipped":
                continue
            findings.append((
                "roadmap-truth",
                f"/roadmap advertises {record.route} as shipped "
                f"({capability!r}) while it refuses {record.code}"
                + (f" for {record.age_line()}" if record.stamp else "")
                + ": refresh the data or correct the roadmap, but a visitor may not "
                  "be told it shipped"))
    return findings


def check_gaps(report, page):
    """One line per stale dependency, with the live age on it."""
    findings = []
    lines = text_lines(page)
    for record in report.stale_dependencies():
        if record.age_computed is None:
            continue
        candidates = [line for line in lines
                      if record.stamp in line and REFRESH_COMMAND in line]
        if not candidates:
            findings.append((
                "gaps-freshness",
                f"/gaps carries no line naming {record.source} snapshot "
                f"{record.stamp}, its age and `{REFRESH_COMMAND}`: the route refuses "
                f"and the page that lists what the site cannot answer is silent about "
                f"why"))
            continue
        line = candidates[0]
        ages = [int(match.group("age")) for match in AGE_TOKEN.finditer(line)]
        if record.source not in line:
            findings.append((
                "gaps-freshness",
                f"the /gaps line for {record.stamp} does not say which dependency is "
                f"stale ({record.source}): {line!r}"))
        elif not ages:
            findings.append((
                "gaps-freshness",
                f"the /gaps line for {record.stamp} carries no age in minutes: {line!r}"))
        elif all(abs(age - record.age_computed) > 1 for age in ages):
            findings.append((
                "gaps-freshness",
                f"the /gaps line says {record.source} {record.stamp} is {ages[0]} min "
                f"old; the snapshot is {record.age_computed} min old — the page is "
                f"quoting a remembered age, not the live one"))
    return findings


def monitor_reasons(report, threshold_hours):
    """Every operational refusal that has outlived the threshold, or is unaged."""
    reasons = []
    for record in report.records:
        if record.klass == "operational":
            if record.stamp and record.age_computed is not None:
                if record.age_computed > threshold_hours * 60:
                    reasons.append(
                        f"{record.route} {record.code}: {record.source} snapshot "
                        f"{record.stamp} is {record.age_computed} min old, past the "
                        f"{threshold_hours:g} h monitor threshold")
            else:
                reasons.append(
                    f"{record.route} {record.code}: operational, with no timestamp to "
                    f"age; a route refusing for want of data is not inside any "
                    f"threshold the monitor can prove")
        elif record.klass in ("inconsistent", "unclassified", "unparsed"):
            reasons.append(
                f"{record.route} {record.code or record.klass}: "
                f"{record.detail[:160] or 'the refusal does not hold up'}")
    return reasons


# ------------------------------------------------------------------- probes

def probe_in_process(server, fixture, now):
    """A real server over a canary market, probed exactly as a visitor would."""
    auction = fixture.build(server, now=now)
    pages = {}
    for path in [route.path for route in CENSUS] + ["/roadmap", "/gaps"]:
        status, _, body, _ = server.respond(
            path, {}, str(READ_DB), str(KB_DB), str(CHARACTER_DIR), auction=auction)
        pages[path] = (int(status), body.decode("utf-8", "replace"))
    return pages


def probe_live(url, timeout=20):
    """GET every census page from a running site. No database, no cache."""
    import http.client
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise GateGap(f"--url is not an http(s) URL: {url!r}")
    connection = (http.client.HTTPSConnection if parts.scheme == "https"
                  else http.client.HTTPConnection)(
        parts.hostname, parts.port or (443 if parts.scheme == "https" else 80),
        timeout=timeout)
    pages = {}
    try:
        for path in [route.path for route in CENSUS] + ["/roadmap", "/gaps"]:
            connection.request("GET", path, headers={
                "Accept": "text/html", "User-Agent": f"notthott-refusal-census/{SCHEMA}"})
            response = connection.getresponse()
            pages[path] = (response.status,
                           response.read().decode("utf-8", "replace"))
    except OSError as exc:
        raise GateGap(f"no site answered at {url}: {exc}") from exc
    finally:
        connection.close()
    return pages


# ------------------------------------------------------------------ reports

def describe(report):
    lines = []
    for record in report.records:
        head = f"{record.route:<14} {record.status}"
        if record.klass == "answer":
            lines.append(f"PASS {head} answered")
        elif record.klass == "request":
            lines.append(f"PASS {head} {record.code} (expected: the bare request "
                         f"must refuse)")
        elif record.klass == "operational":
            lines.append(f"ROT  {head} {record.code}: {record.detail}")
        else:
            lines.append(f"FAIL {head} {record.code or record.klass}: {record.detail}")
    return lines


def census_json(report, source, checked_at, now, extra=None):
    document = {
        "schema": SCHEMA,
        "header": {
            "source": source,
            "generated_at": checked_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "content_checked_at": checked_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "now": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "routes": [record.as_json() for record in report.records],
        "findings": [{"check": check, "detail": detail}
                     for check, detail in report.findings],
    }
    if extra:
        document.update(extra)
    return document


# ------------------------------------------------------------------ runners

def run_fixture(fixture_now, monitor=False, threshold_hours=DEFAULT_THRESHOLD_HOURS,
                as_json=False):
    """The CI half: a canary market, the committed roadmap, the committed /gaps.

    `fixture_now` is the canary market's pinned instant — the freshness is a
    constant, so the census over it is deterministic and a re-run is the same
    answer. Passing the stale instant is the monitor's negative control.
    """
    sys.path.insert(0, str(SITE))
    sys.path.insert(0, str(ROOT / "testing"))
    import auction_plan_fixture as fixture  # noqa: E402
    import server  # noqa: E402

    moment = parse_instant(fixture_now, "fixture instant")
    pages = probe_in_process(server, fixture, fixture_now)
    report = census(pages, moment, tolerance=0)
    report.findings.extend(check_documented_bounds())
    if monitor:
        return report_monitor(report, f"fixture canary market at {fixture_now}",
                              moment, moment, threshold_hours, as_json)
    report.findings.extend(check_roadmap(report, pages["/roadmap"][1]))
    report.findings.extend(check_gaps(report, pages["/gaps"][1]))
    return emit(report, "fixture canary market", moment,
                checked_at=moment, as_json=as_json)


def report_monitor(report, source, moment, checked_at, threshold_hours, as_json):
    """The monitor's verdict: 0 inside the threshold, 1 past it, named."""
    reasons = monitor_reasons(report, threshold_hours)
    for line in describe(report):
        print(line)
    for reason in reasons:
        print(f"MONITOR {reason}")
    if as_json:
        print(json.dumps(census_json(report, source, checked_at, moment, {
            "threshold_hours": threshold_hours,
            "monitor": reasons,
        }), indent=2, sort_keys=True))
    if reasons:
        print(f"FAIL monitor — {len(reasons)} route(s) past {threshold_hours:g} h")
        return 1
    print(f"PASS monitor — no operational refusal past {threshold_hours:g} h")
    return 0


def run_live(url, now=None, monitor=False, threshold_hours=DEFAULT_THRESHOLD_HOURS,
             as_json=False):
    """The operator half: the site a visitor reaches, read over HTTP."""
    checked_at = utc_now()
    moment = now or checked_at
    # The engine floors its own age against its own clock a moment before this
    # one reads it, so a page may be one minute behind at a minute boundary.
    tolerance = 0 if now else 1
    pages = probe_live(url)
    report = census(pages, moment, tolerance=tolerance)
    report.findings.extend(check_documented_bounds())

    if monitor:
        return report_monitor(report, url, moment, checked_at,
                              threshold_hours, as_json)

    try:
        report.findings.extend(check_roadmap(report, pages["/roadmap"][1]))
        report.findings.extend(check_gaps(report, pages["/gaps"][1]))
    except GateGap as gap:
        if not as_json:
            raise
        report.findings.append(("gap", str(gap)))
    return emit(report, url, moment, checked_at=checked_at, as_json=as_json)


def emit(report, source, now, checked_at, as_json=False):
    if as_json:
        print(json.dumps(census_json(report, source, checked_at, now),
                         indent=2, sort_keys=True))
        return 1 if report.findings else 0
    print(f"refusal census — {source}, ages read at {now.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    for line in describe(report):
        print(line)
    for check, detail in report.findings:
        print(f"FAIL {check}: {detail}")
    if report.findings:
        print(f"FAIL — {len(report.findings)} finding(s); a refusal is correct, "
              f"invisibility is the defect")
        return 1
    print("PASS — every refusal is classified, every bound holds, and the "
          "roadmap and /gaps agree with this census")
    return 0


# ---------------------------------------------------------------- self-test

def _refusal(code, detail="", status=409, attr=None, section=""):
    tag = attr or code
    text = f"Refused: {code}." + (f" {detail}" if detail else "")
    scope = f' data-section="{section}"' if section else ""
    return status, (f'<div class="refusal" data-refusal="{tag}"{scope}>'
                    f'<p class="notice">{text}</p></div>')


def _stale_detail(source="houses", stamp="20261204T182452Z", age=181, bound=180,
                  command=REFRESH_COMMAND):
    return (f"{source} snapshot {stamp} is {age} min old, past the {bound} min "
            f"bound; run {command} (or raise --max-age-minutes deliberately)")


FRESH_STAMP = "20261204T235000Z"
NEW_NOW = "2026-12-05T00:00:00+00:00"


def _healthy_pages():
    return {
        "/plan": _refusal("settings_incomplete", "the request supplied no character"),
        "/flips": _refusal("settings_incomplete", "the request supplied no character"),
        "/professions": (200,
                         f"<p>Auction snapshot {FRESH_STAMP} — 10 minutes old</p>"),
        "/flip-scan": (200, "<p>one house's book</p>"),
        "/vendor-watch": (200, "<p>the book against vendor prices</p>"),
        "/roadmap": (200, ROADMAP_HTML),
        "/gaps": (200, "<p>What this site cannot answer</p>"),
    }


ROADMAP_HTML = (
    '<section class="roadmap__theme" data-roadmap-theme="worth">'
    '<ul class="roadmap__items">'
    '<li class="roadmap__item" data-roadmap-state="shipped">'
    '<span class="roadmap__capability">which professions pay on this book</span>'
    '<span class="roadmap__state">shipped</span>'
    '<a class="roadmap__route" href="/professions">/professions</a></li>'
    '<li class="roadmap__item" data-roadmap-state="shipped">'
    '<span class="roadmap__capability">per-craft margins</span>'
    '<span class="roadmap__state">shipped</span>'
    '<a class="roadmap__route" href="/flips?character={player}">/flips</a></li>'
    '</ul></section>')


def _retitled(state):
    return ROADMAP_HTML.replace('data-roadmap-state="shipped"',
                                f'data-roadmap-state="{state}"', 1)


def self_test():
    failures = 0
    canaries = []

    def check(label, condition, detail=""):
        nonlocal failures
        canaries.append(label)
        if condition:
            print(f"PASS {label}")
        else:
            failures += 1
            print(f"FAIL {label}{': ' + detail if detail else ''}")

    def found(report, name):
        return any(check == name for check, _ in report.findings)

    now = parse_instant(NEW_NOW)

    # --- the clean fixture world, through the end-to-end probe ---------------
    sys.path.insert(0, str(SITE))
    sys.path.insert(0, str(ROOT / "testing"))
    import auction_plan_fixture as fixture  # noqa: E402
    import server  # noqa: E402

    fresh = probe_in_process(server, fixture, fixture.NOW)
    fresh_report = census(fresh, parse_instant(fixture.NOW), tolerance=0)
    fresh_report.findings.extend(check_roadmap(fresh_report, fresh["/roadmap"][1]))
    fresh_report.findings.extend(check_gaps(fresh_report, fresh["/gaps"][1]))
    check("clean-world: the fixture market passes the whole census",
          not fresh_report.findings,
          "; ".join(f"{c}: {d}" for c, d in fresh_report.findings[:3]))
    check("clean-world: /plan and /flips are classified as request refusals",
          [r.klass for r in fresh_report.records if r.route in ("/plan", "/flips")]
          == ["request", "request"])

    # --- the stale world, through the same end-to-end probe -----------------
    stale = probe_in_process(server, fixture, fixture.STALE_NOW)
    stale_now = parse_instant(fixture.STALE_NOW)
    stale_report = census(stale, stale_now, tolerance=0)
    rotted = {r.route for r in stale_report.records if r.rot}
    check("stale-world: /professions is reported as operational rot",
          "/professions" in rotted)
    check("stale-world: the snapshot id and the age come off the page",
          all(r.stamp == "20261203T000000Z" and r.age_computed == 1450
              for r in stale_report.records if r.route == "/professions"),
          str([(r.route, r.stamp, r.age_computed)
               for r in stale_report.records if r.rot]))
    stale_roadmap = check_roadmap(stale_report, stale["/roadmap"][1])
    check("stale-world: the roadmap contradiction is caught end to end",
          any("/professions" in detail for _, detail in stale_roadmap),
          str(stale_roadmap[:1]))
    check("stale-world: the monitor names the route, the snapshot and the age",
          any("/professions" in reason and "20261203T000000Z" in reason
              for reason in monitor_reasons(stale_report, DEFAULT_THRESHOLD_HOURS)),
          str(monitor_reasons(stale_report, DEFAULT_THRESHOLD_HOURS)[:2]))
    # `/gaps` is the page that has to join the census, and only the stale world
    # makes it say anything: the fresh page carries no line, so a green clean
    # world proves nothing about the line at all.
    stale_gaps = stale["/gaps"][1]
    stale_gap_findings = check_gaps(stale_report, stale_gaps)
    check("stale-world: /gaps names the stale dependency the routes refuse with",
          not stale_gap_findings,
          str(stale_gap_findings[:1]))
    silent_gaps = "\n".join(line for line in stale_gaps.splitlines()
                            if "20261203T000000Z" not in line)
    check("stale-world: deleting that line turns gaps-freshness red",
          any(check_name == "gaps-freshness"
              for check_name, _ in check_gaps(stale_report, silent_gaps)))
    check("clean-world: /gaps carries no freshness line while the book is inside "
          "its bound",
          REFRESH_COMMAND not in fresh["/gaps"][1])

    # --- 1. every route present, classified, and the expected refusals hold --
    healthy = census(_healthy_pages(), now, tolerance=1)
    healthy.findings.extend(check_roadmap(healthy, ROADMAP_HTML))
    healthy.findings.extend(check_gaps(healthy, _healthy_pages()["/gaps"][1]))
    check("healthy-census: a market inside its bound passes every check",
          not healthy.findings,
          "; ".join(f"{c}: {d}" for c, d in healthy.findings[:3]))

    guessed = _healthy_pages()
    guessed["/plan"] = (200, "<p>A plan for canary-player</p>")
    guess_report = census(guessed, now, tolerance=1)
    check("expected-refusal: a bare /plan that starts guessing is red",
          found(guess_report, "expected-refusal"),
          str(guess_report.findings[:1]))

    # --- 1b. a composed page: each route reads its own section --------------
    # One page answers /flip-scan and /vendor-watch over one book, and each
    # section refuses on its own bound (180 min for the book, 70 for the dated
    # vendor file). A census that read the first sentence would report the
    # vendor route with the flip scan's bound - a false statement in a monitor.
    composed = "".join(page for _status, page in (
        _refusal("stale_snapshot", _stale_detail(age=181, bound=180),
                 section="/flip-scan"),
        _refusal("stale_snapshot", _stale_detail(age=181, bound=70),
                 section="/vendor-watch"),
    ))
    at_181 = parse_instant("2026-12-04T21:25:52Z")
    flip_record = read_page(ROUTE_BY_PATH["/flip-scan"], 409, composed, at_181, 1)
    vendor_record = read_page(ROUTE_BY_PATH["/vendor-watch"], 409, composed,
                              at_181, 1)
    check("composed-page: each route reads its own section's bound",
          (flip_record.bound_reported, vendor_record.bound_reported) == (180, 70),
          f"flip {flip_record.bound_reported}, vendor {vendor_record.bound_reported}")
    check("composed-page: neither route inherits the other's sentence",
          not check_record(ROUTE_BY_PATH["/vendor-watch"], vendor_record, 1)
          and not check_record(ROUTE_BY_PATH["/flip-scan"], flip_record, 1),
          str(check_record(ROUTE_BY_PATH["/vendor-watch"], vendor_record, 1)[:1]))
    # And the tag is not an excuse: a vendor section that refuses on the book's
    # bound is still the wrong bound, read from its own sentence.
    lying = _refusal("stale_snapshot", _stale_detail(age=181, bound=180),
                     section="/vendor-watch")[1]
    check("composed-page: a section refusing on the wrong bound is still red",
          any(name == "age-arithmetic"
              for name, _detail in check_record(
                  ROUTE_BY_PATH["/vendor-watch"],
                  read_page(ROUTE_BY_PATH["/vendor-watch"], 409, lying, at_181, 1),
                  1)))
    # A page with no section tags is the one-refusal page the gate always read.
    untagged = _refusal("stale_snapshot", _stale_detail(age=181, bound=70))[1]
    check("composed-page: an untagged refusal page reads as it always did",
          read_page(ROUTE_BY_PATH["/vendor-watch"], 409, untagged, at_181, 1)
          .bound_reported == 70)

    # --- 2. the age arithmetic, either side of the bound --------------------
    state_181, age_181 = rot_state("20261204T182452Z",
                                   parse_instant("2026-12-04T21:25:52Z"), 180)
    state_179, age_179 = rot_state("20261204T182452Z",
                                   parse_instant("2026-12-04T21:23:52Z"), 180)
    check("age-arithmetic: 181 min against a 180 min bound is rot",
          state_181 == "stale" and age_181 == 181, f"{state_181} {age_181}")
    check("age-arithmetic: 179 min against a 180 min bound is not",
          state_179 == "fresh" and age_179 == 179, f"{state_179} {age_179}")

    pages_179 = _healthy_pages()
    pages_179["/professions"] = _refusal("stale_snapshot", _stale_detail(age=179))
    report_179 = census(pages_179, parse_instant("2026-12-04T21:23:52Z"))
    check("age-arithmetic: a stale refusal at 179 min does not count as rot",
          not any(r.rot for r in report_179.records if r.route == "/professions"),
          str([(r.route, r.klass) for r in report_179.records]))
    check("age-arithmetic: a stale refusal at 179 min is caught as a bound lie",
          found(report_179, "bound-consistency"), str(report_179.findings[:1]))

    lie = _healthy_pages()
    lie["/professions"] = _refusal("stale_snapshot", _stale_detail(age=100))
    lie_report = census(lie, parse_instant("2026-12-04T21:25:52Z"))
    check("age-arithmetic: a page that under-reports its age is red",
          any(check_name == "age-arithmetic" and "delta" in detail
              for check_name, detail in lie_report.findings),
          str(lie_report.findings[:1]))

    drift = _healthy_pages()
    drift["/professions"] = _refusal("stale_snapshot", _stale_detail(age=181, bound=90))
    drift_report = census(drift, parse_instant("2026-12-04T21:25:52Z"))
    check("age-arithmetic: an undocumented bound is red",
          any(check_name == "age-arithmetic" and "documented bound" in detail
              for check_name, detail in drift_report.findings),
          str(drift_report.findings[:1]))

    # --- 3. classification: a code nobody taught the gate fails -------------
    with tempfile.TemporaryDirectory(prefix="refusal-census-doc-") as tmpdir:
        doc = Path(tmpdir) / "AH-CONTRACT.md"
        doc.write_text("The bound is a parameter, default 240. "
                       "`wow_vendor_watch.py` deliberately passes 70.\n",
                       encoding="utf-8", newline="")
        saved_doc = globals()["DOC"]
        try:
            globals()["DOC"] = doc
            doc_findings = check_documented_bounds()
        finally:
            globals()["DOC"] = saved_doc
    check("age-arithmetic: a bound the contract no longer states is red",
          len(doc_findings) == 1 and "'default 180'" in doc_findings[0][1],
          str(doc_findings[:1]))
    check("age-arithmetic: the committed contract states both pinned bounds",
          check_documented_bounds() == [])

    unknown = _healthy_pages()
    unknown["/professions"] = _refusal("cosmic_rays")
    unknown_report = census(unknown, now, tolerance=1)
    check("refusal-class: an unclassified code is red, not a shrug",
          found(unknown_report, "refusal-class"), str(unknown_report.findings[:1]))

    truncated = _healthy_pages()
    truncated["/professions"] = _refusal(
        "stale_snapshot", "houses snapshot is old; run wow_ah_sync.py")
    truncated_report = census(truncated, now, tolerance=1)
    check("age-arithmetic: a stale refusal with no timestamp or bound is red",
          found(truncated_report, "age-arithmetic"),
          str(truncated_report.findings[:1]))

    clash = _healthy_pages()
    clash["/professions"] = _refusal("stale_snapshot", _stale_detail(),
                                     attr="missing_snapshot")
    clash_report = census(clash, parse_instant("2026-12-04T21:25:52Z"))
    check("refusal-class: markup and prose naming different codes is red",
          found(clash_report, "refusal-class"), str(clash_report.findings[:1]))

    # --- 4. the roadmap may not contradict the census -----------------------
    stale_pages = _healthy_pages()
    stale_pages["/professions"] = _refusal("stale_snapshot", _stale_detail())
    at_noon = parse_instant("2026-12-04T21:25:52Z")
    stale_synthetic = census(stale_pages, at_noon)
    contradictions = check_roadmap(stale_synthetic, ROADMAP_HTML)
    check("roadmap-truth: a stale route advertised as shipped is red",
          any("/professions" in detail for _, detail in contradictions),
          str(contradictions[:1]))
    agreeing = census(stale_pages, at_noon)
    check("roadmap-truth: the same census over a roadmap that says next passes",
          not check_roadmap(agreeing, _retitled("next")))
    check("roadmap-truth: a roadmap without the route is not a claim about it",
          not check_roadmap(agreeing, ROADMAP_HTML.replace('href="/professions"',
                                                          'href="/about"')))

    # --- 5. /gaps must carry the freshness line -----------------------------
    silent = check_gaps(stale_synthetic, "<p>What this site cannot answer</p>")
    check("gaps-freshness: a /gaps with no freshness line is red",
          any("carries no line" in detail for _, detail in silent), str(silent[:1]))
    line = ("<p>houses snapshot 20261204T182452Z is 181 min old; run "
            "wow_ah_sync.py to refresh it</p>")
    check("gaps-freshness: a line with the stamp, the source, the live age and "
          "the command passes", not check_gaps(stale_synthetic, line))
    wrong = check_gaps(stale_synthetic, line.replace("181 min", "120 min"))
    check("gaps-freshness: a remembered age on that line is red",
          any("remembered age" in detail for _, detail in wrong), str(wrong[:1]))
    nosource = check_gaps(stale_synthetic, line.replace("houses snapshot",
                                                        "snapshot"))
    check("gaps-freshness: a line that does not say which dependency is red",
          any("which dependency" in detail for _, detail in nosource),
          str(nosource[:1]))

    # --- 6. the monitor, proved both ways -----------------------------------
    check("monitor: a healthy census exits 0",
          monitor_reasons(healthy, DEFAULT_THRESHOLD_HOURS) == [],
          str(monitor_reasons(healthy, DEFAULT_THRESHOLD_HOURS)[:1]))
    young = _healthy_pages()
    young["/professions"] = _refusal(
        "stale_snapshot", _stale_detail(age=200),
        )
    young_report = census(young, parse_instant("2026-12-04T21:44:52Z"))
    check("monitor: rot younger than the threshold does not page anyone",
          monitor_reasons(young_report, DEFAULT_THRESHOLD_HOURS) == [],
          str(monitor_reasons(young_report, DEFAULT_THRESHOLD_HOURS)[:1]))
    old = _healthy_pages()
    old["/professions"] = _refusal("stale_snapshot", _stale_detail(age=420))
    old_report = census(old, parse_instant("2026-12-05T01:24:52Z"))
    reasons = monitor_reasons(old_report, DEFAULT_THRESHOLD_HOURS)
    check("monitor: rot past the threshold exits non-zero and names the route",
          len(reasons) == 1 and reasons[0].startswith("/professions")
          and "420 min" in reasons[0], str(reasons[:1]))

    unaged = _healthy_pages()
    unaged["/professions"] = _refusal("missing_snapshot",
                                      "no AH cache at ah_cache.db; run wow_ah_sync.py")
    unaged_report = census(unaged, now, tolerance=1)
    check("monitor: an operational refusal with no age is not silently inside "
          "the threshold",
          monitor_reasons(unaged_report, DEFAULT_THRESHOLD_HOURS) != [],
          str(monitor_reasons(unaged_report, DEFAULT_THRESHOLD_HOURS)[:1]))

    # --- 7. the monitor as a process, exit codes and all --------------------
    def child(*arguments):
        return subprocess.run([sys.executable, str(Path(__file__).resolve()),
                               *arguments], capture_output=True, text=True,
                              timeout=300)

    healthy_run = child("--monitor", "--fixture")
    check("monitor: the process exits 0 over the healthy canary",
          healthy_run.returncode == 0, healthy_run.stdout[-300:])
    rot_run = child("--monitor", "--fixture-stale")
    check("monitor: the process exits 1 over the rotted canary, naming the "
          "route and the snapshot",
          rot_run.returncode == 1 and "/professions" in rot_run.stdout
          and "20261203T000000Z" in rot_run.stdout, rot_run.stdout[-400:])
    wide_run = child("--monitor", "--fixture-stale", "--threshold-hours", "30")
    check("monitor: the same rot inside a wider pinned threshold exits 0",
          wide_run.returncode == 0, wide_run.stdout[-300:])

    # --- 8. a gap, not a pass, when the pages cannot be read ----------------
    try:
        check_roadmap(census(_healthy_pages(), now), "<p>not a roadmap</p>")
        check("gap: a roadmap with no items is a named gap", False)
    except GateGap:
        check("gap: a roadmap with no items is a named gap", True)

    print()
    if failures:
        print(f"self-test FAILED: {failures} of {len(canaries)} checks")
        return 1
    print(f"self-test ok: {len(canaries)} checks, every planted defect caught")
    return 0


# --------------------------------------------------------------------- main

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="A refusing route must be visible: census, bounds, roadmap, gaps.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true",
                      help="census the running site instead of the fixture world")
    mode.add_argument("--monitor", action="store_true",
                      help="census the site and exit non-zero when an operational "
                           f"refusal is past --threshold-hours")
    mode.add_argument("--self-test", action="store_true",
                      help="plant one defect per rule and require each to go red")
    world = parser.add_mutually_exclusive_group()
    world.add_argument("--fixture", action="store_true",
                       help="the canary world at its pinned instant (the default)")
    world.add_argument("--fixture-stale", action="store_true",
                       help="the canary world at the stale instant: the monitor's "
                            "negative control, used by --self-test")
    parser.add_argument("--url", default=os.environ.get("NOTTHOTT_SITE_URL",
                                                        DEFAULT_URL),
                        help=f"the site to probe (default {DEFAULT_URL})")
    parser.add_argument("--now", metavar="ISO8601",
                        help="evaluate ages at this instant instead of the clock")
    parser.add_argument("--threshold-hours", type=float,
                        default=DEFAULT_THRESHOLD_HOURS,
                        help="monitor threshold in hours "
                             f"(default {DEFAULT_THRESHOLD_HOURS:g})")
    parser.add_argument("--json", action="store_true",
                        help="one JSON document with the source, the instant and "
                             "every route's record")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        use_fixture = args.fixture or args.fixture_stale
        if args.live and use_fixture:
            print("GAP --live probes the site; the fixture flags name a world")
            return 2
        if use_fixture:
            sys.path.insert(0, str(ROOT / "testing"))
            import auction_plan_fixture as fixture  # noqa: E402
            fixture_now = fixture.STALE_NOW if args.fixture_stale else fixture.NOW
            return run_fixture(fixture_now, monitor=args.monitor,
                               threshold_hours=args.threshold_hours,
                               as_json=args.json)
        now = parse_instant(args.now) if args.now else None
        if args.live or args.monitor:
            # The monitor reads the site a visitor reaches; naming a canary world
            # (--fixture) is the only way to point it at a pinned one.
            return run_live(args.url, now=now, monitor=args.monitor,
                            threshold_hours=args.threshold_hours, as_json=args.json)
        sys.path.insert(0, str(ROOT / "testing"))
        import auction_plan_fixture as fixture  # noqa: E402
        return run_fixture(fixture.NOW, as_json=args.json)
    except GateGap as gap:
        print(f"GAP {gap}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
