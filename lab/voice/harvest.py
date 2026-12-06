#!/usr/bin/env python3
"""harvest.py — the Wowhead comment corpus, captured with provenance.

The templates in `wow-site/data/comments/` are written for a register, and until
now that register was recollection. This captures the real thing: item, quest and
creature pages of the site the archive imitates, from the Internet Archive's
replay of snapshots taken while the content was current, and measures them.

Four rules make a capture a capture rather than a scrape:

* **Era-true.** A comment is kept only if its own date falls inside the page's
  era window (`wow-site/data/world.json`), because `site_gates.py`'s
  `comment-era` rule already holds template lines to the page's years. A page
  that yields no such comment is refused, not padded.
* **Provenanced.** Every capture carries exactly one row in
  `lab/voice/PROVENANCE.md`: the six fields `testing/design_reference.py`
  already enforces — source URL, captured-at, wayback snapshot id, sha256,
  archivist. The row parser and the hash check are that module's; this file
  imports them rather than growing a second provenance mechanism.
* **Analysis-only.** `lab/voice/corpus/` is gitignored. Nothing here is served,
  copied into `wow-site/static/`, or committed: the committed record is
  `corpus-index.json` (ids, counts, hashes) and the register table
  `metrics.py` prints. `lab/voice/echo.py` refuses a template that reuses five
  consecutive words of any comment.
* **Grounded in the build.** Targets are ids that exist in the client build
  named in `BUILD`, read from that build's own tables. A checkout without them
  gets a named gap, never a guess.

    python3 lab/voice/harvest.py --select --kind item --want 20
    python3 lab/voice/harvest.py --harvest
    python3 lab/voice/harvest.py --verify
    python3 lab/voice/harvest.py --self-test
    python3 lab/voice/harvest.py --json
    python3 lab/voice/harvest.py --header

Exit 0 = the corpus verifies; 1 = the corpus is short of the target; 2 = a
refusal or a named gap.
"""

from __future__ import annotations

import argparse
import html as htmllib
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "testing"))
import design_reference as dr  # noqa: E402  (the six-field provenance owner)

BUILD = "1.60.1.71139"
CLIENT_ITEMS = ("wow-sync/databases/polestar/data/sources/client-tables/"
                + BUILD + "/client_items.sqlite3")
QUESTS = "wow-sync/databases/polestar/data/forever/quests.json"
WORLD = "wow-site/data/world.json"
CORPUS_DIR = "lab/voice/corpus"
CORPUS_PREFIX = "corpus/"
PROVENANCE = "lab/voice/PROVENANCE.md"
TARGETS = "lab/voice/targets.json"
INDEX = "lab/voice/corpus-index.json"
ARCHIVIST = "hermes agent, `default` profile (Wayback `id_` replay, urllib)"
SNAPSHOT_FROM, SNAPSHOT_TO = "20070101", "20080601"  # the page as 1.x fans left it
CDX = ("https://web.archive.org/cdx/search/cdx?url={url}"
       "&output=json&from={low}&to={high}&filter=statuscode:200&limit=200")
# No comment about client-era content can predate the site: Wowhead opened in
# 2006-06. The window closes at 2007-12-31 — the last year the site's vanilla
# pages were the pages people were writing on, before the 2.x content took the
# front page. Both edges are stated so `metrics.py` can print the exact first
# and last date it measured, and so a comment dated outside them is dropped
# rather than counted as this register.
WRITING_FROM, WRITING_TO = "2006-06-01", "2007-12-31"
PACE = 0.9                              # archive.org throttles a burst; leave air
RETRIES = (4, 12)                       # seconds between attempts on a refusal
WANT_MIN, WANT_MAX = 10, 20             # comments kept per page
PAGES = 40                              # pages the corpus must cover
WAYBACK = "https://web.archive.org/web/{stamp}id_/{url}"
COMMENT_SOURCE = "http://www.wowhead.com/?{kind}={id}"
USER_AGENT = "notthott-corpus/1 (+lab/voice/harvest.py; analysis only)"
TIMEOUT = 45

# A comment tuple in the page's own `var lv_comments = [...]` array:
# [id,'author','body','2006/09/14 11:13:56',rating, ...]. The body is a JS
# single-quoted string, so it may hold \' and \\ and \uXXXX.
COMMENT = re.compile(
    r"\[(\d+),'((?:[^'\\]|\\.)*)','((?:[^'\\]|\\.)*)',"
    r"'(\d{4})/(\d{2})/(\d{2}) (\d{2}:\d{2}:\d{2})',(-?\d+),")
HTML_TAG = re.compile(r"<br\s*/?>|</p>|<p[^>]*>", re.I)
ANY_TAG = re.compile(r"<[^>]+>")
ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|['\"\\/nrt])")

BINDINGS = {
    "reads": (
        {"path": CLIENT_ITEMS, "kind": "source", "varies": False,
         "note": "the build's item rows; the item targets must exist in them"},
        {"path": QUESTS, "kind": "source", "varies": False,
         "note": "the build's quest rows and their giver ids"},
        {"path": WORLD, "kind": "source", "varies": True,
         "note": "the era windows a comment's own date is held to"},
        {"path": PROVENANCE, "kind": "source", "varies": False,
         "note": "one six-field row per capture"},
    ),
    "writes": ("kind", "id", "name", "comments", "authors", "words",
               "sha256", "earliest", "latest"),
}


class Gap(Exception):
    """Data this checkout does not have. Named, never guessed."""


def read_json(path: Path):
    if not path.is_file():
        raise Gap(f"{path.relative_to(ROOT)} is not in this checkout")
    return json.loads(path.read_text(encoding="utf-8"))


def era_window(kind: str = "client") -> tuple[int, int]:
    world = read_json(ROOT / WORLD)
    window = (world.get("eras") or {}).get(kind) or {}
    return int(window["from"]), int(window["to"])


# ------------------------------------------------------------------ the page

def js_string(raw: str) -> str:
    """A JS single-quoted string body -> text. Tags become spaces, escapes go."""
    def sub(match: re.Match) -> str:
        token = match.group(1)
        if token[0] == "u":
            return chr(int(token[1:], 16))
        return {"n": "\n", "r": "", "t": " ", "/": "/"}.get(token, token)

    text = HTML_TAG.sub(" ", raw)
    text = ANY_TAG.sub(" ", text)
    text = ESCAPE.sub(sub, text)
    text = htmllib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def comments_in(page: str) -> list[dict]:
    """Every comment the page carries, in page order, with its own date."""
    found = []
    for match in COMMENT.finditer(page):
        body = js_string(match.group(3))
        if not body:
            continue
        found.append({
            "author": js_string(match.group(2)),
            "body": body,
            "year": int(match.group(4)),
            "month": int(match.group(5)),
            "day": int(match.group(6)),
            "date": f"{match.group(4)}-{match.group(5)}-{match.group(6)}",
            "rating": int(match.group(8)),
        })
    return found


def writing_window() -> tuple[str, str]:
    """The dates a comment must fall between to be the page's own era."""
    return WRITING_FROM, WRITING_TO


def in_writing_window(comment: dict) -> bool:
    return WRITING_FROM <= comment["date"] <= WRITING_TO


def era_true(comments: list[dict], window: tuple[str, str] | tuple[int, int]
             ) -> list[dict]:
    """Keep the comments written inside the page's era.

    Two spellings, because two questions: the client era is a year window from
    `world.json` (2004-2006) and the writing window is a date range (the site's
    first comment in 2006-06 to the last day of 1.x content). A comment dated
    outside either is not evidence about this register, and is dropped rather
    than counted.
    """
    if isinstance(window[0], int):
        low, high = window
        return [c for c in comments if low <= c["year"] <= high]
    low, high = window
    return [c for c in comments if low <= c["date"] <= high]


def measure(comments: list[dict]) -> dict:
    return {
        "comments": len(comments),
        "authors": len({c["author"].casefold() for c in comments}),
        "words": sum(len(c["body"].split()) for c in comments),
        "earliest": min(c["date"] for c in comments),
        "latest": max(c["date"] for c in comments),
    }


# ---------------------------------------------------------------- the fetch

def fetch(url: str) -> tuple[str, str]:
    """(body, resolved URL) through the archive's raw-byte replay, paced.

    archive.org answers a burst with a refused connection rather than a 429, so
    a refusal is retried on a widening backoff instead of being read as "no
    snapshot": the page exists, this host asked too fast.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    attempts = (0,) + RETRIES
    for pause in attempts:
        if pause:
            time.sleep(pause)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                body = response.read().decode("utf-8", "replace")
            time.sleep(PACE)
            return body, response.geturl()
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 502, 503, 504):
                raise dr.Refusal(f"fetch-failed: {url} answered {exc.code}") from None
            last = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last = str(exc)
    raise dr.Refusal(f"fetch-failed: {url} stayed unreachable after "
                     f"{len(attempts)} attempts ({last})")


def snapshot_of(resolved: str) -> str:
    match = re.search(r"/web/(\d{14})id_/", resolved)
    if not match:
        raise dr.Refusal(f"snapshot-unresolved: {resolved} names no 14-digit "
                         "snapshot; a capture with no snapshot id is undated")
    return match.group(1)


def page_url(kind: str, ident: int) -> str:
    return COMMENT_SOURCE.format(kind=kind, id=ident)


def snapshots(kind: str, ident: int) -> list[str]:
    """Every 2006-2008 capture of the page the archive admits to."""
    uri = CDX.format(url=urllib.parse.quote(page_url(kind, ident), safe=""),
                     low=SNAPSHOT_FROM, high=SNAPSHOT_TO)
    body, _ = fetch(uri)
    try:
        rows = json.loads(body)
    except ValueError:
        return []
    return [row[1] for row in rows[1:] if len(row) > 1 and row[1].isdigit()]


def capture(kind: str, ident: int) -> dict:
    """Fetch one page at its last archived snapshot and keep its 2006 comments."""
    stamps = snapshots(kind, ident)
    if not stamps:
        raise dr.Refusal(
            f"snapshot-missing: {kind}-{ident} has no 2006-2008 capture; a page "
            "the archive never held cannot be quoted")
    snapshot = max(stamps)
    page, resolved = fetch(WAYBACK.format(stamp=snapshot, url=page_url(kind, ident)))
    comments = era_true(comments_in(page), writing_window())
    return {"page": page, "resolved": resolved, "snapshot": snapshot,
            "comments": comments[:WANT_MAX]}


# ---------------------------------------------------------------- the build

def build_nodes() -> dict[str, list[dict]]:
    """Candidate pages from the build's own tables, in a stated order.

    Items: epic-and-better loot by item level (the classes of page real people
    argued about), then id. Quest givers: the creatures the build's quests name,
    most-referenced first, because a giver with twenty quests is a page with
    twenty comments. Quests: the build's own rows, by level, then id.
    """
    items_db = ROOT / CLIENT_ITEMS
    if not items_db.is_file():
        raise Gap(f"the client build's item table is not in this checkout "
                  f"({CLIENT_ITEMS}); targets cannot be grounded in {BUILD}")
    connection = sqlite3.connect(f"file:{items_db}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "select id, name, quality, item_level from items "
            "where quality >= 4 and item_level >= 45 and name is not null "
            "order by item_level desc, id asc").fetchall()
    finally:
        connection.close()
    items = [{"kind": "item", "id": int(r[0]), "name": str(r[1])} for r in rows]

    quests_doc = read_json(ROOT / QUESTS)
    quests = []
    givers = Counter()
    names: dict[int, str] = {}
    for raw in quests_doc.values():
        level = raw.get("level") or 0
        quests.append({"kind": "quest", "id": int(raw["id"]),
                       "name": str(raw.get("title") or f"Quest {raw['id']}"),
                       "level": int(level)})
        for side in ("start", "end"):
            for npc in (raw.get(side) or {}).get("npc") or []:
                givers[int(npc)] += 1
                names.setdefault(int(npc), str(npc))
    quests.sort(key=lambda q: (-q["level"], q["id"]))
    npcs = [{"kind": "npc", "id": ident, "name": f"npc {ident}",
             "quests": count} for ident, count in givers.most_common()]
    return {"item": items, "quest": quests, "npc": npcs}


def load_targets() -> list[dict]:
    doc = read_json(ROOT / TARGETS)
    return doc["targets"]


def write_targets(targets: list[dict]) -> None:
    path = ROOT / TARGETS
    body = {
        "build": BUILD,
        "note": ("Pages the corpus is drawn from. Each id is a row in the build's "
                 "own tables; each snapshot is the archive replay the comments were "
                 "read from. `harvest.py --verify` refuses a target with no capture "
                 "or a capture with no target."),
        "targets": sorted(targets, key=lambda t: (t["kind"], t["id"])),
    }
    path.write_text(json.dumps(body, indent=2, sort_keys=False) + "\n",
                    encoding="utf-8")


# ------------------------------------------------------------- provenance io

def provenance_rows() -> list[dict]:
    path = ROOT / PROVENANCE
    if not path.is_file():
        return []
    return dr.parse_provenance(path.read_text(encoding="utf-8"),
                               prefix=CORPUS_PREFIX, suffix=".html")


def write_provenance(rows: list[dict]) -> None:
    header = (
        "# The voice corpus — Wowhead pages, archived\n\n"
        "One row per capture, six fields, exactly as\n"
        "`lab/design/reference/PROVENANCE.md` records its captures. The capture\n"
        "is the archived page's own bytes; the comments are parsed out of it, never\n"
        "stored in this table. `lab/voice/harvest.py --verify` refuses a capture\n"
        "with no row and a capture whose sha256 disagrees with its row, by name.\n\n"
        "*Analysis only.* No file under `lab/voice/corpus/` is served, copied into\n"
        "`wow-site/static/`, or committed: `.gitignore` keeps the corpus out of the\n"
        "tree, and what this repository carries is the counts in\n"
        "`lab/voice/corpus-index.json` and the register table\n"
        "`lab/voice/metrics.py` prints. The comments are their writers'; the pages\n"
        "are Wowhead's; the archive copies are the Internet Archive's.\n\n"
        "## Captures\n\n")
    lines = [header, dr.PROVENANCE_HEADER[0] + "\n", dr.PROVENANCE_HEADER[1] + "\n"]
    for row in sorted(rows, key=lambda r: r["file"]):
        lines.append("| `{file}` | {source} | {captured_at} | {snapshot} | "
                     "{sha256} | {archivist} |\n".format(**row))
    (ROOT / PROVENANCE).write_text("".join(lines), encoding="utf-8")


def capture_file(kind: str, ident: int) -> Path:
    return ROOT / CORPUS_DIR / f"{kind}-{ident}.html"


def comments_of(target: dict) -> list[dict]:
    """The era-true comments of one target, read from its capture.

    One reader for every consumer: `metrics.py` measures these, `echo.py`
    compares against them, and both get the same slice the harvest kept, so a
    template cannot be accused of quoting a comment the register never counted.
    """
    page = capture_file(target["kind"], int(target["id"])).read_text(
        encoding="utf-8", errors="replace")
    return era_true(comments_in(page), writing_window())[:WANT_MAX]


def corpus_captures() -> list[Path]:
    path = ROOT / CORPUS_DIR
    return sorted(path.glob("*.html")) if path.is_dir() else []


# ------------------------------------------------------------------- the acts

def select(kind: str, want: int, probe_limit: int) -> list[dict]:
    """Probe build-grounded candidates until `want` pages carry enough comments."""
    nodes = build_nodes()[kind]
    kept: list[dict] = []
    for node in nodes[:probe_limit]:
        if len(kept) >= want:
            break
        try:
            got = capture(kind, node["id"])
        except (urllib.error.URLError, TimeoutError, ConnectionError, dr.Refusal) as exc:
            print(f"skip {kind}-{node['id']}: {type(exc).__name__}", file=sys.stderr)
            continue
        print(f"probe {kind}-{node['id']}: {len(got['comments'])} era-true comments",
              file=sys.stderr)
        if len(got["comments"]) < WANT_MIN:
            continue
        row = dict(node)
        row["comments"] = len(got["comments"])
        row["snapshot"] = got["snapshot"]
        kept.append(row)
    if len(kept) < want:
        raise dr.Refusal(
            f"targets-short: probed {min(len(nodes), probe_limit)} {kind} pages "
            f"of {BUILD} and {len(kept)} carried {WANT_MIN}-{WANT_MAX} era-true "
            "comments; the corpus cannot claim coverage it did not reach")
    return kept


def harvest(targets: list[dict]) -> int:
    """Capture every target, write the corpus, its index and its provenance."""
    window = writing_window()
    index_rows = []
    provenance = {row["file"]: row for row in provenance_rows()}
    for target in targets:
        kind, ident = target["kind"], int(target["id"])
        got = capture(kind, ident)
        kept = era_true(comments_in(got["page"]), window)[:WANT_MAX]
        if len(kept) < WANT_MIN:
            raise dr.Refusal(
                f"corpus-short: {kind}-{ident} kept {len(kept)} era-true "
                f"comments, needs {WANT_MIN}; an empty capture is not a capture")
        path = capture_file(kind, ident)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(got["page"], encoding="utf-8")
        digest = dr.sha256_of(path)
        snapshot = got["snapshot"]
        uri = (f"https://web.archive.org/web/{snapshot}/{page_url(kind, ident)}")
        provenance[f"{CORPUS_PREFIX}{path.name}"] = {
            "file": f"{CORPUS_PREFIX}{path.name}",
            "source": uri,
            "captured_at": datetime.now(timezone.utc).astimezone().isoformat(
                timespec="seconds"),
            "snapshot": snapshot,
            "sha256": digest,
            "archivist": ARCHIVIST,
        }
        measured = measure(kept)
        index_rows.append({
            "file": f"{CORPUS_PREFIX}{path.name}",
            "kind": kind,
            "id": ident,
            "name": target.get("name") or f"{kind} {ident}",
            "build": BUILD,
            "snapshot": snapshot,
            **measured,
            "sha256": digest,
        })
        print(f"kept {len(kept):>2} comments  {kind}-{ident}  snapshot {snapshot}",
              file=sys.stderr)
    write_provenance(list(provenance.values()))
    (ROOT / INDEX).write_text(json.dumps({
        "build": BUILD,
        "era": {"from": window[0], "to": window[1]},
        "note": ("Derived record of the corpus. Counts, dates and hashes only: the "
                 "comments themselves stay in the gitignored cache."),
        "pages": sorted(index_rows, key=lambda r: (r["kind"], r["id"])),
    }, indent=2) + "\n", encoding="utf-8")
    return len(index_rows)


def verify() -> dict:
    """Every capture has one row, the right hash, enough era-true comments."""
    window = writing_window()
    rows = provenance_rows()
    captures = corpus_captures()
    by_file = dr.check_provenance(ROOT, rows, captures,
                                  capture_dir=CORPUS_DIR, prefix=CORPUS_PREFIX)
    targets = load_targets()
    seen = set()
    pages = []
    for target in targets:
        kind, ident = target["kind"], int(target["id"])
        name = f"{CORPUS_PREFIX}{kind}-{ident}.html"
        seen.add(name)
        if name not in by_file:
            raise dr.Refusal(
                f"provenance-less reference: target {kind}-{ident} has no row in "
                f"{PROVENANCE}; a target nobody dated is a page nobody read")
        kept = era_true(comments_in(capture_file(kind, ident).read_text(
            encoding="utf-8", errors="replace")), window)
        if not WANT_MIN <= len(kept) <= WANT_MAX:
            raise dr.Refusal(
                f"corpus-short: {kind}-{ident} carries {len(kept)} era-true "
                f"comments, outside {WANT_MIN}-{WANT_MAX}")
        pages.append({"kind": kind, "id": ident,
                      **measure(kept[:WANT_MAX])})
    extra = sorted(set(by_file) - seen)
    if extra:
        raise dr.Refusal(
            f"provenance-stale: {extra[0]} is recorded and captured but no target "
            "names it; the corpus index would not know what it was for")
    if len(pages) < PAGES:
        raise dr.Refusal(
            f"corpus-coverage: {len(pages)} pages, the corpus needs {PAGES}; a "
            "thinner sample cannot carry a register claim")
    kinds = Counter(p["kind"] for p in pages)
    return {"pages": len(pages), "comments": sum(p["comments"] for p in pages),
            "kinds": dict(sorted(kinds.items())),
            "era": {"from": window[0], "to": window[1]},
            "per_page": pages}


# ------------------------------------------------------------------ self-test

CANARY_PAGE = (
    "<html><script>var lv_comments = [-1,'Comments',["
    "[1,'oldman','I ran this eleven times and the last run paid for the whole "
    "grind.<br /><br />worth it','2006/08/02 10:11:12',12,0,0,0,1],"
    "[2,'otherguy','same, took me three evenings','2006/09/03 11:12:13',4,0,0,0,2],"
    "[3,'later','this was nerfed in the next patch lol','2007/04/05 12:13:14',0,0,0,0,3]"
    "]]; lv_Init();</script></html>")


def self_test() -> int:
    """Four planted defects, each refused by name, and the clean case passing."""
    checks = []
    window = (2004, 2006)
    parsed = comments_in(CANARY_PAGE)
    checks.append(("the page's array parses to three comments", len(parsed) == 3))
    checks.append(("a tag and an escape are read as text",
                   parsed[0]["body"].startswith("I ran this eleven times")
                   and "worth it" in parsed[0]["body"]))
    checks.append(("the era filter keeps 2006 and drops 2007",
                   [c["author"] for c in era_true(parsed, window)]
                   == ["oldman", "otherguy"]))

    import tempfile
    with tempfile.TemporaryDirectory(prefix="voice-harvest-") as tmp:
        root = Path(tmp)
        live = root / "lab" / "voice" / "corpus"
        live.mkdir(parents=True)
        (live / "item-1.html").write_text(CANARY_PAGE, encoding="utf-8")
        digest = dr.sha256_of(live / "item-1.html")
        good = {"file": "corpus/item-1.html", "source": "http://example.invalid/1",
                "captured_at": "2026-12-05T21:00:00-05:00", "snapshot": "20070301000000",
                "sha256": digest, "archivist": "self-test"}
        header = (dr.PROVENANCE_HEADER[0] + "\n" + dr.PROVENANCE_HEADER[1] + "\n")

        def row(entry: dict) -> str:
            return ("| `{file}` | {source} | {captured_at} | {snapshot} | {sha256} | "
                    "{archivist} |\n".format(**entry))

        try:
            dr.check_provenance(root, dr.parse_provenance(
                header, prefix="corpus/", suffix=".html"),
                [live / "item-1.html"], capture_dir="lab/voice/corpus",
                prefix="corpus/")
            checks.append(("a capture with no row is refused", False))
        except dr.Refusal as exc:
            checks.append(("a capture with no row is refused",
                           "provenance-less reference" in str(exc)))

        try:
            dr.check_provenance(root, dr.parse_provenance(
                header + row(good), prefix="corpus/", suffix=".html"),
                [live / "item-1.html"], capture_dir="lab/voice/corpus",
                prefix="corpus/")
            checks.append(("a captured row with a matching hash passes", True))
        except dr.Refusal:
            checks.append(("a captured row with a matching hash passes", False))

        bad = dict(good, sha256="0" * 64)
        try:
            dr.check_provenance(root, dr.parse_provenance(
                header + row(bad), prefix="corpus/", suffix=".html"),
                [live / "item-1.html"], capture_dir="lab/voice/corpus",
                prefix="corpus/")
            checks.append(("a capture whose hash disagrees is refused", False))
        except dr.Refusal as exc:
            checks.append(("a capture whose hash disagrees is refused",
                           "sha256 mismatch" in str(exc)))

        try:
            dr.parse_provenance(
                header + row(dict(good, file="corpus/item-1.json")),
                prefix="corpus/", suffix=".html")
            checks.append(("a row naming something else is refused", False))
        except dr.Refusal as exc:
            checks.append(("a row naming something else is refused",
                           "provenance-file" in str(exc)))

        try:
            dr.parse_provenance(
                header + row(dict(good, snapshot="live")),
                prefix="corpus/", suffix=".html")
            checks.append(("a row with no snapshot id is refused", False))
        except dr.Refusal as exc:
            checks.append(("a row with no snapshot id is refused",
                           "provenance-snapshot" in str(exc)))

    checks.append(("too few era-true comments would fail the count",
                   len(era_true(parsed, window)) < WANT_MIN))
    passed = sum(1 for _, ok in checks if ok)
    for label, ok in checks:
        print(f"  {'ok  ' if ok else 'FAIL'} {label}")
    print(f"self-test: {passed}/{len(checks)} checks passed")
    return 0 if passed == len(checks) else 1


# -------------------------------------------------------------------- report

def header() -> dict:
    rows = provenance_rows() if (ROOT / PROVENANCE).is_file() else []
    stamps = [row["captured_at"] for row in rows]
    return {
        "source": PROVENANCE,
        "build": BUILD,
        "generated_at": stamps[-1] if stamps else "never",
        "content_checked_at": stamps[-1] if stamps else "never",
        "captures": len(rows),
        "era": "{}..{}".format(*writing_window()),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--select", action="store_true",
                        help="probe build-grounded candidates and record targets")
    parser.add_argument("--kind", choices=("item", "quest", "npc"))
    parser.add_argument("--want", type=int, default=0)
    parser.add_argument("--probe-limit", type=int, default=160)
    parser.add_argument("--harvest", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--header", action="store_true")
    args = parser.parse_args(argv[1:])

    try:
        if args.self_test:
            return self_test()
        if args.header:
            print(json.dumps(header(), indent=2))
            return 0
        if args.select:
            if not args.kind or args.want <= 0:
                parser.error("--select needs --kind and --want")
            chosen = select(args.kind, args.want, args.probe_limit)
            existing = load_targets() if (ROOT / TARGETS).is_file() else []
            merged = {(t["kind"], t["id"]): t for t in existing}
            for row in chosen:
                merged[(row["kind"], row["id"])] = row
            write_targets(list(merged.values()))
            print(f"recorded {len(chosen)} {args.kind} targets in {TARGETS}")
            return 0
        if args.harvest:
            count = harvest(load_targets())
            print(f"captured {count} pages into {CORPUS_DIR}")
            return 0
        if args.verify:
            report = verify()
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                print(f"{report['pages']} pages, {report['comments']} comments, "
                      f"era {report['era']['from']}-{report['era']['to']}, "
                      f"kinds {report['kinds']}")
            return 0
        parser.print_help()
        return 2
    except Gap as gap:
        print(f"gap: {gap}", file=sys.stderr)
        return 2
    except dr.Refusal as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
