#!/usr/bin/env python3
"""link_gate.py — every internal link a visitor can click resolves, and every
route a page advertises as live answers.

The site is served from this tree on a free loopback port, crawled one hop from
a fixed seed tuple, and checked four ways:

  links-resolve    every internal `href` on every seed page answers 200 or a 3xx
                   that lands on 200: no 404, no 409, no 500. An href carrying
                   `data-dead` is a declared absence and is checked by
                   `dead-anchor-reason` instead; hrefs with `{`/`}` are
                   documentation templates (text, not links) and external hosts
                   are out of scope.
  roadmap-routes   `/roadmap` advertises each item's state and its route. A
                   shipped route the tree can always serve is drawn as a link
                   and must answer 200. A route template (`/item/{id}`), the
                   CLI-first em dash, and a market screen's route are named as
                   text instead: the first two are not pages, and a market
                   screen answers only from a pinned auction book, so a link
                   would promise a page the site cannot stand behind.
  timeline-rows    a `/timeline` row links to an item page only when this
                   server answers that page. Every other row carries
                   `data-dead` with a pinned reason and says it in visible text.
  dead-anchor-reason  a `data-dead` reason is one of a pinned tuple and the
                   reason is rendered as visible text. A declared absence that
                   actually resolves is also a failure: the marker hides a
                   working link from `links-resolve`.

The seeds are a fixed tuple — one per surface that exists as a page — so the
crawl is deterministic and cheap: no discovery, no recursion, no public URL.
The market screens (`/professions`, `/flip-scan`, `/vendor-watch`) are not
seeds: without a fresh auction book they answer 409 `stale_snapshot`, and
`testing/capability_gate.py` already probes them against the pinned fixture
market. What this gate owes them is the roadmap rule above: a screen that
refuses when its data is stale is not published as a one-click page.

The server is `testing/serve.py` from the tree under test, on a port the kernel
picks, with the committed chat read-model fixture (or the live databases with
`--live`). It is stopped on exit and on failure. Nothing outside 127.0.0.1 is
read, no clock reaches the output, and two runs print identical bytes.

`--self-test` plants one defect per check in a throwaway copy of `wow-site` and
requires each to go red; a gate that cannot be shown to fail guards nothing.

Exit 0 clean, 1 on any failure, 2 on a usage error.

Run: python3 testing/link_gate.py
     python3 testing/link_gate.py --live          # the host's own databases
     python3 testing/link_gate.py --self-test
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"
# One seed per surface that exists as a page for every visitor. `/credits` is a
# 302 to `/thanks` (a provenance chip still links the old name), so it is a seed
# whose answer is a redirect: the crawl follows it and requires the landing page.
SEEDS = ("/", "/chat", "/timeline", "/roadmap", "/pulse", "/how", "/gaps",
         "/search?q=thunder", "/talents", "/item/19019", "/credits", "/thanks")
# A declared absence carries one of these reasons, and the phrase is what the
# page has to say out loud. Silence is the failure.
DEAD_REASONS = {"removed": "removed", "not-served": "no page in this database"}
# The module whose screens answer from a pinned auction book rather than from
# the tree. A roadmap link to one of them is a promise the static page cannot
# keep; the row names the route and the condition instead.
MARKET_MODULES = frozenset({"wow-auction"})
MARKET_CONDITION = "answers from a pinned auction snapshot"
TIMELINE_ITEM_TABLES = ("Item", "ItemSparse")
REDIRECTS = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 3

MATRIX_HEADER = ("capability", "module", "entry point", "schema id", "route",
                 "status")
NO_ROUTE = "\u2014"

ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
ATTRIBUTE = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*"([^"]*)"')
TAG = re.compile(r"<[^>]+>")
DEAD_ELEMENT = re.compile(
    r"<([a-zA-Z][a-zA-Z0-9]*)\b([^>]*?)data-dead=\"([^\"]*)\"([^>]*)>(.*?)</\1>",
    re.S)
ROADMAP_ITEM = re.compile(
    r'<li class="roadmap__item" data-roadmap-state="([^"]*)">(.*?)</li>', re.S)
ROADMAP_LINK = re.compile(r'<a class="roadmap__route" href="([^"]*)">([^<]*)</a>')
ROADMAP_TEXT = re.compile(r'<span class="roadmap__route">([^<]*)</span>')
ROADMAP_CONDITION = re.compile(
    r'<span class="roadmap__condition">([^<]*)</span>')
TIMELINE_ROW = re.compile(
    r'<li class="timeline__row timeline__row--([^"]*)" data-timeline-row[^>]*>'
    r'(.*?)</li>', re.S)
TIMELINE_LINK = re.compile(r'<a class="timeline__row-id" href="([^"]*)"')
TIMELINE_TEXT = re.compile(r'<span class="timeline__row-id"([^>]*)>(.*?)</span>',
                           re.S)
ITEM_ROW_ID = re.compile(r"^item (\d+)\b")


# ----------------------------------------------------------------- fetching

class Finding(str):
    """One failure: the prose a human reads, and the subject it is about.

    It *is* a `str`, so every printer and every self-test that reads the
    message keeps working unchanged. `.subject` is the finding's stable
    identity — the route, the item id, the seed page — and it is never parsed
    back out of the message. A census built on these fingerprints cannot file a
    second issue because somebody reworded a sentence.

    `.klass` is the failure class the check measured — the HTTP status a link
    answered — and is empty when the check measured nothing finer than the
    gate itself. The census groups by `(case, class)`, so a class is read off
    the measurement, never parsed back out of the message either.
    """

    def __new__(cls, subject, detail, klass=""):
        finding = super().__new__(cls, detail)
        finding.subject = subject
        finding.klass = str(klass or "")
        return finding


class Site:
    """One page fetcher against the served instance; no redirects followed."""

    def __init__(self, base):
        self.base = base
        self.host = urllib.parse.urlsplit(base).hostname or HOST
        self._redirect = urllib.request.HTTPRedirectHandler()
        self._redirect.redirect_request = lambda *a, **k: None
        self._opener = urllib.request.build_opener(self._redirect)
        self._cache = {}

    def get(self, path):
        """(status, location, body bytes) for one same-host path."""
        if path in self._cache:
            return self._cache[path]
        url = self.base + _quote(path)
        request = urllib.request.Request(url, headers={"Accept": "text/html"})
        try:
            with self._opener.open(request, timeout=30) as response:
                answer = (response.status, response.headers.get("Location"), response.read())
        except urllib.error.HTTPError as error:
            answer = (error.code, error.headers.get("Location"), error.read())
        except urllib.error.URLError as error:
            # A refused connection is the server still starting, not an answer:
            # it is not cached, so the readiness poll can retry.
            return (0, None, str(error).encode("utf-8"))
        self._cache[path] = answer
        return answer

    def status(self, path):
        """The status of `path` after any same-host redirect chain."""
        seen = []
        current = path
        status = 0
        for _ in range(MAX_REDIRECTS + 1):
            status, location, _body = self.get(current)
            if status not in REDIRECTS or not location:
                return status
            target = _path(urllib.parse.urljoin(self.base + current, location))
            if target in seen:
                return status
            seen.append(target)
            current = target
        return status


def _quote(path):
    return urllib.parse.quote(path, safe="/?=&%:@,+")


def _path(url, host=None):
    """The same-host path of an already-resolved target, or None when external.

    `host` is the served instance's own host: the gate starts a loopback server,
    but a census reads the LAN address the operator's visitors use, and every
    internal href on that site has the LAN hostname.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.scheme and parts.scheme not in ("http", "https"):
        return None
    if parts.hostname and parts.hostname != (host or HOST):
        return None
    return urllib.parse.urlunsplit(("", "", parts.path or "/", parts.query, ""))


def _skip(href):
    """A target this gate does not follow, with the reason in the docstring."""
    if not href or href.startswith("#") or href.startswith("mailto:"):
        return True
    if "{" in href or "}" in href:
        return True
    return False


def _text(fragment):
    return " ".join(html.unescape(TAG.sub(" ", fragment)).split())


def _attrs(text):
    return {name.lower(): value for name, value in ATTRIBUTE.findall(text)}


def anchors(body):
    """Every `<a>` on a page: (href, attributes, visible text)."""
    found = []
    for raw, inner in ANCHOR.findall(body):
        attributes = _attrs(raw)
        if "href" not in attributes:
            continue
        found.append((html.unescape(attributes["href"]), attributes, _text(inner)))
    return found


def dead_elements(body):
    """Every element carrying `data-dead`: (tag, reason, visible text)."""
    found = []
    for match in DEAD_ELEMENT.finditer(body):
        found.append((match.group(1).lower(), html.unescape(match.group(3)),
                      _text(match.group(5))))
    return found


# ----------------------------------------------------------------- the server

def free_port():
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


class Server:
    """`testing/serve.py` from the tree under test, on a free loopback port."""

    def __init__(self, root, fixture):
        self.root = Path(root)
        self.fixture = fixture
        self.process = None
        self.base = ""
        self.output = ""

    def __enter__(self):
        try:
            return self.start()
        except BaseException:
            self.stop()
            raise

    def start(self):
        port = free_port()
        command = [sys.executable, str(self.root / "testing" / "serve.py"),
                   "--host", HOST, "--port", str(port)]
        if self.fixture:
            command += ["--fixture", str(self.fixture)]
        self.process = subprocess.Popen(
            command, cwd=str(self.root), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        self.base = f"http://{HOST}:{port}"
        self._wait()
        return self

    def _wait(self, timeout=30):
        deadline = time.monotonic() + timeout
        site = Site(self.base)
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self.output = self.process.stdout.read()
                raise SystemExit(
                    f"link gate: the server exited before it answered "
                    f"({self.process.returncode}):\n{self.output.strip()[:1200]}")
            if site.get("/healthz")[0] == 200:
                return
            time.sleep(0.05)
        raise SystemExit("link gate: the server did not answer /healthz in "
                         f"{timeout}s")

    def __exit__(self, *_exc):
        self.stop()
        return False

    def stop(self):
        if self.process is None or self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=10)


# ------------------------------------------------------------------- inputs

def matrix_rows(path):
    """capability -> module, from the capability matrix `CAPABILITIES.md`."""
    rows, inside = {}, False
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            inside = False
            continue
        cells = [cell.strip().strip("`").strip()
                 for cell in stripped.strip("|").split("|")]
        if not inside:
            inside = tuple(cells) == MATRIX_HEADER
            continue
        if all(cell and set(cell) <= {"-", ":"} for cell in cells):
            continue
        if len(cells) == len(MATRIX_HEADER):
            rows[cells[0]] = cells[1]
    return rows


def roadmap_items(root):
    path = Path(root) / "wow-site" / "data" / "roadmap.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    return [item for item in document.get("items") or [] if isinstance(item, dict)]


def timeline_ids(root):
    """{item id: {kinds}} for the routed tables of the committed ledger."""
    path = Path(root) / "wow-timeline" / "data" / "timeline.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    found = {}
    for build in document.get("builds") or []:
        for table in build.get("tables") or []:
            if table.get("table") not in TIMELINE_ITEM_TABLES:
                continue
            for row in table.get("rows") or []:
                found.setdefault(int(row["id"]), set()).add(row["kind"])
    return found


# ------------------------------------------------------------------- checks

def check_links(site, root):
    """Every internal href on every seed page answers a page."""
    failures, targets, seeds = [], {}, []
    for seed in SEEDS:
        try:
            status, _location, body = site.get(seed)
        except OSError as drop:
            # A connection that dies mid-probe is a fact about the probe, not a
            # crash of the census: the deploy restarts the site on its own
            # schedule, and http.client.RemoteDisconnected used to take the whole
            # run down with it (2026-12-05T20:00, census and deploy both at :00).
            failures.append(Finding(
                seed, f"{seed} could not be fetched: {type(drop).__name__}: {drop}",
                klass="probe-unreachable"))
            continue
        if site.status(seed) != 200:
            failures.append(Finding(
                seed, f"{seed} answers {status} and does not land on 200",
                klass=str(status)))
            continue
        seeds.append(seed)
        for href, attributes, _text_value in anchors(body.decode("utf-8", "replace")):
            if _skip(href) or "data-dead" in attributes:
                continue
            target = _path(urllib.parse.urljoin(site.base + seed, href), site.host)
            if target is None:
                continue
            targets.setdefault(target, []).append(seed)
    for target in sorted(targets):
        if site.status(target) != 200:
            origin = ", ".join(sorted(set(targets[target])))
            status = site.get(target)[0]
            failures.append(Finding(
                target, f"{target} answers {status} (linked from {origin})",
                klass=str(status)))
    return failures, (
        f"{len(targets)} internal target(s) from {len(seeds)} seed(s) answer a page")


def check_roadmap(site, root):
    """A shipped route is a link only when this tree can serve it."""
    body = site.get("/roadmap")[2].decode("utf-8", "replace")
    rows = ROADMAP_ITEM.findall(body)
    items = roadmap_items(root)
    modules = matrix_rows(Path(root) / "wow-site" / "CAPABILITIES.md")
    failures, linked = [], 0
    if len(rows) != len(items):
        failures.append(Finding(
            "/roadmap", f"/roadmap draws {len(rows)} item(s); the committed "
                        f"snapshot holds {len(items)}"))
    for number, (item, (state, chunk)) in enumerate(zip(items, rows), 1):
        capability = str(item.get("capability") or "")
        label = capability[:60]
        route = item.get("route")
        subject = (str(route) if route not in (None, NO_ROUTE)
                   else f"roadmap item {number}")
        module = modules.get(capability)
        anchors_here = ROADMAP_LINK.findall(chunk)
        text_here = ROADMAP_TEXT.findall(chunk)
        if module is None:
            failures.append(Finding(
                subject, f"item {number} ({label!r}) is not a capability "
                         "matrix cell"))
            continue
        if state != "shipped":
            if anchors_here:
                failures.append(Finding(
                    subject, f"item {number} ({label!r}) is {state} and links "
                             f"{anchors_here[0][0]!r}"))
            continue
        if route == NO_ROUTE:
            if anchors_here:
                failures.append(Finding(
                    subject, f"item {number} ({label!r}) is CLI-first and "
                             "publishes the em dash as a link"))
            continue
        if "{" in str(route):
            if anchors_here:
                failures.append(Finding(
                    subject, f"item {number} ({label!r}) publishes the route "
                             f"template {route!r} as a link"))
            elif str(route) not in [html.unescape(value) for value in text_here]:
                failures.append(Finding(
                    subject, f"item {number} ({label!r}) names no route: "
                             f"{route!r} is neither linked nor drawn as text"))
            continue
        if module in MARKET_MODULES:
            if anchors_here:
                failures.append(Finding(
                    subject, f"item {number} ({label!r}) links the market "
                             f"screen {route!r}; it answers only from a "
                             "pinned auction book"))
                continue
            condition = " ".join(ROADMAP_CONDITION.findall(chunk))
            if MARKET_CONDITION not in condition:
                failures.append(Finding(
                    subject, f"item {number} ({label!r}) names the market "
                             f"screen {route!r} with no condition; "
                             f"expected {MARKET_CONDITION!r}"))
            continue
        if not anchors_here:
            failures.append(Finding(
                subject, f"item {number} ({label!r}) ships {route!r} and "
                         "does not link it"))
            continue
        href, drawn = anchors_here[0]
        href = html.unescape(href)
        if href != str(route) or html.unescape(drawn) != str(route):
            failures.append(Finding(
                subject, f"item {number} ({label!r}) links {href!r} for "
                         f"route {route!r}"))
            continue
        status = site.status(href)
        if status != 200:
            failures.append(Finding(
                subject, f"item {number} ({label!r}) links {href!r}, which "
                         f"answers {status}", klass=str(status)))
            continue
        linked += 1
    return failures, (f"{len(items)} item(s); {linked} shipped route(s) linked "
                      "and answering")


def _row_id(chunk):
    """The item id a timeline row's id line names, or None for other tables.

    Only the routed tables draw `item <id>`; a spell or reagent row draws its
    own noun and has no page family, so it is not this check's business.
    """
    link = TIMELINE_LINK.search(chunk)
    if link:
        opened = chunk.find(">", link.start()) + 1
        label = _text(chunk[opened:chunk.find("</a>", opened)])
    else:
        span = TIMELINE_TEXT.search(chunk)
        if not span:
            return None
        label = _text(span.group(2))
    match = ITEM_ROW_ID.match(label.strip())
    return int(match.group(1)) if match else None


def check_timeline(site, root):
    """A timeline row links an item page exactly when this server answers it."""
    body = site.get("/timeline")[2].decode("utf-8", "replace")
    rows = {}
    for kind, chunk in TIMELINE_ROW.findall(body):
        item_id = _row_id(chunk)
        if item_id is None:
            continue
        link = TIMELINE_LINK.search(chunk)
        span = TIMELINE_TEXT.search(chunk)
        rows[item_id] = {
            "kind": kind,
            "href": html.unescape(link.group(1)) if link else None,
            "reason": _attrs(span.group(1)).get("data-dead") if span else None,
            "chunk": chunk,
        }
    ledger = timeline_ids(root)
    failures, linked, named = [], 0, 0
    for item_id in sorted(ledger):
        page = f"/item/{item_id}"
        servable = site.status(page) == 200
        row = rows.get(item_id)
        if row is None:
            failures.append(Finding(
                f"item {item_id}",
                f"row {item_id} is in the ledger and not on the page"))
            continue
        if servable:
            if row["href"] != page:
                failures.append(Finding(
                    f"item {item_id}", f"row {item_id} has a page and no link to it"))
            elif row["reason"]:
                failures.append(Finding(
                    f"item {item_id}",
                    f"row {item_id} links {page} and is marked dead"))
            else:
                linked += 1
            continue
        if row["href"]:
            failures.append(Finding(
                f"item {item_id}",
                f"row {item_id} links {row['href']!r}; {page} "
                f"answers {site.get(page)[0]}",
                klass=str(site.get(page)[0])))
            continue
        expected = "removed" if "removed" in ledger[item_id] else "not-served"
        if row["reason"] != expected:
            failures.append(Finding(
                f"item {item_id}",
                f"row {item_id} has no page and declares "
                f"{row['reason']!r}, expected {expected!r}"))
            continue
        phrase = DEAD_REASONS[expected]
        if phrase not in _text(row["chunk"]):
            failures.append(Finding(
                f"item {item_id}",
                f"row {item_id} declares {expected!r} and does not "
                f"say {phrase!r} in its text"))
            continue
        named += 1
    for item_id in sorted(set(rows) - set(ledger)):
        failures.append(Finding(
            f"item {item_id}",
            f"row {item_id} is on the page and not in the ledger"))
    return failures, (f"{len(ledger)} item row(s); {linked} linked, {named} "
                      "named as no page")


def check_dead_reasons(site, root):
    """A declared absence names a pinned reason and says it out loud."""
    failures, declared = [], 0
    for seed in SEEDS:
        body = site.get(seed)[2].decode("utf-8", "replace")
        for tag, reason, text in dead_elements(body):
            if reason not in DEAD_REASONS:
                failures.append(Finding(
                    seed, f"{seed}: <{tag} data-dead={reason!r}> is not "
                          f"one of {tuple(sorted(DEAD_REASONS))}"))
                continue
            phrase = DEAD_REASONS[reason]
            if phrase not in text:
                failures.append(Finding(
                    seed, f"{seed}: <{tag} data-dead={reason!r}> does "
                          f"not say {phrase!r} in its text"))
                continue
            declared += 1
        for href, attributes, text in anchors(body):
            if "data-dead" not in attributes:
                continue
            target = _path(urllib.parse.urljoin(site.base + seed, href),
                           site.host)
            if target is not None and not _skip(href) and site.status(target) == 200:
                failures.append(Finding(
                    seed, f"{seed}: {href!r} is marked "
                          f"data-dead={attributes['data-dead']!r} and "
                          "resolves"))
    return failures, (f"{declared} declared absence(s), each pinned and said")


CHECKS = (("links-resolve", check_links),
          ("roadmap-routes", check_roadmap),
          ("timeline-rows", check_timeline),
          ("dead-anchor-reason", check_dead_reasons))


def run_gate(root, fixture):
    """Every check against one served tree: [(name, note, problems)]."""
    results = []
    with Server(root, fixture) as server:
        site = Site(server.base)
        for name, check in CHECKS:
            problems, note = check(site, root)
            results.append((name, note, problems))
    return results


# ----------------------------------------------------------------- self-test

def _build_tree(base):
    """A throwaway root: a copy of wow-site and serve.py, neighbours linked."""
    root = Path(base) / "root"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "wow-site", root / "wow-site",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (root / "testing").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "testing" / "serve.py", root / "testing" / "serve.py")
    # `/roadmap` draws docs/roadmap.md, one level above the module. Without the
    # doc the page is its own "missing document" notice and draws no item, so a
    # throwaway tree would fail the clean run for a reason the real tree lacks.
    shutil.copytree(ROOT / "docs", root / "docs")
    for name in sorted(path.name for path in ROOT.iterdir()
                       if path.is_dir() and path.name.startswith("wow-")):
        if name != "wow-site":
            (root / name).symlink_to(ROOT / name, target_is_directory=True)
    return root


def _plant(root, filename, old, new):
    path = Path(root) / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect, {filename} changed: "
                         f"{old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def _run_child(root, fixture):
    command = [sys.executable, str(Path(__file__).resolve()), "--root", str(root),
               "--fixture", str(fixture)]
    result = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True,
                            timeout=300)
    return result.returncode, result.stdout + result.stderr


def _expect_red(label, root, fixture, output_needle):
    code, output = _run_child(root, fixture)
    if code == 0:
        print(f"FAIL {label}: exit 0, the gate did not catch it")
        print(output.strip()[:900])
        return 1
    if output_needle not in output:
        print(f"FAIL {label}: red for the wrong reason, {output_needle!r} missing")
        print(output.strip()[:900])
        return 1
    print(f"PASS {label}: {output_needle} went red")
    return 0


def self_test(fixture):
    failures, canaries = 0, []

    def red(label, root, needle):
        nonlocal failures
        canaries.append(label)
        failures += _expect_red(label, root, fixture, needle)

    with tempfile.TemporaryDirectory(prefix="link-gate-selftest-") as tmp:
        clean = _build_tree(Path(tmp) / "clean")
        code, output = _run_child(clean, fixture)
        if code != 0:
            print("FAIL clean-tree: the unmodified site does not pass")
            print(output.strip()[:1200])
            failures += 1
        else:
            print("PASS clean-tree: the unmodified site passes")

        root = _build_tree(Path(tmp) / "dead")
        _plant(root, "wow-site/render/html.py", '    out.append("</footer>")',
               '    out.append(\'<a href="/no-such-page">a missing page</a>'
               '</footer>\')')
        red("dead-link-canary", root, "FAIL links-resolve")

        root = _build_tree(Path(tmp) / "unpinned")
        _plant(root, "wow-site/render/html.py", '    out.append("</footer>")',
               '    out.append(\'<a href="/no-such-page" data-dead="broken">'
               'gone</a></footer>\')')
        red("unpinned-reason-canary", root, "FAIL dead-anchor-reason")

        root = _build_tree(Path(tmp) / "silent")
        _plant(root, "wow-site/render/html.py", '    out.append("</footer>")',
               '    out.append(\'<a href="/no-such-page" data-dead="removed">'
               'gone</a></footer>\')')
        red("silent-reason-canary", root, "FAIL dead-anchor-reason")

        root = _build_tree(Path(tmp) / "route-link")
        _plant(root, "wow-site/render/html.py",
               '                if item.get("href"):',
               '                if item.get("route"):')
        red("route-link-canary", root, "FAIL roadmap-routes")

        root = _build_tree(Path(tmp) / "condition")
        _plant(root, "wow-site/render/html.py",
               '                    if item.get("condition"):',
               '                    if False:')
        red("condition-canary", root, "FAIL roadmap-routes")

        root = _build_tree(Path(tmp) / "timeline-link")
        _plant(root, "wow-site/view.py",
               "    if href is not None and int(row[\"id\"]) not in served:",
               "    if False:")
        red("timeline-link-canary", root, "FAIL timeline-rows")

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print(f"PASS self-test: every planted defect failed its check ({len(canaries)})")
    return 0


# --------------------------------------------------------------------- main

def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Every internal link resolves; every live route answers.")
    parser.add_argument("--root", default=str(ROOT),
                        help="the tree to serve (default: this checkout)")
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE),
                        help="the read model to serve (default: the committed "
                             "chat fixture)")
    parser.add_argument("--live", action="store_true",
                        help="serve the host's databases instead of the fixture")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test(Path(args.fixture).resolve())
    fixture = None if args.live else Path(args.fixture).resolve()
    results = run_gate(Path(args.root).resolve(), fixture)
    failed = 0
    for name, note, problems in results:
        if problems:
            failed += len(problems)
            print(f"FAIL {name}: {len(problems)} problem(s)")
            for problem in problems:
                print(f"  {problem}")
        else:
            print(f"PASS {name}: {note}")
    if failed:
        print(f"FAIL — {failed} link(s) failed")
        return 1
    print("PASS — every internal link resolves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
