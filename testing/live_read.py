#!/usr/bin/env python3
"""live_read.py — the words the served site says, and whether it is the pin's.

`testing/census.py` reads links and refusals over HTTP and the tree gates over
the fixture, but nothing read the *served pages* for the two failures a
visitor actually sees: a route the manifest publishes that no longer answers,
and a fact cell filled with a placeholder instead of the value. This module is
those three rules, and they are aggregated by the census the same way
`link_gate` and `refusal_census` are. There is no second loop here.

  route-answers   every placeholder-free route `wow-site/CAPABILITIES.md`
                  publishes answers:
                  200, or a redirect that lands on 200, or a 409 that carries
                  the documented `data-refusal` code the row's status implies.
                  A 404/405/5xx is a finding naming the route.
  absence-words   a fact cell (`<td>`, `<th>`, `<dd>`) whose whole text is an
                  unregistered absence literal — `None`, `null`, `N/A`,
                  `0 bytes`, `not captured`, … — is a finding naming the page
                  and the words. The registry's own phrases are allowed: they
                  are the site's vocabulary, and a phrase that is *false* on a
                  recorded fact needs an oracle the loop does not have (see
                  `docs/qa/autonomy/CEILING.md`).
  stale-site      the commit the deploy serves is the commit the pin names. A
                  mismatch younger than the tick's grace is a promotion in
                  flight; one older than the grace is a deploy that stopped.

Reads: HTTP, `wow-site/CAPABILITIES.md`, and the deploy's `.pinned-commit` /
`.served-commit`. Writes: nothing. No clock in the rules except the one age
the staleness rule is about, and `--now` pins it.

Exit 0 clean, 1 findings, 2 usage or a named gap.

Run: python3 testing/live_read.py --base http://127.0.0.1:8080
     python3 testing/live_read.py --base … --json
     python3 testing/live_read.py --self-test
"""
from __future__ import annotations

import argparse
import html as html_module
import http.client
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[1])
MANIFEST = ROOT / "wow-site" / "CAPABILITIES.md"

SCHEMA = "notthott-live-read/1"
DEFAULT_GRACE = 1800  # two deploy ticks at */15; a shorter mismatch is a promote in flight

# A cell that says any of these is not a value. Case matters for the two
# Python-ish tokens; the phrases are matched case-insensitively. This list is
# deliberately short and literal: a fuzzy "looks like an absence" rule would
# flag prose, and prose is not a fact cell.
LITERALS = (
    ("None", False),
    ("null", False),
    ("N/A", False),
    ("NaN", False),
    ("undefined", True),
    ("0 bytes", True),
    ("not captured", True),
    ("no known source", True),
    ("icon not read", True),
    ("level unrecorded", True),
)

CELL = re.compile(r"(?is)<(td|th|dd)\b[^>]*>(.*?)</\1>")
TAGS = re.compile(r"(?s)<[^>]+>")
REFUSAL = re.compile(r'data-refusal="([a-z_]+)"')


class Unreadable(RuntimeError):
    """The rule could not run, and the reason is not a finding about the site."""


# ------------------------------------------------------------------- manifest

def manifest_routes(root=ROOT):
    """[(route, status)] for every row the capability matrix publishes.

    Parsed through `capability_gate`, never by a second route list: a row the
    manifest does not carry cannot be probed, and a row it carries cannot be
    dropped.
    """
    import capability_gate as cg

    path = Path(root) / "wow-site" / "CAPABILITIES.md"
    if not path.is_file():
        raise Unreadable(f"no capability manifest at {path}")
    rows = cg.find_table(cg.parse_tables(path.read_text(encoding="utf-8")),
                         cg.MATRIX_HEADER, "capability matrix")
    seen, out = set(), []
    for row in rows:
        if len(row) != len(cg.MATRIX_HEADER):
            continue
        route = row[4].strip()
        if not route.startswith("/") or route in seen:
            continue
        seen.add(route)
        out.append((route, row[5].strip()))
    return out


def render_route(route):
    """Substitute the manifest's own probe values, or None for a hole nobody fills."""
    import capability_gate as cg

    probes = dict(cg.PROBES)
    for prefix, overlay in cg.ROUTE_PROBES.items():
        if route.startswith(prefix):
            probes.update(overlay)
    unknown = sorted({name for name in re.findall(r"\{([a-z_]+)\}", route)
                      if name not in probes})
    if unknown:
        return None
    path = route
    for name, value in probes.items():
        path = path.replace("{" + name + "}", value)
    return path


# ---------------------------------------------------------------- pure rules

def cell_texts(body):
    """The visible text of every fact cell, tags stripped and whitespace folded."""
    out = []
    for match in CELL.finditer(body):
        text = TAGS.sub(" ", match.group(2))
        text = re.sub(r"\s+", " ", html_module.unescape(text)).strip()
        if text:
            out.append(text)
    return out


def placeholder_cells(body):
    """[(literal, cell text)] for cells whose whole text is an absence literal."""
    found = []
    for text in cell_texts(body):
        for literal, loose in LITERALS:
            hit = text.lower() == literal.lower() if loose else text == literal
            if hit:
                found.append((literal, text))
    return found


def route_problem(status, location, body, declared):
    """Why a route failed to answer, or '' when it answered.

    A `not-yet` row is allowed to refuse: the manifest says the surface is not
    shipped, and a named `data-refusal` is that row keeping its promise. A
    shipped row must answer, and a 409 without a named code is not a refusal,
    it is a wall.
    """
    if status == 200:
        return ""
    if 300 <= status < 400 and location:
        if urlsplit(location).path in ("", "/"):
            return ""
        return f"redirects to {location}"  # one hop is followed by the caller
    if status == 409 and declared.startswith("not-yet"):
        if REFUSAL.search(body):
            return ""
        return "409 without a named data-refusal code"
    return f"answered {status}"


def stale_problem(served, pin, pin_age, grace):
    """Why the served commit is stale, or '' when it is the pin's."""
    if not pin:
        return ""  # an unpinned host follows main by design; no pin to miss
    if not served:
        return ""  # nothing extracted yet: a first deploy, not a stale one
    if served == pin:
        return ""
    if pin_age is None:
        return f"serves {served[:9]}, pin names {pin[:9]}, and the pin's age is unknown"
    if pin_age <= grace:
        return ""  # a promotion in flight is not a stopped tick
    return (f"serves {served[:9]}, pin names {pin[:9]}, "
            f"pin is {int(pin_age)}s old (grace {int(grace)}s)")


# ------------------------------------------------------------------ fetching

def _once(base, path, timeout):
    parts = urlsplit(base)
    connection = (http.client.HTTPSConnection if parts.scheme == "https"
                  else http.client.HTTPConnection)(
        parts.hostname, parts.port or (443 if parts.scheme == "https" else 80),
        timeout=timeout)
    try:
        connection.request("GET", path,
                           headers={"User-Agent": f"notthott-live-read/{SCHEMA}"})
        response = connection.getresponse()
        body = response.read(4_000_000).decode("utf-8", "replace")
        return response.status, response.getheader("Location") or "", body
    finally:
        connection.close()


def fetch(base, path, timeout=10):
    status, location, body = _once(base, path, timeout)
    if 300 <= status < 400 and location:
        target = urlsplit(location)
        follow = target.path if target.path else "/"
        if target.query:
            follow += "?" + target.query
        try:
            final_status, _location, final_body = _once(base, follow, timeout)
        except OSError:
            return status, location, body
        return final_status, location, final_body
    return status, location, body



BINDINGS = {
    "reads": [
        # The server: every route the manifest publishes is fetched from it.
        {"name": "base", "kind": "source", "varies": True},
        # The tree: the manifest decides which routes exist at all.
        {"name": "root", "kind": "source", "varies": True},
    ],
    "writes": ["schema", "mode", "base", "grace", "exit_code",
               "probed", "answered", "routes", "findings"],
}

CONTENT_CHECKED_AT = "2026-12-05T23:40:00+00:00"


def header(base, root):
    """Provenance: what was read, from where, and when the rules were last checked."""
    build = "unknown"
    proc = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True)
    if proc.returncode == 0 and proc.stdout.strip():
        build = proc.stdout.strip()
    return {"source": f"{base} + {root}/wow-site/CAPABILITIES.md",
            "build": build,
            "bindings": BINDINGS,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "content_checked_at": CONTENT_CHECKED_AT}


def check_bindings(root=ROOT):
    """Both declared reads must reach the output, or the declaration is a rumour.

    `root` varies: two trees with different manifests must yield different route
    sets. `base` varies: the document must carry the base it was handed.
    """
    import tempfile
    failures = 0
    routes_here = manifest_routes(root)
    with tempfile.TemporaryDirectory(prefix="live-read-bindings-") as tmp:
        variant = Path(tmp)
        (variant / "wow-site").mkdir(parents=True)
        source = (Path(root) / "wow-site" / "CAPABILITIES.md").read_text(encoding="utf-8")
        trimmed = "\n".join(line for line in source.splitlines()
                             if "/timeline" not in line)
        (variant / "wow-site" / "CAPABILITIES.md").write_text(trimmed, encoding="utf-8")
        try:
            routes_there = manifest_routes(variant)
        except Unreadable:
            routes_there = []
        if routes_here == routes_there:
            print("FAIL check-bindings: two different manifests produced the same "
                  "route set; root is not reaching the query")
            failures += 1
    doc = document("read", "http://192.0.2.1:9", [], 0)
    if doc["base"] != "http://192.0.2.1:9":
        print("FAIL check-bindings: the document did not carry the base it was handed")
        failures += 1
    if failures:
        return 1
    print(f"PASS check-bindings: root varies ({len(routes_here)} routes here, "
          f"{len(routes_there)} from a trimmed manifest); base reaches the document")
    return 0


def replay(path):
    """Re-run the analysis over recorded pages and compare to a written expectation.

    The expectation in the fixture was written from the page, not dumped from a
    run: a `None` cell must produce an `absence-words` finding on that route.
    """
    fixture = json.loads(Path(path).read_text())
    pages = {route: tuple(row) for route, row in fixture.get("pages", {}).items()}
    default = tuple(fixture.get("default", [200, "", "<html><body>ok</body></html>"]))

    def fetcher(_base, route, _timeout=10):
        return pages.get(route, default)

    got, _probed = probe(fixture.get("base", "http://replay.invalid"),
                         fixture.get("root", str(ROOT)), fetcher=fetcher)
    want = [tuple(row) for row in fixture.get("expect", [])]
    pairs = [((check, subject), (c, s)) for check, subject, _e in got for c, s in [want[0]]] if False else None
    failures = 0
    if len(got) != len(want):
        print(f"REPLAY FAIL: {len(got)} finding(s), expected {len(want)}")
        failures += 1
    for index, ((check, subject, evidence), expected) in enumerate(zip(got, want), start=1):
        if (check, subject) != tuple(expected):
            print(f"REPLAY FAIL row {index}: got ({check}, {subject}), want {tuple(expected)}")
            failures += 1
    if failures:
        print(f"FAIL replay: {failures} difference(s) from {path}")
        return 1
    print(f"PASS replay: {len(want)} case(s) from {Path(path).name}, "
          f"expectation written from the recorded page by hand")
    return 0


# ----------------------------------------------------------------- findings

def findings(base, root=ROOT, timeout=10, grace=DEFAULT_GRACE, now=None):
    """[(check, subject, evidence)] — pure over the fetched pages and two files.

    Kept as the old shape for census.py, which unpacks three-tuples. Callers that
    need to know *what was read* use `probe()`; a green that cannot say how many
    routes it visited is unfalsifiable from its own output.
    """
    return probe(base, root, timeout, grace, now)[0]


def probe(base, root=ROOT, timeout=10, grace=DEFAULT_GRACE, now=None, fetcher=None):
    """(findings, probed) — the second half names every route and its status.

    `fetcher` exists so a recorded page can be replayed through the same
    analysis: a replay that re-derives its fixture from the server is a second
    live run wearing a different name.
    """
    if not re.match(r"^https?://", base or ""):
        raise Unreadable(f"--base is not an http(s) URL: {base!r}")
    fetch_page = fetcher or fetch
    root = Path(root)
    routes = manifest_routes(root)
    out, probed = [], []
    for route, declared in routes:
        path = render_route(route)
        if path is None:
            out.append(("route-answers", route,
                        "a manifest placeholder has no probe value; the gate "
                        "cannot fetch it, and guessing would probe a page "
                        "nobody asked for"))
            probed.append({"route": route, "path": None, "status": None,
                           "findings": 1, "note": "no probe value"})
            continue
        try:
            status, location, body = fetch_page(base, path, timeout)
        except OSError as exc:
            raise Unreadable(f"{path} could not be fetched: {exc}") from exc
        before = len(out)
        # A route with a placeholder is probed with the manifest's own sample
        # object, and a sample nobody has is a 404 by design: the object pages
        # are covered by the words rule below and by `capability_gate`'s
        # deploy probe. The route rule owns the surfaces that take no object.
        if "{" not in route:
            problem = route_problem(status, location, body, declared)
            if problem:
                out.append(("route-answers", route, f"{path}: {problem}"))
        for literal, text in placeholder_cells(body):
            out.append(("absence-words", route,
                        f"{path}: a fact cell says {text!r} (literal {literal!r})"))
        probed.append({"route": route, "path": path, "status": status,
                       "findings": len(out) - before})

    served = (root / ".served-commit").read_text().strip() if (root / ".served-commit").is_file() else ""
    pin_file = root / ".pinned-commit"
    pin = pin_file.read_text().strip() if pin_file.is_file() else ""
    if pin:
        import time
        stamp = now if now is not None else time.time()
        age = stamp - pin_file.stat().st_mtime
        problem = stale_problem(served, pin, age, grace)
        if problem:
            out.append(("stale-site", f"{root.name or 'deploy'}/.served-commit", problem))
    return out, probed


# ------------------------------------------------------------------- self-test

def self_test():
    failures = 0

    def check(label, condition, detail=""):
        nonlocal failures
        if condition:
            print(f"PASS {label}")
        else:
            failures += 1
            print(f"FAIL {label}{(': ' + detail) if detail else ''}")

    page = ('<table><tr><td class="fact">Thunderfury</td>'
            '<td>25g</td></tr></table>')
    check("a clean cell is not a placeholder", placeholder_cells(page) == [])

    prose = ('<p>None of these pages guessed.</p>'
             '<td>the set holds none</td>')
    check("prose is not a fact cell", placeholder_cells(prose) == [])

    bad = '<td>0 bytes</td><td>None</td><td>N/A</td><td>not captured</td>'
    hits = sorted(literal for literal, _text in placeholder_cells(bad))
    check("each planted literal is named",
          hits == ["0 bytes", "N/A", "None", "not captured"], str(hits))

    with_phrase = '<td>not recorded in this build</td>'
    check("a registry phrase is not an unregistered literal",
          placeholder_cells(with_phrase) == [])

    check("200 answers", route_problem(200, "", "", "shipped") == "")
    check("404 fails and names the status",
          route_problem(404, "", "", "shipped") == "answered 404")
    check("500 fails", route_problem(500, "", "", "shipped") != "")
    check("a not-yet row may refuse by name",
          route_problem(409, "", '<p data-refusal="missing_dependency">', "not-yet t_1") == "")
    check("a shipped row may not refuse",
          route_problem(409, "", '<p data-refusal="missing_dependency">', "shipped") != "")
    check("an unnamed 409 on a not-yet row is a wall",
          route_problem(409, "", "<p>broken</p>", "not-yet t_1") != "")

    check("served == pin is not stale", stale_problem("a" * 40, "a" * 40, 9999, 1800) == "")
    check("no pin is not stale", stale_problem("a" * 40, "", 0, 1800) == "")
    check("a young mismatch is a promotion in flight",
          stale_problem("a" * 40, "b" * 40, 60, 1800) == "")
    stale = stale_problem("a" * 40, "b" * 40, 7200, 1800)
    check("an old mismatch is a stopped tick", "serves aaaaaaaa" in stale, stale)
    check("an old mismatch names the pin", "bbbbbbbb" in stale, stale)

    if failures:
        print(f"FAIL self-test: {failures} check(s) did not hold")
        return 1
    print("PASS self-test: every rule and every refusal holds")
    return 0


# ----------------------------------------------------------------------- main

def document(mode, base, result, code, probed=None, header=None):
    """The answer and its basis: a green has to say how much was read."""
    doc = {"schema": SCHEMA, "mode": mode, "base": base,
           "grace": DEFAULT_GRACE, "exit_code": code,
           "probed": len(probed or []),
           "answered": sum(1 for row in (probed or []) if row.get("status") == 200),
           "routes": probed or [],
           "findings": [{"check": c, "subject": s, "evidence": e}
                        for c, s, e in result]}
    if header:
        doc["header"] = header
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="the served site's routes and words, and whether it is the pin's")
    parser.add_argument("--base", default="http://127.0.0.1:8080")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--timeout", type=int, default=10)
    parser.add_argument("--grace", type=int, default=DEFAULT_GRACE)
    parser.add_argument("--now", type=float, default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--header", action="store_true")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--replay", metavar="FILE")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.header:
        print(json.dumps(header(args.base, args.root), indent=1, sort_keys=True))
        return 0
    if args.check_bindings:
        return check_bindings(args.root)
    if args.replay:
        return replay(args.replay)
    try:
        result, probed = probe(args.base, args.root, args.timeout, args.grace, args.now)
    except Unreadable as gap:
        print(f"GAP live_read: {gap}")
        return 2
    code = 1 if result else 0
    if args.json:
        print(json.dumps(document("read", args.base, result, code, probed,
                                  header(args.base, args.root)), indent=1))
    else:
        for check, subject, evidence in result:
            print(f"FAIL live:{check}:{subject}: {evidence}")
        print(f"{len(result)} finding(s) on {args.base} "
              f"({len(probed)} route(s) probed)")
    return code


if __name__ == "__main__":
    sys.exit(main())
